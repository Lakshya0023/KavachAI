"""Tests for name detection (NER) and how names flow through masking,
the LLM call, restoring and the audit log.

These use the real spaCy model, because what matters is what the model
actually finds. Known misses are recorded as "expected failures" (xfail):
if a better model starts finding them, pytest reports it.
"""
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from kavach import ner
from kavach.config import Settings
from kavach.crypto import mask
from kavach.detection import detect_sensitive
from kavach.main import MAX_PROMPT_CHARS, app, get_http_client, load_settings


def names_in(text):
    return [f.value for f in detect_sensitive(text) if f.type == "PERSON"]


# ---------------------------------------------------------------- what it finds

@pytest.mark.parametrize("text, names", [
    ("Rahul Verma owes me 5000 rupees. Write a polite reminder.", ["Rahul Verma"]),
    ("Write an email from Lakshmi Narayanan to Arjun about the project.", ["Lakshmi Narayanan", "Arjun"]),
    ("Draft a leave letter for Mohammed Irfan Khan, employee ID 4521.", ["Mohammed Irfan Khan"]),
    ("My name is Priya Sharma and I live in Mumbai.", ["Priya Sharma"]),
    ("rahul verma owes me money", ["rahul verma"]),  # lowercase: found by the medium model
])
def test_finds_names(text, names):
    assert names_in(text) == names


@pytest.mark.parametrize("text", [
    "What is the capital of France?",
    "Explain how Google search works.",
    "I work at Infosys in Bengaluru.",
    "Kavach AI is a privacy gateway.",
])
def test_places_and_organisations_are_not_masked(text):
    """Only people are masked, so ordinary questions still make sense to the LLM."""
    assert detect_sensitive(text) == []


def test_possessive_is_not_part_of_the_name(monkeypatch):
    """If the model returns "Gandhi's", only "Gandhi" is masked: "[PERSON_1]'s role"."""
    text = "Tell me about Gandhi's role"
    fake_entity = SimpleNamespace(label_="PERSON", start_char=14, end_char=22)  # "Gandhi's"
    monkeypatch.setattr(ner, "load_model", lambda: lambda t: SimpleNamespace(ents=[fake_entity]))

    [(start, end)] = ner.find_names(text)
    assert text[start:end] == "Gandhi"


def test_names_and_patterns_together():
    findings = detect_sensitive("Rahul Verma's email is rahul@example.com")
    assert [(f.type, f.value) for f in findings] == [("PERSON", "Rahul Verma"), ("EMAIL", "rahul@example.com")]


@pytest.mark.parametrize("text, expected", [
    # The model labels the name and the number together as one PERSON.
    ("Priya Sharma 9876543210", [("PERSON", "Priya Sharma"), ("PHONE", "9876543210")]),
    ("Rahul Verma ABCPE1234F", [("PERSON", "Rahul Verma"), ("PAN", "ABCPE1234F")]),
])
def test_name_run_into_a_number_is_split(text, expected):
    """The pattern keeps its type, and the name part is still masked, not dropped."""
    assert [(f.type, f.value) for f in detect_sensitive(text)] == expected


@pytest.mark.parametrize("text, kind, value", [
    ("pan abcpe1234f", "PAN", "abcpe1234f"),       # the model calls this whole text a PERSON
    ("ping 8.8.8.8.", "IP_ADDRESS", "8.8.8.8"),
])
def test_patterns_keep_their_type_inside_a_wrong_name(text, kind, value):
    """Checksummed patterns are more reliable than the model, so they keep their type.
    (The leftover word may be masked as a name: a harmless over-masking.)"""
    assert (kind, value) in [(f.type, f.value) for f in detect_sensitive(text)]


def test_no_overlapping_findings():
    text = "Priya Sharma 9876543210, Rahul Verma ABCPE1234F, ping 8.8.8.8"
    findings = detect_sensitive(text)
    for before, after in zip(findings, findings[1:]):
        assert before.end <= after.start


def test_same_name_twice_gets_one_token():
    text = "Rahul Verma called. Please call Rahul Verma back."
    masked, vault = mask(text, detect_sensitive(text))
    assert masked == "[PERSON_1] called. Please call [PERSON_1] back."
    assert len(vault) == 1


# ---------------------------------------------------------------- known limits

@pytest.mark.xfail(strict=True, reason="the model misses a lone first name in a sign-off")
def test_known_miss_sign_off():
    assert "Ananya" in names_in("Thanks for the update. Regards, Ananya")


@pytest.mark.xfail(strict=True, reason="the model misses the second first name")
def test_known_miss_second_first_name():
    assert names_in("Tell Rahul to call Deepika tomorrow.") == ["Rahul", "Deepika"]


@pytest.mark.xfail(strict=True, reason="the model often misses a name right after a command word")
def test_known_miss_after_command_word():
    assert names_in("Call Priya Sharma on 9876543210") == ["Priya Sharma"]


# ---------------------------------------------------------------- loading the model

@pytest.fixture
def missing_model(monkeypatch):
    monkeypatch.setenv("NER_MODEL", "no_such_model")
    ner.load_model.cache_clear()
    yield
    ner.load_model.cache_clear()  # the next test loads the real model again


def test_missing_model_gives_a_clear_error(missing_model):
    with pytest.raises(ner.NERError, match="pip install -r requirements.txt"):
        ner.find_names("Rahul")


def test_server_refuses_to_start_without_the_model(missing_model):
    """Fail closed: better not to start than to send names to the LLM unmasked."""
    with pytest.raises(ner.NERError):
        with TestClient(app):
            pass


def test_server_starts_with_the_model():
    with TestClient(app) as client:
        assert client.post("/detect", json={"text": "Hi Arjun"}).status_code == 200


# ---------------------------------------------------------------- through /chat

@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_chat_masks_and_restores_names(client, audit_log):
    seen = {}

    def handler(request):
        seen["prompt"] = request.read().decode()
        return httpx.Response(200, json={"choices": [{"message": {"content": "Dear [PERSON_1], a gentle reminder..."}}]})

    async def fake_client():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            yield c

    app.dependency_overrides[get_http_client] = fake_client
    app.dependency_overrides[load_settings] = lambda: Settings("https://llm.test/v1", "m", "k")

    response = client.post("/chat", json={"prompt": "Write a polite reminder to Rahul Verma about the money."})

    assert "Rahul" not in seen["prompt"]  # the LLM never saw the name
    assert response.json()["masked_prompt"] == "Write a polite reminder to [PERSON_1] about the money."
    assert response.json()["reply"] == "Dear Rahul Verma, a gentle reminder..."
    assert audit_log.entries()[0]["detected"] == {"PERSON": 1}
    assert "Rahul" not in audit_log.path.read_text()


@pytest.mark.parametrize("path, field", [("/chat", "prompt"), ("/detect", "text")])
def test_very_long_input_is_refused(client, path, field):
    app.dependency_overrides[load_settings] = lambda: Settings("https://llm.test/v1", "m", "k")
    assert client.post(path, json={field: "a" * (MAX_PROMPT_CHARS + 1)}).status_code == 422
