"""Configuration: reads settings from the .env file / environment.

Switching provider (Groq, Gemini, Ollama) only means changing .env,
never the code, because all three speak the OpenAI-compatible API.
"""
import os
from dataclasses import dataclass

from dotenv import load_dotenv


class ConfigError(Exception):
    """Raised when a required setting is missing."""


@dataclass(frozen=True)
class Settings:
    base_url: str        # e.g. https://api.groq.com/openai/v1
    model: str           # e.g. openai/gpt-oss-120b
    api_key: str         # empty for Ollama, which needs no key
    timeout: float = 30.0  # seconds to wait for the LLM


def get_settings() -> Settings:
    """Load .env (if present) and build a Settings object."""
    load_dotenv()  # copies values from .env into os.environ; real env vars win

    base_url = os.getenv("LLM_BASE_URL", "").strip()
    model = os.getenv("LLM_MODEL", "").strip()
    missing = [name for name, value in
               (("LLM_BASE_URL", base_url), ("LLM_MODEL", model)) if not value]
    if missing:
        raise ConfigError(f"Missing setting(s) in .env: {', '.join(missing)}")

    return Settings(
        base_url=base_url.rstrip("/"),
        model=model,
        api_key=os.getenv("LLM_API_KEY", "").strip(),
        timeout=float(os.getenv("LLM_TIMEOUT", "30")),
    )


def audit_log_path() -> str:
    """Where the audit log is written (AUDIT_LOG_PATH, default audit_log.jsonl)."""
    load_dotenv()
    return os.getenv("AUDIT_LOG_PATH", "").strip() or "audit_log.jsonl"


def ner_model_name() -> str:
    """Which spaCy model finds names (NER_MODEL, default en_core_web_md)."""
    load_dotenv()
    return os.getenv("NER_MODEL", "").strip() or "en_core_web_md"
