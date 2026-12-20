"""Unit tests for aiogram 3 check-in handlers without hitting Telegram API."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

from backend.bot.context import AppContext
from backend.bot.handlers.checkin import (
    cb_delete_checkin,
    cb_move_to_wishlist,
    handle_instant_checkin,
)
from backend.config import Settings


async def test_instant_location_handler_saves_and_moves_to_wishlist(
    services, test_settings: Settings
) -> None:
    ctx = AppContext(
        settings=test_settings,
        users=services["users"],
        checkins=services["checkins"],
        wishlist=services["wishlist"],
        privacy_zones=services["zones"],
        checkin_service=services["checkin_service"],
        wishlist_service=services["wishlist_service"],
        memories_service=services["memories"],
        poster_service=services["poster_service"],
    )

    sent_msg = SimpleNamespace(message_id=501)
    msg = SimpleNamespace(
        from_user=SimpleNamespace(id=555, username="walker", first_name="Макс"),
        venue=None,
        location=SimpleNamespace(latitude=55.7558, longitude=37.6173),
        answer=AsyncMock(return_value=sent_msg),
    )

    await handle_instant_checkin(msg, ctx)
    msg.answer.assert_awaited_once()
    reply_text = msg.answer.await_args.args[0]
    assert "Новая зона открыта" in reply_text

    saved = await services["checkins"].list_by_user(555)
    assert len(saved) == 1
    assert saved[0].bot_message_id == 501

    # Move to wishlist via inline callback
    call = SimpleNamespace(
        from_user=SimpleNamespace(id=555),
        data=f"mv_wish:{saved[0].id}",
        answer=AsyncMock(),
        message=SimpleNamespace(edit_text=AsyncMock()),
    )
    await cb_move_to_wishlist(call, ctx)
    assert await services["checkins"].list_by_user(555) == []
    planned = await services["wishlist"].list_by_user(555, status="planned")
    assert len(planned) == 1

    # Delete non-existent check-in handled gracefully
    del_call = SimpleNamespace(
        from_user=SimpleNamespace(id=555),
        data=f"del_chk:{saved[0].id}",
        answer=AsyncMock(),
        message=SimpleNamespace(edit_text=AsyncMock()),
    )
    await cb_delete_checkin(del_call, ctx)
    del_call.answer.assert_awaited_once()
