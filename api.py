import hmac
import os
import re
import secrets
import time
from datetime import datetime, timezone

from flask import Flask, abort, g, jsonify, request
from werkzeug.exceptions import HTTPException

from auth import AuthError, validate_init_data
from bot import BotError, ShareSync, webhook_secret
from limits import Limited, Limiter
from store import Gone, ListFull, NotFound

MAX_TEXT = 500
MAX_NAME = 100
# The client generates list ids (128 random bits, hex). Knowing the id is what
# grants access to a list, so ids must stay unguessable.
LIST_ID = re.compile(r"[0-9a-f]{32}")
ITEM_ID = re.compile(r"[0-9a-f]{28}")
# Telegram's inline_message_id: base64url, used as a Firestore document id.
MESSAGE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")


# Firestore documents written per change: the item, and the list's version.
WRITES_PER_CHANGE = 2


def create_app(store, bot_token, max_age=86400, limiter=None, bot=None):
    """Without a bot, Share falls back to a plain link (see index.html)."""
    limiter = limiter or Limiter()
    shares = ShareSync(bot, store) if bot else None
    hook_secret = webhook_secret(bot_token)
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 8 * 1024

    @app.before_request
    def authenticate():
        if not request.path.startswith(("/lists/", "/items/")):
            return
        scheme, _, init_data = request.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "tma":
            abort(401, "missing init data")
        try:
            g.user_id, g.user_name = validate_init_data(init_data, bot_token, max_age, time.time())
        except AuthError as e:
            abort(401, str(e))
        limiter.check_request(g.user_id, "read" if request.method == "GET" else "write")

    @app.after_request
    def no_store(resp):
        resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    @app.errorhandler(HTTPException)
    def http_error(e):
        return jsonify(error=e.description), e.code

    @app.errorhandler(NotFound)
    def not_found(_):
        return jsonify(error="not found"), 404

    @app.errorhandler(Limited)
    def limited(e):
        resp = jsonify(error=e.message)
        resp.headers["Retry-After"] = str(e.retry_after)
        return resp, 429

    @app.errorhandler(Gone)
    def gone(_):
        return jsonify(error="list was deleted"), 410

    @app.errorhandler(ListFull)
    def list_full(_):
        return jsonify(error="list is full"), 409

    @app.get("/lists/<list_id>")
    def get_list(list_id):
        """204 if ?since=<version> is current. An unused id reads as empty."""
        check_id(LIST_ID, list_id)
        # Read the version before the items: if a write lands in between, the
        # client holds an old version and simply refetches on its next poll.
        info = store.list_info(list_id)
        version = info["version"]
        if request.args.get("since") == str(version):
            return "", 204
        items = store.list_items(list_id) if version else []
        return jsonify(id=list_id, name=info["name"], version=version, deleted=info["deleted"],
                       updated_by=info["updated_by"], updated_by_name=info["updated_by_name"],
                       items=[to_json(i) for i in items])

    @app.patch("/lists/<list_id>")
    def rename_list(list_id):
        """An empty name clears it. Creates the list if needed."""
        check_id(LIST_ID, list_id)
        name = json_body().get("name")
        if not isinstance(name, str):
            abort(400, "name must be a string")
        name = " ".join(name.split())
        if len(name) > MAX_NAME:
            abort(400, f"name must be at most {MAX_NAME} characters")
        check_new_list(list_id)
        limiter.reserve_writes(1)  # the list document only
        if store.rename_list(list_id, name, change()):
            limiter.list_created(g.user_id)
        if shares:
            shares.update(list_id)
        return jsonify(id=list_id, name=name)

    @app.post("/lists/<list_id>/share")
    def share_list(list_id):
        """Prepares a share message; returns its id for WebApp.shareMessage."""
        check_id(LIST_ID, list_id)
        if not bot:
            abort(501, "share messages are not set up")
        info = store.list_info(list_id)
        if info["deleted"]:
            raise Gone
        try:
            return jsonify(id=bot.prepare(g.user_id, list_id, info["name"]))
        except BotError as e:
            app.logger.warning("preparing share message: %s", e)
            abort(502, "Telegram is not responding")

    @app.post("/telegram/webhook")
    def webhook():
        """Records sent share messages, so that renames can edit them."""
        sent = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not hmac.compare_digest(sent.encode(), hook_secret.encode()):
            abort(403)
        update = request.get_json(silent=True)
        chosen = update.get("chosen_inline_result") if isinstance(update, dict) else None
        if not isinstance(chosen, dict) or not shares:
            return ""
        list_id, message_id = chosen.get("result_id"), chosen.get("inline_message_id")
        if not (isinstance(list_id, str) and LIST_ID.fullmatch(list_id)
                and isinstance(message_id, str) and MESSAGE_ID.fullmatch(message_id)):
            return ""
        try:
            limiter.reserve_writes(1)
        except Limited:
            return ""  # an error would only make Telegram retry
        store.add_share(list_id, message_id, utcnow())
        return ""

    @app.delete("/lists/<list_id>")
    def delete_list(list_id):
        check_id(LIST_ID, list_id)
        # Items added meanwhile are deleted too but not counted; a small undercount.
        limiter.reserve_writes(len(store.list_items(list_id)) + 1)
        store.delete_list(list_id, change())
        if shares:
            shares.update(list_id)
        return "", 204

    def check_new_list(list_id):
        # The list's version is only read when the user is out of new lists.
        if not limiter.may_create_list(g.user_id) and store.list_version(list_id) == 0:
            raise limiter.new_list_refused()

    @app.post("/lists/<list_id>/items")
    def add_item(list_id):
        check_id(LIST_ID, list_id)
        now = utcnow()
        item = {
            "id": f"{int(now.timestamp() * 1000):012x}{secrets.token_hex(8)}",
            "list_id": list_id,
            "text": clean_text(json_body().get("text")),
            "done": False,
        } | change(now)
        check_new_list(list_id)
        limiter.reserve_writes(WRITES_PER_CHANGE)
        if store.add_item(item):
            limiter.list_created(g.user_id)
        return jsonify(to_json(item)), 201

    @app.patch("/items/<item_id>")
    def patch_item(item_id):
        check_id(ITEM_ID, item_id)
        body = json_body()
        changes = {}
        if "text" in body:
            changes["text"] = clean_text(body["text"])
        if "done" in body:
            if not isinstance(body["done"], bool):
                abort(400, "done must be a boolean")
            changes["done"] = body["done"]
        if not changes:
            abort(400, "nothing to update")
        changes |= change()
        limiter.reserve_writes(WRITES_PER_CHANGE)
        return jsonify(to_json(store.patch_item(item_id, changes)))

    @app.delete("/items/<item_id>")
    def delete_item(item_id):
        check_id(ITEM_ID, item_id)
        limiter.reserve_writes(WRITES_PER_CHANGE)
        store.delete_item(item_id, change())
        return "", 204

    @app.get("/_ah/warmup")
    def warmup():
        return ""

    if not os.environ.get("GAE_ENV"):
        # In production app.yaml's static handler serves this.
        @app.get("/")
        def index():
            with open(os.path.join(app.root_path, "static", "index.html")) as f:
                return f.read()

    return app


def change(now=None):
    """Who changed an item or a list, and when."""
    return {"updated_by": g.user_id, "updated_by_name": g.user_name,
            "updated_at": now or utcnow()}


def utcnow():
    return datetime.now(timezone.utc)


def check_id(pattern, value):
    if not pattern.fullmatch(value):
        abort(404, "not found")


def json_body():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        abort(400, "invalid JSON body")
    return body


def clean_text(text):
    text = text.strip() if isinstance(text, str) else ""
    if not 1 <= len(text) <= MAX_TEXT:
        abort(400, f"text must be 1-{MAX_TEXT} characters")
    return text


def to_json(item):
    return item | {"updated_at": item["updated_at"].isoformat()}
