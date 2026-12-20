"""Tests for Turso/libSQL Hrana HTTP v2 driver via httpx.MockTransport."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from backend.db.database import Database, _encode_hrana_arg, _normalize_turso_pipeline_url
from backend.db.repositories import UserRepository


def test_turso_url_normalization_and_arg_encoding() -> None:
    assert (
        _normalize_turso_pipeline_url("libsql://lifemap-user.turso.io/")
        == "https://lifemap-user.turso.io/v2/pipeline"
    )
    assert (
        _normalize_turso_pipeline_url("turso://demo.turso.io")
        == "https://demo.turso.io/v2/pipeline"
    )
    # bool MUST serialize as integer "1"/"0" rather than falling through incorrectly
    assert _encode_hrana_arg(True) == {"type": "integer", "value": "1"}
    assert _encode_hrana_arg(False) == {"type": "integer", "value": "0"}
    assert _encode_hrana_arg(999000111222333) == {"type": "integer", "value": "999000111222333"}
    assert _encode_hrana_arg(55.7558) == {"type": "float", "value": 55.7558}
    assert _encode_hrana_arg(None) == {"type": "null"}
    assert _encode_hrana_arg("Москва") == {"type": "text", "value": "Москва"}


async def test_turso_driver_pipeline_protocol_and_repo_roundtrip() -> None:
    captured: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://lifemap-test.turso.io/v2/pipeline"
        assert request.headers.get("Authorization") == "Bearer secret-turso-token"
        body = json.loads(request.content.decode("utf-8"))
        captured.append(body)
        reqs = body["requests"]
        # Return matching results for each execute statement + close
        results: list[dict[str, Any]] = []
        for r in reqs:
            if r["type"] == "close":
                results.append({"type": "ok", "response": {"type": "close"}})
                continue
            sql = r["stmt"]["sql"]
            if sql.startswith("SELECT * FROM users"):
                results.append(
                    {
                        "type": "ok",
                        "response": {
                            "type": "execute",
                            "result": {
                                "cols": [
                                    {"name": "telegram_id"},
                                    {"name": "username"},
                                    {"name": "first_name"},
                                    {"name": "timezone_offset_min"},
                                    {"name": "reminder_hour"},
                                    {"name": "reminders_enabled"},
                                    {"name": "last_reminded_date"},
                                    {"name": "last_checkin_id"},
                                    {"name": "last_checkin_at"},
                                    {"name": "created_at"},
                                ],
                                "rows": [
                                    [
                                        {"type": "integer", "value": "777"},
                                        {"type": "text", "value": "alice"},
                                        {"type": "text", "value": "Алиса"},
                                        {"type": "integer", "value": "180"},
                                        {"type": "integer", "value": "10"},
                                        {"type": "integer", "value": "1"},
                                        {"type": "null"},
                                        {"type": "null"},
                                        {"type": "null"},
                                        {"type": "text", "value": "2026-12-20T10:00:00+00:00"},
                                    ]
                                ],
                                "affected_row_count": 0,
                                "last_insert_rowid": None,
                            },
                        },
                    }
                )
            elif sql.startswith("INSERT INTO users"):
                results.append(
                    {
                        "type": "ok",
                        "response": {
                            "type": "execute",
                            "result": {
                                "cols": [],
                                "rows": [],
                                "affected_row_count": 1,
                                "last_insert_rowid": "42",
                            },
                        },
                    }
                )
            elif sql.startswith("SELECT 1"):
                results.append(
                    {
                        "type": "ok",
                        "response": {
                            "type": "execute",
                            "result": {
                                "cols": [{"name": "ok"}],
                                "rows": [[{"type": "integer", "value": "1"}]],
                                "affected_row_count": 0,
                                "last_insert_rowid": None,
                            },
                        },
                    }
                )
            else:
                results.append(
                    {
                        "type": "ok",
                        "response": {
                            "type": "execute",
                            "result": {
                                "cols": [],
                                "rows": [],
                                "affected_row_count": 0,
                                "last_insert_rowid": None,
                            },
                        },
                    }
                )
        return httpx.Response(200, json={"results": results})

    db = Database(
        turso_url="libsql://lifemap-test.turso.io",
        turso_auth_token="secret-turso-token",
        http_transport=httpx.MockTransport(handler),
    )
    assert db.backend_name == "turso"
    await db.connect()
    assert await db.ping() is True

    repo = UserRepository(db)
    user = await repo.upsert_user(777, username="alice", first_name="Алиса")
    assert user.telegram_id == 777
    assert user.username == "alice"
    assert user.first_name == "Алиса"
    assert user.reminders_enabled is True
    # Confirm FK pragma was batched in the same pipeline request as INSERT
    insert_batch = next(
        b["requests"] for b in captured if "INSERT INTO users" in b["requests"][1]["stmt"]["sql"]
    )
    assert insert_batch[0]["stmt"]["sql"] == "PRAGMA foreign_keys = ON"
    assert insert_batch[1]["stmt"]["args"][0] == {"type": "integer", "value": "777"}
    await db.close()


async def test_turso_driver_raises_on_sql_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "type": "ok",
                        "response": {"type": "execute", "result": {"cols": [], "rows": []}},
                    },
                    {"type": "error", "error": {"message": "no such table: missing"}},
                    {"type": "ok", "response": {"type": "close"}},
                ]
            },
        )

    db = Database(
        turso_url="https://err.turso.io",
        turso_auth_token="tok",
        http_transport=httpx.MockTransport(handler),
    )
    with pytest.raises(RuntimeError, match="no such table: missing"):
        await db.execute("SELECT * FROM missing")
    await db.close()
