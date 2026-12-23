"""Tests for the detection module and the POST /detect endpoint.

All numbers here are made up. The Aadhaar-format ones were generated to
pass the Verhoeff checksum; the card numbers are public test numbers.
"""
import httpx
import pytest
from fastapi.testclient import TestClient

from kavach.config import Settings
from kavach.detection import count_by_type, detect_patterns, detect_sensitive, luhn_valid, verhoeff_valid
from kavach.main import app, get_http_client, load_settings

VALID_AADHAAR = "2345 6789 0124"      # passes Verhoeff
VALID_AADHAAR_6_TO_9 = "9876 5432 1012"  # passes Verhoeff, starts like a phone number


def types_in(text):
    """Types found by the pattern detectors alone (names are tested in test_ner.py)."""
    return [f.type for f in detect_patterns(text)]


# ---------------------------------------------------------------- checksums

def test_luhn_known_examples():
    assert luhn_valid("79927398713")
    assert not luhn_valid("79927398710")


def test_verhoeff_known_examples():
    assert verhoeff_valid("2363")       # textbook example: check digit of 236 is 3
    assert not verhoeff_valid("2364")
    assert verhoeff_valid("234567890124")
    assert not verhoeff_valid("234567890125")  # one digit changed


# ---------------------------------------------------------------- each type

@pytest.mark.parametrize("text", [
    "mail me at priya.sharma@example.co.in please",
    "a.b+tag@mail.example.com",
])
def test_email(text):
    assert types_in(text) == ["EMAIL"]


@pytest.mark.parametrize("text", [
    "call 9876543210",
    "call +91 98765 43210",
    "call +91-98765-43210",
    "call 098765 43210",
    "call +919876543210",
])
def test_phone(text):
    assert types_in(text) == ["PHONE"]


@pytest.mark.parametrize("text", [
    "1234567890",       # Indian mobiles start with 6-9
    "98765432101",      # 11 digits
    "order 9876543210123",  # part of a longer number
])
def test_not_a_phone(text):
    assert "PHONE" not in types_in(text)


@pytest.mark.parametrize("text", [
    f"my aadhaar is {VALID_AADHAAR}",
    "my aadhaar is 234567890124",
    "my aadhaar is 2345-6789-0124",
    f"aadhaar {VALID_AADHAAR_6_TO_9}",  # must not be mistaken for a phone
])
def test_aadhaar(text):
    assert types_in(text) == ["AADHAAR"]


@pytest.mark.parametrize("text", [
    "2345 6789 0125",   # fails the checksum
    "1345 6789 0124",   # Aadhaar never starts with 0 or 1
])
def test_not_aadhaar(text):
    assert "AADHAAR" not in types_in(text)


@pytest.mark.parametrize("text", ["PAN: ABCPE1234F", "pan abcpe1234f", "ABCCE1234F."])
def test_pan(text):
    assert types_in(text) == ["PAN"]


def test_pan_needs_valid_holder_letter():
    assert types_in("ABCXE1234F") == []  # X is not a valid 4th letter


@pytest.mark.parametrize("text", [
    "card 4111 1111 1111 1111",
    "card 5555-5555-5555-4444",
    "card 4111111111111111",
])
def test_credit_card(text):
    assert types_in(text) == ["CREDIT_CARD"]


@pytest.mark.parametrize("text", [
    "card 4111 1111 1111 1112",  # fails Luhn
    "0000 0000 0000 0000",       # passes Luhn but is not a card
])
def test_not_a_credit_card(text):
    assert "CREDIT_CARD" not in types_in(text)


@pytest.mark.parametrize("text", ["server 192.168.1.10", "ping 8.8.8.8."])
def test_ip_address(text):
    assert types_in(text) == ["IP_ADDRESS"]


@pytest.mark.parametrize("text", ["999.1.1.1", "1.2.3.4.5"])
def test_not_an_ip_address(text):
    assert types_in(text) == []


# ---------------------------------------------------------------- behaviour

def test_clean_text_has_no_findings():
    assert detect_sensitive("What is the capital of France?") == []
    assert detect_sensitive("") == []


def test_long_id_numbers_are_ignored():
    assert detect_sensitive("transaction 12345678901234567890123") == []


def test_positions_point_at_the_value():
    text = f"Hi, I'm Priya, priya@example.com, 9876543210, Aadhaar {VALID_AADHAAR}, PAN ABCPE1234F."
    findings = detect_sensitive(text)

    assert [f.type for f in findings] == ["PERSON", "EMAIL", "PHONE", "AADHAAR", "PAN"]  # in text order
    for f in findings:
        assert text[f.start:f.end] == f.value
    assert findings[0].value == "Priya"
    assert findings[1].value == "priya@example.com"


def test_overlap_keeps_the_longer_finding():
    # The phone number is inside the email address: report it once, as EMAIL.
    assert types_in("9876543210@example.com") == ["EMAIL"]


def test_card_is_not_also_reported_as_aadhaar():
    assert types_in("4111 1111 1111 1111") == ["CREDIT_CARD"]


def test_long_text_is_fast():
    """Regression: the email pattern used to take seconds on long words with no "@"."""
    import time

    start = time.perf_counter()
    detect_sensitive("a" * 200_000 + " " + "9" * 200_000)
    assert time.perf_counter() - start < 1.0  # about 0.03s now; about 20s before the fix


def test_count_by_type():
    findings = detect_sensitive("a@x.com, b@y.com and 9876543210")
    assert count_by_type(findings) == {"EMAIL": 2, "PHONE": 1}


# ---------------------------------------------------------------- endpoints

@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_detect_endpoint(client):
    response = client.post("/detect", json={"text": "email priya@example.com"})

    assert response.status_code == 200
    assert response.json() == {
        "findings": [{"type": "EMAIL", "start": 6, "end": 23, "value": "priya@example.com"}],
        "counts": {"EMAIL": 1},
        "masked_text": "email [EMAIL_1]",
    }


def test_detect_endpoint_needs_no_llm(client):
    """/detect never calls the LLM, so it works even without a .env file."""
    def fail(request):
        raise AssertionError("the LLM must not be called")

    async def fake_client():
        async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as c:
            yield c

    app.dependency_overrides[get_http_client] = fake_client
    assert client.post("/detect", json={"text": "hello"}).json() == {
        "findings": [], "counts": {}, "masked_text": "hello",
    }


def test_chat_reports_what_was_detected(client):
    def handler(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    async def fake_client():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            yield c

    app.dependency_overrides[get_http_client] = fake_client
    app.dependency_overrides[load_settings] = lambda: Settings("https://llm.test/v1", "m", "k")

    prompt = "Write to priya@example.com or call 9876543210"
    response = client.post("/chat", json={"prompt": prompt})

    assert response.status_code == 200
    assert response.json()["detected"] == {"EMAIL": 1, "PHONE": 1}
