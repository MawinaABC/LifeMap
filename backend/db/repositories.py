"""Typed async repositories for users, check-ins, wishlist items, and privacy zones."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import aiosqlite

from backend.db.database import Database


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@dataclass(slots=True)
class UserRow:
    telegram_id: int
    username: str | None
    first_name: str | None
    timezone_offset_min: int
    reminder_hour: int
    reminders_enabled: bool
    last_reminded_date: str | None
    last_checkin_id: int | None
    last_checkin_at: str | None
    created_at: str

    @classmethod
    def from_row(cls, row: aiosqlite.Row) -> UserRow:
        return cls(
            telegram_id=int(row["telegram_id"]),
            username=row["username"],
            first_name=row["first_name"],
            timezone_offset_min=int(row["timezone_offset_min"]),
            reminder_hour=int(row["reminder_hour"]),
            reminders_enabled=bool(row["reminders_enabled"]),
            last_reminded_date=row["last_reminded_date"],
            last_checkin_id=int(row["last_checkin_id"])
            if row["last_checkin_id"] is not None
            else None,
            last_checkin_at=row["last_checkin_at"],
            created_at=str(row["created_at"]),
        )


@dataclass(slots=True)
class CheckinRow:
    id: int
    user_id: int
    lat: float
    lon: float
    place_name: str | None
    note: str | None
    photo_file_id: str | None
    country_code: str | None
    country_name: str | None
    region_code: str | None
    region_name: str | None
    city_name: str | None
    grid_cell_id: str
    bot_message_id: int | None
    created_at: str
    local_date: str
    local_month_day: str

    @classmethod
    def from_row(cls, row: aiosqlite.Row) -> CheckinRow:
        return cls(
            id=int(row["id"]),
            user_id=int(row["user_id"]),
            lat=float(row["lat"]),
            lon=float(row["lon"]),
            place_name=row["place_name"],
            note=row["note"],
            photo_file_id=row["photo_file_id"],
            country_code=row["country_code"],
            country_name=row["country_name"],
            region_code=row["region_code"],
            region_name=row["region_name"],
            city_name=row["city_name"],
            grid_cell_id=str(row["grid_cell_id"]),
            bot_message_id=int(row["bot_message_id"])
            if row["bot_message_id"] is not None
            else None,
            created_at=str(row["created_at"]),
            local_date=str(row["local_date"]),
            local_month_day=str(row["local_month_day"]),
        )


@dataclass(slots=True)
class WishlistRow:
    id: int
    user_id: int
    lat: float
    lon: float
    title: str | None
    note: str | None
    photo_file_id: str | None
    country_code: str | None
    city_name: str | None
    status: str
    visited_checkin_id: int | None
    created_at: str

    @classmethod
    def from_row(cls, row: aiosqlite.Row) -> WishlistRow:
        return cls(
            id=int(row["id"]),
            user_id=int(row["user_id"]),
            lat=float(row["lat"]),
            lon=float(row["lon"]),
            title=row["title"],
            note=row["note"],
            photo_file_id=row["photo_file_id"],
            country_code=row["country_code"],
            city_name=row["city_name"],
            status=str(row["status"]),
            visited_checkin_id=(
                int(row["visited_checkin_id"]) if row["visited_checkin_id"] is not None else None
            ),
            created_at=str(row["created_at"]),
        )


@dataclass(slots=True)
class PrivacyZoneRow:
    id: int
    user_id: int
    label: str
    lat: float
    lon: float
    radius_m: int
    created_at: str

    @classmethod
    def from_row(cls, row: aiosqlite.Row) -> PrivacyZoneRow:
        return cls(
            id=int(row["id"]),
            user_id=int(row["user_id"]),
            label=str(row["label"]),
            lat=float(row["lat"]),
            lon=float(row["lon"]),
            radius_m=int(row["radius_m"]),
            created_at=str(row["created_at"]),
        )


@dataclass(slots=True)
class DistinctGeoSets:
    countries: set[str]
    regions: set[str]
    cities: set[str]
    grid_cells: set[str]


class UserRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def upsert_user(
        self,
        telegram_id: int,
        username: str | None = None,
        first_name: str | None = None,
    ) -> UserRow:
        now = utc_now_iso()
        async with self.db.write_lock:
            await self.db.conn.execute(
                """
                INSERT INTO users (telegram_id, username, first_name, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(telegram_id) DO UPDATE SET
                    username = COALESCE(excluded.username, users.username),
                    first_name = COALESCE(excluded.first_name, users.first_name)
                """,
                (telegram_id, username, first_name, now),
            )
            await self.db.conn.commit()
        user = await self.get_user(telegram_id)
        assert user is not None
        return user

    async def get_user(self, telegram_id: int) -> UserRow | None:
        async with self.db.conn.execute(
            "SELECT * FROM users WHERE telegram_id = ?",
            (telegram_id,),
        ) as cur:
            row = await cur.fetchone()
        return UserRow.from_row(row) if row else None

    async def update_last_checkin(self, telegram_id: int, checkin_id: int, at_iso: str) -> None:
        async with self.db.write_lock:
            await self.db.conn.execute(
                """
                UPDATE users
                SET last_checkin_id = ?, last_checkin_at = ?
                WHERE telegram_id = ?
                """,
                (checkin_id, at_iso, telegram_id),
            )
            await self.db.conn.commit()

    async def update_reminder_settings(
        self,
        telegram_id: int,
        *,
        reminders_enabled: bool | None = None,
        reminder_hour: int | None = None,
        timezone_offset_min: int | None = None,
    ) -> UserRow | None:
        updates: list[str] = []
        params: list[Any] = []
        if reminders_enabled is not None:
            updates.append("reminders_enabled = ?")
            params.append(1 if reminders_enabled else 0)
        if reminder_hour is not None:
            updates.append("reminder_hour = ?")
            params.append(max(0, min(23, int(reminder_hour))))
        if timezone_offset_min is not None:
            updates.append("timezone_offset_min = ?")
            params.append(max(-720, min(840, int(timezone_offset_min))))
        if updates:
            params.append(telegram_id)
            async with self.db.write_lock:
                await self.db.conn.execute(
                    f"UPDATE users SET {', '.join(updates)} WHERE telegram_id = ?",
                    params,
                )
                await self.db.conn.commit()
        return await self.get_user(telegram_id)

    async def mark_reminded(self, telegram_id: int, local_date: str) -> None:
        async with self.db.write_lock:
            await self.db.conn.execute(
                "UPDATE users SET last_reminded_date = ? WHERE telegram_id = ?",
                (local_date, telegram_id),
            )
            await self.db.conn.commit()

    async def list_users_for_reminder(self) -> list[UserRow]:
        async with self.db.conn.execute(
            "SELECT * FROM users WHERE reminders_enabled = 1",
        ) as cur:
            rows = await cur.fetchall()
        return [UserRow.from_row(r) for r in rows]


class CheckinRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def create(
        self,
        *,
        user_id: int,
        lat: float,
        lon: float,
        grid_cell_id: str,
        local_date: str,
        local_month_day: str,
        created_at: str | None = None,
        place_name: str | None = None,
        note: str | None = None,
        photo_file_id: str | None = None,
        country_code: str | None = None,
        country_name: str | None = None,
        region_code: str | None = None,
        region_name: str | None = None,
        city_name: str | None = None,
        bot_message_id: int | None = None,
    ) -> CheckinRow:
        ts = created_at or utc_now_iso()
        async with self.db.write_lock:
            cur = await self.db.conn.execute(
                """
                INSERT INTO checkins (
                    user_id, lat, lon, place_name, note, photo_file_id,
                    country_code, country_name, region_code, region_name, city_name,
                    grid_cell_id, bot_message_id, created_at, local_date, local_month_day
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    lat,
                    lon,
                    place_name,
                    note,
                    photo_file_id,
                    country_code,
                    country_name,
                    region_code,
                    region_name,
                    city_name,
                    grid_cell_id,
                    bot_message_id,
                    ts,
                    local_date,
                    local_month_day,
                ),
            )
            await self.db.conn.commit()
            checkin_id = int(cur.lastrowid)
        row = await self.get_by_id(user_id, checkin_id)
        assert row is not None
        return row

    async def get_by_id(self, user_id: int, checkin_id: int) -> CheckinRow | None:
        async with self.db.conn.execute(
            "SELECT * FROM checkins WHERE id = ? AND user_id = ?",
            (checkin_id, user_id),
        ) as cur:
            row = await cur.fetchone()
        return CheckinRow.from_row(row) if row else None

    async def get_by_bot_message_id(self, user_id: int, bot_message_id: int) -> CheckinRow | None:
        async with self.db.conn.execute(
            (
                "SELECT * FROM checkins WHERE user_id = ? AND bot_message_id = ? "
                "ORDER BY id DESC LIMIT 1"
            ),
            (user_id, bot_message_id),
        ) as cur:
            row = await cur.fetchone()
        return CheckinRow.from_row(row) if row else None

    async def list_by_user(
        self,
        user_id: int,
        *,
        year: int | None = None,
        since_date: str | None = None,
        until_date: str | None = None,
        ascending: bool = False,
    ) -> list[CheckinRow]:
        clauses = ["user_id = ?"]
        params: list[Any] = [user_id]
        if year is not None:
            clauses.append("local_date LIKE ?")
            params.append(f"{year:04d}-%")
        if since_date is not None:
            clauses.append("local_date >= ?")
            params.append(since_date)
        if until_date is not None:
            clauses.append("local_date <= ?")
            params.append(until_date)
        order = "ASC" if ascending else "DESC"
        sql = (
            f"SELECT * FROM checkins WHERE {' AND '.join(clauses)} "
            f"ORDER BY created_at {order}, id {order}"
        )
        async with self.db.conn.execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [CheckinRow.from_row(r) for r in rows]

    async def list_years(self, user_id: int) -> list[int]:
        async with self.db.conn.execute(
            (
                "SELECT DISTINCT substr(local_date, 1, 4) AS y FROM checkins "
                "WHERE user_id = ? ORDER BY y DESC"
            ),
            (user_id,),
        ) as cur:
            rows = await cur.fetchall()
        result: list[int] = []
        for r in rows:
            try:
                result.append(int(r["y"]))
            except (TypeError, ValueError):
                continue
        return result

    async def update_details(
        self,
        user_id: int,
        checkin_id: int,
        *,
        place_name: str | None = None,
        note: str | None = None,
        photo_file_id: str | None = None,
        clear_note: bool = False,
    ) -> CheckinRow | None:
        updates: list[str] = []
        params: list[Any] = []
        if place_name is not None:
            updates.append("place_name = ?")
            params.append(place_name.strip() or None)
        if clear_note:
            updates.append("note = NULL")
        elif note is not None:
            updates.append("note = ?")
            params.append(note.strip() or None)
        if photo_file_id is not None:
            updates.append("photo_file_id = ?")
            params.append(photo_file_id)
        if updates:
            params.extend([checkin_id, user_id])
            async with self.db.write_lock:
                await self.db.conn.execute(
                    f"UPDATE checkins SET {', '.join(updates)} WHERE id = ? AND user_id = ?",
                    params,
                )
                await self.db.conn.commit()
        return await self.get_by_id(user_id, checkin_id)

    async def set_bot_message_id(self, user_id: int, checkin_id: int, bot_message_id: int) -> None:
        async with self.db.write_lock:
            await self.db.conn.execute(
                "UPDATE checkins SET bot_message_id = ? WHERE id = ? AND user_id = ?",
                (bot_message_id, checkin_id, user_id),
            )
            await self.db.conn.commit()

    async def delete(self, user_id: int, checkin_id: int) -> bool:
        async with self.db.write_lock:
            cur = await self.db.conn.execute(
                "DELETE FROM checkins WHERE id = ? AND user_id = ?",
                (checkin_id, user_id),
            )
            await self.db.conn.commit()
            return cur.rowcount > 0

    async def distinct_sets(self, user_id: int, *, year: int | None = None) -> DistinctGeoSets:
        rows = await self.list_by_user(user_id, year=year)
        return DistinctGeoSets(
            countries={r.country_code for r in rows if r.country_code},
            regions={r.region_code for r in rows if r.region_code},
            cities={r.city_name for r in rows if r.city_name},
            grid_cells={r.grid_cell_id for r in rows if r.grid_cell_id},
        )

    async def find_on_this_day(
        self,
        user_id: int,
        month_days: list[str],
        current_year: int,
    ) -> list[CheckinRow]:
        if not month_days:
            return []
        placeholders = ",".join("?" for _ in month_days)
        sql = (
            f"SELECT * FROM checkins "
            f"WHERE user_id = ? AND local_month_day IN ({placeholders}) "
            f"AND CAST(substr(local_date, 1, 4) AS INTEGER) < ? "
            f"ORDER BY local_date DESC, id DESC"
        )
        async with self.db.conn.execute(sql, [user_id, *month_days, current_year]) as cur:
            rows = await cur.fetchall()
        return [CheckinRow.from_row(r) for r in rows]


class WishlistRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def create(
        self,
        *,
        user_id: int,
        lat: float,
        lon: float,
        title: str | None = None,
        note: str | None = None,
        photo_file_id: str | None = None,
        country_code: str | None = None,
        city_name: str | None = None,
        created_at: str | None = None,
    ) -> WishlistRow:
        ts = created_at or utc_now_iso()
        async with self.db.write_lock:
            cur = await self.db.conn.execute(
                """
                INSERT INTO wishlist_items (
                    user_id, lat, lon, title, note, photo_file_id,
                    country_code, city_name, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'planned', ?)
                """,
                (user_id, lat, lon, title, note, photo_file_id, country_code, city_name, ts),
            )
            await self.db.conn.commit()
            item_id = int(cur.lastrowid)
        item = await self.get_by_id(user_id, item_id)
        assert item is not None
        return item

    async def get_by_id(self, user_id: int, wishlist_id: int) -> WishlistRow | None:
        async with self.db.conn.execute(
            "SELECT * FROM wishlist_items WHERE id = ? AND user_id = ?",
            (wishlist_id, user_id),
        ) as cur:
            row = await cur.fetchone()
        return WishlistRow.from_row(row) if row else None

    async def list_by_user(
        self, user_id: int, *, status: str | None = "planned"
    ) -> list[WishlistRow]:
        if status is None:
            sql = "SELECT * FROM wishlist_items WHERE user_id = ? ORDER BY id DESC"
            params: list[Any] = [user_id]
        else:
            sql = "SELECT * FROM wishlist_items WHERE user_id = ? AND status = ? ORDER BY id DESC"
            params = [user_id, status]
        async with self.db.conn.execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [WishlistRow.from_row(r) for r in rows]

    async def update_note(
        self, user_id: int, wishlist_id: int, note: str | None
    ) -> WishlistRow | None:
        async with self.db.write_lock:
            await self.db.conn.execute(
                "UPDATE wishlist_items SET note = ? WHERE id = ? AND user_id = ?",
                (note.strip() if note else None, wishlist_id, user_id),
            )
            await self.db.conn.commit()
        return await self.get_by_id(user_id, wishlist_id)

    async def mark_visited(
        self,
        user_id: int,
        wishlist_id: int,
        checkin_id: int,
    ) -> WishlistRow | None:
        async with self.db.write_lock:
            await self.db.conn.execute(
                """
                UPDATE wishlist_items
                SET status = 'visited', visited_checkin_id = ?
                WHERE id = ? AND user_id = ?
                """,
                (checkin_id, wishlist_id, user_id),
            )
            await self.db.conn.commit()
        return await self.get_by_id(user_id, wishlist_id)

    async def delete(self, user_id: int, wishlist_id: int) -> bool:
        async with self.db.write_lock:
            cur = await self.db.conn.execute(
                "DELETE FROM wishlist_items WHERE id = ? AND user_id = ?",
                (wishlist_id, user_id),
            )
            await self.db.conn.commit()
            return cur.rowcount > 0


class PrivacyZoneRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def create(
        self,
        *,
        user_id: int,
        label: str,
        lat: float,
        lon: float,
        radius_m: int = 1000,
    ) -> PrivacyZoneRow:
        now = utc_now_iso()
        clamped_radius = max(100, min(10_000, int(radius_m)))
        async with self.db.write_lock:
            cur = await self.db.conn.execute(
                """
                INSERT INTO privacy_zones (user_id, label, lat, lon, radius_m, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, label.strip()[:60] or "Дом", lat, lon, clamped_radius, now),
            )
            await self.db.conn.commit()
            zone_id = int(cur.lastrowid)
        async with self.db.conn.execute(
            "SELECT * FROM privacy_zones WHERE id = ? AND user_id = ?",
            (zone_id, user_id),
        ) as cur:
            row = await cur.fetchone()
        assert row is not None
        return PrivacyZoneRow.from_row(row)

    async def list_by_user(self, user_id: int) -> list[PrivacyZoneRow]:
        async with self.db.conn.execute(
            "SELECT * FROM privacy_zones WHERE user_id = ? ORDER BY id ASC",
            (user_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [PrivacyZoneRow.from_row(r) for r in rows]

    async def delete(self, user_id: int, zone_id: int) -> bool:
        async with self.db.write_lock:
            cur = await self.db.conn.execute(
                "DELETE FROM privacy_zones WHERE id = ? AND user_id = ?",
                (zone_id, user_id),
            )
            await self.db.conn.commit()
            return cur.rowcount > 0
