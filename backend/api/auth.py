"""Strict Telegram Mini App initData HMAC-SHA256 validation."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl

from fastapi import Header, HTTPException, Request, status


@dataclass(slots=True, frozen=True)
class TelegramAuthUser:
    telegram_id: int
    username: str | None = None
    first_name: str | None = None


DEV_AUTH_USER = TelegramAuthUser(
    telegram_id=999000111,
    username="demo_explorer",
    first_name="Алексей",
)


def validate_telegram_init_data(
    init_data: str,
    bot_token: str,
    *,
    max_age_sec: int = 86400,
    now_ts: int | None = None,
) -> TelegramAuthUser:
    """Validate raw window.Telegram.WebApp.initData using Telegram's WebAppData HMAC scheme."""
    if not init_data or not bot_token:
        raise ValueError("Missing initData or bot_token")

    pairs = parse_qsl(init_data, keep_blank_values=True)
    values = dict(pairs)
    received_hash = values.pop("hash", None)
    if not received_hash:
        raise ValueError("Missing hash parameter")

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(values.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    calculated_hash = hmac.new(
        secret_key, data_check_string.encode("utf-8"), hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(calculated_hash, received_hash):
        raise ValueError("Invalid initData signature")

    auth_date_raw = values.get("auth_date")
    if auth_date_raw is None:
        raise ValueError("Missing auth_date")
    try:
        auth_date = int(auth_date_raw)
    except ValueError as exc:
        raise ValueError("Invalid auth_date") from exc

    current = int(time.time()) if now_ts is None else int(now_ts)
    age = current - auth_date
    if age > max_age_sec or age < -300:
        raise ValueError("Expired initData")

    user_raw = values.get("user")
    if not user_raw:
        raise ValueError("Missing user payload")
    try:
        user_obj = json.loads(user_raw)
        user_id = int(user_obj["id"])
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise ValueError("Invalid user payload") from exc

    return TelegramAuthUser(
        telegram_id=user_id,
        username=user_obj.get("username"),
        first_name=user_obj.get("first_name"),
    )


async def get_current_user(
    request: Request,
    x_telegram_init_data: str | None = Header(default=None, alias="X-Telegram-Init-Data"),
) -> TelegramAuthUser:
    settings = request.app.state.settings
    raw = (x_telegram_init_data or "").strip()

    if settings.dev_mode and (not raw or raw == "dev"):
        return DEV_AUTH_USER

    if not raw:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Telegram initData",
        )
    if not settings.bot_token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Bot token is not configured",
        )
    try:
        return validate_telegram_init_data(
            raw,
            settings.bot_token,
            max_age_sec=settings.init_data_max_age_sec,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid Telegram initData: {exc}",
        ) from exc
