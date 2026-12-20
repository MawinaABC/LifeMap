"""Single-origin FastAPI application serving REST API, Telegram Bot, and Mini App SPA.

Supports both long-running local/VPS/Docker mode (with SQLite + polling) and
serverless deployment on Vercel Hobby + Turso (with webhook + Vercel Schedules).
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from aiogram.types import Update
from fastapi import APIRouter, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.api.routes import register_dev_routes
from backend.api.routes import router as api_router
from backend.bot.context import AppContext
from backend.bot.loader import build_bot, build_dispatcher
from backend.config import Settings, get_settings
from backend.db.database import Database
from backend.db.repositories import (
    CheckinRepository,
    PrivacyZoneRepository,
    UserRepository,
    WishlistRepository,
)
from backend.geo.assets_loader import ensure_runtime_assets
from backend.geo.natural_earth import NaturalEarthIndex
from backend.services.checkin_service import CheckinService
from backend.services.memories_service import MemoriesService
from backend.services.photo_proxy import PhotoCache
from backend.services.poster_service import PosterService
from backend.services.wishlist_service import WishlistService

log = logging.getLogger(__name__)

_CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self' https://telegram.org; "
    "connect-src 'self' https://tiles.openfreemap.org; "
    "img-src 'self' data: blob: https://tiles.openfreemap.org; "
    "style-src 'self' 'unsafe-inline'; "
    "font-src 'self' data: https://tiles.openfreemap.org; "
    "worker-src 'self' blob:; "
    "child-src 'self' blob:; "
    "frame-ancestors 'self' https://web.telegram.org https://webk.telegram.org https://webz.telegram.org;"
)


async def _memories_loop(app: FastAPI) -> None:
    interval = app.state.settings.memories_tick_sec
    while True:
        try:
            await asyncio.sleep(interval)
            sent = await app.state.memories_service.run_daily_memories_tick(
                bot=app.state.bot,
                poster_service=app.state.poster_service,
            )
            if sent:
                log.info("Sent %d 'On this day' memory reminders", sent)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("Memories scheduler tick failed: %s", exc)


def create_app(
    *,
    settings: Settings | None = None,
    geo_index: NaturalEarthIndex | None = None,
    db: Database | None = None,
    bot: Any | None = None,
    start_background_tasks: bool = True,
) -> FastAPI:
    cfg = settings or get_settings()
    logging.basicConfig(
        level=getattr(logging, cfg.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )

    init_lock = asyncio.Lock()

    async def ensure_initialized(app: FastAPI) -> None:
        """Idempotent startup so serverless adapters without ASGI lifespan still initialize."""
        if getattr(app.state, "_initialized", False):
            return
        async with init_lock:
            if getattr(app.state, "_initialized", False):
                return
            database = db or Database(
                cfg.db_path,
                turso_url=cfg.turso_database_url,
                turso_auth_token=cfg.turso_auth_token,
            )
            await database.connect()

            if geo_index is None:
                resolved_geo_dir, resolved_fonts_dir = await ensure_runtime_assets(
                    cfg.geo_data_dir,
                    cfg.fonts_dir,
                )
                index = NaturalEarthIndex(resolved_geo_dir)
            else:
                index = geo_index
                resolved_fonts_dir = cfg.fonts_dir
            users_repo = UserRepository(database)
            checkins_repo = CheckinRepository(database)
            wishlist_repo = WishlistRepository(database)
            zones_repo = PrivacyZoneRepository(database)

            memories_svc = MemoriesService(checkins_repo, users_repo)
            checkin_svc = CheckinService(
                users=users_repo,
                checkins=checkins_repo,
                wishlist=wishlist_repo,
                privacy_zones=zones_repo,
                geo_index=index,
                memories=memories_svc,
            )
            wishlist_svc = WishlistService(
                wishlist=wishlist_repo,
                geo_index=index,
                checkin_service=checkin_svc,
            )
            poster_svc = PosterService(index, fonts_dir=str(resolved_fonts_dir))
            photo_cache = PhotoCache(
                max_mb=cfg.photo_cache_max_mb,
                ttl_sec=cfg.photo_url_ttl_sec,
            )

            active_bot = bot
            dp = None
            own_bot_session = False
            if active_bot is None and cfg.resolved_bot_mode != "disabled":
                active_bot = build_bot(cfg.bot_token)
                own_bot_session = True

            if active_bot is not None:
                ctx = AppContext(
                    settings=cfg,
                    users=users_repo,
                    checkins=checkins_repo,
                    wishlist=wishlist_repo,
                    privacy_zones=zones_repo,
                    checkin_service=checkin_svc,
                    wishlist_service=wishlist_svc,
                    memories_service=memories_svc,
                    poster_service=poster_svc,
                )
                dp = build_dispatcher(ctx, db=database)

            app.state.settings = cfg
            app.state.db = database
            app.state.geo_index = index
            app.state.users = users_repo
            app.state.checkins = checkins_repo
            app.state.wishlist = wishlist_repo
            app.state.privacy_zones = zones_repo
            app.state.memories_service = memories_svc
            app.state.checkin_service = checkin_svc
            app.state.wishlist_service = wishlist_svc
            app.state.poster_service = poster_svc
            app.state.fonts_dir = str(resolved_fonts_dir)
            app.state.photo_cache = photo_cache
            app.state.bot = active_bot
            app.state.dp = dp
            app.state._own_bot_session = own_bot_session
            app.state._initialized = True
            log.info(
                "LifeMap initialized (db_backend=%s, bot_mode=%s, geo_loaded=%s)",
                database.backend_name,
                cfg.resolved_bot_mode,
                index.is_loaded,
            )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await ensure_initialized(app)
        active_bot = app.state.bot
        dp = app.state.dp
        polling_task: asyncio.Task | None = None
        memories_task: asyncio.Task | None = None

        if start_background_tasks and active_bot is not None and dp is not None:
            memories_task = asyncio.create_task(_memories_loop(app), name="lifemap-memories")
            if cfg.resolved_bot_mode == "webhook" and cfg.has_https_webapp_url:
                webhook_url = f"{cfg.effective_webapp_url}/webhook/telegram"
                log.info("Registering Telegram webhook at %s", webhook_url)
                await active_bot.set_webhook(
                    url=webhook_url,
                    secret_token=cfg.webhook_secret or None,
                    drop_pending_updates=False,
                )
            elif cfg.resolved_bot_mode == "polling":
                log.info("Starting Telegram bot long polling")
                polling_task = asyncio.create_task(
                    dp.start_polling(active_bot, handle_signals=False),
                    name="lifemap-bot-polling",
                )
        elif start_background_tasks and active_bot is None:
            log.info("Running without BOT_TOKEN (DEV_MODE=%s)", cfg.dev_mode)

        try:
            yield
        finally:
            if polling_task is not None:
                polling_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await polling_task
            if memories_task is not None:
                memories_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await memories_task
            if getattr(app.state, "_own_bot_session", False) and app.state.bot is not None:
                with contextlib.suppress(Exception):
                    await app.state.bot.session.close()
            if getattr(app.state, "db", None) is not None:
                await app.state.db.close()
            app.state._initialized = False

    app = FastAPI(title="LifeMap API", version="0.1.0", lifespan=lifespan)
    app.state.settings = cfg
    app.state._initialized = False

    @app.middleware("http")
    async def security_and_init_middleware(request: Request, call_next):
        if not getattr(request.app.state, "_initialized", False):
            await ensure_initialized(request.app)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Content-Security-Policy", _CSP_POLICY)
        return response

    app.include_router(api_router)
    if cfg.dev_mode:
        dev_router = APIRouter()
        register_dev_routes(dev_router)
        app.include_router(dev_router)

    @app.post("/webhook/telegram")
    async def telegram_webhook(
        request: Request,
        x_telegram_bot_api_secret_token: str | None = Header(default=None),
    ) -> dict[str, bool]:
        if cfg.webhook_secret:
            if not x_telegram_bot_api_secret_token or not hmac.compare_digest(
                x_telegram_bot_api_secret_token, cfg.webhook_secret
            ):
                raise HTTPException(status_code=403, detail="Invalid webhook secret")
        active_bot = request.app.state.bot
        dp = request.app.state.dp
        if active_bot is None or dp is None:
            raise HTTPException(status_code=503, detail="Bot is not initialized")
        payload = await request.json()
        update = Update.model_validate(payload, context={"bot": active_bot})
        await dp.feed_update(active_bot, update)
        return {"ok": True}

    # Single-origin static SPA hosting (used in local/VPS mode; on Vercel CDN serves webapp/dist)
    dist_dir = Path(cfg.webapp_dist_dir)
    assets_dir = dist_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="webapp-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        if full_path.startswith(("api/", "webhook/", "healthz")):
            raise HTTPException(status_code=404, detail="Not found")
        index_file = dist_dir / "index.html"
        if not index_file.is_file():
            return JSONResponse(
                {
                    "service": "LifeMap",
                    "status": "api_ready_frontend_not_built",
                    "hint": (
                        "Run pnpm --dir webapp build to serve the Telegram Mini App on this origin."
                    ),
                }
            )
        if full_path:
            candidate = (dist_dir / full_path).resolve()
            if candidate.is_file() and candidate.is_relative_to(dist_dir.resolve()):
                return FileResponse(str(candidate))
        return FileResponse(str(index_file))

    return app


app = create_app()
