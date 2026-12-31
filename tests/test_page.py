"""The page in headless Chromium, against the app with the in-memory store.

Telegram's script is replaced by a stub (TELEGRAM_STUB) that the tests configure: the
user, the list link, and how Telegram's CloudStorage answers. The page itself, its CSP
and the API are the real ones.

Skipped where no browser starts, except on CI. Playwright's own Chromium
(`playwright install chromium-headless-shell`), else Google Chrome (CI uses the runner's),
else the system's chromium-browser.
"""

import gzip
import hashlib
import json
import os
import re
import shutil
import threading
import time
from datetime import UTC, datetime

import pytest
from werkzeug.serving import make_server

from api import create_app, page_headers
from test_app import LIST, TOKEN, MemoryStore, sign

playwright_api = pytest.importorskip("playwright.sync_api")

OTHER_LIST = "cd" * 16
ME = {"id": 42, "username": "me"}
NOW = {"updated_by": 7, "updated_by_name": "@ann", "updated_at": datetime(2026, 12, 1, tzinfo=UTC)}

# Window.Telegram.WebApp, as much of it as the page uses. OPTIONS is replaced.
TELEGRAM_STUB = """
(() => {
  const o = OPTIONS, handlers = {};
  const t = window.__tg = { handlers, cloudSets: [], confirms: [], opened: [],
                            emit: e => (handlers[e] || []).forEach(f => f()) };
  window.Telegram = { WebApp: {
    initData: o.initData, initDataUnsafe: { user: o.user, start_param: o.startParam || undefined },
    platform: o.platform, version: o.version, isActive: true,
    isVersionAtLeast: v => parseFloat(v) <= parseFloat(o.version),
    ready() {}, expand() {}, showAlert() {}, disableVerticalSwipes() {}, enableVerticalSwipes() {},
    openLink: url => t.opened.push(url), openTelegramLink: url => t.opened.push(url),
    onEvent: (e, f) => (handlers[e] ||= []).push(f),
    showConfirm: (msg, cb) => { t.confirms.push(msg); cb(o.confirm); },
    BackButton: { show() {}, hide() {}, onClick() {} },
    HapticFeedback: { notificationOccurred() {}, impactOccurred() {}, selectionChanged() {} },
    checkHomeScreenStatus: cb => cb('unsupported'),
    // cloud null: Telegram never answers.
    CloudStorage: {
      getItem: (key, cb) => { if (o.cloud) setTimeout(() => cb(null, o.cloud[key] ?? ''), o.cloudDelay); },
      setItem: (key, value) => { t.cloudSets.push([key, value]); },
    },
  } };
})();
"""


@pytest.fixture(scope="module")
def browser():
    """Playwright's Chromium, else Google Chrome, else the system's Chromium."""
    with playwright_api.sync_playwright() as p:
        system = shutil.which("chromium-browser") or shutil.which("chromium")
        options = [{}, {"channel": "chrome"}] + ([{"executable_path": system}] if system else [])
        error = None
        for option in options:
            try:
                # A fake microphone (a beeping tone) for dictation.
                browser = p.chromium.launch(args=["--use-fake-device-for-media-stream",
                                                  "--use-fake-ui-for-media-stream"], **option)
                break
            except playwright_api.Error as e:
                error = e
        else:
            if os.environ.get("CI"):
                raise error
            pytest.skip(f"Chromium can't start: {str(error).splitlines()[0]}")
        yield browser
        browser.close()


@pytest.fixture
def store():
    return MemoryStore()


@pytest.fixture
def server(store):
    """The app on a free port, serving the page and the API."""
    srv = make_server("127.0.0.1", 0, create_app(store, TOKEN))
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
    thread.join()


