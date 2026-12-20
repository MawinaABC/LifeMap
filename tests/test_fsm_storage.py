"""Tests for persistent SQL FSM storage (serverless-safe aiogram state)."""

from __future__ import annotations

from aiogram.fsm.storage.base import StorageKey

from backend.bot.fsm_storage import SqlFSMStorage
from backend.bot.states import PrivacyStates
from backend.db.database import Database


async def test_sql_fsm_storage_roundtrip_and_cleanup(db: Database) -> None:
    storage = SqlFSMStorage(db)
    key = StorageKey(bot_id=100, chat_id=200, user_id=200)

    assert await storage.get_state(key) is None
    assert await storage.get_data(key) == {}

    await storage.set_state(key, PrivacyStates.waiting_location)
    await storage.set_data(key, {"privacy_label": "Дом", "lat": 55.75})

    assert await storage.get_state(key) == PrivacyStates.waiting_location.state
    assert await storage.get_data(key) == {"privacy_label": "Дом", "lat": 55.75}

    # New instance sharing the same DB simulates a fresh Vercel serverless invocation
    storage_cold = SqlFSMStorage(db)
    assert await storage_cold.get_state(key) == PrivacyStates.waiting_location.state
    assert await storage_cold.get_data(key) == {"privacy_label": "Дом", "lat": 55.75}

    # Clearing both state and data removes the empty row
    await storage_cold.set_state(key, None)
    await storage_cold.set_data(key, {})
    assert await storage_cold.get_state(key) is None
    assert await storage_cold.get_data(key) == {}
    remaining = await db.fetchall("SELECT * FROM fsm_storage")
    assert remaining == []
