"""Entrypoint: gunicorn main:app"""

import os

from api import create_app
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


app = create_app(
    FirestoreStore(),
    load_bot_token(),
    int(os.environ.get("AUTH_MAX_AGE_SECONDS", "86400")),
)

if __name__ == "__main__":
    app.run(port=8080)
