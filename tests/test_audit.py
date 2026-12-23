"""Tests for the audit module: what is logged, what is never logged,
the hash chain, and how /chat writes entries."""
import json
import logging

import httpx
import pytest
from fastapi.testclient import TestClient

from kavach.audit import GENESIS_HASH, AuditLog, main, verify
from kavach.config import Settings, audit_log_path
from kavach.main import app, get_audit_log, get_http_client, load_settings

EVENT = {"event": "chat", "provider": "api.groq.com", "model": "m",
         "detected": {"EMAIL": 1}, "status": 200, "duration_ms": 5}


def write_entries(log, n):
    for i in range(n):
        log.record({**EVENT, "duration_ms": i})


def lines_of(log):
    return log.path.read_text().splitlines()


def rewrite(log, lines):
    log.path.write_text("\n".join(lines) + "\n")


# ---------------------------------------------------------------- recording

def test_entry_has_metadata_time_and_hashes(audit_log):
    entry = audit_log.record(EVENT)

    assert {key: entry[key] for key in EVENT} == EVENT
    assert entry["time"].endswith("+00:00")  # UTC
    assert entry["prev_hash"] == GENESIS_HASH
    assert len(entry["hash"]) == 64          # SHA-256 in hex
    assert audit_log.entries() == [entry]


def test_entries_are_chained(audit_log):
    first = audit_log.record(EVENT)
    second = audit_log.record(EVENT)
    assert second["prev_hash"] == first["hash"]


def test_chain_continues_after_restart(tmp_path):
    path = tmp_path / "log.jsonl"
    first = AuditLog(path).record(EVENT)
    second = AuditLog(path).record(EVENT)  # a new AuditLog, like after a server restart

    assert second["prev_hash"] == first["hash"]
    assert verify(path)[0]


@pytest.mark.parametrize("field", ["prompt", "reply", "masked_prompt", "value"])
def test_unknown_fields_are_refused(audit_log, field):
    """The allowlist makes it impossible to log the prompt by mistake."""
    with pytest.raises(ValueError, match=field):
        audit_log.record({**EVENT, field: "secret"})
    assert not audit_log.path.exists()  # nothing was written


# ---------------------------------------------------------------- verification

def test_verify_intact_log(audit_log):
    write_entries(audit_log, 3)
    assert verify(audit_log.path) == (True, "3 entries, chain intact.")


def test_verify_missing_log(tmp_path):
    assert verify(tmp_path / "nope.jsonl") == (True, "No audit log yet.")


def test_verify_detects_an_edited_entry(audit_log):
    write_entries(audit_log, 3)
    lines = lines_of(audit_log)
    entry = json.loads(lines[1])
    entry["status"] = 500  # someone tries to hide what happened
    lines[1] = json.dumps(entry)
    rewrite(audit_log, lines)

    ok, message = verify(audit_log.path)
    assert not ok
    assert message == "Line 2 was changed after it was written."


def test_verify_detects_a_deleted_entry(audit_log):
    write_entries(audit_log, 3)
    lines = lines_of(audit_log)
    rewrite(audit_log, [lines[0], lines[2]])

    ok, message = verify(audit_log.path)
    assert not ok
    assert message.startswith("Line 2 does not follow")


def test_verify_detects_reordered_entries(audit_log):
    write_entries(audit_log, 3)
    lines = lines_of(audit_log)
    rewrite(audit_log, [lines[1], lines[0], lines[2]])
    assert verify(audit_log.path)[0] is False


def test_verify_detects_broken_json(audit_log):
    write_entries(audit_log, 2)
    rewrite(audit_log, [lines_of(audit_log)[0], "{not json"])
    assert verify(audit_log.path) == (False, "Line 2 is not valid JSON.")


def test_command_line(audit_log, capsys):
    write_entries(audit_log, 2)
    assert main([str(audit_log.path)]) == 0
    assert "2 entries, chain intact." in capsys.readouterr().out

    rewrite(audit_log, lines_of(audit_log)[1:])  # delete the first entry
    assert main([str(audit_log.path)]) == 1


def test_audit_log_path_setting(monkeypatch):
    monkeypatch.setattr("kavach.config.load_dotenv", lambda: None)
    monkeypatch.delenv("AUDIT_LOG_PATH", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    assert audit_log_path() == "audit_log.jsonl"

    monkeypatch.setenv("AUDIT_LOG_PATH", "/var/log/kavach.jsonl")
    assert audit_log_path() == "/var/log/kavach.jsonl"


# ---------------------------------------------------------------- /chat

@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.clear()


def fake_llm(response):
    async def fake_client():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: response)) as c:
            yield c

    app.dependency_overrides[get_http_client] = fake_client
    app.dependency_overrides[load_settings] = lambda: Settings("https://api.groq.com/openai/v1", "m", "k")


def ok(text):
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


PROMPT = "Email priya@example.com and call 9876543210"


def test_chat_writes_one_entry(client, audit_log):
    fake_llm(ok("Done, [EMAIL_1]"))
    assert client.post("/chat", json={"prompt": PROMPT}).status_code == 200

    [entry] = audit_log.entries()
    assert entry["event"] == "chat"
    assert entry["provider"] == "api.groq.com"
    assert entry["model"] == "m"
    assert entry["detected"] == {"EMAIL": 1, "PHONE": 1}
    assert entry["status"] == 200
    assert entry["duration_ms"] >= 0


def test_log_never_contains_the_prompt_reply_or_values(client, audit_log):
    fake_llm(ok("Sure, writing to [EMAIL_1] now"))
    client.post("/chat", json={"prompt": PROMPT})

    raw = audit_log.path.read_text()
    for secret in ["priya@example.com", "9876543210", "[EMAIL_1]", "Email", "writing"]:
        assert secret not in raw


@pytest.mark.parametrize("response, status", [
    (httpx.Response(429, headers={"retry-after": "3"}), 429),
    (httpx.Response(401), 502),
    (httpx.Response(500), 502),
])
def test_failed_requests_are_logged_too(client, audit_log, response, status):
    fake_llm(response)
    assert client.post("/chat", json={"prompt": PROMPT}).status_code == status
    assert audit_log.entries()[0]["status"] == status


def test_many_requests_keep_the_chain_intact(client, audit_log):
    fake_llm(ok("ok"))
    for _ in range(5):
        client.post("/chat", json={"prompt": PROMPT})
    assert verify(audit_log.path) == (True, "5 entries, chain intact.")


def test_detect_endpoint_is_not_logged(client, audit_log):
    """/detect sends nothing to the LLM, so there is nothing to account for."""
    client.post("/detect", json={"text": PROMPT})
    assert audit_log.entries() == []


def test_audit_failure_does_not_break_chat(client, tmp_path, caplog):
    """Fail open: if the log cannot be written, the user still gets the answer."""
    broken = AuditLog(tmp_path)  # a folder, not a file: writing to it fails
    app.dependency_overrides[get_audit_log] = lambda: broken
    fake_llm(ok("Hello"))

    with caplog.at_level(logging.ERROR, logger="kavach"):
        response = client.post("/chat", json={"prompt": "Hi"})

    assert response.status_code == 200
    assert response.json()["reply"] == "Hello"
    assert "Could not write the audit log" in caplog.text


def test_broken_last_line_is_reported_not_crashing(client, audit_log, caplog):
    audit_log.path.write_text("{half a line")
    fake_llm(ok("Hello"))

    with caplog.at_level(logging.ERROR, logger="kavach"):
        assert client.post("/chat", json={"prompt": "Hi"}).status_code == 200
    assert "Could not write the audit log" in caplog.text
