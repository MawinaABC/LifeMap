"""Tests for local Pillow poster & memory card rendering."""

from __future__ import annotations

import io
from datetime import UTC, datetime

from PIL import Image


async def test_poster_dimensions_and_privacy_masking(services) -> None:
    chk_svc = services["checkin_service"]
    zones_repo = services["zones"]
    poster_svc = services["poster_service"]

    await chk_svc.record_checkin(
        user_id=1,
        lat=55.7510,
        lon=37.6000,
        place_name="Дом",
        note="Приватная точка",
        now_utc=datetime(2026, 5, 10, 9, 0, tzinfo=UTC),
    )
    await chk_svc.record_checkin(
        user_id=1,
        lat=48.8566,
        lon=2.3522,
        place_name="Набережная Сены",
        note="Огни Парижа",
        now_utc=datetime(2026, 6, 10, 18, 0, tzinfo=UTC),
    )
    zones = [
        await zones_repo.create(user_id=1, label="Дом", lat=55.7510, lon=37.6000, radius_m=1000)
    ]
    checkins = await services["checkins"].list_by_user(1, ascending=True)

    stories_png = poster_svc.render_summary_poster(
        checkins=checkins,
        privacy_zones=zones,
        period_label="ИТОГИ 2026",
        fmt="stories",
        theme="dark",
        mask_private=True,
    )
    stories_img = Image.open(io.BytesIO(stories_png))
    assert stories_img.format == "PNG"
    assert stories_img.size == (1080, 1920)

    feed_png = poster_svc.render_summary_poster(
        checkins=checkins,
        privacy_zones=zones,
        period_label="ПОЕЗДКА",
        fmt="feed",
        theme="light",
        mask_private=True,
    )
    feed_img = Image.open(io.BytesIO(feed_png))
    assert feed_img.format == "PNG"
    assert feed_img.size == (1080, 1350)

    mem_png = poster_svc.render_memory_card(checkins[1], years_ago=1)
    mem_img = Image.open(io.BytesIO(mem_png))
    assert mem_img.format == "PNG"
    assert mem_img.size == (800, 450)
