"""Telegram Bot API: share messages that follow the list's name.

Share asks the bot to prepare a message (savePreparedInlineMessage), which the
Mini App hands to Telegram.WebApp.shareMessage. When the user sends it,
Telegram posts a chosen_inline_result update to the webhook with the message's
inline_message_id. That needs inline feedback enabled in BotFather, and a
keyboard on the message. Renaming or deleting the list then edits every
recorded message.
"""

import hashlib
import hmac
import json
import logging
import os
import threading
import urllib.error
import urllib.request

log = logging.getLogger(__name__)

# Messages edited per change; older shares keep their text.
MAX_EDITS = 20


def load_bot_token():
    """BOT_TOKEN, or the Secret Manager secret named by BOT_TOKEN_SECRET."""
    token = os.environ.get("BOT_TOKEN", "").strip()
    if token:
        return token
    name = os.environ.get("BOT_TOKEN_SECRET")
    if not name:
        raise RuntimeError("set BOT_TOKEN or BOT_TOKEN_SECRET")
    from google.cloud import secretmanager

    project = os.environ["GOOGLE_CLOUD_PROJECT"]
    res = secretmanager.SecretManagerServiceClient().access_secret_version(
        name=f"projects/{project}/secrets/{name}/versions/latest"
    )
    token = res.payload.data.decode().strip()
    if not token:
        raise RuntimeError(f"secret {name} is empty")
    return token


def webhook_secret(bot_token):
    """Telegram sends this back in X-Telegram-Bot-Api-Secret-Token.

    Derived from the token, so there is no second secret to store, and
    rotating the token rotates it (run set_webhook.py again)."""
    return hmac.new(bot_token.encode(), b"webhook", hashlib.sha256).hexdigest()


class BotError(Exception):
    def __init__(self, code, description):
        super().__init__(f"{code} {description}")
        self.code = code
        self.description = description


class Bot:
    def __init__(self, token, app_link, timeout=5):
        self._token = token
        self.app_link = app_link  # https://t.me/<bot>/<app>
        self.timeout = timeout

    def call(self, method, **params):
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{self._token}/{method}",
            data=json.dumps(params).encode(),
            headers={"Content-Type": "application/json"},
        )
        # Errors never include the URL, which holds the token.
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as res:
                body = json.load(res)
        except urllib.error.HTTPError as e:
            try:
                body = json.load(e)
            except ValueError:
                raise BotError(e.code, e.reason) from None
        except (urllib.error.URLError, TimeoutError) as e:
            raise BotError(0, str(getattr(e, "reason", e))) from None
        if not body.get("ok"):
            raise BotError(body.get("error_code", 0), body.get("description", ""))
        return body["result"]

    def message(self, list_id, name, deleted=False):
        """editMessageText parameters for a list's share message."""
        if deleted:
            return {"text": f"Checklist “{name}” was deleted." if name
                    else "This checklist was deleted."}
        button = {"text": "Open checklist", "url": f"{self.app_link}?startapp={list_id}"}
        return {
            "text": f"Join my checklist “{name}”" if name else "Join my checklist",
            "reply_markup": {"inline_keyboard": [[button]]},
        }

    def prepare(self, user_id, list_id, name):
        """Returns the id for Telegram.WebApp.shareMessage."""
        msg = self.message(list_id, name)
        result = self.call(
            "savePreparedInlineMessage",
            user_id=user_id,
            result={
                "type": "article",
                "id": list_id,  # comes back as chosen_inline_result.result_id
                "title": name or "Checklist",
                "input_message_content": {"message_text": msg["text"]},
                "reply_markup": msg["reply_markup"],
            },
            allow_user_chats=True,
            allow_group_chats=True,
            allow_channel_chats=True,
        )
        return result["id"]

    def edit(self, inline_message_id, message):
        self.call("editMessageText", inline_message_id=inline_message_id, **message)


# Errors that mean the message is gone or can no longer be edited.
GONE = ("MESSAGE_ID_INVALID", "message to edit not found", "message can't be edited")


class ShareSync:
    """Brings a list's share messages in line with its name.

    Runs inside the request that changed the list: there are only a few
    messages per list, and App Engine doesn't promise CPU after a response."""

    def __init__(self, bot, store):
        self.bot = bot
        self.store = store
        # Two quick renames: the second waits, then reads the newest name.
        self._lock = threading.Lock()

    def update(self, list_id):
        try:
            with self._lock:
                self._update(list_id)
        except Exception:
            log.exception("updating share messages of list %s", list_id)

    def _update(self, list_id):
        info = self.store.list_info(list_id)
        message = self.bot.message(list_id, info["name"], info["deleted"])
        shares = self.store.list_shares(list_id)
        for message_id in shares[:MAX_EDITS]:
            try:
                self.bot.edit(message_id, message)
            except BotError as e:
                if e.code == 429:
                    log.warning("Bot API rate limit; %d messages not updated", len(shares))
                    break
                if "message is not modified" in e.description:
                    pass
                elif e.code == 400 and any(g in e.description for g in GONE):
                    self.store.remove_share(message_id)
                    continue
                else:
                    log.warning("editing share message: %s", e)
        if info["deleted"]:
            for message_id in shares:
                self.store.remove_share(message_id)