class App:
    """The page in a fresh browser context, as one Telegram user sees it."""

    def __init__(self, browser, url, *, start_param=LIST, cloud=None, cloud_delay=0,
                 device_lists=None, lang="en", version="8.0", platform="android",
                 confirm=True, clock=False):
        user = ME | {"language_code": lang}
        options = {"initData": sign(user=json.dumps(user)), "user": user,
                   "startParam": start_param, "cloud": cloud, "cloudDelay": cloud_delay,
                   "version": version, "platform": platform, "confirm": confirm}
        self.url = url
        self.context = browser.new_context(viewport={"width": 360, "height": 740})
        stub = TELEGRAM_STUB.replace("OPTIONS", json.dumps(options))
        self.context.route("https://telegram.org/js/telegram-web-app.js",
                           lambda route, _: route.fulfill(body=stub, content_type="text/javascript"))
        if device_lists is not None:
            # My lists as an earlier visit left them on this device.
            value = json.dumps(json.dumps(device_lists))
            self.context.add_init_script(f"try {{ localStorage.getItem('lists') ?? "
                                         f"localStorage.setItem('lists', {value}); }} catch {{}}")
        self.page = self.context.new_page()
        self.errors, self.requests = [], []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.on("console", lambda m: m.type == "error" and self.errors.append(m.text))
        # The app's own requests, as (method, path).
        self.page.on("request", lambda r: r.url.startswith(url + "/")
                     and self.requests.append((r.method, r.url[len(url):])))
        if clock:
            self.page.clock.install()

    def open(self):
        self.started = time.monotonic()
        self.page.goto(self.url + "/")
        return self

    def polls(self):
        return [path for method, path in self.requests if method == "GET" and path.startswith("/lists/")]

    def close(self):
        self.context.close()
        assert not self.errors, self.errors


@pytest.fixture
def app(browser, server):
    apps = []

    def make(**options):
        apps.append(App(browser, server, **options))
        return apps[-1]

    yield make
    for a in apps:
        a.close()


def add(store, list_id, text, **fields):
    item = {"id": f"{len(store.items):028x}", "list_id": list_id, "text": text,
            "done": False} | fields | NOW
    store.add_item(item)
    return item


def until(check, timeout=5):
    """Waits for check() to be true. (wait_for_function evaluates a string, which the
    page's CSP refuses.)"""
    end = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.05)


def rows(page):
    return page.locator("#list li .text").all_text_contents()


# --- startup: the list loads without waiting for Telegram's CloudStorage ---
# My lists come from CloudStorage, which can take seconds to answer, or never does;
# the page waits for it at most 2 s (loadRecents). The first load must not.

FAST = 1000  # ms to the list on screen, well under that 2 s


def test_linked_list_loads_without_waiting_for_my_lists(app, store):
    add(store, LIST, "milk")
    page = app(start_param=LIST, cloud=None).open().page
    page.locator("#list li .text", has_text="milk").wait_for(timeout=FAST)


def test_last_list_loads_from_the_device_copy(app, store):
    add(store, OTHER_LIST, "eggs")
    page = app(start_param=None, cloud=None, device_lists=[{"id": OTHER_LIST, "name": ""}]).open().page
    page.locator("#list li .text", has_text="eggs").wait_for(timeout=FAST)


def test_device_copy_is_replaced_by_the_cloud_once_it_answers(app, store):
    add(store, OTHER_LIST, "eggs")
    cloud = {"lists": json.dumps([{"id": LIST, "name": "From the cloud"}])}
    a = app(start_param=None, cloud=cloud, cloud_delay=500,
            device_lists=[{"id": OTHER_LIST, "name": ""}]).open()
    a.page.locator("#list li .text", has_text="eggs").wait_for(timeout=FAST)
    # The open list goes first, then the cloud's.
    saved = lambda: [e["id"] for e in json.loads(a.page.evaluate("localStorage.getItem('lists')"))]
    until(lambda: saved() == [OTHER_LIST, LIST])
    a.page.click("#menu")
    assert "From the cloud" in a.page.locator("#my-lists").inner_text()


