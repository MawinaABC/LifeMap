"""Tests for FastAPI API, initData HMAC validation, user isolation, and signed photo URLs."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

from httpx import ASGITransport, AsyncClient

from backend.api.auth import validate_telegram_init_data
from backend.config import Settings
from backend.main import create_app
from backend.services.photo_proxy import sign_photo_url


def _make_init_data(
    bot_token: str, user_id: int, username: str = "tester", auth_date: int | None = None
) -> str:
    ts = int(time.time()) if auth_date is None else auth_date
    user_json = json.dumps({"id": user_id, "username": username, "first_name": "Тест"})
    payload = {"auth_date": str(ts), "user": user_json}
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(payload.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    sig = hmac.new(secret, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    payload["hash"] = sig
    return urlencode(payload)


def test_validate_init_data_checks_signature_and_expiry() -> None:
    token = "999:SECRET"
    valid = _make_init_data(token, 12345, "alice")
    user = validate_telegram_init_data(valid, token)
    assert user.telegram_id == 12345
    assert user.username == "alice"

    # Tampered hash must fail
    try:
        validate_telegram_init_data(valid[:-4] + "0000", token)
        raise AssertionError("Should have rejected tampered hash")
    except ValueError:
        pass

    # Expired auth_date must fail
    expired = _make_init_data(token, 12345, auth_date=int(time.time()) - 90_000)
    try:
        validate_telegram_init_data(expired, token)
        raise AssertionError("Should have rejected expired auth_date")
    except ValueError:
        pass


async def test_api_auth_isolation_poster_and_healthz(test_settings: Settings) -> None:
    # Configure cron_secret for cron endpoint tests
    test_settings.cron_secret = "cron_secret_xyz"
    app = create_app(settings=test_settings, start_background_tasks=False)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # Unauthenticated healthcheck
            hz = await client.get("/healthz")
            assert hz.status_code == 200
            assert hz.json()["geo_loaded"] is True
            assert hz.json()["db_backend"] == "sqlite"

            # Cron endpoint enforces CRON_SECRET bearer token
            cron_no_auth = await client.post("/api/v1/cron/memories")
            assert cron_no_auth.status_code == 401
            cron_bad_auth = await client.post(
                "/api/v1/cron/memories",
                headers={"Authorization": "Bearer wrong"},
            )
            assert cron_bad_auth.status_code == 401
            cron_ok = await client.post(
                "/api/v1/cron/memories",
                headers={"Authorization": "Bearer cron_secret_xyz"},
            )
            assert cron_ok.status_code == 200
            assert cron_ok.json()["ok"] is True

            # Setup-webhook endpoint enforces X-Webhook-Secret
            wh_bad = await client.post("/api/v1/admin/setup-webhook")
            assert wh_bad.status_code == 403

            # Missing initData -> 401
            unauth = await client.get("/api/v1/map/state")
            assert unauth.status_code == 401

            init_a = _make_init_data(test_settings.bot_token, 1001, "alice")
            init_b = _make_init_data(test_settings.bot_token, 2002, "bob")

            # Alice creates a check-in
            created = await client.post(
                "/api/v1/checkins",
                headers={"X-Telegram-Init-Data": init_a},
                json={"lat": 55.7558, "lon": 37.6173, "place_name": "Красная площадь"},
            )
            assert created.status_code == 201
            chk_id = created.json()["checkin"]["id"]

            # Bob cannot edit or delete Alice's check-in
            bob_patch = await client.patch(
                f"/api/v1/checkins/{chk_id}",
                headers={"X-Telegram-Init-Data": init_b},
                json={"note": "hacked"},
            )
            assert bob_patch.status_code == 404
            bob_del = await client.delete(
                f"/api/v1/checkins/{chk_id}",
                headers={"X-Telegram-Init-Data": init_b},
            )
            assert bob_del.status_code == 404

            # Alice fetches map state and poster
            st = await client.get("/api/v1/map/state", headers={"X-Telegram-Init-Data": init_a})
            assert st.status_code == 200
            assert st.json()["stats"]["countries_count"] == 1
            assert st.json()["stats"]["checkins_count"] == 1

            pst = await client.get(
                "/api/v1/poster?period=all&format=stories&mask_private=true",
                headers={"X-Telegram-Init-Data": init_a},
            )
            assert pst.status_code == 200
            assert pst.headers["content-type"] == "image/png"
            assert pst.content.startswith(b"\x89PNG")

            # Photo proxy rejects tampered signature
            bad_url = sign_photo_url(chk_id, 1001, "wrong-secret")
            bad_photo = await client.get(bad_url)
            assert bad_photo.status_code == 403


async def test_serverless_lazy_init_without_lifespan(test_settings: Settings) -> None:
    """Verify FastAPI app initializes lazily even when ASGI lifespan is skipped (Vercel mode)."""
    app = create_app(settings=test_settings, start_background_tasks=False)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        hz = await client.get("/healthz")
        assert hz.status_code == 200
        assert hz.json()["status"] == "ok"
        assert hz.json()["geo_loaded"] is True
    await app.state.bot.session.close()
    await app.state.db.close()


def test_vercel_entrypoint_imports() -> None:
    import api.index as vercel_entry

    assert vercel_entry.app is not None
