"""Points the bot's webhook at the app. Run it once, and again after rotating the token.

    GOOGLE_CLOUD_PROJECT=$PROJECT_ID BOT_TOKEN_SECRET=bot-token \\
      python set_webhook.py "$(cd terraform && terraform output -raw app_url)"

The webhook only receives chosen_inline_result updates: a share message was
sent. Inline feedback must be enabled in BotFather (/setinlinefeedback).
"""

import sys

from bot import Bot, load_bot_token, webhook_secret


def main():
    if len(sys.argv) != 2 or not sys.argv[1].startswith("https://"):
        sys.exit(__doc__)
    token = load_bot_token()
    url = sys.argv[1].rstrip("/") + "/telegram/webhook"
    Bot(token, "").call(
        "setWebhook",
        url=url,
        secret_token=webhook_secret(token),
        allowed_updates=["chosen_inline_result"],
    )
    print("webhook set:", url)


if __name__ == "__main__":
    main()