def test_first_start_waits_for_the_cloud_at_most_2s(app):
    a = app(start_param=None, cloud=None).open()
    a.page.locator("#name-input").wait_for(timeout=3000)  # a new, unnamed list
    assert a.polls()


def test_first_start_opens_the_last_list_from_the_cloud(app, store):
    add(store, OTHER_LIST, "eggs")
    cloud = {"lists": json.dumps([{"id": OTHER_LIST, "name": ""}])}
    page = app(start_param=None, cloud=cloud).open().page
    page.locator("#list li .text", has_text="eggs").wait_for(timeout=FAST)


# --- polling: what it costs while the page is open ---

def test_unchanged_poll_asks_only_for_changes(app, store):
    add(store, LIST, "milk")
    a = app(clock=True).open()
    a.page.locator("#list li .text", has_text="milk").wait_for()
    version = store.list_version(LIST)
    with a.page.expect_response(lambda r: f"since={version}" in r.url, timeout=5000) as poll:
        a.page.clock.fast_forward(5000)
    assert poll.value.status == 204


def test_polls_pause_while_the_app_is_in_the_background(app, store):
    add(store, LIST, "milk")
    a = app(clock=True).open()
    a.page.locator("#list li .text", has_text="milk").wait_for()
    a.page.evaluate("Telegram.WebApp.isActive = false; __tg.emit('deactivated')")
    before = len(a.polls())
    a.page.clock.fast_forward(60_000)
    a.page.wait_for_timeout(200)
    assert len(a.polls()) == before
    with a.page.expect_request(lambda r: "/lists/" in r.url):
        a.page.evaluate("Telegram.WebApp.isActive = true; __tg.emit('activated')")


def test_others_changes_show_up_on_the_next_poll(app, store):
    milk = add(store, LIST, "milk")
    a = app(clock=True).open()
    a.page.locator("#list li .text", has_text="milk").wait_for()
    store.patch_item(milk["id"], {"done": True} | NOW)
    add(store, LIST, "bread")
    a.page.clock.fast_forward(5000)
    a.page.locator("#list li .text", has_text="bread").wait_for()
    assert a.page.locator("#toast").inner_text() == "@ann added 1 item and checked off 1 item."


# --- changes show at once, before the server answers ---

def test_changes_show_before_the_server_answers(app, store):
    add(store, LIST, "milk")
    a = app()
    held = []
    a.page.route("**/lists/*/items", lambda route, _: held.append(route))
    a.open()
    a.page.locator("#list li .text", has_text="milk").wait_for()
    a.page.fill("#text", "bread")
    a.page.press("#text", "Enter")
    a.page.locator("#list li .text", has_text="bread").wait_for(timeout=500)
    assert not store.list_items(LIST)[1:]  # not saved yet
    held[0].continue_()
    until(lambda: len(store.list_items(LIST)) == 2)
    assert [i["text"] for i in store.list_items(LIST)] == ["milk", "bread"]


# --- the page's own work, with a full list ---
# Budgets about 5x what a laptop takes, so CI's slower runners pass; a change that makes
# the page much slower fails.

def full_list(store):
    """200 rows: 10 sections of 19 items, a third of them checked."""
    for s in range(10):
        add(store, LIST, f"Section {s}", header=True)
        for i in range(19):
            add(store, LIST, f"item {s}-{i} " + "x" * 40, done=i % 3 == 0)


def test_full_list_loads_fast(app, store):
    full_list(store)
    page = app().open().page
    page.locator("#list li").nth(199).wait_for(timeout=FAST)


def redraw_ms(page, rows):
    """How long render() takes with the first rows of the list: the fastest of 5 runs
    of 10, so a busy CI runner barely moves it."""
    return page.evaluate("""n => {
      const all = items;
      items = all.slice(0, n);
      let best = Infinity;
      for (let run = 0; run < 5; run++) {
        const t = performance.now();
        for (let i = 0; i < 10; i++) render();
        best = Math.min(best, (performance.now() - t) / 10);
      }
      items = all;
      render();
      return best;
    }""", rows)


