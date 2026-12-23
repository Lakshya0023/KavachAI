"""The FastAPI app: the web chat page (GET /) and the endpoints POST /chat and POST /detect.

Run it with:  uvicorn kavach.main:app --reload
"""
import logging
import math
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from kavach.audit import AuditError, AuditLog
from kavach.config import ConfigError, Settings, audit_log_path, get_settings, on_vercel, rate_limits
from kavach.crypto import PLACEHOLDER_INSTRUCTION, mask, unmask
from kavach.detection import count_by_type, detect_sensitive
from kavach.gateway import RateLimitError, UpstreamError, ask_llm
from kavach.ner import load_model
from kavach.ratelimit import RateLimiter

# Longest prompt accepted. It keeps name detection under about a second and
# well inside spaCy's limit of 1,000,000 characters.
MAX_PROMPT_CHARS = 100_000


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Load the NER model when the server starts. If it is missing, Kavach refuses
    # to start instead of quietly sending names to the LLM.
    load_model()
    yield


app = FastAPI(title="Kavach AI", description="Privacy gateway between users and an LLM", lifespan=lifespan)
logger = logging.getLogger("kavach")

# ---------------------------------------------------------------- web chat page (stage 6)

STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Sent with the chat page and its files. The page and the API share one origin
# (same host and port), so the browser needs no CORS rules.
UI_SECURITY_HEADERS = {
    # Run only scripts and styles from Kavach itself: no inline or third-party
    # scripts, so injected HTML could not run code. Never inside another site's frame.
    "Content-Security-Policy": "default-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",  # don't guess file types: a .txt is never run as a script
    "Referrer-Policy": "no-referrer",     # don't tell other sites where a click came from
}


@app.middleware("http")
async def add_ui_security_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers.update(UI_SECURITY_HEADERS)
    return response


@app.get("/", include_in_schema=False)
def chat_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")

# ---------------------------------------------------------------- API


class ChatRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=MAX_PROMPT_CHARS, description="The user's message")


class ChatResponse(BaseModel):
    reply: str
    model: str
    detected: dict[str, int] = Field(
        description="Kinds of sensitive data found in the prompt, with counts, e.g. {\"EMAIL\": 1}"
    )
    masked_prompt: str = Field(description="Exactly what was sent to the LLM")


class DetectRequest(BaseModel):
    text: str = Field(max_length=MAX_PROMPT_CHARS)


class FindingOut(BaseModel):
    type: str
    start: int
    end: int
    value: str


class DetectResponse(BaseModel):
    findings: list[FindingOut]
    counts: dict[str, int]
    masked_text: str = Field(description="What would be sent to the LLM")


def load_settings() -> Settings:
    """Dependency: settings for this request (tests replace it with fakes)."""
    try:
        return get_settings()
    except ConfigError as exc:
        raise HTTPException(status_code=500, detail=str(exc))


async def get_http_client() -> AsyncIterator[httpx.AsyncClient]:
    """Dependency: an HTTP client, closed after the request (tests replace it)."""
    async with httpx.AsyncClient() as client:
        yield client


@lru_cache  # one AuditLog for the whole process, so writes share one lock
def get_audit_log() -> AuditLog:
    """Dependency: the audit log (tests replace it with a temporary file)."""
    return AuditLog(audit_log_path())


@lru_cache  # one limiter for the whole process, so all requests share its counts
def get_rate_limiter() -> RateLimiter:
    """Dependency: the per-visitor rate limiter (tests replace it)."""
    try:
        per_minute, per_day = rate_limits()
    except ConfigError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    return RateLimiter(per_minute, per_day)


def client_ip(request: Request) -> str:
    """The visitor's IP address.

    On Vercel every request comes through Vercel's edge, which overwrites the
    X-Forwarded-For header with the real visitor's address, so a visitor cannot
    fake it. Anywhere else that header could be typed by anyone, so it is
    ignored and the address of the direct connection is used.
    """
    if on_vercel():
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def enforce_rate_limit(request: Request, limiter: RateLimiter = Depends(get_rate_limiter)) -> None:
    """Runs before /chat: refuse with 429 if this visitor has sent too many messages."""
    wait = limiter.check(client_ip(request))
    if wait is not None:
        seconds = max(1, math.ceil(wait))
        raise HTTPException(
            status_code=429,
            detail=f"Too many messages from your network. Please wait {seconds} seconds and try again.",
            headers={"Retry-After": str(seconds)},
        )


@app.post("/chat", response_model=ChatResponse, dependencies=[Depends(enforce_rate_limit)])
async def chat(
    request: ChatRequest,
    settings: Settings = Depends(load_settings),
    client: httpx.AsyncClient = Depends(get_http_client),
    audit: AuditLog = Depends(get_audit_log),
) -> ChatResponse:
    # 1. Detect sensitive data (stage 2).
    findings = detect_sensitive(request.prompt)
    # 2. Swap it for tokens like [EMAIL_1]; the real values wait, encrypted, in the vault (stage 3).
    masked_prompt, vault = mask(request.prompt, findings)
    # 3. Only the masked prompt leaves Kavach.
    system = PLACEHOLDER_INSTRUCTION if len(vault) else None

    started = time.perf_counter()
    status = 500  # replaced below; stays 500 only if something unexpected breaks
    try:
        reply = await ask_llm(masked_prompt, settings, client, system=system)
        status = 200
    except RateLimitError as exc:
        status = 429
        wait = f" Try again in {exc.retry_after} seconds." if exc.retry_after else " Wait a moment and try again."
        raise HTTPException(
            status_code=429,
            detail="The LLM provider is rate-limiting requests (HTTP 429)." + wait,
            headers={"Retry-After": exc.retry_after} if exc.retry_after else None,
        )
    except UpstreamError as exc:
        status = exc.status_code
        raise HTTPException(status_code=exc.status_code, detail=str(exc))
    finally:
        # 4. Record what happened, whether it worked or not (stage 4).
        write_audit(audit, settings, findings, status, started)

    # 5. Put the real values back into the reply before the user sees it.
    return ChatResponse(
        reply=unmask(reply, vault),
        model=settings.model,
        detected=count_by_type(findings),
        masked_prompt=masked_prompt,
    )


def write_audit(audit: AuditLog, settings: Settings, findings: list, status: int, started: float) -> None:
    """Write one audit entry: metadata only, never the prompt, the reply or the values."""
    try:
        audit.record({
            "event": "chat",
            "provider": urlparse(settings.base_url).netloc,  # e.g. api.groq.com
            "model": settings.model,
            "detected": count_by_type(findings),             # kinds and counts, no values
            "status": status,
            "duration_ms": round((time.perf_counter() - started) * 1000),
        })
    except (OSError, AuditError):
        # Fail open: the user still gets their answer (the prompt was already masked),
        # but the failure is reported loudly in the server log.
        logger.exception("Could not write the audit log")


@app.post("/detect", response_model=DetectResponse)
def detect(request: DetectRequest) -> DetectResponse:
    """Show what Kavach would detect and mask in a text, without calling the LLM."""
    findings = detect_sensitive(request.text)
    masked_text, _ = mask(request.text, findings)
    return DetectResponse(
        findings=[FindingOut(**asdict(f)) for f in findings],
        counts=count_by_type(findings),
        masked_text=masked_text,
    )
