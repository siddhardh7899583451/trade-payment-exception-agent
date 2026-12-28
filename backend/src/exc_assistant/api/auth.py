"""Minimal bearer-token role authentication (local demo maker/checker)."""

import hmac
import os
from dataclasses import dataclass

from fastapi import Header, HTTPException

from exc_assistant.config.settings import get_settings


@dataclass(frozen=True)
class Actor:
    actor_id: str
    role: str  # maker | checker


_DEFAULT_DEV_TOKENS = frozenset({"dev-maker-token", "dev-checker-token"})


def validate_runtime_auth_config() -> None:
    """Refuse to start in production with empty, default dev, or shared maker/checker tokens."""
    if os.getenv("APP_ENV", "").strip().lower() != "production":
        return
    settings = get_settings()
    maker_token = (settings.maker_token or "").strip()
    checker_token = (settings.checker_token or "").strip()
    if not maker_token or not checker_token:
        raise RuntimeError("APP_ENV=production requires non-empty maker and checker bearer tokens")
    if maker_token in _DEFAULT_DEV_TOKENS or checker_token in _DEFAULT_DEV_TOKENS:
        raise RuntimeError("APP_ENV=production cannot use default dev bearer tokens")
    if hmac.compare_digest(maker_token, checker_token):
        raise RuntimeError("APP_ENV=production requires distinct maker and checker bearer tokens")


def get_actor(authorization: str | None = Header(default=None)) -> Actor:
    settings = get_settings()
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Missing bearer token")
    if settings.maker_token and hmac.compare_digest(token, settings.maker_token):
        return Actor(actor_id="analyst-maker", role="maker")
    if settings.checker_token and hmac.compare_digest(token, settings.checker_token):
        return Actor(actor_id="reviewer-checker", role="checker")
    raise HTTPException(status_code=401, detail="Invalid bearer token")
