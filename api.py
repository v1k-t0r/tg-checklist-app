import base64
import hashlib
import os
import re
import secrets
import time
from datetime import datetime, UTC

from flask import Flask, abort, g, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

import bills
import i18n
from auth import AuthError, validate_init_data
from bot import BotError
from limits import Limited, Limiter
from store import MAX_ITEMS, BillsFull, Exists, Gone, ListFull, NotFound, NotSection

MAX_TEXT = 500
MAX_NAME = 100
# The client generates list ids (128 random bits, hex). Knowing the id is what
# grants access to a list, so ids must stay unguessable.
LIST_ID = re.compile(r"[0-9a-f]{32}")
ITEM_ID = re.compile(r"[0-9a-f]{28}")
# Amounts entered by hand: in cents, with an id the client makes (so it can remove one
# before the server answers).
BILL_ID = re.compile(r"[0-9a-f]{16}")
MAX_AMOUNT = 999_999_999


# Firestore documents written per change: the item, and the list's version.
WRITES_PER_CHANGE = 2

# On every response from the app: the API's JSON, and 404s. The page's own
# headers are in app.yaml.
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Strict-Transport-Security": "max-age=31536000",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def create_app(store, bot_token, max_age=86400, limiter=None, bot=None):
    """Without a bot, Share sends a plain link (see index.html)."""
    limiter = limiter or Limiter()
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 8 * 1024
    privacy_page, privacy_csp = load_privacy(app.root_path)
    mic_test_page, mic_test_headers = load_mic_test(app.root_path)
    version = load_version(app.root_path)

    @app.before_request
    def authenticate():
        if not request.path.startswith(("/lists/", "/items/")):
            return
        scheme, _, init_data = request.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "tma":
            abort(401, "missing init data")
        try:
            g.user_id, g.user_name, g.lang = validate_init_data(init_data, bot_token, max_age, time.time())
        except AuthError as e:
            abort(401, str(e))
        limiter.check_request(g.user_id, "read" if request.method == "GET" else "write")

    @app.after_request
    def headers(resp):
        resp.headers.setdefault("Cache-Control", "no-store")
        for name, value in SECURITY_HEADERS.items():
            resp.headers.setdefault(name, value)
        return resp

    @app.errorhandler(HTTPException)
    def http_error(e):
        return jsonify(error=e.description), e.code

    @app.errorhandler(NotFound)
    def not_found(_):
        return jsonify(error="not found"), 404

    @app.errorhandler(Limited)
    def limited(e):
        resp = jsonify(error=e.message, reason=e.reason)  # the page words it by reason
        resp.headers["Retry-After"] = str(e.retry_after)
        return resp, 429

    @app.errorhandler(Exists)
    def exists(_):
        return jsonify(error="list already exists"), 409

    @app.errorhandler(Gone)
    def gone(_):
        return jsonify(error="list was deleted"), 410

    @app.errorhandler(bills.NotABill)
    def not_a_bill(e):
        return jsonify(error=str(e)), 400

    @app.errorhandler(NotSection)
    def not_section(_):
        return jsonify(error="only sections have bills"), 400

    @app.errorhandler(BillsFull)
    def bills_full(_):
        return jsonify(error="section has too many bills"), 409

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
        items = store.list_items(list_id, info["order"]) if version else []
        return jsonify(id=list_id, name=info["name"], version=version, deleted=info["deleted"],
                       updated_by=info["updated_by"], updated_by_name=info["updated_by_name"],
                       items=[to_json(i) for i in items])

    @app.patch("/lists/<list_id>")
    def rename_list(list_id):
        """Creates the list if needed. A name can't be cleared: sharing needs one."""
        check_id(LIST_ID, list_id)
        name = json_body().get("name")
        if not isinstance(name, str):
            abort(400, "name must be a string")
        name = " ".join(name.split())
        if not 1 <= len(name) <= MAX_NAME:
            abort(400, f"name must be 1-{MAX_NAME} characters")
        check_new_list(list_id)
        limiter.reserve_writes(1)  # the list document only
        if store.rename_list(list_id, name, change()):
            limiter.list_created(g.user_id)
        return jsonify(id=list_id, name=name)

    @app.post("/lists/<list_id>/share")
    def share_list(list_id):
        """Prepares the message Share sends; returns its id for WebApp.shareMessage."""
        check_id(LIST_ID, list_id)
        if not bot:
            abort(501, "share messages are not set up")
        info = store.list_info(list_id)
        if info["deleted"]:
            raise Gone
        items = store.list_items(list_id, info["order"]) if info["version"] else []
        try:
            return jsonify(id=bot.prepare(g.user_id, list_id, info["name"], items, g.lang))
        except BotError as e:
            app.logger.warning("preparing share message: %s", e)
            abort(502, "Telegram is not responding")

    @app.delete("/lists/<list_id>")
    def delete_list(list_id):
        check_id(LIST_ID, list_id)
        # Items added meanwhile are deleted too but not counted; a small undercount.
        limiter.reserve_writes(len(store.list_items(list_id)) + 1)
        store.delete_list(list_id, change())
        return "", 204

    @app.post("/lists/<list_id>/move")
    def move_items(list_id):
        """Moves items (an item, or a section with its items) before another item,
        or last if before is null."""
        check_id(LIST_ID, list_id)
        body = json_body()
        ids, before = item_ids(body), body.get("before")
        if before is not None and not (isinstance(before, str) and ITEM_ID.fullmatch(before)
                                       and before not in ids):
            abort(400, "before must be the id of an item not moved, or null")
        limiter.reserve_writes(1)  # the list document only
        store.move_items(list_id, ids, before, change())
        return "", 204

    @app.post("/lists/<list_id>/items/delete")
    def delete_items(list_id):
        """Deletes items in one change: a section with its items."""
        check_id(LIST_ID, list_id)
        ids = item_ids(json_body())
        limiter.reserve_writes(len(ids) + 1)  # the items and the list
        store.delete_items(list_id, ids, change())
        return "", 204

    def check_new_list(list_id):
        # The list's version is only read when the user is out of new lists.
        if not limiter.may_create_list(g.user_id) and store.list_version(list_id) == 0:
            raise limiter.new_list_refused()

    @app.post("/lists/<list_id>/items")
    def add_item(list_id):
        check_id(LIST_ID, list_id)
        body = json_body()
        header = body.get("header", False)
        if not isinstance(header, bool):
            abort(400, "header must be a boolean")
        after = body.get("after")
        if after is not None and not (isinstance(after, str) and ITEM_ID.fullmatch(after)):
            abort(400, "after must be an item id, or null")
        now = utcnow()
        item = {
            "id": new_item_id(now),
            "list_id": list_id,
            "text": clean_text(body.get("text")),
            "done": False,
        } | ({"header": True} if header else {}) | change(now)
        check_new_list(list_id)
        limiter.reserve_writes(WRITES_PER_CHANGE)
        if store.add_item(item, after):
            limiter.list_created(g.user_id)
        return jsonify(to_json(item)), 201

    @app.post("/lists/<list_id>/bills")
    def add_bill_section(list_id):
        """Adds a section for a scanned bill, with the bill in it: named text, or "Bill"
        and the bill's date if text is missing or blank."""
        check_id(LIST_ID, list_id)
        body = json_body()
        url, text = body.get("url"), body.get("text", "")
        bill = bills.params(url)
        cents = bills.amount(bill)
        if not isinstance(text, str):
            abort(400, "text must be a string")
        name = clean_text(text) if text.strip() else bills.fallback_name(bill)
        check_new_list(list_id)
        now = utcnow()
        item = {
            "id": new_item_id(now),
            "list_id": list_id,
            "text": name,
            "done": False,
            "header": True,
            "bills": [{"url": url, "amount": cents}],
        } | change(now)
        limiter.reserve_writes(WRITES_PER_CHANGE)
        if store.add_item(item):
            limiter.list_created(g.user_id)
        return jsonify(to_json(item)), 201

    @app.post("/lists/<list_id>/sections")
    def add_section(list_id):
        """Adds a section named text, last, with items (texts, in order) in it, all in
        one change: what the page's dictation sends."""
        check_id(LIST_ID, list_id)
        body = json_body()
        texts = body.get("items", [])
        if not (isinstance(texts, list) and len(texts) < MAX_ITEMS):
            abort(400, f"items must be a list of at most {MAX_ITEMS - 1} texts")
        now = utcnow()
        rows = [clean_text(body.get("text"))] + [clean_text(t) for t in texts]
        # new_item_id is random past the time, so ids made in the same millisecond differ.
        items = [{
            "id": new_item_id(now),
            "list_id": list_id,
            "text": text,
            "done": False,
        } | ({"header": True} if i == 0 else {}) | change(now) for i, text in enumerate(rows)]
        check_new_list(list_id)
        limiter.reserve_writes(1 + len(items))  # the list, and each item
        if store.add_items(items):
            limiter.list_created(g.user_id)
        return jsonify([to_json(i) for i in items]), 201

    @app.post("/lists/<list_id>/copy")
    def copy_list(list_id):
        """Copies the list to the new list "to", named "<name> (copy)" in the user's language, with all its
        items unchecked."""
        check_id(LIST_ID, list_id)
        to = json_body().get("to")
        if not (isinstance(to, str) and LIST_ID.fullmatch(to)) or to == list_id:
            abort(400, "to must be a new list id")
        info = store.list_info(list_id)
        if not info["version"]:
            abort(404, "not found")
        if not limiter.may_create_list(g.user_id):
            raise limiter.new_list_refused()
        limiter.reserve_writes(info["item_count"] + 1)
        now = utcnow()
        name = copy_name(info["name"], g.lang)
        store.copy_list(list_id, to, name, change(now), lambda: new_item_id(now))
        limiter.list_created(g.user_id)
        return jsonify(id=to, name=name), 201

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

    @app.post("/items/<item_id>/bills")
    def add_bill(item_id):
        """Adds a scanned bill ({url}: the server reads its amount from the link) or an
        amount entered by hand ({id, amount}) to a section."""
        check_id(ITEM_ID, item_id)
        body = json_body()
        if "url" in body and "amount" not in body and "id" not in body:
            bill = {"url": body["url"], "amount": bills.amount(bills.params(body["url"]))}
        elif set(body) == {"id", "amount"}:
            amount = body["amount"]
            if not (isinstance(amount, int) and not isinstance(amount, bool)
                    and 1 <= amount <= MAX_AMOUNT):
                abort(400, f"amount must be 1-{MAX_AMOUNT} cents")
            bill = {"id": bill_id(body["id"]), "amount": amount}
        else:
            abort(400, "send a url, or an id and an amount")
        limiter.reserve_writes(WRITES_PER_CHANGE)
        return jsonify(to_json(store.add_bill(item_id, bill, change()))), 201

    @app.post("/items/<item_id>/bills/delete")
    def remove_bill(item_id):
        check_id(ITEM_ID, item_id)
        body = json_body()
        if set(body) == {"url"} and isinstance(body["url"], str):
            key, value = "url", body["url"]
        elif set(body) == {"id"}:
            key, value = "id", bill_id(body["id"])
        else:
            abort(400, "send the bill's url or id")
        limiter.reserve_writes(WRITES_PER_CHANGE)
        return jsonify(to_json(store.remove_bill(item_id, key, value, change())))

    @app.delete("/items/<item_id>")
    def delete_item(item_id):
        check_id(ITEM_ID, item_id)
        limiter.reserve_writes(WRITES_PER_CHANGE)
        store.delete_item(item_id, change())
        return "", 204

    @app.get("/_ah/warmup")
    def warmup():
        return ""

    @app.get("/cron/expire-lists")
    def expire_lists():
        # App Engine removes X-Appengine-* headers from outside requests, so only
        # its cron (cron.yaml) can send this one.
        if request.headers.get("X-Appengine-Cron") != "true":
            abort(403, "cron only")
        return jsonify(deleted=store.expire_inactive(utcnow()))

    @app.get("/version")
    def get_version():
        return jsonify(version)

    @app.get("/privacy")
    def privacy():
        return privacy_page, {"Content-Type": "text/html; charset=utf-8",
                              "Content-Security-Policy": privacy_csp,
                              "Cache-Control": "public, max-age=3600"}

    @app.get("/mic-test")
    def mic_test():
        """What on-device dictation would need, checked in Telegram (?startapp=mictest)."""
        return mic_test_page, mic_test_headers

    if not os.environ.get("GAE_ENV"):
        # In production app.yaml's static handler serves this. Same headers, so
        # that a page change the CSP blocks shows up locally too.
        @app.get("/")
        def index():
            with open(os.path.join(app.root_path, "static", "index.html"), encoding="utf-8") as f:
                return f.read(), page_headers(app.root_path)

        @app.get("/asr/<name>")
        def asr(name):
            resp = send_from_directory(os.path.join(app.root_path, "static", "asr"), name)
            resp.headers.update(page_headers(app.root_path, "/asr"))
            return resp

    return app


