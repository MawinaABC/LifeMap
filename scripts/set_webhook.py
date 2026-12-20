"""One-shot CLI helper to register or inspect the Telegram bot webhook after Vercel deploy."""

from __future__ import annotations

import os
import sys

import httpx
from dotenv import load_dotenv


def main() -> int:
    load_dotenv()
    token = os.environ.get("BOT_TOKEN", "").strip()
    webapp_url = os.environ.get("WEBAPP_URL", "").strip().rstrip("/")
    webhook_secret = os.environ.get("WEBHOOK_SECRET", "").strip()

    if not token:
        print("ERROR: BOT_TOKEN is required (env or .env)", file=sys.stderr)
        return 1

    base = f"https://api.telegram.org/bot{token}"
    if len(sys.argv) > 1 and sys.argv[1] == "--info":
        resp = httpx.get(f"{base}/getWebhookInfo", timeout=15.0)
        resp.raise_for_status()
        print(resp.json())
        return 0

    if not webapp_url or not webapp_url.startswith("https://"):
        print(
            "ERROR: WEBAPP_URL must start with https:// (e.g. https://lifemap.vercel.app)",
            file=sys.stderr,
        )
        return 1

    webhook_url = f"{webapp_url}/webhook/telegram"
    payload: dict[str, object] = {
        "url": webhook_url,
        "drop_pending_updates": False,
    }
    if webhook_secret:
        payload["secret_token"] = webhook_secret

    resp = httpx.post(f"{base}/setWebhook", json=payload, timeout=15.0)
    resp.raise_for_status()
    data = resp.json()
    print(f"Webhook result for {webhook_url}: {data}")
    return 0 if data.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
