import io
import json
import urllib.error

import pytest

import bot as bot_module
from api import create_app
from bot import Bot, BotError, ShareSync, webhook_secret
from test_app import LIST, TOKEN, MemoryStore, sign

LINK = "https://t.me/TestBot/app"
HOOK = "/telegram/webhook"


class FakeBot(Bot):
    """Records calls; fail maps an inline_message_id to the BotError to raise."""

    def __init__(self):
        super().__init__(TOKEN, LINK)
        self.calls = []
        self.fail = {}

    def call(self, method, **params):
        self.calls.append((method, params))
        error = self.fail.get(params.get("inline_message_id"))
        if error:
            raise error
        if method == "savePreparedInlineMessage":
            return {"id": "prep1", "expiration_date": 0}
        return True

    def edits(self):
        return {p["inline_message_id"]: p["text"] for m, p in self.calls if m == "editMessageText"}


@pytest.fixture
def env():
    store, fake = MemoryStore(), FakeBot()
    return create_app(store, TOKEN, bot=fake).test_client(), store, fake


def headers(user='{"id":42}'):
    return {"Authorization": "tma " + sign(user=user)}


def chosen(list_id=LIST, message_id="AgAAAEb_-1", secret=None):
    return dict(
        json={"update_id": 1, "chosen_inline_result": {
            "result_id": list_id, "inline_message_id": message_id, "query": "",
            "from": {"id": 42}}},
        headers={"X-Telegram-Bot-Api-Secret-Token": secret or webhook_secret(TOKEN)})


# --- messages ---

def test_message():
    b = Bot(TOKEN, LINK)
    assert b.message(LIST, "") == {"text": "Join my checklist", "reply_markup": {
        "inline_keyboard": [[{"text": "Open checklist", "url": f"{LINK}?startapp={LIST}"}]]}}
    assert b.message(LIST, "Trip")["text"] == "Join my checklist “Trip”"
    assert b.message(LIST, "Trip", deleted=True) == {"text": "Checklist “Trip” was deleted."}
    assert b.message(LIST, "", deleted=True) == {"text": "This checklist was deleted."}


def test_webhook_secret():
    assert webhook_secret(TOKEN) != webhook_secret("other")
    assert len(webhook_secret(TOKEN)) == 64  # Telegram allows 1-256 of [A-Za-z0-9_-]


# --- share endpoint ---

def test_share(env):
    client, store, fake = env
    client.patch(f"/lists/{LIST}", json={"name": "Trip"}, headers=headers())
    r = client.post(f"/lists/{LIST}/share", headers=headers('{"id":7}'))
    assert (r.status_code, r.json) == (200, {"id": "prep1"})
    method, params = fake.calls[-1]
    assert method == "savePreparedInlineMessage" and params["user_id"] == 7
    assert params["result"]["id"] == LIST
    assert params["result"]["input_message_content"] == {"message_text": "Join my checklist “Trip”"}
    assert params["result"]["reply_markup"]["inline_keyboard"][0][0]["url"].endswith(LIST)


def test_share_errors(env):
    client, store, fake = env
    fake.fail[None] = BotError(400, "Bad Request")
    assert client.post(f"/lists/{LIST}/share", headers=headers()).status_code == 502
    del fake.fail[None]
    client.post(f"/lists/{LIST}/items", json={"text": "x"}, headers=headers())
    client.delete(f"/lists/{LIST}", headers=headers())
    assert client.post(f"/lists/{LIST}/share", headers=headers()).status_code == 410
    plain = create_app(MemoryStore(), TOKEN).test_client()
    assert plain.post(f"/lists/{LIST}/share", headers=headers()).status_code == 501


# --- webhook ---

def test_webhook_records_shares(env):
    client, store, fake = env
    assert client.post(HOOK, **chosen()).status_code == 200
    assert store.list_shares(LIST) == ["AgAAAEb_-1"]


@pytest.mark.parametrize("kwargs", [
    chosen(secret="wrong"),
    {"json": chosen()["json"]},  # no secret
])
def test_webhook_auth(env, kwargs):
    client, store, fake = env
    assert client.post(HOOK, **kwargs).status_code == 403
    assert store.shares == {}


@pytest.mark.parametrize("body", [
    None, [], {"update_id": 1}, {"chosen_inline_result": "x"},
    chosen(list_id="nope")["json"], chosen(message_id="a/b")["json"],
    chosen(message_id=None)["json"],  # message without a keyboard
])
def test_webhook_ignores(env, body):
    client, store, fake = env
    r = client.post(HOOK, json=body, headers=chosen()["headers"])
    assert r.status_code == 200 and store.shares == {}


