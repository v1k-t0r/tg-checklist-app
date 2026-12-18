"""Telegram Bot API: the message Share sends.

Share asks the bot to prepare a message (savePreparedInlineMessage) with the list's
name, a summary and an Open button, and the Mini App hands its id to
Telegram.WebApp.shareMessage. The message isn't edited afterwards.
"""

import html
import json
import urllib.error
import urllib.request


class BotError(Exception):
    def __init__(self, code, description):
        super().__init__(f"{code} {description}")
        self.code = code
        self.description = description


def money(cents):
    return f"€{cents / 100:.2f}"  # Montenegro's bills are in euros


def plural(n, word):
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def summary(items):
    """'12 items · 5 done · €200.50 spent', leaving out what's zero."""
    tasks = [i for i in items if not i.get("header")]
    done = sum(1 for i in tasks if i.get("done"))
    spent = sum(b["amount"] for i in items for b in i.get("bills", ()))
    parts = [plural(len(tasks), "item") if tasks else "No items yet"]
    if done:
        parts.append(f"{done} done")
    if spent:
        parts.append(f"{money(spent)} spent")
    return " · ".join(parts)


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
            with urllib.request.urlopen(req, timeout=self.timeout) as res:  # noqa: S310 (fixed https URL)
                body = json.load(res)
        except urllib.error.HTTPError as e:
            # An error response is only ever an error, whatever its body says.
            try:
                description = json.load(e).get("description", "")
            except (ValueError, AttributeError):
                description = e.reason
            raise BotError(e.code, description) from None
        except (urllib.error.URLError, TimeoutError) as e:
            raise BotError(0, str(getattr(e, "reason", e))) from None
        if not body.get("ok"):
            raise BotError(body.get("error_code", 0), body.get("description", ""))
        return body["result"]

    def prepare(self, user_id, list_id, name, items):
        """Returns the id for Telegram.WebApp.shareMessage."""
        name = name or "Checklist"
        about = summary(items)
        button = {"text": "Open list", "url": f"{self.app_link}?startapp={list_id}"}
        result = self.call(
            "savePreparedInlineMessage",
            user_id=user_id,
            result={
                "type": "article",
                "id": list_id,
                "title": name,
                "description": about,
                "input_message_content": {
                    "message_text": f"📋 <b>{html.escape(name)}</b>\n{about}",
                    "parse_mode": "HTML",
                },
                "reply_markup": {"inline_keyboard": [[button]]},
            },
            allow_user_chats=True,
            allow_bot_chats=True,
            allow_group_chats=True,
            allow_channel_chats=True,
        )
        return result["id"]
