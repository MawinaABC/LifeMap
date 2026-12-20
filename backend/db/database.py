"""Dual async database layer: local SQLite (aiosqlite) and Turso/libSQL (Hrana HTTP v2)."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import aiosqlite
import httpx

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


@dataclass(slots=True)
class QueryResult:
    rows: list[dict[str, Any]]
    lastrowid: int | None
    rowcount: int


def _normalize_turso_pipeline_url(url: str) -> str:
    cleaned = url.strip().rstrip("/")
    if cleaned.startswith("libsql://"):
        cleaned = "https://" + cleaned[len("libsql://") :]
    elif cleaned.startswith("turso://"):
        cleaned = "https://" + cleaned[len("turso://") :]
    return f"{cleaned}/v2/pipeline"


def _encode_hrana_arg(value: Any) -> dict[str, Any]:
    if value is None:
        return {"type": "null"}
    # Check bool BEFORE int because bool is a subclass of int in Python
    if isinstance(value, bool):
        return {"type": "integer", "value": "1" if value else "0"}
    if isinstance(value, int):
        return {"type": "integer", "value": str(value)}
    if isinstance(value, float):
        return {"type": "float", "value": value}
    if isinstance(value, (bytes, bytearray)):
        return {"type": "blob", "base64": base64.b64encode(bytes(value)).decode("ascii")}
    return {"type": "text", "value": str(value)}


def _decode_hrana_cell(cell: dict[str, Any]) -> Any:
    ctype = cell.get("type")
    if ctype == "null":
        return None
    val = cell.get("value")
    if ctype == "integer":
        return int(val) if val is not None else None
    if ctype == "float":
        return float(val) if val is not None else None
    if ctype == "blob":
        b64 = cell.get("base64") or ""
        return base64.b64decode(b64)
    return val


def _split_sql_script(sql_script: str) -> list[str]:
    statements: list[str] = []
    for chunk in sql_script.split(";"):
        lines = [
            line
            for line in chunk.splitlines()
            if line.strip() and not line.strip().startswith("--")
        ]
        stmt = "\n".join(lines).strip()
        if stmt:
            statements.append(stmt)
    return statements


class _SqliteDriver:
    def __init__(self, db_path: Path | str) -> None:
        self.db_path = str(db_path)
        self._conn: aiosqlite.Connection | None = None
        self.write_lock = asyncio.Lock()

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database is not connected")
        return self._conn

    async def connect(self) -> None:
        if self._conn is not None:
            return
        is_memory = self.db_path == ":memory:"
        if not is_memory:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = await aiosqlite.connect(self.db_path)
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA foreign_keys = ON;")
        await conn.execute("PRAGMA busy_timeout = 5000;")
        if not is_memory:
            await conn.execute("PRAGMA journal_mode = WAL;")
            await conn.execute("PRAGMA synchronous = NORMAL;")
        await conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        await conn.commit()
        self._conn = conn

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> QueryResult:
        verb = sql.lstrip().split(None, 1)[0].upper() if sql.strip() else ""
        is_read = verb in {"SELECT", "PRAGMA", "WITH"}
        if is_read:
            async with self.conn.execute(sql, tuple(params)) as cur:
                rows = [dict(r) for r in await cur.fetchall()]
            return QueryResult(rows=rows, lastrowid=None, rowcount=len(rows))
        async with self.write_lock:
            cur = await self.conn.execute(sql, tuple(params))
            await self.conn.commit()
            return QueryResult(
                rows=[],
                lastrowid=(int(cur.lastrowid) if cur.lastrowid is not None else None),
                rowcount=int(cur.rowcount),
            )

    async def execute_script(self, sql_script: str) -> None:
        async with self.write_lock:
            await self.conn.executescript(sql_script)
            await self.conn.commit()

    async def ping(self) -> bool:
        if self._conn is None:
            return False
        res = await self.execute("SELECT 1 AS ok")
        return bool(res.rows)


class _TursoHttpDriver:
    def __init__(
        self,
        url: str,
        auth_token: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.pipeline_url = _normalize_turso_pipeline_url(url)
        self.auth_token = auth_token.strip()
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"
        return headers

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(15.0, connect=5.0),
                transport=self._transport,
            )
        return self._client

    async def _send_pipeline(
        self, statements: list[tuple[str, Sequence[Any]]]
    ) -> list[QueryResult]:
        requests: list[dict[str, Any]] = [
            {
                "type": "execute",
                "stmt": {
                    "sql": sql,
                    "args": [_encode_hrana_arg(a) for a in params],
                },
            }
            for sql, params in statements
        ]
        requests.append({"type": "close"})

        resp = await self.client.post(
            self.pipeline_url,
            headers=self._headers(),
            json={"requests": requests},
        )
        resp.raise_for_status()
        payload = resp.json()
        raw_results = payload.get("results") or []
        if len(raw_results) < len(statements):
            raise RuntimeError("Turso pipeline returned fewer results than requested")

        parsed: list[QueryResult] = []
        for idx in range(len(statements)):
            item = raw_results[idx]
            if item.get("type") == "error":
                err = item.get("error") or {}
                raise RuntimeError(f"Turso SQL error: {err.get('message', err)}")
            result = (item.get("response") or {}).get("result") or {}
            cols = [str(c.get("name")) for c in (result.get("cols") or [])]
            rows_raw = result.get("rows") or []
            rows = [
                {cols[i]: _decode_hrana_cell(cell) for i, cell in enumerate(row)}
                for row in rows_raw
            ]
            rowid_raw = result.get("last_insert_rowid")
            lastrowid = int(rowid_raw) if rowid_raw is not None else None
            rowcount = int(result.get("affected_row_count") or 0)
            parsed.append(QueryResult(rows=rows, lastrowid=lastrowid, rowcount=rowcount))
        return parsed

    async def connect(self) -> None:
        await self.execute_script(SCHEMA_PATH.read_text(encoding="utf-8"))

    async def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> QueryResult:
        # Run PRAGMA foreign_keys = ON in the same pipeline request so FK cascades match SQLite
        results = await self._send_pipeline(
            [("PRAGMA foreign_keys = ON", ()), (sql, params)]
        )
        return results[1]

    async def execute_script(self, sql_script: str) -> None:
        stmts = _split_sql_script(sql_script)
        if not stmts:
            return
        batch: list[tuple[str, Sequence[Any]]] = [("PRAGMA foreign_keys = ON", ())]
        batch.extend((stmt, ()) for stmt in stmts)
        await self._send_pipeline(batch)

    async def ping(self) -> bool:
        try:
            res = await self.execute("SELECT 1 AS ok")
            return bool(res.rows)
        except Exception:
            return False


class Database:
    """Unified async database wrapper selecting Turso HTTP or local SQLite."""

    def __init__(
        self,
        db_path: Path | str = "data/lifemap.db",
        *,
        turso_url: str = "",
        turso_auth_token: str = "",
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.db_path = str(db_path)
        self.turso_url = turso_url.strip()
        self._driver: _SqliteDriver | _TursoHttpDriver
        if self.turso_url:
            self.backend_name = "turso"
            self._driver = _TursoHttpDriver(
                self.turso_url,
                turso_auth_token,
                transport=http_transport,
            )
        else:
            self.backend_name = "sqlite"
            self._driver = _SqliteDriver(db_path)

    async def connect(self) -> None:
        await self._driver.connect()

    async def close(self) -> None:
        await self._driver.close()

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> QueryResult:
        return await self._driver.execute(sql, params)

    async def fetchone(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
        res = await self._driver.execute(sql, params)
        return res.rows[0] if res.rows else None

    async def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        res = await self._driver.execute(sql, params)
        return res.rows

    async def execute_script(self, sql_script: str) -> None:
        await self._driver.execute_script(sql_script)

    async def ping(self) -> bool:
        return await self._driver.ping()