SEMVER = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")


def load_version(root):
    """VERSION (semver), and the commit the deploy workflow wrote to REVISION."""
    with open(os.path.join(root, "VERSION")) as f:
        version = f.read().strip()
    if not SEMVER.fullmatch(version):
        raise RuntimeError(f"VERSION is not MAJOR.MINOR.PATCH: {version!r}")
    try:
        with open(os.path.join(root, "REVISION")) as f:
            revision = f.read().strip()
    except FileNotFoundError:
        revision = "dev"
    return {"version": version, "revision": revision}


def inline_hash(page, tag):
    """The CSP hash of the page's inline <tag> (one without attributes)."""
    body = re.search(rf"<{tag}>(.*?)</{tag}>", page, re.S).group(1)
    return "'sha256-" + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode() + "'"


def load_privacy(root):
    """The privacy policy page, and a CSP allowing only its inline <style>."""
    with open(os.path.join(root, "static", "privacy.html"), encoding="utf-8") as f:
        page = f.read()
    return page, f"default-src 'none'; style-src {inline_hash(page, 'style')}; frame-ancestors 'none'"


def load_mic_test(root):
    """The microphone test page, and its headers: the main page's isolation and
    microphone policy, and a CSP for its own inline script and style, Telegram's
    script, and WebAssembly (which it checks it may compile)."""
    with open(os.path.join(root, "static", "mic-test.html"), encoding="utf-8") as f:
        page = f.read()
    csp = (f"default-src 'none'; script-src {inline_hash(page, 'script')} https://telegram.org "
           f"'wasm-unsafe-eval'; style-src {inline_hash(page, 'style')}; base-uri 'none'; "
           "form-action 'none'; frame-ancestors https://web.telegram.org")
    return page, {
        "Content-Type": "text/html; charset=utf-8",
        "Content-Security-Policy": csp,
        "Permissions-Policy": "camera=(), microphone=(self), geolocation=(), payment=(), usb=()",
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cross-Origin-Embedder-Policy": "credentialless",
    }