def test_full_list_redraws_fast(app, store):
    full_list(store)
    page = app().open().page
    page.locator("#list li").nth(199).wait_for()
    ms = redraw_ms(page, 200)
    assert ms < 50, f"redrawing 200 rows takes {ms:.0f} ms"
    # Drawing should grow with the rows, not faster: 4 times the rows, about 4 times
    # the time. Whatever the machine's speed, work per row that grows with the list
    # (16 times, at 4 times the rows) shows here.
    ratio = ms / redraw_ms(page, 50)
    assert ratio < 8, f"200 rows take {ratio:.1f} times as long as 50"


# --- requests: one to start, one per change ---

def writes(a):
    return [(method, path) for method, path in a.requests if method != "GET"]


def test_startup_makes_one_request(app, store):
    add(store, LIST, "milk")
    a = app(clock=True).open()
    a.page.locator("#list li .text", has_text="milk").wait_for()
    a.page.wait_for_timeout(300)
    assert a.requests == [("GET", "/"), ("GET", f"/lists/{LIST}")]


def test_each_change_is_one_request(app, store):
    add(store, LIST, "milk")
    a = app(clock=True).open()
    page = a.page
    page.locator("#list li .text", has_text="milk").wait_for()

    def change(do, request):
        before = len(writes(a))
        do()
        until(lambda: len(writes(a)) > before)
        page.wait_for_timeout(200)
        assert writes(a)[before:] == [request]

    change(lambda: (page.fill("#text", "bread"), page.press("#text", "Enter")),
           ("POST", f"/lists/{LIST}/items"))
    milk = store.list_items(LIST)[0]["id"]
    change(lambda: page.locator("#list li", has_text="milk").locator("input").check(),
           ("PATCH", f"/items/{milk}"))
    change(lambda: (page.fill("#name-input", "Shop"), page.press("#name-input", "Enter")),
           ("PATCH", f"/lists/{LIST}"))
    change(lambda: page.locator("#list li", has_text="milk").locator("button").last.click(),
           ("DELETE", f"/items/{milk}"))


def test_section_adds_its_first_item(app, store):
    add(store, LIST, "Food", header=True)
    add(store, LIST, "milk")
    add(store, LIST, "Home", header=True)
    add(store, LIST, "soap")
    a = app().open()
    page = a.page
    page.locator("#list li .text", has_text="soap").wait_for()
    page.get_by_role("button", name="Add an item to section Home").click()
    page.fill("#list .item-entry input", "tea")
    if os.environ.get("SCREENSHOT"):
        page.screenshot(path=os.environ["SCREENSHOT"])
    page.press("#list .item-entry input", "Enter")
    assert rows(page) == ["milk", "tea", "soap"]  # before the server answers
    until(lambda: len(store.items) == 5)
    page.wait_for_timeout(200)
    assert writes(a) == [("POST", f"/lists/{LIST}/items")]
    order = [i["text"] for i in store.list_items(LIST, store.orders[LIST])]
    assert order == ["Food", "milk", "Home", "tea", "soap"]
    assert page.locator("#list .item-entry").count() == 0


