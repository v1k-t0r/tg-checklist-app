"""Entrypoint: gunicorn main:app"""

import logging
import os

from api import create_app
from bot import Bot, load_bot_token
from limits import Limiter
from store import FirestoreStore

logging.basicConfig(level=logging.INFO)

token = load_bot_token()
app_link = os.environ.get("MINI_APP_LINK", "").rstrip("/")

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