def page_headers(root, url="/"):
    """The headers of app.yaml's static handler for url: the page's, or dictation's files'."""
    import yaml  # requirements-dev.txt: only local runs serve the page

    with open(os.path.join(root, "app.yaml")) as f:
        handlers = yaml.safe_load(f)["handlers"]
    return next(h["http_headers"] for h in handlers if h["url"] == url)


def item_ids(body):
    ids = body.get("ids")
    if not (isinstance(ids, list) and 1 <= len(ids) <= MAX_ITEMS
            and all(isinstance(i, str) and ITEM_ID.fullmatch(i) for i in ids)
            and len(set(ids)) == len(ids)):
        abort(400, "ids must be a list of distinct item ids")
    return ids


def change(now=None):
    """Who changed an item or a list, and when."""
    return {"updated_by": g.user_id, "updated_by_name": g.user_name,
            "updated_at": now or utcnow()}


def new_item_id(now):
    """Time-prefixed, so items from before lists kept an order sort by age."""
    return f"{int(now.timestamp() * 1000):012x}{secrets.token_hex(8)}"


def copy_name(name, lang="en"):
    if not name:
        return ""
    suffix = i18n.TEXT[lang]["copy"].format("")
    return i18n.TEXT[lang]["copy"].format(name[:MAX_NAME - len(suffix)].rstrip())


def utcnow():
    return datetime.now(UTC)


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


def bill_id(value):
    if not (isinstance(value, str) and BILL_ID.fullmatch(value)):
        abort(400, "id must be 16 hex digits")
    return value


def to_json(item):
    return item | {"updated_at": item["updated_at"].isoformat()}
