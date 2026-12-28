"""Tests for production bearer-token guardrails, /ready probe, security headers, and rate limiting."""

import pytest
from exc_assistant.api.app import create_app
from exc_assistant.api.auth import validate_runtime_auth_config
from fastapi.testclient import TestClient


def test_allows_default_tokens_outside_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("EXC_MAKER_TOKEN", raising=False)
    monkeypatch.delenv("EXC_CHECKER_TOKEN", raising=False)
    validate_runtime_auth_config()


def test_rejects_default_dev_tokens_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("EXC_MAKER_TOKEN", "dev-maker-token")
    monkeypatch.setenv("EXC_CHECKER_TOKEN", "strong-checker-token-value")
    with pytest.raises(RuntimeError, match="default dev"):
        validate_runtime_auth_config()


def test_rejects_empty_tokens_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("EXC_MAKER_TOKEN", "")
    monkeypatch.setenv("EXC_CHECKER_TOKEN", "")
    with pytest.raises(RuntimeError, match="non-empty"):
        validate_runtime_auth_config()


def test_rejects_identical_tokens_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("EXC_MAKER_TOKEN", "same-secret-token")
    monkeypatch.setenv("EXC_CHECKER_TOKEN", "same-secret-token")
    with pytest.raises(RuntimeError, match="distinct"):
        validate_runtime_auth_config()


def test_accepts_distinct_non_default_tokens_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("EXC_MAKER_TOKEN", "prod-maker-9f8e7d6c")
    monkeypatch.setenv("EXC_CHECKER_TOKEN", "prod-checker-1a2b3c4d")
    validate_runtime_auth_config()


def test_ready_probe_and_security_headers(tmp_path) -> None:
    app = create_app(db_path=tmp_path / "exc.db")
    client = TestClient(app)
    resp = client.get("/ready", headers={"X-Request-ID": "req-exc-test-1"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ready"
    assert body["cases_loaded"] > 0
    assert resp.headers["X-Request-ID"] == "req-exc-test-1"
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"


def test_rate_limit_enforced_when_configured(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXC_RATE_LIMIT_PER_MIN", "2")
    app = create_app(db_path=tmp_path / "exc_rl.db")
    client = TestClient(app)
    headers = {"Authorization": "Bearer dev-maker-token"}
    assert client.get("/v1/reference-data", headers=headers).status_code == 200
    assert client.get("/v1/reference-data", headers=headers).status_code == 200
    blocked = client.get("/v1/reference-data", headers=headers)
    assert blocked.status_code == 429
    assert blocked.headers["Retry-After"] == "60"
    assert blocked.headers["Content-Type"].startswith("application/problem+json")