def test_section_menu_hides_checked_items_and_deletes(app, store):
    """A section's ⋮ menu: hiding its checked items is a view setting (no request, kept on
    reload), and deleting it asks first, as it has items."""
    add(store, LIST, "Food", header=True)
    add(store, LIST, "milk", done=True)
    add(store, LIST, "bread")
    add(store, LIST, "Home", header=True)
    add(store, LIST, "soap", done=True)
    a = app().open()
    page = a.page
    page.locator("#list li .text", has_text="soap").wait_for()
    page.get_by_role("button", name="More for section Food").click()
    page.get_by_role("menuitem", name="Hide checked items").click()
    assert rows(page) == ["bread", "soap"]
    assert page.locator("#list li.section", has_text="Food").locator(".count").text_content() == "1 hidden"
    assert page.locator("#section-menu").is_hidden()
    page.reload()
    page.locator("#list li .text", has_text="soap").wait_for()
    assert rows(page) == ["bread", "soap"]
    page.get_by_role("button", name="More for section Food").click()
    page.keyboard.press("Escape")
    assert page.locator("#section-menu").is_hidden()
    page.get_by_role("button", name="More for section Food").click()
    page.get_by_role("menuitem", name="Show checked items").click()
    assert rows(page) == ["milk", "bread", "soap"]
    page.get_by_role("button", name="More for section Home").click()
    page.get_by_role("menuitem", name="Delete section").click()
    assert page.evaluate("window.__tg.confirms") == ["Delete section “Home” and its 1 item?"]
    assert rows(page) == ["milk", "bread"]
    until(lambda: len(store.list_items(LIST)) == 3)
    assert writes(a) == [("POST", f"/lists/{LIST}/items/delete")]


# Dictation's worker (static/asr/worker.js), faked: the page, static/asr/dictate.js and the
# audio worklet are real, on Chromium's fake microphone. It reports a download, the language of
# each recording, what it hears once audio comes, and its final phrases when stopped.
FAKE_ASR_WORKER = """
let audio = 0;
const words = (...ws) => ws.map(text => ({ text }));
onmessage = ({ data: m }) => {
  if (m.type === 'init') {
    postMessage({ type: 'progress', got: 17e6, total: 35e6 });
    postMessage({ type: 'ready' });
  } else if (m.type === 'start') {
    postMessage({ type: 'events', ev: [{ type: 'partial', open: words('lang:' + m.lang), tail: [] }] });
  } else if (m.type === 'audio' && ++audio === 3) {
    postMessage({ type: 'events', ev: [{ type: 'partial', open: words('Market.'), tail: words('Bread') }] });
  } else if (m.type === 'stop') {
    postMessage({ type: 'events', ev: [
      { type: 'commit', words: words('Market.') },
      { type: 'commit', words: words('Bread,', 'cheese,', '1.5', 'kg', 'olives.') }] });
    postMessage({ type: 'stopped' });
  }
};
"""


def fake_asr(a):
    a.context.route(a.url + "/asr/worker.js",
                    lambda route, _: route.fulfill(body=FAKE_ASR_WORKER, content_type="text/javascript",
                                                   headers=page_headers(".", "/asr")))
    return a


def test_dictated_section_is_one_request(app, store):
    add(store, LIST, "milk")
    a = fake_asr(app())
    page = a.open().page
    page.locator("#list li .text", has_text="milk").wait_for()
    page.get_by_role("button", name="Dictate a section").click()
    # The model isn't on the device yet: nothing starts until Speak.
    page.locator("#dictate-live", has_text="35 MB").wait_for()
    page.click("#dictate-mic")
    page.locator("#dictate-live", has_text="Market. Bread").wait_for()
    assert page.locator("#dictate-mic").text_content() == "■ Stop"
    if os.environ.get("SCREENSHOT"):
        page.screenshot(path=os.environ["SCREENSHOT"])
    # Stopping puts the last phrases in: the first names the section, as it has no name yet, and
    # each piece after it is an item, with a capital; a dot in a number doesn't cut it.
    page.click("#dictate-mic")
    until(lambda: len(dictated(page)) == 5)
    assert dictated(page) == ["Market", "Bread", "Cheese", "1.5 kg olives", ""]
    if os.environ.get("SCREENSHOT_ROWS"):
        page.screenshot(path=os.environ["SCREENSHOT_ROWS"])
    page.get_by_role("button", name="Add section").last.click()
    page.locator("#dictate-dialog").wait_for(state="hidden")
    assert rows(page) == ["milk", "Bread", "Cheese", "1.5 kg olives"]  # before the server answers
    until(lambda: len(store.items) == 5)
    page.wait_for_timeout(200)
    assert writes(a) == [("POST", f"/lists/{LIST}/sections")]
    order = [(i["text"], i.get("header", False)) for i in store.list_items(LIST, store.orders[LIST])]
    assert order == [("milk", False), ("Market", True), ("Bread", False), ("Cheese", False),
                     ("1.5 kg olives", False)]


