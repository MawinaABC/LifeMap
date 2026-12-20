"""5-second check-in flow, follow-up photo/note attachment, and Russian card formatting."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from backend.db.repositories import (
    CheckinRepository,
    CheckinRow,
    PrivacyZoneRepository,
    UserRepository,
    WishlistRepository,
    WishlistRow,
)
from backend.geo.grid import lat_lon_to_cell
from backend.geo.metrics import AtlasMetrics, compute_atlas_metrics
from backend.geo.natural_earth import NaturalEarthIndex
from backend.services.memories_service import MemoriesService, MemoryItem, user_local_datetime


def _plural_ru(n: int, one: str, few: str, many: str) -> str:
    a = abs(n)
    if 11 <= (a % 100) <= 14:
        return many
    m = a % 10
    if m == 1:
        return one
    if 2 <= m <= 4:
        return few
    return many


@dataclass(slots=True)
class CheckinResult:
    checkin: CheckinRow
    is_new_country: bool
    is_new_region: bool
    is_new_city: bool
    is_new_cell: bool
    year_metrics: AtlasMetrics
    memories_today: list[MemoryItem]
    summary_text: str


class CheckinService:
    def __init__(
        self,
        *,
        users: UserRepository,
        checkins: CheckinRepository,
        wishlist: WishlistRepository,
        privacy_zones: PrivacyZoneRepository,
        geo_index: NaturalEarthIndex,
        memories: MemoriesService,
    ) -> None:
        self.users = users
        self.checkins = checkins
        self.wishlist = wishlist
        self.privacy_zones = privacy_zones
        self.geo_index = geo_index
        self.memories = memories

    async def record_checkin(
        self,
        *,
        user_id: int,
        lat: float,
        lon: float,
        username: str | None = None,
        first_name: str | None = None,
        place_name: str | None = None,
        note: str | None = None,
        photo_file_id: str | None = None,
        now_utc: datetime | None = None,
    ) -> CheckinResult:
        user = await self.users.upsert_user(user_id, username=username, first_name=first_name)
        utc_dt = now_utc or datetime.now(UTC)
        if utc_dt.tzinfo is None:
            utc_dt = utc_dt.replace(tzinfo=UTC)
        local_dt = user_local_datetime(user.timezone_offset_min, utc_dt)
        local_date_str = local_dt.date().isoformat()
        local_md_str = local_dt.strftime("%m-%d")

        before = await self.checkins.distinct_sets(user_id)
        geo = self.geo_index.resolve(lat, lon)
        cell = lat_lon_to_cell(lat, lon)

        is_new_country = bool(geo.country_code and geo.country_code not in before.countries)
        is_new_region = bool(geo.region_code and geo.region_code not in before.regions)
        is_new_city = bool(geo.city_name and geo.city_name not in before.cities)
        is_new_cell = cell.cell_id not in before.grid_cells

        checkin = await self.checkins.create(
            user_id=user_id,
            lat=float(lat),
            lon=float(lon),
            place_name=(place_name.strip() if place_name else None),
            note=(note.strip() if note else None),
            photo_file_id=photo_file_id,
            country_code=geo.country_code,
            country_name=geo.country_name,
            region_code=geo.region_code,
            region_name=geo.region_name,
            city_name=geo.city_name,
            grid_cell_id=cell.cell_id,
            created_at=utc_dt.isoformat(timespec="seconds"),
            local_date=local_date_str,
            local_month_day=local_md_str,
        )
        await self.users.update_last_checkin(user_id, checkin.id, checkin.created_at)

        year_checkins = await self.checkins.list_by_user(
            user_id, year=local_dt.year, ascending=True
        )
        zones = await self.privacy_zones.list_by_user(user_id)
        year_metrics = compute_atlas_metrics(year_checkins, zones)
        memories_today = await self.memories.get_on_this_day(user_id, local_dt.date())

        summary_text = self.format_checkin_card(
            checkin=checkin,
            is_new_country=is_new_country,
            is_new_region=is_new_region,
            is_new_city=is_new_city,
            is_new_cell=is_new_cell,
            year_metrics=year_metrics,
            memories_today=memories_today,
        )
        return CheckinResult(
            checkin=checkin,
            is_new_country=is_new_country,
            is_new_region=is_new_region,
            is_new_city=is_new_city,
            is_new_cell=is_new_cell,
            year_metrics=year_metrics,
            memories_today=memories_today,
            summary_text=summary_text,
        )

    async def attach_followup(
        self,
        *,
        user_id: int,
        note: str | None = None,
        photo_file_id: str | None = None,
        reply_to_bot_msg_id: int | None = None,
        window_minutes: int = 10,
        now_utc: datetime | None = None,
    ) -> CheckinRow | None:
        if not note and not photo_file_id:
            return None

        target: CheckinRow | None = None
        if reply_to_bot_msg_id is not None:
            target = await self.checkins.get_by_bot_message_id(user_id, reply_to_bot_msg_id)

        if target is None:
            user = await self.users.get_user(user_id)
            if user and user.last_checkin_id and user.last_checkin_at:
                try:
                    last_dt = datetime.fromisoformat(user.last_checkin_at)
                    if last_dt.tzinfo is None:
                        last_dt = last_dt.replace(tzinfo=UTC)
                    current = now_utc or datetime.now(UTC)
                    if current.tzinfo is None:
                        current = current.replace(tzinfo=UTC)
                    if current - last_dt <= timedelta(minutes=window_minutes):
                        target = await self.checkins.get_by_id(user_id, user.last_checkin_id)
                except ValueError:
                    target = None

        if target is None:
            return None

        merged_note = note
        if note and target.note and reply_to_bot_msg_id is None:
            merged_note = f"{target.note}\n{note.strip()}"
        return await self.checkins.update_details(
            user_id,
            target.id,
            note=merged_note,
            photo_file_id=photo_file_id,
        )

    async def move_checkin_to_wishlist(self, user_id: int, checkin_id: int) -> WishlistRow | None:
        chk = await self.checkins.get_by_id(user_id, checkin_id)
        if chk is None:
            return None
        title = chk.place_name or chk.city_name or chk.region_name or chk.country_name
        item = await self.wishlist.create(
            user_id=user_id,
            lat=chk.lat,
            lon=chk.lon,
            title=title,
            note=chk.note,
            photo_file_id=chk.photo_file_id,
            country_code=chk.country_code,
            city_name=chk.city_name,
        )
        await self.checkins.delete(user_id, checkin_id)
        return item

    @staticmethod
    def format_checkin_card(
        *,
        checkin: CheckinRow,
        is_new_country: bool,
        is_new_region: bool,
        is_new_city: bool,
        is_new_cell: bool,
        year_metrics: AtlasMetrics,
        memories_today: list[MemoryItem],
    ) -> str:
        unlocked: list[str] = []
        if is_new_country and checkin.country_name:
            unlocked.append(f"новая страна — {checkin.country_name}")
        elif is_new_region and checkin.region_name:
            unlocked.append(f"новый регион — {checkin.region_name}")
        elif is_new_city and checkin.city_name:
            unlocked.append(f"новый город — {checkin.city_name}")
        elif is_new_cell:
            unlocked.append("новый квадрат 500×500 м")

        header = "✨ Новая зона открыта!" if unlocked else "📍 Отметка сохранена!"
        location_parts = [
            p
            for p in (
                checkin.place_name,
                checkin.city_name,
                checkin.region_name if checkin.region_name != checkin.city_name else None,
                checkin.country_name,
            )
            if p
        ]
        location_line = (
            " · ".join(location_parts)
            if location_parts
            else f"{checkin.lat:.4f}, {checkin.lon:.4f}"
        )

        cities_n = year_metrics.cities_count
        checks_n = year_metrics.checkins_count
        stats_line = (
            f"За год: {cities_n} {_plural_ru(cities_n, 'город', 'города', 'городов')}, "
            f"{checks_n} {_plural_ru(checks_n, 'отметка', 'отметки', 'отметок')}"
        )
        if year_metrics.district is not None:
            stats_line += f" и {year_metrics.district.percent:.1f}% сетки твоего района"
        stats_line += "."

        lines = [header, f"📌 {location_line}"]
        if unlocked:
            lines.append(f"🔓 Открыто: {', '.join(unlocked)}")
        lines.append("")
        lines.append(stats_line)

        if memories_today:
            mem = memories_today[0]
            quote = f": «{mem.checkin.note}»" if mem.checkin.note else ""
            where = mem.checkin.city_name or mem.checkin.country_name or "том же путешествии"
            lines.append("")
            lines.append(f"🕰 Кстати, {mem.label_ru} в этот день ты оставил метку ({where}){quote}")

        if not checkin.note and not checkin.photo_file_id:
            lines.append("")
            lines.append(
                "💡 Просто отправь фото или строчку текста в течение 10 мин — "
                "прикреплю к этой метке."
            )
        return "\n".join(lines)
