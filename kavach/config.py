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


def on_vercel() -> bool:
    """Vercel sets VERCEL=1 in every deployment."""
    return bool(os.getenv("VERCEL"))


def audit_log_path() -> str:
    """Where the audit log is written (AUDIT_LOG_PATH).

    Default: audit_log.jsonl, or "stdout" on Vercel, where the app's folder is
    read-only; there the entries appear in the project's Logs tab instead.
    """
    load_dotenv()
    configured = os.getenv("AUDIT_LOG_PATH", "").strip()
    if configured:
        return configured
    return "stdout" if on_vercel() else "audit_log.jsonl"


def rate_limits() -> tuple[int, int]:
    """Messages allowed per visitor: (per minute, per day). 0 means no limit."""
    load_dotenv()
    limits = []
    for name, default in (("RATE_LIMIT_PER_MINUTE", 10), ("RATE_LIMIT_PER_DAY", 100)):
        raw = os.getenv(name, "").strip() or str(default)
        if not raw.isdigit():
            raise ConfigError(f"{name} must be a whole number (0 means no limit), not {raw!r}")
        limits.append(int(raw))
    return limits[0], limits[1]


def ner_model_name() -> str:
    """Which spaCy model finds names (NER_MODEL, default en_core_web_md)."""
    load_dotenv()
    return os.getenv("NER_MODEL", "").strip() or "en_core_web_md"