def test_dictation_language_switch(app, store):
    """The language spoken: Telegram's at first, then the switch's, kept on the device; a switch
    while listening goes on listening in the new language."""
    add(store, LIST, "milk")
    a = fake_asr(app(lang="en"))
    page = a.open().page
    page.locator("#list li .text", has_text="milk").wait_for()
    page.get_by_role("button", name="Dictate a section").click()
    assert page.get_by_role("radio", name="English").get_attribute("aria-checked") == "true"
    page.click("#dictate-mic")
    page.locator("#dictate-live", has_text="Market. Bread").wait_for()  # after lang:en
    page.get_by_role("radio", name="Русский").click()
    page.locator("#dictate-live", has_text="lang:ru").wait_for()
    assert page.get_by_role("radio", name="Русский").get_attribute("aria-checked") == "true"
    assert page.locator("#dictate-mic").text_content() == "■ Stop"
    if os.environ.get("SCREENSHOT"):
        page.screenshot(path=os.environ["SCREENSHOT"])
    page.get_by_role("button", name="Cancel").click()
    page.get_by_role("button", name="Dictate a section").click()
    assert page.get_by_role("radio", name="Русский").get_attribute("aria-checked") == "true"
    page.get_by_role("button", name="Cancel").click()


def test_new_list_can_start_with_a_section(app, store):
    """The ways to start a section show in a list not yet made; duplicating and deleting it wait
    until it exists."""
    page = app(start_param=OTHER_LIST).open().page
    page.locator("#empty").wait_for()
    for name in ("Add section", "Dictate a section"):
        assert page.get_by_role("button", name=name).is_visible(), name
    assert page.locator("#list-actions").is_hidden()
    page.fill("#text", "milk")
    page.press("#text", "Enter")
    page.locator("#duplicate").wait_for()
    assert page.locator("#delete").is_visible()


def dictated(page):
    """The dictation dialog's rows: the section's name, then its items."""
    return page.locator("#dictate-rows input").evaluate_all("els => els.map(e => e.value)")


def test_dictation_falls_back_to_typing(app, store):
    """Without what on-device dictation needs (here, audio worklets), the rows take typing: Enter
    goes to the next, typing in the last adds one after it, Backspace in an empty one takes it out."""
    add(store, LIST, "milk")
    a = app()
    a.page.add_init_script("delete window.AudioWorkletNode;")
    page = a.open().page
    page.locator("#list li .text", has_text="milk").wait_for()
    page.get_by_role("button", name="Dictate a section").click()
    assert page.locator("#dictate-mic").is_hidden()
    page.locator("#dictate-rows .section input:focus").wait_for()  # the name's row, once the dialog loads
    page.keyboard.type(" Home ")
    page.keyboard.press("Enter")
    page.keyboard.type("soap")
    page.keyboard.press("Enter")
    page.keyboard.type("x")
    assert dictated(page) == [" Home ", "soap", "x", ""]
    page.keyboard.press("Backspace")
    page.keyboard.press("Backspace")
    assert dictated(page) == [" Home ", "soap", ""]
    # Pasted lines become rows, from the focused one on: here the empty last.
    page.keyboard.press("Enter")
    page.evaluate("""() => {
        const data = new DataTransfer();
        data.setData('text/plain', 'tea\\n\\n  rice  \\n');
        document.activeElement.dispatchEvent(
            new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true }));
    }""")
    assert dictated(page) == [" Home ", "soap", "tea", "rice", ""]
    if os.environ.get("SCREENSHOT"):
        page.screenshot(path=os.environ["SCREENSHOT"])
    page.get_by_role("button", name="Add section").last.click()
    until(lambda: len(store.items) == 5)
    texts = [i["text"] for i in store.list_items(LIST, store.orders[LIST])]
    assert texts == ["milk", "Home", "soap", "tea", "rice"]


