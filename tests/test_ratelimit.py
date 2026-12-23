"""Tests for the per-visitor rate limit on POST /chat."""
import httpx
import pytest
from fastapi.testclient import TestClient

from kavach import main
from kavach.config import ConfigError, Settings, rate_limits
from kavach.main import app, get_http_client, get_rate_limiter, load_settings
from kavach.ratelimit import DAY, RateLimiter


class FakeClock:
    """A clock the test moves by hand, so no test has to wait a minute."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return FakeClock()


# ---------------------------------------------------------------- the limiter

def test_per_minute_limit(clock):
    limiter = RateLimiter(per_minute=3, per_day=0, clock=clock)
    assert [limiter.check("1.2.3.4") for _ in range(3)] == [None, None, None]

    clock.now += 10
    assert limiter.check("1.2.3.4") == pytest.approx(50)  # 4th: wait 50 more seconds

    clock.now += 50
    assert limiter.check("1.2.3.4") is None  # the first message is now a minute old


def test_per_day_limit(clock):
    limiter = RateLimiter(per_minute=0, per_day=2, clock=clock)
    assert limiter.check("ip") is None
    clock.now += 3600
    assert limiter.check("ip") is None

    assert limiter.check("ip") == pytest.approx(DAY - 3600)
    clock.now += DAY - 3600
    assert limiter.check("ip") is None


def test_visitors_are_counted_separately(clock):
    limiter = RateLimiter(per_minute=1, per_day=0, clock=clock)
    assert limiter.check("1.1.1.1") is None
    assert limiter.check("1.1.1.1") is not None
    assert limiter.check("2.2.2.2") is None


def test_refused_messages_do_not_count(clock):
    limiter = RateLimiter(per_minute=1, per_day=0, clock=clock)
    limiter.check("ip")
    for _ in range(5):
        limiter.check("ip")  # all refused
    clock.now += 60
    assert limiter.check("ip") is None  # free again after one minute, not six


def test_zero_means_no_limit(clock):
    limiter = RateLimiter(per_minute=0, per_day=0, clock=clock)
    assert all(limiter.check("ip") is None for _ in range(500))


def test_quiet_visitors_are_forgotten(clock):
    limiter = RateLimiter(per_minute=0, per_day=0, clock=clock)
    for i in range(999):
        limiter.check(f"visitor-{i}")
    clock.now += DAY
    limiter.check("someone-new")  # the 1000th check cleans up
    assert list(limiter._hits) == ["someone-new"]


# ---------------------------------------------------------------- settings

def test_rate_limit_settings(monkeypatch):
    monkeypatch.setattr("kavach.config.load_dotenv", lambda: None)
    monkeypatch.delenv("RATE_LIMIT_PER_MINUTE", raising=False)
    monkeypatch.delenv("RATE_LIMIT_PER_DAY", raising=False)
    assert rate_limits() == (10, 100)

    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "5")
    monkeypatch.setenv("RATE_LIMIT_PER_DAY", "0")
    assert rate_limits() == (5, 0)

    monkeypatch.setenv("RATE_LIMIT_PER_DAY", "lots")
    with pytest.raises(ConfigError, match="RATE_LIMIT_PER_DAY"):
        rate_limits()


def test_real_limiter_uses_the_settings(monkeypatch):
    monkeypatch.setattr("kavach.config.load_dotenv", lambda: None)
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "7")
    monkeypatch.setenv("RATE_LIMIT_PER_DAY", "70")
    main.get_rate_limiter.cache_clear()
    try:
        limiter = main.get_rate_limiter()
        assert (limiter.per_minute, limiter.per_day) == (7, 70)
    finally:
        main.get_rate_limiter.cache_clear()


# ---------------------------------------------------------------- through /chat

@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_chat_is_refused_after_the_limit(client, audit_log):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    async def fake_client():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            yield c

    limiter = RateLimiter(per_minute=2, per_day=0)
    app.dependency_overrides[get_rate_limiter] = lambda: limiter
    app.dependency_overrides[get_http_client] = fake_client
    app.dependency_overrides[load_settings] = lambda: Settings("https://llm.test/v1", "m", "k")

    assert client.post("/chat", json={"prompt": "Hi"}).status_code == 200
    assert client.post("/chat", json={"prompt": "Hi"}).status_code == 200
    refused = client.post("/chat", json={"prompt": "Hi"})

    assert refused.status_code == 429
    assert "Too many messages from your network" in refused.json()["detail"]
    assert 1 <= int(refused.headers["retry-after"]) <= 60
    assert len(calls) == 2              # the LLM was not called the third time
    assert len(audit_log.entries()) == 2  # and nothing was sent, so nothing to audit


def test_detect_is_not_rate_limited(client):
    """The live preview calls /detect while you type; it never uses the LLM."""
    app.dependency_overrides[get_rate_limiter] = lambda: RateLimiter(per_minute=1, per_day=1)
    for _ in range(5):
        assert client.post("/detect", json={"text": "hello"}).status_code == 200
