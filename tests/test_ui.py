"""Tests for the web chat page: that it is served, with the right security
headers, and that its JavaScript follows the no-innerHTML safety rule.

(What the page does in a browser was checked by driving Chrome; see the README.)
"""
import re

import pytest
from fastapi.testclient import TestClient

from kavach.main import STATIC_DIR, app


@pytest.fixture
def client():
    return TestClient(app)


def test_chat_page_is_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "<title>Kavach AI</title>" in response.text
    assert '<script src="/static/app.js" defer></script>' in response.text


@pytest.mark.parametrize("path, content_type", [
    ("/static/app.js", "javascript"),
    ("/static/style.css", "text/css"),
])
def test_page_files_are_served(client, path, content_type):
    response = client.get(path)
    assert response.status_code == 200
    assert content_type in response.headers["content-type"]


@pytest.mark.parametrize("path", ["/", "/static/app.js", "/static/style.css"])
def test_security_headers_on_the_page(client, path):
    headers = client.get(path).headers
    assert "default-src 'self'" in headers["content-security-policy"]
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"


def test_api_docs_still_work(client):
    """/docs loads Swagger from a CDN, so the page's strict policy must not apply there."""
    response = client.get("/docs")
    assert response.status_code == 200
    assert "content-security-policy" not in response.headers


def test_unknown_static_file_is_404(client):
    assert client.get("/static/nope.js").status_code == 404


def test_files_outside_static_cannot_be_read(client):
    assert client.get("/static/../main.py").status_code == 404
    assert client.get("/static/%2e%2e/main.py").status_code == 404


def test_page_has_no_inline_scripts():
    """The Content-Security-Policy would block them, so all code must be in app.js."""
    html = (STATIC_DIR / "index.html").read_text()
    assert re.findall(r"<script(?![^>]*\bsrc=)", html) == []
    assert not re.search(r"\son[a-z]+=", html)  # no onclick="..." handlers either


def test_javascript_never_inserts_html():
    """The XSS rule: text from the user or the LLM goes in as text, never as HTML."""
    js = (STATIC_DIR / "app.js").read_text()
    code = re.sub(r"/\*.*?\*/|//[^\n]*", "", js, flags=re.DOTALL)  # ignore comments
    for unsafe in ["innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("]:
        assert unsafe not in code
