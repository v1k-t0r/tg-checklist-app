"""The app on http://localhost:8080, with the tests' in-memory store and bot token: what
deploy.yml's zap job scans. The page and dictation's files come with app.yaml's headers, as
App Engine serves them (api.py). Run from the repository's root: python tests/serve.py"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]

from werkzeug.serving import WSGIRequestHandler, make_server  # noqa: E402

from api import create_app  # noqa: E402
from test_app import TOKEN, MemoryStore  # noqa: E402


class Handler(WSGIRequestHandler):
    """Without Werkzeug's and Python's versions in the Server header, which production (behind
    Google's frontend) doesn't send either, so ZAP's rule for them still means something."""

    server_version = "tg-checklist"
    sys_version = ""


if __name__ == "__main__":
    make_server("127.0.0.1", 8080, create_app(MemoryStore(), TOKEN), request_handler=Handler).serve_forever()
