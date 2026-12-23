"""Tests for POST /chat. The LLM is faked with httpx.MockTransport,
so no network call or API key is ever needed."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from kavach.config import Settings
from kavach.main import app, get_http_client, load_settings

FAKE_SETTINGS = Settings(base_url="https://llm.test/v1", model="test-model", api_key="secret-key")


def use_fake_llm(handler, settings=FAKE_SETTINGS):
    """Make the app talk to `handler` instead of a real LLM."""
    async def fake_client():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            yield client

    app.dependency_overrides[get_http_client] = fake_client
    app.dependency_overrides[load_settings] = lambda: settings


@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.clear()  # don't leak fakes into the next test


def ok_reply(text):
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": text}}]})


def test_chat_returns_llm_reply(client):
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return ok_reply("Hello from the fake LLM")

    use_fake_llm(handler)
    response = client.post("/chat", json={"prompt": "Hi"})

    assert response.status_code == 200
    assert response.json() == {
        "reply": "Hello from the fake LLM", "model": "test-model", "detected": {}, "masked_prompt": "Hi",
    }
    # The gateway sent a correct OpenAI-style request
    assert seen["url"] == "https://llm.test/v1/chat/completions"
    assert seen["auth"] == "Bearer secret-key"
    assert seen["body"] == {"model": "test-model", "messages": [{"role": "user", "content": "Hi"}]}


def test_no_auth_header_when_key_is_empty(client):
    """Ollama needs no key, so we must not send an empty Bearer header."""
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("authorization")
        return ok_reply("ok")

    use_fake_llm(handler, Settings(base_url="http://localhost:11434/v1", model="llama3.2", api_key=""))
    assert client.post("/chat", json={"prompt": "Hi"}).status_code == 200
    assert seen["auth"] is None


def test_rate_limit_is_reported_clearly(client):
    use_fake_llm(lambda request: httpx.Response(429, headers={"retry-after": "12"}, json={"error": "slow down"}))
    response = client.post("/chat", json={"prompt": "Hi"})

    assert response.status_code == 429
    assert response.headers["retry-after"] == "12"
    assert "rate-limiting" in response.json()["detail"]
    assert "12 seconds" in response.json()["detail"]


def test_rate_limit_without_retry_after(client):
    use_fake_llm(lambda request: httpx.Response(429))
    response = client.post("/chat", json={"prompt": "Hi"})

    assert response.status_code == 429
    assert "retry-after" not in response.headers
    assert "Wait a moment" in response.json()["detail"]


def test_bad_api_key(client):
    use_fake_llm(lambda request: httpx.Response(401))
    response = client.post("/chat", json={"prompt": "Hi"})

    assert response.status_code == 502
    assert "LLM_API_KEY" in response.json()["detail"]


def test_unknown_model(client):
    use_fake_llm(lambda request: httpx.Response(404))
    response = client.post("/chat", json={"prompt": "Hi"})

    assert response.status_code == 502
    assert "'test-model'" in response.json()["detail"]
    assert "LLM_MODEL" in response.json()["detail"]


def test_provider_overloaded(client):
    """Gemini answers 503 under high demand: temporary, so say so and pass on 503."""
    use_fake_llm(lambda request: httpx.Response(503))
    response = client.post("/chat", json={"prompt": "Hi"})

    assert response.status_code == 503
    assert "overloaded" in response.json()["detail"]


def test_provider_server_error(client):
    use_fake_llm(lambda request: httpx.Response(500))
    response = client.post("/chat", json={"prompt": "Hi"})

    assert response.status_code == 502
    assert "HTTP 500" in response.json()["detail"]


def test_provider_unreachable(client):
    def handler(request):
        raise httpx.ConnectError("connection refused")

    use_fake_llm(handler)
    response = client.post("/chat", json={"prompt": "Hi"})
    assert response.status_code == 502
    assert "Could not reach" in response.json()["detail"]


def test_provider_timeout(client):
    def handler(request):
        raise httpx.ReadTimeout("too slow")

    use_fake_llm(handler)
    assert client.post("/chat", json={"prompt": "Hi"}).status_code == 504


def test_unexpected_reply_format(client):
    use_fake_llm(lambda request: httpx.Response(200, json={"something": "else"}))
    response = client.post("/chat", json={"prompt": "Hi"})
    assert response.status_code == 502
    assert "unexpected format" in response.json()["detail"]


def test_empty_prompt_is_rejected(client):
    use_fake_llm(lambda request: ok_reply("should not be called"))
    assert client.post("/chat", json={"prompt": ""}).status_code == 422


def test_missing_prompt_is_rejected(client):
    use_fake_llm(lambda request: ok_reply("should not be called"))
    assert client.post("/chat", json={}).status_code == 422