@pytest.mark.skipif(not os.environ.get("TINYASR_MODELS"), reason="needs TINYASR_MODELS and TINYASR_SPEECH")
def test_dictation_with_the_real_model(server, store):
    """TinyASR itself, on a recording played as the microphone: TINYASR_MODELS is a folder with
    en-ru-uk.tzf.gz and silero_vad.onnx.gz (as .github/scripts/upload_asr_models.sh gets them),
    TINYASR_SPEECH a WAV file of English speech naming "bread" (espeak-ng -w makes one)."""
    models, speech = os.environ["TINYASR_MODELS"], os.environ["TINYASR_SPEECH"]
    bucket = re.search(r"const ASR_MODELS = '([^']+)'", page_source()).group(1)
    with playwright_api.sync_playwright() as p:
        b = p.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
                                    f"--use-file-for-fake-audio-capture={speech}"])
        try:
            a = App(b, server)
            a.context.route(bucket + "*", lambda route, req: route.fulfill(
                body=open(os.path.join(models, req.url[len(bucket):]), "rb").read(),
                headers={"Access-Control-Allow-Origin": "*", "Content-Type": "application/octet-stream"}))
            page = a.open().page
            page.locator("#empty").wait_for()
            page.get_by_role("button", name="Dictate a section").click()
            page.click("#dictate-mic")
            until(lambda: "bread" in " ".join(dictated(page)).lower()
                  or "bread" in (page.text_content("#dictate-live") or "").lower(), timeout=90)
            page.click("#dictate-mic")  # stop: the last phrase goes in
            until(lambda: "bread" in " ".join(dictated(page)).lower(), timeout=10)
            print(dictated(page))
            a.close()
        finally:
            b.close()


def test_list_total_shows_once_a_section_has_bills(app, store):
    add(store, LIST, "Food", header=True, bills=[{"id": "1" * 16, "amount": 1250}])
    add(store, LIST, "milk")
    home = add(store, LIST, "Home", header=True)["id"]
    page = app().open().page
    page.locator("#list li .text", has_text="milk").wait_for()
    assert page.locator("#spent").text_content() == "Total spent: €12.50"
    page.get_by_role("button", name="Add an amount to section Home").click()
    page.fill("#list .amount-entry input", "3,05")
    page.press("#list .amount-entry input", "Enter")
    assert page.locator("#spent").text_content() == "Total spent: €15.55"  # before the server answers
    until(lambda: store.items[home].get("bills"))
    page.wait_for_timeout(200)
    assert page.locator("#spent").text_content() == "Total spent: €15.55"


def test_list_total_is_hidden_without_bills(app, store):
    add(store, LIST, "Food", header=True)
    add(store, LIST, "milk")
    page = app().open().page
    page.locator("#list li .text", has_text="milk").wait_for()
    assert page.locator("#spent").is_hidden()


@pytest.mark.parametrize("confirm", [True, False])
def test_duplicate_asks_first(app, store, confirm):
    add(store, LIST, "milk")
    add(store, LIST, "Food", header=True)
    add(store, LIST, "Bread", done=True)
    a = app(confirm=confirm).open()
    page = a.page
    page.locator("#list li .text", has_text="Bread").wait_for()
    confirms = lambda: page.evaluate("window.__tg.confirms")  # noqa: E731
    page.fill("#text", "tea")  # not a duplicate: no question
    page.press("#text", "Enter")
    until(lambda: len(store.items) == 4)
    page.fill("#text", "  MILK ")
    page.press("#text", "Enter")
    assert confirms() == ["“milk” is already in the list. Add it again?"]
    page.get_by_role("button", name="Add an item to section Food").click()
    page.fill("#list .item-entry input", "bread")
    page.press("#list .item-entry input", "Enter")
    assert confirms()[1] == "“Bread” is already in section Food. Add it again?"
    page.wait_for_timeout(300)
    if confirm:
        until(lambda: len(store.items) == 6)
        assert rows(page) == ["milk", "bread", "Bread", "tea", "MILK"]
    else:
        assert len(store.items) == 4
        assert page.input_value("#text") == "MILK"
        assert rows(page) == ["milk", "Bread", "tea"]


