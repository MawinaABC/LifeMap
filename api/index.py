"""Vercel Python ASGI entrypoint for LifeMap (single-origin API + Telegram webhook)."""

from __future__ import annotations

from backend.main import create_app

app = create_app(start_background_tasks=False)
