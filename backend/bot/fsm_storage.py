"""Persistent SQLite/Turso FSM storage for aiogram 3 (serverless-safe on Vercel)."""

from __future__ import annotations

import json
from typing import Any

from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, StateType, StorageKey

from backend.db.database import Database
from backend.db.repositories import utc_now_iso


def _make_storage_key(key: StorageKey) -> str:
    return f"{key.bot_id}:{key.chat_id}:{key.user_id}:{key.thread_id or ''}:{key.destiny}"


class SqlFSMStorage(BaseStorage):
    """Stores aiogram FSM states & data in the ``fsm_storage`` table (SQLite or Turso)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        sk = _make_storage_key(key)
        state_str = state.state if isinstance(state, State) else state
        now = utc_now_iso()
        await self.db.execute(
            """
            INSERT INTO fsm_storage (storage_key, state, data_json, updated_at)
            VALUES (?, ?, '{}', ?)
            ON CONFLICT(storage_key) DO UPDATE SET
                state = excluded.state,
                updated_at = excluded.updated_at
            """,
            (sk, state_str, now),
        )
        await self._cleanup_if_empty(sk)

    async def get_state(self, key: StorageKey) -> str | None:
        sk = _make_storage_key(key)
        row = await self.db.fetchone(
            "SELECT state FROM fsm_storage WHERE storage_key = ?",
            (sk,),
        )
        if not row:
            return None
        val = row.get("state")
        return str(val) if val is not None else None

    async def set_data(self, key: StorageKey, data: dict[str, Any]) -> None:
        sk = _make_storage_key(key)
        data_json = json.dumps(data or {}, ensure_ascii=False)
        now = utc_now_iso()
        await self.db.execute(
            """
            INSERT INTO fsm_storage (storage_key, state, data_json, updated_at)
            VALUES (?, NULL, ?, ?)
            ON CONFLICT(storage_key) DO UPDATE SET
                data_json = excluded.data_json,
                updated_at = excluded.updated_at
            """,
            (sk, data_json, now),
        )
        await self._cleanup_if_empty(sk)

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        sk = _make_storage_key(key)
        row = await self.db.fetchone(
            "SELECT data_json FROM fsm_storage WHERE storage_key = ?",
            (sk,),
        )
        if not row or not row.get("data_json"):
            return {}
        try:
            loaded = json.loads(str(row["data_json"]))
            return loaded if isinstance(loaded, dict) else {}
        except (TypeError, ValueError):
            return {}

    async def _cleanup_if_empty(self, sk: str) -> None:
        row = await self.db.fetchone(
            "SELECT state, data_json FROM fsm_storage WHERE storage_key = ?",
            (sk,),
        )
        if not row:
            return
        if row.get("state") is None and (row.get("data_json") or "{}") == "{}":
            await self.db.execute(
                "DELETE FROM fsm_storage WHERE storage_key = ?",
                (sk,),
            )

    async def close(self) -> None:
        return None
