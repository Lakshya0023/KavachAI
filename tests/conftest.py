"""Shared test setup: pytest loads this file automatically before the tests."""
import pytest

from kavach.audit import AuditLog
from kavach.main import app, get_audit_log, get_rate_limiter
from kavach.ratelimit import RateLimiter


@pytest.fixture(autouse=True)
def audit_log(tmp_path):
    """Every test writes audit entries to its own temporary file, never the real log."""
    log = AuditLog(tmp_path / "audit_log.jsonl")
    app.dependency_overrides[get_audit_log] = lambda: log
    yield log
    app.dependency_overrides.pop(get_audit_log, None)


@pytest.fixture(autouse=True)
def no_rate_limit():
    """Tests send many messages quickly; only test_ratelimit.py tests the limits."""
    app.dependency_overrides[get_rate_limiter] = lambda: RateLimiter(per_minute=0, per_day=0)
    yield
    app.dependency_overrides.pop(get_rate_limiter, None)
