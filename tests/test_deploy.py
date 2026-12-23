"""Tests for running on Vercel: the entry point, where the audit log goes,
how the visitor's IP address is read, and what is kept out of the upload."""
import json
from pathlib import Path

from fastapi.testclient import TestClient

from kavach.audit import GENESIS_HASH, AuditLog
from kavach.audit import main as audit_main
from kavach.config import audit_log_path
from kavach.main import app, client_ip

ROOT = Path(__file__).parent.parent


def test_vercel_finds_the_app_in_app_py():
    import app as entry  # the root app.py

    assert entry.app is app


def test_python_version_is_pinned():
    assert (ROOT / ".python-version").read_text().strip() == "3.13"


def test_vercel_never_uploads_secrets_or_the_virtualenv():
    ignored = (ROOT / ".vercelignore").read_text().splitlines()
    for entry in [".env", ".env.*", ".venv/", "audit_log.jsonl"]:
        assert entry in ignored


def test_only_requirements_txt_lists_dependencies():
    """No pyproject.toml, so Vercel cannot pick a different dependency list."""
    assert not (ROOT / "pyproject.toml").exists()
    assert "fastapi" in (ROOT / "requirements.txt").read_text()


# ---------------------------------------------------------------- audit log on Vercel

def test_audit_goes_to_stdout_on_vercel(monkeypatch):
    monkeypatch.setattr("kavach.config.load_dotenv", lambda: None)
    monkeypatch.delenv("AUDIT_LOG_PATH", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    assert audit_log_path() == "stdout"

    monkeypatch.delenv("VERCEL")
    assert audit_log_path() == "audit_log.jsonl"


def test_stdout_audit_log_prints_chained_entries(capsys, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    log = AuditLog("stdout")
    event = {"event": "chat", "provider": "api.groq.com", "model": "m",
             "detected": {"EMAIL": 1}, "status": 200, "duration_ms": 3}
    log.record(event)
    log.record(event)

    first, second = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert first["prev_hash"] == GENESIS_HASH
    assert second["prev_hash"] == first["hash"]
    assert not (tmp_path / "stdout").exists()  # no file called "stdout"


def test_audit_command_explains_stdout(capsys):
    assert audit_main(["stdout"]) == 0
    assert "Logs tab" in capsys.readouterr().out


# ---------------------------------------------------------------- the visitor's IP

def ip_seen(headers):
    seen = {}

    @app.get("/_test_ip")
    def show_ip(request: __import__("fastapi").Request):
        seen["ip"] = client_ip(request)
        return {}

    try:
        TestClient(app).get("/_test_ip", headers=headers)
    finally:
        app.router.routes.pop()  # remove the temporary route
    return seen["ip"]


def test_on_vercel_the_forwarded_ip_is_used(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    assert ip_seen({"X-Forwarded-For": "203.0.113.7, 10.0.0.1"}) == "203.0.113.7"


def test_elsewhere_a_typed_forwarded_ip_is_ignored(monkeypatch):
    """Off Vercel anyone could type that header to dodge the limit, so it is not trusted."""
    monkeypatch.delenv("VERCEL", raising=False)
    assert ip_seen({"X-Forwarded-For": "203.0.113.7"}) == "testclient"
