"""Shared test setup: pytest loads this file automatically before the tests."""
import pytest

from kavach.audit import AuditLog
from kavach.main import app, get_audit_log


@pytest.fixture(autouse=True)
def audit_log(tmp_path):
    """Every test writes audit entries to its own temporary file, never the real log."""
    log = AuditLog(tmp_path / "audit_log.jsonl")
    app.dependency_overrides[get_audit_log] = lambda: log
    yield log
    app.dependency_overrides.pop(get_audit_log, None)
