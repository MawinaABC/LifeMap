"""'On this day' memories engine (including Feb 29 handling) and daily scheduler tick."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from aiogram.types import BufferedInputFile

from backend.db.repositories import CheckinRow, UserRow

if TYPE_CHECKING:
    from backend.db.repositories import CheckinRepository, UserRepository
    from backend.services.poster_service import PosterService

log = logging.getLogger(__name__)


def _is_leap_year(year: int) -> bool:
    return (year % 4 == 0 and year % 100 != 0) or (year % 400 == 0)


def user_local_datetime(tz_offset_min: int, now_utc: datetime | None = None) -> datetime:
    base = now_utc or datetime.now(UTC)
    if base.tzinfo is None:
        base = base.replace(tzinfo=UTC)
    return base + timedelta(minutes=tz_offset_min)


def years_ago_label_ru(years: int) -> str:
    n = abs(years)
    mod100 = n % 100
    mod10 = n % 10
    if 11 <= mod100 <= 14:
        unit = "лет"
    elif mod10 == 1:
        unit = "год"
    elif 2 <= mod10 <= 4:
        unit = "года"
    else:
        unit = "лет"
    return f"{n} {unit} назад"


@dataclass(slots=True, frozen=True)
class MemoryItem:
    checkin: CheckinRow
    years_ago: int
    label_ru: str


class MemoriesService:
    def __init__(self, checkins: CheckinRepository, users: UserRepository) -> None:
        self.checkins = checkins
        self.users = users

    async def get_on_this_day(self, user_id: int, local_date: date) -> list[MemoryItem]:
        month_days = [local_date.strftime("%m-%d")]
        # On Feb 28 in non-leap years, also surface Feb 29 memories so they aren't lost
        if local_date.month == 2 and local_date.day == 28 and not _is_leap_year(local_date.year):
            month_days.append("02-29")
        rows = await self.checkins.find_on_this_day(user_id, month_days, local_date.year)
        items: list[MemoryItem] = []
        for row in rows:
            try:
                year = int(row.local_date[:4])
            except (TypeError, ValueError):
                continue
            years = local_date.year - year
            if years <= 0:
                continue
            items.append(
                MemoryItem(checkin=row, years_ago=years, label_ru=years_ago_label_ru(years))
            )
        return items

    async def run_daily_memories_tick(
        self,
        *,
        bot: Any | None,
        poster_service: PosterService,
        now_utc: datetime | None = None,
    ) -> int:
        """Check all subscribed users and send 'On this day' memories at their local hour."""
        if bot is None:
            return 0
        sent_count = 0
        users: list[UserRow] = await self.users.list_users_for_reminder()
        for user in users:
            local_dt = user_local_datetime(user.timezone_offset_min, now_utc)
            local_date_str = local_dt.date().isoformat()
            if local_dt.hour != user.reminder_hour:
                continue
            if user.last_reminded_date == local_date_str:
                continue
            memories = await self.get_on_this_day(user.telegram_id, local_dt.date())
            if memories:
                top = memories[0]
                caption = _format_memory_caption(top)
                try:
                    if top.checkin.photo_file_id and not top.checkin.photo_file_id.startswith(
                        "dev_sample:"
                    ):
                        await bot.send_photo(
                            chat_id=user.telegram_id,
                            photo=top.checkin.photo_file_id,
                            caption=caption,
                        )
                    else:
                        png_bytes = poster_service.render_memory_card(top.checkin, top.years_ago)
                        await bot.send_photo(
                            chat_id=user.telegram_id,
                            photo=BufferedInputFile(png_bytes, filename="memory.png"),
                            caption=caption,
                        )
                    sent_count += 1
                except Exception as exc:
                    log.warning("Failed to send memory reminder to %s: %s", user.telegram_id, exc)
                    continue
            await self.users.mark_reminded(user.telegram_id, local_date_str)
        return sent_count


def _format_memory_caption(item: MemoryItem) -> str:
    c = item.checkin
    where = (
        c.place_name
        or c.city_name
        or c.region_name
        or c.country_name
        or f"{c.lat:.2f}, {c.lon:.2f}"
    )
    parts = [f"🕰 В этот день ({item.label_ru}) ты был в: {where}"]
    if c.country_name and c.country_name not in where:
        parts[0] += f" ({c.country_name})"
    if c.note:
        parts.append(f"«{c.note}»")
    return "\n".join(parts)
