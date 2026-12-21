"""Telegram Mini App initData validation.

https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
"""

import hashlib
import hmac
import json
from typing import NamedTuple
from urllib.parse import parse_qsl

import i18n

CLOCK_SKEW = 300  # seconds auth_date may lie in the future
MAX_NAME = 64     # characters of the display name kept


class AuthError(Exception):
    pass


class User(NamedTuple):
    id: int
    name: str  # "@username", or the first name for users without one
    lang: str  # "en" or "ru" (i18n.language)


def validate_init_data(init_data: str, bot_token: str, max_age: int, now: float) -> User:
    """Return the Telegram user, or raise AuthError."""
    try:
        pairs = parse_qsl(
            init_data, keep_blank_values=True, strict_parsing=True, errors="strict"
        )
    except ValueError:
        raise AuthError("invalid init data") from None
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise AuthError("invalid init data")

    # Every field except hash is signed (including "signature").
    received = fields.pop("hash", "")
    check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.digest(b"WebAppData", bot_token.encode(), "sha256")
    expected = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(received.encode(), expected.encode()):
        raise AuthError("invalid init data")

    try:
        age = now - int(fields["auth_date"])
        user = json.loads(fields["user"])
        user_id = user["id"]
    except (KeyError, TypeError, ValueError):
        raise AuthError("invalid init data") from None
    if age > max_age or age < -CLOCK_SKEW:
        raise AuthError("stale init data")
    if type(user_id) is not int:
        raise AuthError("invalid init data")
    return User(user_id, display_name(user), i18n.language(user.get("language_code")))


def display_name(user):
    username, first = user.get("username"), user.get("first_name")
    if isinstance(username, str) and username:
        name = "@" + username
    else:
        name = " ".join(first.split()) if isinstance(first, str) else ""
    return name[:MAX_NAME]
