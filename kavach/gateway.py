"""Gateway: forwards a prompt to the LLM and returns its reply.

This is the only module that talks to the outside LLM. By the time a
prompt gets here, detection and crypto have already masked it.
"""
import httpx

from kavach.config import Settings


class RateLimitError(Exception):
    """The provider answered 429 Too Many Requests."""

    def __init__(self, retry_after: str | None):
        self.retry_after = retry_after  # seconds, as sent by the provider (may be None)
        super().__init__("LLM provider rate limit reached")


class UpstreamError(Exception):
    """Any other failure talking to the provider (bad key, down, timeout...)."""

    def __init__(self, message: str, status_code: int = 502):
        self.status_code = status_code  # what we send back to our own client
        super().__init__(message)


async def ask_llm(
    prompt: str,
    settings: Settings,
    client: httpx.AsyncClient,
    system: str | None = None,
) -> str:
    """Send one user message (plus an optional system message) to
    POST {base_url}/chat/completions and return the reply text."""
    headers = {}
    if settings.api_key:  # Ollama runs locally without a key
        headers["Authorization"] = f"Bearer {settings.api_key}"

    messages = [{"role": "system", "content": system}] if system else []
    messages.append({"role": "user", "content": prompt})
    body = {"model": settings.model, "messages": messages}

    try:
        response = await client.post(
            f"{settings.base_url}/chat/completions",
            json=body,
            headers=headers,
            timeout=settings.timeout,
        )
    except httpx.TimeoutException:
        raise UpstreamError("The LLM provider took too long to answer.", status_code=504)
    except httpx.RequestError as exc:
        raise UpstreamError(f"Could not reach the LLM provider: {exc.__class__.__name__}")

    if response.status_code == 429:
        raise RateLimitError(response.headers.get("retry-after"))
    if response.status_code in (401, 403):
        raise UpstreamError("The LLM provider rejected the API key. Check LLM_API_KEY in .env.")
    if response.status_code == 404:  # e.g. a retired Gemini model
        raise UpstreamError(
            f"The LLM provider does not offer the model '{settings.model}'. Check LLM_MODEL in .env."
        )
    if response.status_code == 503:  # e.g. Gemini's "high demand" answer; temporary
        raise UpstreamError(
            "The LLM provider is overloaded right now (HTTP 503). Try again in a moment.",
            status_code=503,
        )
    if response.status_code >= 400:
        raise UpstreamError(f"The LLM provider returned an error (HTTP {response.status_code}).")

    try:
        return response.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise UpstreamError("The LLM provider sent a reply in an unexpected format.")
