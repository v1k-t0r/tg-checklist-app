"""Telegram Mini App initData validation.

https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
"""

import hashlib
import hmac
import json
from urllib.parse import parse_qsl

CLOCK_SKEW = 300  # seconds auth_date may lie in the future


class AuthError(Exception):
    pass


def validate_init_data(init_data: str, bot_token: str, max_age: int, now: float) -> int:
    """Return the Telegram user id, or raise AuthError."""
    try:
        pairs = parse_qsl(
            init_data, keep_blank_values=True, strict_parsing=True, errors="strict"
        )
    except ValueError:
        raise AuthError("invalid init data")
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
        user_id = json.loads(fields["user"])["id"]
    except (KeyError, TypeError, ValueError):
        raise AuthError("invalid init data")
    if age > max_age or age < -CLOCK_SKEW:
        raise AuthError("stale init data")
    if type(user_id) is not int:
        raise AuthError("invalid init data")
    return user_id
