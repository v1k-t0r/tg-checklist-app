"""Security headers, and the page's CSP hashes against its inline script and style."""

import base64
import hashlib
import os
import re

import pytest

from api import SECURITY_HEADERS, create_app, page_headers
from test_app import LIST, TOKEN, MemoryStore, sign

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def client():
    return create_app(MemoryStore(), TOKEN).test_client()


@pytest.fixture
def auth():
    return {"Authorization": "tma " + sign()}


def inline_hash(tag):
    with open(os.path.join(ROOT, "static", "index.html"), encoding="utf-8") as f:
        blocks = re.findall(rf"<{tag}>(.*?)</{tag}>", f.read(), re.S)
    assert len(blocks) == 1, f"expected one inline <{tag}>"
    return "'sha256-" + base64.b64encode(hashlib.sha256(blocks[0].encode()).digest()).decode() + "'"


@pytest.mark.parametrize("tag,directive", [("script", "script-src"), ("style", "style-src")])
def test_csp_hashes(tag, directive):
    csp = page_headers(ROOT)["Content-Security-Policy"]
    sources = re.search(rf"{directive} ([^;]*)", csp).group(1).split()
    want = inline_hash(tag)
    assert want in sources, f"index.html's <{tag}> changed: in app.yaml, set {directive} to {want}"


def test_page_headers(client):
    r = client.get("/")
    assert r.status_code == 200
    for name, value in page_headers(ROOT).items():
        assert r.headers[name] == value
    assert "frame-ancestors https://web.telegram.org" in r.headers["Content-Security-Policy"]


@pytest.mark.parametrize("path", [f"/lists/{LIST}", "/robots.txt"])
def test_app_headers(client, auth, path):
    r = client.get(path, headers=auth)
    for name, value in SECURITY_HEADERS.items():
        assert r.headers[name] == value


def test_privacy_page(client):
    r = client.get("/privacy")
    assert r.status_code == 200 and "privacy policy" in r.text
    style = re.search(r"<style>(.*?)</style>", r.text, re.S).group(1)
    digest = base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()
    assert f"style-src 'sha256-{digest}'" in r.headers["Content-Security-Policy"]
    assert "<script" not in r.text


def test_version(client):
    r = client.get("/version")
    with open(os.path.join(ROOT, "VERSION")) as f:
        assert r.json["version"] == f.read().strip()
    assert set(r.json) == {"version", "revision"}
    for name, value in SECURITY_HEADERS.items():
        assert r.headers[name] == value


def test_mic_test_page(client):
    r = client.get("/mic-test")
    assert r.status_code == 200 and "Microphone test" in r.text
    csp = r.headers["Content-Security-Policy"]
    for tag, directive in (("script", "script-src"), ("style", "style-src")):
        body = re.search(rf"<{tag}>(.*?)</{tag}>", r.text, re.S).group(1)
        digest = base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
        assert f"{directive} 'sha256-{digest}'" in csp
    assert "connect-src" not in csp  # it sends nothing anywhere
    assert "microphone=(self)" in r.headers["Permissions-Policy"]
    assert r.headers["Cross-Origin-Embedder-Policy"] == page_headers(".")["Cross-Origin-Embedder-Policy"]
    assert not re.search(r"\son[a-z]+=|\sstyle=", r.text)  # no inline handlers or style attributes


def test_asr_files(client):
    """Dictation's files (served by app.yaml's /asr handler in production) with its headers:
    WebAssembly and the model bucket allowed, and the page's isolation for its worker."""
    headers = page_headers(".", "/asr")
    for name in ("worker.js", "dictate.js", "capture.js", "tinyasr.wasm", "tinyasr-relaxed.wasm"):
        r = client.get("/asr/" + name)
        assert r.status_code == 200, name
        for header, value in headers.items():
            assert r.headers[header] == value, (name, header)
    assert "'wasm-unsafe-eval'" in headers["Content-Security-Policy"]
    with open("static/index.html") as f:
        bucket = re.search(r"const ASR_MODELS = '(https://[^/]+/[^/]+/)", f.read()).group(1)
    assert f"connect-src 'self' {bucket}" in headers["Content-Security-Policy"]
    page = page_headers(".")["Content-Security-Policy"]
    assert "worker-src 'self'" in page and bucket in page
