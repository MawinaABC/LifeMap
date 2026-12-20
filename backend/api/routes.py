"""REST API endpoints for the LifeMap Telegram Mini App + Railway healthcheck."""

from __future__ import annotations

import asyncio
import hmac
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status

from backend.api.auth import TelegramAuthUser, get_current_user
from backend.api.schemas import (
    CheckinDTO,
    CreateCheckinRequest,
    CreateCheckinResponse,
    CreatePrivacyZoneRequest,
    CreateWishlistRequest,
    DistrictStatsDTO,
    ExtremePointDTO,
    MapStateDTO,
    MemoryDTO,
    NearbyPickDTO,
    PrivacyZoneDTO,
    StatsDTO,
    TopPlaceDTO,
    UpdateCheckinRequest,
    UpdateReminderSettingsRequest,
    UserProfileDTO,
    WishlistDTO,
)
from backend.db.repositories import CheckinRow, PrivacyZoneRow, WishlistRow
from backend.geo.grid import build_grid_fog_geojson, cells_to_geojson
from backend.geo.metrics import AtlasMetrics, compute_atlas_metrics
from backend.services.memories_service import user_local_datetime
from backend.services.photo_proxy import fetch_photo_bytes, sign_photo_url, verify_photo_signature

router = APIRouter()


def _checkin_to_dto(row: CheckinRow, request: Request) -> CheckinDTO:
    settings = request.app.state.settings
    has_photo = bool(row.photo_file_id)
    photo_url = (
        sign_photo_url(
            row.id,
            row.user_id,
            settings.photo_signing_secret,
            ttl_sec=settings.photo_url_ttl_sec,
        )
        if has_photo
        else None
    )
    return CheckinDTO(
        id=row.id,
        lat=row.lat,
        lon=row.lon,
        place_name=row.place_name,
        note=row.note,
        has_photo=has_photo,
        photo_url=photo_url,
        country_code=row.country_code,
        country_name=row.country_name,
        region_code=row.region_code,
        region_name=row.region_name,
        city_name=row.city_name,
        grid_cell_id=row.grid_cell_id,
        created_at=row.created_at,
        local_date=row.local_date,
    )


def _wishlist_to_dto(row: WishlistRow) -> WishlistDTO:
    return WishlistDTO(
        id=row.id,
        lat=row.lat,
        lon=row.lon,
        title=row.title,
        note=row.note,
        country_code=row.country_code,
        city_name=row.city_name,
        status=row.status,
        created_at=row.created_at,
    )


def _zone_to_dto(row: PrivacyZoneRow) -> PrivacyZoneDTO:
    return PrivacyZoneDTO(
        id=row.id,
        label=row.label,
        lat=row.lat,
        lon=row.lon,
        radius_m=row.radius_m,
    )


def _metrics_to_dto(metrics: AtlasMetrics) -> StatsDTO:
    return StatsDTO(
        countries_count=metrics.countries_count,
        regions_count=metrics.regions_count,
        cities_count=metrics.cities_count,
        checkins_count=metrics.checkins_count,
        grid_cells_count=metrics.grid_cells_count,
        total_route_km=metrics.total_route_km,
        northernmost=(
            ExtremePointDTO(
                checkin_id=metrics.northernmost.checkin_id,
                label=metrics.northernmost.label,
                lat=metrics.northernmost.lat,
                lon=metrics.northernmost.lon,
                local_date=metrics.northernmost.local_date,
            )
            if metrics.northernmost
            else None
        ),
        southernmost=(
            ExtremePointDTO(
                checkin_id=metrics.southernmost.checkin_id,
                label=metrics.southernmost.label,
                lat=metrics.southernmost.lat,
                lon=metrics.southernmost.lon,
                local_date=metrics.southernmost.local_date,
            )
            if metrics.southernmost
            else None
        ),
        top_places=[TopPlaceDTO(label=lbl, count=cnt) for lbl, cnt in metrics.top_places],
        district=(
            DistrictStatsDTO(
                anchor_lat=metrics.district.anchor_lat,
                anchor_lon=metrics.district.anchor_lon,
                radius_m=metrics.district.radius_m,
                unlocked_in_district=metrics.district.unlocked_in_district,
                total_in_district=metrics.district.total_in_district,
                percent=metrics.district.percent,
            )
            if metrics.district
            else None
        ),
    )