def page_source():
    with open(os.path.join(os.path.dirname(__file__), "..", "static", "index.html"), encoding="utf-8") as f:
        return f.read()


def test_strings_have_no_key_twice():
    """A key given twice in a language's strings silently replaces the first."""
    source = page_source()
    strings = source[source.index("const STRINGS = {"):source.index("const T = STRINGS")]
    langs = re.split(r"^    (\w+): \{$", strings, flags=re.M)[1:]
    assert [lang for lang in langs[::2]] == ["en", "ru"]
    for lang, block in zip(langs[::2], langs[1::2], strict=True):
        keys = re.findall(r"^      (\w+):", block, flags=re.M)
        assert keys
        assert not sorted({k for k in keys if keys.count(k) > 1}), lang


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_page_words_are_text(app, store, lang):
    add(store, LIST, "milk")
    page = app(lang=lang).open().page
    page.locator("#list li .text", has_text="milk").wait_for()
    words = page.evaluate("""() => [
        ...document.querySelectorAll('[data-t], [data-t-label], [data-t-placeholder]')]
        .map(el => [el.textContent, el.getAttribute('aria-label') || '', el.placeholder || ''].join(' '))""")
    assert not [w for w in words if "=>" in w or "undefined" in w]
    if lang == "en":
        assert page.locator("#duplicate").text_content() == "Duplicate list"


def test_dialog_url_has_its_hash():
    """The page imports the dictation dialog by a URL with the file's hash, as /asr is cached for
    longer than the page: a changed dialog gets a URL no cache has."""
    with open(os.path.join(os.path.dirname(__file__), "..", "static", "asr", "dialog.js"), "rb") as f:
        want = hashlib.sha256(f.read()).hexdigest()[:12]
    got = re.search(r"const DIALOG = '/asr/dialog\.js\?(\w+)'", page_source()).group(1)
    assert got == want, f"static/asr/dialog.js changed: in index.html, set DIALOG to '/asr/dialog.js?{want}'"


def test_page_weight():
    """What Telegram downloads on every open, compressed as App Engine serves it. Raise
    the budget only for a change worth the extra bytes."""
    with open(os.path.join(os.path.dirname(__file__), "..", "static", "index.html"), "rb") as f:
        size = len(gzip.compress(f.read()))
    assert size < 25_000, f"index.html is {size} bytes gzipped"


@pytest.mark.parametrize("lang, url", [
    ("en", "https://github.com/v1k-t0r/tg-checklist-app#usage"),
    ("ru", "https://github.com/v1k-t0r/tg-checklist-app/blob/master/README.ru.md"),
])
def test_how_to_use_opens_usage_in_the_users_language(app, store, lang, url):
    page = app(lang=lang).open().page
    page.locator("#empty .help").click()
    page.click("#menu")
    page.locator("#about .help").click()
    assert page.evaluate("window.__tg.opened") == [url, url]


def test_version_opens_its_release(app, store):
    page = app().open().page
    page.click("#menu")
    page.locator("#version").click()
    with open(os.path.join(os.path.dirname(__file__), "..", "VERSION"), encoding="utf-8") as f:
        tag = "v" + f.read().strip()
    assert page.evaluate("window.__tg.opened") == [
        f"https://github.com/v1k-t0r/tg-checklist-app/releases/tag/{tag}"]
