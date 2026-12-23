"""Tests for reading settings from the environment."""
import pytest

from kavach import config
from kavach.config import ConfigError, get_settings


@pytest.fixture(autouse=True)
def ignore_real_env_file(monkeypatch):
    """Stop get_settings() from reading the developer's real .env file."""
    monkeypatch.setattr(config, "load_dotenv", lambda: None)
    for name in ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY", "LLM_TIMEOUT"):
        monkeypatch.delenv(name, raising=False)


def test_reads_settings(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "https://api.groq.com/openai/v1/")
    monkeypatch.setenv("LLM_MODEL", "llama-3.3-70b-versatile")
    monkeypatch.setenv("LLM_API_KEY", "abc")

    s = get_settings()
    assert s.base_url == "https://api.groq.com/openai/v1"  # trailing slash removed
    assert s.model == "llama-3.3-70b-versatile"
    assert s.api_key == "abc"
    assert s.timeout == 30.0


def test_api_key_is_optional(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("LLM_MODEL", "llama3.2")
    assert get_settings().api_key == ""


def test_missing_settings_raise(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "llama3.2")
    with pytest.raises(ConfigError, match="LLM_BASE_URL"):
        get_settings()


def test_missing_config_gives_clear_500():
    from fastapi.testclient import TestClient
    from kavach.main import app

    response = TestClient(app).post("/chat", json={"prompt": "Hi"})
    assert response.status_code == 500
    assert "LLM_BASE_URL" in response.json()["detail"]