@router.get("/healthz")
async def healthz(request: Request) -> dict[str, object]:
    db_ok = await request.app.state.db.ping()
    geo_ok = request.app.state.geo_index.is_loaded
    settings = request.app.state.settings
    return {
        "status": "ok" if (db_ok and geo_ok) else "degraded",
        "db_ok": db_ok,
        "db_backend": request.app.state.db.backend_name,
        "geo_loaded": geo_ok,
        "bot_mode": settings.resolved_bot_mode,
        "webapp_url": settings.effective_webapp_url,
        "dev_mode": settings.dev_mode,
    }


def _verify_cron_bearer(authorization: str | None, cron_secret: str) -> bool:
    if not cron_secret or not authorization:
        return False
    prefix = "Bearer "
    if not authorization.startswith(prefix):
        return False
    token = authorization[len(prefix) :].strip()
    return hmac.compare_digest(token, cron_secret)


@router.post("/api/v1/cron/memories")
@router.get("/api/v1/cron/memories")
async def cron_memories_tick(
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict[str, object]:
    state = request.app.state
    if not _verify_cron_bearer(authorization, state.settings.cron_secret):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized cron")
    sent = await state.memories_service.run_daily_memories_tick(
        bot=state.bot,
        poster_service=state.poster_service,
    )
    return {"ok": True, "sent": sent}


@router.post("/api/v1/admin/setup-webhook")
async def setup_telegram_webhook(
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
) -> dict[str, object]:
    state = request.app.state
    cfg = state.settings
    if not cfg.webhook_secret or not x_webhook_secret or not hmac.compare_digest(
        x_webhook_secret, cfg.webhook_secret
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid webhook secret")
    if state.bot is None:
        raise HTTPException(status_code=503, detail="Bot token is not configured")
    if not cfg.has_https_webapp_url:
        raise HTTPException(status_code=400, detail="HTTPS WEBAPP_URL is not configured")
    webhook_url = f"{cfg.effective_webapp_url}/webhook/telegram"
    await state.bot.set_webhook(
        url=webhook_url,
        secret_token=cfg.webhook_secret,
        drop_pending_updates=False,
    )
    return {"ok": True, "webhook_url": webhook_url}


@router.get("/api/v1/map/state", response_model=MapStateDTO)
async def get_map_state(
    request: Request,
    year: str = Query(default="all"),
    auth_user: TelegramAuthUser = Depends(get_current_user),
) -> MapStateDTO:
    state = request.app.state
    user = await state.users.upsert_user(
        auth_user.telegram_id,
        username=auth_user.username,
        first_name=auth_user.first_name,
    )

    year_filter: int | None = None
    selected_year = "all"
    if year != "all":
        try:
            year_filter = int(year)
            selected_year = str(year_filter)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid year parameter") from exc

    checkins = await state.checkins.list_by_user(
        user.telegram_id, year=year_filter, ascending=False
    )
    available_years = await state.checkins.list_years(user.telegram_id)
    zones = await state.privacy_zones.list_by_user(user.telegram_id)
    wishlist_rows = await state.wishlist.list_by_user(user.telegram_id, status="planned")

    metrics = compute_atlas_metrics(checkins, zones)
    country_codes = {c.country_code for c in checkins if c.country_code}
    region_codes = {c.region_code for c in checkins if c.region_code}
    cell_ids = {c.grid_cell_id for c in checkins if c.grid_cell_id}

    geo_index = state.geo_index
    country_geoms = geo_index.get_country_display_geoms(country_codes)
    region_geoms = geo_index.get_region_display_geoms(region_codes)
    unlocked_countries_geojson = geo_index.geoms_to_geojson(country_geoms, prop_name="country_code")
    unlocked_regions_geojson = geo_index.geoms_to_geojson(region_geoms, prop_name="region_code")
    unlocked_grid_geojson = cells_to_geojson(cell_ids)

    fog_countries_geojson = await asyncio.to_thread(
        geo_index.build_fog_geojson,
        [geom for _, geom in country_geoms.values()],
    )
    fog_grid_geojson = await asyncio.to_thread(build_grid_fog_geojson, cell_ids)

    local_dt = user_local_datetime(user.timezone_offset_min, datetime.now(UTC))
    memories_today = await state.memories_service.get_on_this_day(user.telegram_id, local_dt.date())

    return MapStateDTO(
        user=UserProfileDTO(
            telegram_id=user.telegram_id,
            username=user.username,
            first_name=user.first_name,
            timezone_offset_min=user.timezone_offset_min,
            reminder_hour=user.reminder_hour,
            reminders_enabled=user.reminders_enabled,
            dev_mode=state.settings.dev_mode,
        ),
        selected_year=selected_year,
        available_years=available_years,
        stats=_metrics_to_dto(metrics),
        unlocked_countries_geojson=unlocked_countries_geojson,
        unlocked_regions_geojson=unlocked_regions_geojson,
        unlocked_grid_geojson=unlocked_grid_geojson,
        fog_countries_geojson=fog_countries_geojson,
        fog_grid_geojson=fog_grid_geojson,
        checkins=[_checkin_to_dto(c, request) for c in checkins],
        wishlist=[_wishlist_to_dto(w) for w in wishlist_rows],
        privacy_zones=[_zone_to_dto(z) for z in zones],
        memories_today=[
            MemoryDTO(
                checkin=_checkin_to_dto(m.checkin, request),
                years_ago=m.years_ago,
                label_ru=m.label_ru,
            )
            for m in memories_today
        ],
    )


@router.post(
    "/api/v1/checkins", response_model=CreateCheckinResponse, status_code=status.HTTP_201_CREATED
)
async def create_checkin(
    body: CreateCheckinRequest,
    request: Request,
    auth_user: TelegramAuthUser = Depends(get_current_user),
) -> CreateCheckinResponse:
    result = await request.app.state.checkin_service.record_checkin(
        user_id=auth_user.telegram_id,
        lat=body.lat,
        lon=body.lon,
        username=auth_user.username,
        first_name=auth_user.first_name,
        place_name=body.place_name,
        note=body.note,
    )
    return CreateCheckinResponse(
        checkin=_checkin_to_dto(result.checkin, request),
        is_new_country=result.is_new_country,
        is_new_region=result.is_new_region,
        is_new_city=result.is_new_city,
        is_new_cell=result.is_new_cell,
        summary_text=result.summary_text,
    )


@router.patch("/api/v1/checkins/{checkin_id}", response_model=CheckinDTO)
async def update_checkin(
    checkin_id: int,
    body: UpdateCheckinRequest,
    request: Request,
    auth_user: TelegramAuthUser = Depends(get_current_user),
) -> CheckinDTO:
    existing = await request.app.state.checkins.get_by_id(auth_user.telegram_id, checkin_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Check-in not found")
    updated = await request.app.state.checkins.update_details(
        auth_user.telegram_id,
        checkin_id,
        place_name=body.place_name,
        note=body.note,
        clear_note=(body.note == ""),
    )
    assert updated is not None
    return _checkin_to_dto(updated, request)


@router.delete("/api/v1/checkins/{checkin_id}")
async def delete_checkin(
    checkin_id: int,
    request: Request,
    auth_user: TelegramAuthUser = Depends(get_current_user),
) -> dict[str, bool]:
    deleted = await request.app.state.checkins.delete(auth_user.telegram_id, checkin_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Check-in not found")
    return {"deleted": True}


@router.post("/api/v1/wishlist", response_model=WishlistDTO, status_code=status.HTTP_201_CREATED)
async def create_wishlist_item(
    body: CreateWishlistRequest,
    request: Request,
    auth_user: TelegramAuthUser = Depends(get_current_user),
) -> WishlistDTO:
    await request.app.state.users.upsert_user(
        auth_user.telegram_id,
        username=auth_user.username,
        first_name=auth_user.first_name,
    )
    item = await request.app.state.wishlist_service.add_item(
        user_id=auth_user.telegram_id,
        lat=body.lat,
        lon=body.lon,
        title=body.title,
        note=body.note,
    )
    return _wishlist_to_dto(item)


@router.delete("/api/v1/wishlist/{wishlist_id}")
async def delete_wishlist_item(
    wishlist_id: int,
    request: Request,
    auth_user: TelegramAuthUser = Depends(get_current_user),
) -> dict[str, bool]:
    deleted = await request.app.state.wishlist.delete(auth_user.telegram_id, wishlist_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Wishlist item not found")
    return {"deleted": True}


@router.post("/api/v1/wishlist/{wishlist_id}/visit", response_model=CreateCheckinResponse)
async def visit_wishlist_item(
    wishlist_id: int,
    request: Request,
    auth_user: TelegramAuthUser = Depends(get_current_user),
) -> CreateCheckinResponse:
    result = await request.app.state.wishlist_service.promote_to_checkin(
        user_id=auth_user.telegram_id,
        wishlist_id=wishlist_id,
        username=auth_user.username,
        first_name=auth_user.first_name,
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Wishlist item not found")
    return CreateCheckinResponse(
        checkin=_checkin_to_dto(result.checkin, request),
        is_new_country=result.is_new_country,
        is_new_region=result.is_new_region,
        is_new_city=result.is_new_city,
        is_new_cell=result.is_new_cell,
        summary_text=result.summary_text,
    )


@router.get("/api/v1/wishlist/random", response_model=NearbyPickDTO)
async def random_nearby_wishlist(
    request: Request,
    lat: float = Query(ge=-90, le=90),
    lon: float = Query(ge=-180, le=180),
    radius_km: float = Query(default=3.0, ge=0, le=20000),
    exclude_id: int | None = Query(default=None),
    auth_user: TelegramAuthUser = Depends(get_current_user),
) -> NearbyPickDTO:
    pick = await request.app.state.wishlist_service.pick_random_nearby(
        user_id=auth_user.telegram_id,
        lat=lat,
        lon=lon,
        radius_km=(None if radius_km <= 0 else radius_km),
        exclude_id=exclude_id,
    )
    if pick is None:
        raise HTTPException(status_code=404, detail="No wishlist spots found in this radius")
    return NearbyPickDTO(
        item=_wishlist_to_dto(pick.item),
        distance_km=pick.distance_km,
        distance_label=pick.distance_label,
        bearing_arrow=pick.bearing_arrow,
        bearing_label=pick.bearing_label,
        total_candidates=pick.total_candidates,
    )


@router.post(
    "/api/v1/privacy-zones", response_model=PrivacyZoneDTO, status_code=status.HTTP_201_CREATED
)
async def create_privacy_zone(
    body: CreatePrivacyZoneRequest,
    request: Request,
    auth_user: TelegramAuthUser = Depends(get_current_user),
) -> PrivacyZoneDTO:
    await request.app.state.users.upsert_user(
        auth_user.telegram_id,
        username=auth_user.username,
        first_name=auth_user.first_name,
    )
    zone = await request.app.state.privacy_zones.create(
        user_id=auth_user.telegram_id,
        label=body.label,
        lat=body.lat,
        lon=body.lon,
        radius_m=body.radius_m,
    )
    return _zone_to_dto(zone)


@router.delete("/api/v1/privacy-zones/{zone_id}")
async def delete_privacy_zone(
    zone_id: int,
    request: Request,
    auth_user: TelegramAuthUser = Depends(get_current_user),
) -> dict[str, bool]:
    deleted = await request.app.state.privacy_zones.delete(auth_user.telegram_id, zone_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Privacy zone not found")
    return {"deleted": True}


@router.patch("/api/v1/settings/reminders", response_model=UserProfileDTO)
async def update_reminders(
    body: UpdateReminderSettingsRequest,
    request: Request,
    auth_user: TelegramAuthUser = Depends(get_current_user),
) -> UserProfileDTO:
    await request.app.state.users.upsert_user(auth_user.telegram_id)
    updated = await request.app.state.users.update_reminder_settings(
        auth_user.telegram_id,
        reminders_enabled=body.reminders_enabled,
        reminder_hour=body.reminder_hour,
        timezone_offset_min=body.timezone_offset_min,
    )
    assert updated is not None
    return UserProfileDTO(
        telegram_id=updated.telegram_id,
        username=updated.username,
        first_name=updated.first_name,
        timezone_offset_min=updated.timezone_offset_min,
        reminder_hour=updated.reminder_hour,
        reminders_enabled=updated.reminders_enabled,
        dev_mode=request.app.state.settings.dev_mode,
    )


@router.get("/api/v1/poster")
async def get_poster(
    request: Request,
    period: str = Query(default="year"),
    format: Literal["stories", "feed"] = Query(default="stories"),
    theme: Literal["dark", "light"] = Query(default="dark"),
    mask_private: bool = Query(default=True),
    auth_user: TelegramAuthUser = Depends(get_current_user),
) -> Response:
    state = request.app.state
    user = await state.users.upsert_user(auth_user.telegram_id)
    local_dt = user_local_datetime(user.timezone_offset_min, datetime.now(UTC))

    if period == "month":
        since = f"{local_dt.year:04d}-{local_dt.month:02d}-01"
        checkins = await state.checkins.list_by_user(
            user.telegram_id, since_date=since, ascending=True
        )
        label = f"{local_dt.month:02d}.{local_dt.year}"
    elif period == "year":
        checkins = await state.checkins.list_by_user(
            user.telegram_id, year=local_dt.year, ascending=True
        )
        label = f"ИТОГИ {local_dt.year}"
    elif period == "all":
        checkins = await state.checkins.list_by_user(user.telegram_id, ascending=True)
        label = "АТЛАС ЖИЗНИ"
    elif period.isdigit() and len(period) == 4:
        checkins = await state.checkins.list_by_user(
            user.telegram_id, year=int(period), ascending=True
        )
        label = f"ИТОГИ {period}"
    else:
        raise HTTPException(status_code=400, detail="Invalid period")

    zones = await state.privacy_zones.list_by_user(user.telegram_id)
    png_bytes = await asyncio.to_thread(
        state.poster_service.render_summary_poster,
        checkins=checkins,
        privacy_zones=zones,
        period_label=label,
        fmt=format,
        theme=theme,
        mask_private=mask_private,
    )
    filename = f"lifemap-{period}-{format}.png"
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "Content-Disposition": f'inline; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/api/v1/photos/{checkin_id}")
async def get_photo_proxy(
    checkin_id: int,
    request: Request,
    u: int = Query(...),
    exp: int = Query(...),
    sig: str = Query(...),
) -> Response:
    state = request.app.state
    if not verify_photo_signature(checkin_id, u, exp, sig, state.settings.photo_signing_secret):
        raise HTTPException(status_code=403, detail="Invalid or expired photo URL")

    chk = await state.checkins.get_by_id(u, checkin_id)
    if chk is None or not chk.photo_file_id:
        raise HTTPException(status_code=404, detail="Photo not found")

    try:
        data, media_type = await fetch_photo_bytes(
            bot=state.bot,
            file_id=chk.photo_file_id,
            cache=state.photo_cache,
            dev_mode=state.settings.dev_mode,
            fonts_dir=getattr(state, "fonts_dir", str(state.settings.fonts_dir)),
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Photo fetch failed: {exc}") from exc

    return Response(
        content=data,
        media_type=media_type,
        headers={"Cache-Control": "private, max-age=1800"},
    )


def register_dev_routes(app_router: APIRouter) -> None:
    """Register demo seeding endpoint strictly when DEV_MODE=true."""

    @app_router.post("/api/v1/dev/seed")
    async def dev_seed_demo_data(
        request: Request,
        auth_user: TelegramAuthUser = Depends(get_current_user),
    ) -> dict[str, object]:
        state = request.app.state
        await state.users.upsert_user(
            auth_user.telegram_id,
            username=auth_user.username,
            first_name=auth_user.first_name,
        )
        existing = await state.checkins.list_by_user(auth_user.telegram_id)
        if existing:
            return {"seeded": False, "existing_checkins": len(existing)}

        now = datetime.now(UTC)
        one_year_ago = now - timedelta(days=365)

        demo_points: list[tuple[float, float, str | None, str | None, str | None, datetime]] = [
            # Last year memory (exactly today - 1 year)
            (
                55.7540,
                37.6030,
                "Патриаршие пруды",
                "Самый странный закат за всю осень",
                "dev_sample:sunset",
                one_year_ago,
            ),
            # Current year Moscow neighborhood 500m squares
            (
                55.7558,
                37.6173,
                "Красная площадь",
                "Утренняя прогулка по центру",
                None,
                now - timedelta(days=120),
            ),
            (
                55.7517,
                37.6285,
                "Парк Зарядье",
                "Парящий мост на рассвете",
                None,
                now - timedelta(days=118),
            ),
            (55.7602, 37.6186, "Большой театр", None, None, now - timedelta(days=112)),
            (
                55.7652,
                37.6052,
                "Бульварное кольцо",
                "Хороший фильтр-кофе на скамейке",
                None,
                now - timedelta(days=108),
            ),
            (55.7484, 37.6054, "Кропоткинская", None, None, now - timedelta(days=105)),
            (55.7440, 37.6140, "Якиманка", "Тёплый вечер у реки", None, now - timedelta(days=98)),
            (
                55.7510,
                37.6000,
                "Переулок рядом с домом",
                "Вечерняя пробежка",
                None,
                now - timedelta(days=95),
            ),
            (55.7495, 37.6215, "Пятницкая улица", None, None, now - timedelta(days=90)),
            # Trips across Russia & abroad
            (
                59.9343,
                30.3351,
                "Невский проспект",
                "Белые ночи и развод мостов",
                None,
                now - timedelta(days=82),
            ),
            (
                55.7961,
                49.1064,
                "Казанский кремль",
                "Чак-чак и вид на Волгу",
                None,
                now - timedelta(days=70),
            ),
            (
                41.7151,
                44.8271,
                "Старый Тбилиси",
                "Хинкали и серные бани",
                None,
                now - timedelta(days=56),
            ),
            (
                43.2389,
                76.8897,
                "Кок-Тобе",
                "Вид на заснеженные горы",
                "dev_sample:almaty",
                now - timedelta(days=44),
            ),
            (
                41.0082,
                28.9784,
                "Галатская башня",
                "Чай на пароме через Босфор",
                None,
                now - timedelta(days=30),
            ),
            (
                48.8566,
                2.3522,
                "Набережная Сены",
                "Вечерние огни Парижа",
                "dev_sample:paris",
                now - timedelta(days=18),
            ),
            (
                59.9139,
                10.7522,
                "Опера Осло",
                "Холодный ветер со стороны фьорда",
                None,
                now - timedelta(days=8),
            ),
            (35.6762, 139.6503, "Сибуя", "Самый шумный перекрёсток", None, now - timedelta(days=2)),
        ]

        for lat, lon, place, note, photo_id, dt in demo_points:
            await state.checkin_service.record_checkin(
                user_id=auth_user.telegram_id,
                lat=lat,
                lon=lon,
                place_name=place,
                note=note,
                photo_file_id=photo_id,
                now_utc=dt,
            )

        # Wishlist items around Moscow (for instant 'Random nearby' testing)
        demo_wishlist = [
            (55.7645, 37.6382, "Смотровая на Чистых", "Заглянуть на закат"),
            (55.7412, 37.6208, "Кофейня в Замоскворечье", "Сырный раф и тихий дворик"),
            (55.7589, 37.6335, "Винный бар на Покровке", "Советовали друзья"),
            (55.7365, 37.6012, "Парк Горького — пирс", "Взять термос и погулять"),
            (55.7715, 37.6210, "Секретный книжный", "Поискать альбомы по архитектуре"),
        ]
        for lat, lon, title, note in demo_wishlist:
            await state.wishlist_service.add_item(
                user_id=auth_user.telegram_id,
                lat=lat,
                lon=lon,
                title=title,
                note=note,
            )

        # Privacy zone: Home around (55.7510, 37.6000) radius 900m
        await state.privacy_zones.create(
            user_id=auth_user.telegram_id,
            label="Дом",
            lat=55.7510,
            lon=37.6000,
            radius_m=900,
        )

        return {"seeded": True, "checkins": len(demo_points), "wishlist": len(demo_wishlist)}
