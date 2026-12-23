"""Tests for the crypto module (masking, encryption, restoring) and for
what POST /chat sends to the LLM now that prompts are masked."""
import json

import httpx
import pytest
from cryptography.fernet import InvalidToken
from fastapi.testclient import TestClient

from kavach.config import Settings
from kavach.crypto import PLACEHOLDER_INSTRUCTION, Vault, decrypt, encrypt, mask, unmask
from kavach.detection import Finding, detect_sensitive
from kavach.main import app, get_http_client, load_settings


def mask_text(text):
    return mask(text, detect_sensitive(text))


# ---------------------------------------------------------------- encryption

def test_encrypt_then_decrypt_gives_back_the_value():
    assert decrypt(encrypt("priya@example.com")) == "priya@example.com"


def test_ciphertext_does_not_contain_the_value():
    assert "priya" not in encrypt("priya@example.com")


def test_same_value_encrypts_differently_each_time():
    """A random IV means equal values cannot be spotted by equal ciphertexts."""
    assert encrypt("9876543210") != encrypt("9876543210")


def test_tampered_ciphertext_is_rejected():
    """Fernet's HMAC tag detects any change to the ciphertext."""
    ciphertext = encrypt("9876543210")
    flipped = ciphertext[:20] + ("A" if ciphertext[20] != "A" else "B") + ciphertext[21:]
    with pytest.raises(InvalidToken):
        decrypt(flipped)


# ---------------------------------------------------------------- vault

def test_vault_stores_values_encrypted():
    vault = Vault()
    vault.add("[EMAIL_1]", "priya@example.com")

    assert vault.reveal("[EMAIL_1]") == "priya@example.com"
    assert "priya" not in str(vault._encrypted)  # nothing readable inside


def test_vault_repr_shows_no_values():
    vault = Vault()
    vault.add("[EMAIL_1]", "priya@example.com")
    assert repr(vault) == "Vault(tokens=['[EMAIL_1]'])"


# ---------------------------------------------------------------- masking

def test_mask_replaces_values_with_tokens():
    masked, vault = mask_text("Email priya@example.com or call 9876543210")

    assert masked == "Email [EMAIL_1] or call [PHONE_1]"
    assert vault.tokens == ["[EMAIL_1]", "[PHONE_1]"]


def test_masked_text_contains_no_sensitive_values():
    text = ("I'm Priya, priya@example.com, 9876543210, Aadhaar 2345 6789 0124, "
            "PAN ABCPE1234F, card 4111 1111 1111 1111, server 192.168.1.10")
    masked, _ = mask_text(text)

    for finding in detect_sensitive(text):
        assert finding.value not in masked
    assert detect_sensitive(masked) == []  # nothing sensitive left to find


def test_same_value_gets_same_token():
    masked, vault = mask_text("a@x.com wrote to b@y.com, then a@x.com again")

    assert masked == "[EMAIL_1] wrote to [EMAIL_2], then [EMAIL_1] again"
    assert len(vault) == 2


def test_each_type_is_numbered_separately():
    masked, _ = mask_text("a@x.com 9876543210 b@y.com 9123456789")
    assert masked == "[EMAIL_1] [PHONE_1] [EMAIL_2] [PHONE_2]"


def test_token_already_in_text_is_skipped():
    """If the user literally typed [EMAIL_1], pick another number so the two can't be confused."""
    masked, vault = mask_text("The template says [EMAIL_1]; mine is priya@example.com")

    assert masked == "The template says [EMAIL_1]; mine is [EMAIL_2]"
    assert unmask("Use [EMAIL_1] or [EMAIL_2]", vault) == "Use [EMAIL_1] or priya@example.com"


def test_nothing_to_mask():
    masked, vault = mask_text("What is the capital of France?")
    assert masked == "What is the capital of France?"
    assert len(vault) == 0


# ---------------------------------------------------------------- unmasking

def test_unmask_restores_values():
    _, vault = mask_text("Email priya@example.com or call 9876543210")
    reply = "I emailed [EMAIL_1] and will call [PHONE_1]. [EMAIL_1] confirmed."

    assert unmask(reply, vault) == (
        "I emailed priya@example.com and will call 9876543210. priya@example.com confirmed."
    )


def test_unmask_leaves_unknown_tokens_alone():
    _, vault = mask_text("Email priya@example.com")
    assert unmask("[EMAIL_1] and [EMAIL_9]", vault) == "priya@example.com and [EMAIL_9]"


def test_unmask_does_not_confuse_token_1_with_token_10():
    text = " ".join(f"u{i}@x.com" for i in range(1, 11))  # ten different emails
    _, vault = mask_text(text)
    assert unmask("[EMAIL_10] [EMAIL_1]", vault) == "u10@x.com u1@x.com"


def test_unmask_is_a_single_pass():
    """A restored value that looks like a token must not be replaced again."""
    text = "[PHONE_1] x@y.com"
    findings = [Finding("NOTE", 0, 9, "[PHONE_1]"), Finding("EMAIL", 10, 17, "x@y.com")]
    masked, vault = mask(text, findings)

    assert masked == "[NOTE_1] [EMAIL_1]"
    assert unmask(masked, vault) == text


def test_mask_then_unmask_round_trip():
    text = "Card 4111 1111 1111 1111, PAN ABCPE1234F, email priya@example.com"
    masked, vault = mask_text(text)
    assert unmask(masked, vault) == text


# ---------------------------------------------------------------- /chat end to end

@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.clear()


def fake_llm(reply_text, seen):
    """A fake LLM that records what it was sent and answers with `reply_text`."""
    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": reply_text}}]})

    async def fake_client():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            yield c

    app.dependency_overrides[get_http_client] = fake_client
    app.dependency_overrides[load_settings] = lambda: Settings("https://llm.test/v1", "m", "k")


def test_llm_never_sees_the_real_values(client):
    seen = {}
    fake_llm("ok", seen)

    client.post("/chat", json={"prompt": "Email priya@example.com, PAN ABCPE1234F"})

    sent = json.dumps(seen["body"])
    assert "priya@example.com" not in sent
    assert "ABCPE1234F" not in sent
    assert seen["body"]["messages"] == [
        {"role": "system", "content": PLACEHOLDER_INSTRUCTION},
        {"role": "user", "content": "Email [EMAIL_1], PAN [PAN_1]"},
    ]


def test_reply_has_real_values_put_back(client):
    fake_llm("Draft: Dear [EMAIL_1], your PAN [PAN_1] is verified.", {})

    response = client.post("/chat", json={"prompt": "Email priya@example.com, PAN ABCPE1234F"})

    assert response.status_code == 200
    assert response.json() == {
        "reply": "Draft: Dear priya@example.com, your PAN ABCPE1234F is verified.",
        "model": "m",
        "detected": {"EMAIL": 1, "PAN": 1},
        "masked_prompt": "Email [EMAIL_1], PAN [PAN_1]",
    }


def test_no_system_message_when_nothing_is_masked(client):
    seen = {}
    fake_llm("Paris", seen)

    client.post("/chat", json={"prompt": "Capital of France?"})
    assert seen["body"]["messages"] == [{"role": "user", "content": "Capital of France?"}]
