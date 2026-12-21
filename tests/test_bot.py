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


@pytest.mark.parametrize("items,text", [
    ([], "Пока пусто"),
    ([{"text": "a"}], "1 пункт"),
    ([{"text": "a", "done": True}, {"text": "b"}], "2 пункта · выполнено 1"),
    ([{"text": "a"}] * 5, "5 пунктов"),
    ([{"text": "a"}] * 11, "11 пунктов"),
    ([{"text": "a"}] * 21, "21 пункт"),
    ([{"text": "Shop", "header": True, "bills": [{"amount": 1250}, {"amount": 50}]},
      {"text": "a", "done": True}], "1 пункт · выполнено 1 · потрачено 13,00 €"),
])
def test_summary_ru(items, text):
    assert summary(items, "ru") == text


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


def test_prepare_ru(monkeypatch):
    bot = Bot("123:token", "https://t.me/bot/app")
    calls = []
    monkeypatch.setattr(bot, "call", lambda method, **p: calls.append(p) or {"id": "x"})
    bot.prepare(42, LIST, "", [], "ru")
    result = calls[0]["result"]
    assert result["input_message_content"]["message_text"] == "📋 <b>Список</b>\nПока пусто"
    assert result["reply_markup"]["inline_keyboard"][0][0]["text"] == "Открыть список"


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
