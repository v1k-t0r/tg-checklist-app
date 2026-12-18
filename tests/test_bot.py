import pytest

from bot import Bot, summary

LIST = "ab" * 16


@pytest.mark.parametrize("items,text", [
    ([], "No items yet"),
    ([{"text": "a"}], "1 item"),
    ([{"text": "a", "done": True}, {"text": "b"}], "2 items · 1 done"),
    ([{"text": "Shop", "header": True, "bills": [{"amount": 1250}, {"amount": 50}]},
      {"text": "a", "done": True}], "1 item · 1 done · €13.00 spent"),
    ([{"text": "Shop", "header": True}], "No items yet"),
])
def test_summary(items, text):
    assert summary(items) == text


def test_prepare(monkeypatch):
    bot = Bot("123:token", "https://t.me/bot/app")
    calls = []
    monkeypatch.setattr(bot, "call", lambda method, **p: calls.append((method, p)) or {"id": "x"})
    assert bot.prepare(42, LIST, "Tom & <Jerry>", [{"text": "a"}]) == "x"
    [(method, params)] = calls
    assert method == "savePreparedInlineMessage"
    assert params["user_id"] == 42
    result = params["result"]
    assert result["title"] == "Tom & <Jerry>"
    assert result["input_message_content"] == {
        "message_text": "📋 <b>Tom &amp; &lt;Jerry&gt;</b>\n1 item", "parse_mode": "HTML"}
    assert result["reply_markup"] == {"inline_keyboard": [[
        {"text": "Open list", "url": f"https://t.me/bot/app?startapp={LIST}"}]]}


def test_call_errors(monkeypatch):
    import io
    import urllib.error

    import bot as bot_module
    from bot import BotError

    def fail(body):
        def urlopen(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 400, "Bad Request", {}, io.BytesIO(body))
        return urlopen

    bot = Bot("123:token", "https://t.me/bot/app")
    for body, description in ((b'{"ok":true,"result":{"id":"x"}}', ""),
                              (b'{"ok":false,"description":"Bad Request: no"}', "Bad Request: no"),
                              (b"<html>", "Bad Request")):
        monkeypatch.setattr(bot_module.urllib.request, "urlopen", fail(body))
        with pytest.raises(BotError) as e:
            bot.call("getMe")
        assert (e.value.code, e.value.description) == (400, description)
        assert "token" not in str(e.value)