def test_webhook_needs_no_init_data(env):
    client, store, fake = env
    assert client.post(HOOK, **chosen()).status_code == 200  # no Authorization header


# --- edits ---

def test_rename_edits_shares(env):
    client, store, fake = env
    for m in ("m1", "m2"):
        client.post(HOOK, **chosen(message_id=m))
    client.post(HOOK, **chosen(list_id="cd" * 16, message_id="other"))
    client.patch(f"/lists/{LIST}", json={"name": "Trip"}, headers=headers())
    assert fake.edits() == {"m1": "Join my checklist “Trip”", "m2": "Join my checklist “Trip”"}
    client.post(f"/lists/{LIST}/items", json={"text": "x"}, headers=headers())
    assert len(fake.edits()) == 2  # items don't change the message


def test_delete_edits_and_forgets_shares(env):
    client, store, fake = env
    client.patch(f"/lists/{LIST}", json={"name": "Trip"}, headers=headers())
    client.post(HOOK, **chosen(message_id="m1"))
    client.delete(f"/lists/{LIST}", headers=headers())
    method, params = fake.calls[-1]
    assert (params["inline_message_id"], params["text"]) == ("m1", "Checklist “Trip” was deleted.")
    assert "reply_markup" not in params
    assert store.shares == {}


def test_edit_errors(env, caplog):
    client, store, fake = env
    for m in ("same", "gone", "broken", "ok"):
        client.post(HOOK, **chosen(message_id=m))
    fake.fail = {
        "same": BotError(400, "Bad Request: message is not modified"),
        "gone": BotError(400, "Bad Request: MESSAGE_ID_INVALID"),
        "broken": BotError(500, "Internal Server Error"),
    }
    assert client.patch(f"/lists/{LIST}", json={"name": "Trip"}, headers=headers()).status_code == 200
    assert set(store.list_shares(LIST)) == {"same", "broken", "ok"}
    assert "ok" in fake.edits() and "500" in caplog.text


def test_rate_limited_and_capped(env, monkeypatch):
    client, store, fake = env
    monkeypatch.setattr(bot_module, "MAX_EDITS", 3)
    for i in range(5):
        client.post(HOOK, **chosen(message_id=f"m{i}"))
    client.patch(f"/lists/{LIST}", json={"name": "Trip"}, headers=headers())
    assert len(fake.edits()) == 3
    fake.calls.clear()
    fake.fail = {"m3": BotError(429, "Too Many Requests: retry after 5")}  # newest first: m4, m3
    client.patch(f"/lists/{LIST}", json={"name": "Trip 2"}, headers=headers())
    assert list(fake.edits()) == ["m4", "m3"]


def test_store_errors_dont_fail_the_change(env):
    client, store, fake = env
    store.list_shares = lambda list_id: 1 / 0
    assert client.patch(f"/lists/{LIST}", json={"name": "Trip"}, headers=headers()).status_code == 200


# --- Bot.call ---

class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass


def test_call(monkeypatch):
    sent = []

    def urlopen(req, timeout):
        sent.append((req.full_url, json.loads(req.data)))
        return Response(b'{"ok":true,"result":{"id":"x"}}')

    monkeypatch.setattr(bot_module.urllib.request, "urlopen", urlopen)
    assert Bot("123:abc", LINK).call("getMe", a=1) == {"id": "x"}
    assert sent == [("https://api.telegram.org/bot123:abc/getMe", {"a": 1})]


@pytest.mark.parametrize("error,code,text", [
    (urllib.error.HTTPError("u", 400, "Bad", {}, io.BytesIO(
        b'{"ok":false,"error_code":400,"description":"Bad Request: x"}')), 400, "Bad Request: x"),
    (urllib.error.HTTPError("u", 502, "Bad Gateway", {}, io.BytesIO(b"<html>")), 502, "Bad Gateway"),
    (urllib.error.URLError("no route"), 0, "no route"),
    (TimeoutError("timed out"), 0, "timed out"),
])
def test_call_errors(monkeypatch, error, code, text):
    def urlopen(req, timeout):
        raise error

    monkeypatch.setattr(bot_module.urllib.request, "urlopen", urlopen)
    with pytest.raises(BotError) as e:
        Bot("123:secret", LINK).call("getMe")
    assert (e.value.code, e.value.description) == (code, text)
    assert "secret" not in str(e.value)
