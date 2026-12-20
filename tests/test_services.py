"""Tests for check-in flow, follow-ups, wishlist random-nearby, and Feb 29 memories."""

from __future__ import annotations

import random
from datetime import UTC, date, datetime, timedelta


async def test_checkin_unlock_flags_and_followup(services) -> None:
    svc = services["checkin_service"]
    chk_repo = services["checkins"]
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)

    # First check-in in Moscow
    r1 = await svc.record_checkin(user_id=1, lat=55.7558, lon=37.6173, now_utc=now)
    assert r1.is_new_country is True
    assert r1.is_new_region is True
    assert r1.is_new_city is True
    assert r1.is_new_cell is True
    assert "Новая зона открыта" in r1.summary_text
    assert "Россия" in r1.summary_text

    # Attach photo + note within 10-minute window
    updated = await svc.attach_followup(
        user_id=1,
        note="Крутой кофе",
        photo_file_id="tg_file_123",
        now_utc=now + timedelta(minutes=3),
    )
    assert updated is not None
    assert updated.note == "Крутой кофе"
    assert updated.photo_file_id == "tg_file_123"

    # Second check-in in same cell -> nothing new
    r2 = await svc.record_checkin(
        user_id=1,
        lat=55.7559,
        lon=37.6174,
        now_utc=now + timedelta(minutes=15),
    )
    assert r2.is_new_country is False
    assert r2.is_new_cell is False

    # Follow-up by reply_to_bot_msg_id works even outside the 10-min window
    await chk_repo.set_bot_message_id(1, r1.checkin.id, 777)
    replied = await svc.attach_followup(
        user_id=1,
        note="Дописал спустя месяц",
        reply_to_bot_msg_id=777,
        now_utc=now + timedelta(days=30),
    )
    assert replied is not None
    assert replied.id == r1.checkin.id
    assert replied.note == "Дописал спустя месяц"


async def test_wishlist_random_nearby_and_promote(services) -> None:
    ws = services["wishlist_service"]
    users = services["users"]
    await users.upsert_user(42)

    near1 = await ws.add_item(user_id=42, lat=55.7600, lon=37.6200, title="Ближнее кафе 1")
    near2 = await ws.add_item(user_id=42, lat=55.7620, lon=37.6250, title="Ближнее кафе 2")
    await ws.add_item(user_id=42, lat=48.8566, lon=2.3522, title="Далёкий Париж")

    pick1 = await ws.pick_random_nearby(
        user_id=42,
        lat=55.7558,
        lon=37.6173,
        radius_km=3.0,
        rng=random.Random(1),
    )
    assert pick1 is not None
    assert pick1.total_candidates == 2
    assert pick1.item.id in {near1.id, near2.id}

    # Anti-repeat picks the other candidate
    pick2 = await ws.pick_random_nearby(
        user_id=42,
        lat=55.7558,
        lon=37.6173,
        radius_km=3.0,
        exclude_id=pick1.item.id,
        rng=random.Random(1),
    )
    assert pick2 is not None
    assert pick2.item.id != pick1.item.id

    # Promote to check-in marks wishlist item visited
    res = await ws.promote_to_checkin(user_id=42, wishlist_id=pick1.item.id)
    assert res is not None
    remaining = await services["wishlist"].list_by_user(42, status="planned")
    assert all(w.id != pick1.item.id for w in remaining)


async def test_memories_on_this_day_and_leap_day(services) -> None:
    svc = services["checkin_service"]
    mem = services["memories"]

    # Record a check-in on 2024-02-29 (leap day)
    await svc.record_checkin(
        user_id=7,
        lat=48.8566,
        lon=2.3522,
        note="Високосный Париж",
        now_utc=datetime(2024, 2, 29, 10, 0, tzinfo=UTC),
    )

    # On 2025-02-28 (non-leap year), leap-day memory MUST surface
    items = await mem.get_on_this_day(7, date(2025, 2, 28))
    assert len(items) == 1
    assert items[0].years_ago == 1
    assert items[0].checkin.note == "Високосный Париж"
