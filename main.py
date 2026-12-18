"""Entrypoint: gunicorn main:app"""

import os

from api import create_app
from bot import Bot
from limits import Limiter
from store import FirestoreStore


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


token = load_bot_token()
# The Mini App's direct link, for the Open button of shared messages.
app_link = os.environ.get("MINI_APP_LINK")

app = create_app(
    FirestoreStore(),
    token,
    int(os.environ.get("AUTH_MAX_AGE_SECONDS", "86400")),
    Limiter(
        reads_per_minute=int(os.environ.get("READS_PER_MINUTE", "120")),
        writes_per_minute=int(os.environ.get("CHANGES_PER_MINUTE", "30")),
        new_lists_per_day=int(os.environ.get("NEW_LISTS_PER_DAY", "20")),
        daily_writes=int(os.environ.get("DAILY_FIRESTORE_WRITES", "15000")),
    ),
    Bot(token, app_link) if app_link else None,
)

if __name__ == "__main__":
    app.run(port=8080)
