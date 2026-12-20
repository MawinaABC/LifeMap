"""/memories handler — view today's 'On this day' memories and configure daily reminders."""

from __future__ import annotations

from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from backend.bot.context import AppContext
from backend.bot.keyboards import memories_settings_kb
from backend.services.memories_service import user_local_datetime

router = Router(name="memories")


def _settings_text(enabled: bool, hour: int, tz_offset_min: int) -> str:
    state = "включены" if enabled else "выключены"
    tz_h = tz_offset_min // 60
    sign = "+" if tz_h >= 0 else ""
    return (
        f"🕰 <b>Напоминания «В этот день год назад»</b>\n"
        f"Статус: <b>{state}</b>\n"
        f"Время отправки: <b>{hour:02d}:00</b> (UTC{sign}{tz_h})"
    )


@router.message(Command("memories"))
async def cmd_memories(message: Message, ctx: AppContext) -> None:
    if not message.from_user:
        return
    user = await ctx.users.upsert_user(
        message.from_user.id,
        username=message.from_user.username,
        first_name=message.from_user.first_name,
    )
    local_dt = user_local_datetime(user.timezone_offset_min, datetime.now(UTC))
    memories = await ctx.memories_service.get_on_this_day(user.telegram_id, local_dt.date())
    if memories:
        top = memories[0]
        where = (
            top.checkin.place_name
            or top.checkin.city_name
            or top.checkin.country_name
            or "точка на карте"
        )
        caption = f"🕰 {top.label_ru} в этот день: {where}"
        if top.checkin.note:
            caption += f"\n«{top.checkin.note}»"
        if top.checkin.photo_file_id and not top.checkin.photo_file_id.startswith("dev_sample:"):
            await message.answer_photo(photo=top.checkin.photo_file_id, caption=caption)
        else:
            png = ctx.poster_service.render_memory_card(top.checkin, top.years_ago)
            await message.answer_photo(
                photo=BufferedInputFile(png, filename="memory.png"),
                caption=caption,
            )
    else:
        await message.answer(
            "На сегодняшний день прошлых воспоминаний пока нет — "
            "через год здесь появятся сегодняшние метки!"
        )

    await message.answer(
        _settings_text(user.reminders_enabled, user.reminder_hour, user.timezone_offset_min),
        parse_mode="HTML",
        reply_markup=memories_settings_kb(
            user.reminders_enabled, user.reminder_hour, user.timezone_offset_min
        ),
    )


@router.callback_query(F.data == "mem_toggle")
async def cb_mem_toggle(call: CallbackQuery, ctx: AppContext) -> None:
    if not call.from_user or not call.message:
        return
    user = await ctx.users.upsert_user(call.from_user.id)
    updated = await ctx.users.update_reminder_settings(
        user.telegram_id,
        reminders_enabled=not user.reminders_enabled,
    )
    if updated is None:
        return
    await call.answer("Обновлено")
    await call.message.edit_text(
        _settings_text(
            updated.reminders_enabled, updated.reminder_hour, updated.timezone_offset_min
        ),
        parse_mode="HTML",
        reply_markup=memories_settings_kb(
            updated.reminders_enabled, updated.reminder_hour, updated.timezone_offset_min
        ),
    )


@router.callback_query(F.data.startswith("mem_h:"))
async def cb_mem_hour(call: CallbackQuery, ctx: AppContext) -> None:
    if not call.from_user or not call.data or not call.message:
        return
    hour = int(call.data.split(":", 1)[1])
    updated = await ctx.users.update_reminder_settings(call.from_user.id, reminder_hour=hour)
    if updated is None:
        return
    await call.answer(f"Время: {hour:02d}:00")
    await call.message.edit_text(
        _settings_text(
            updated.reminders_enabled, updated.reminder_hour, updated.timezone_offset_min
        ),
        parse_mode="HTML",
        reply_markup=memories_settings_kb(
            updated.reminders_enabled, updated.reminder_hour, updated.timezone_offset_min
        ),
    )


@router.callback_query(F.data.startswith("mem_tz:"))
async def cb_mem_tz(call: CallbackQuery, ctx: AppContext) -> None:
    if not call.from_user or not call.data or not call.message:
        return
    offset_min = int(call.data.split(":", 1)[1])
    updated = await ctx.users.update_reminder_settings(
        call.from_user.id, timezone_offset_min=offset_min
    )
    if updated is None:
        return
    await call.answer(f"Часовой пояс: UTC+{offset_min // 60}")
    await call.message.edit_text(
        _settings_text(
            updated.reminders_enabled, updated.reminder_hour, updated.timezone_offset_min
        ),
        parse_mode="HTML",
        reply_markup=memories_settings_kb(
            updated.reminders_enabled, updated.reminder_hour, updated.timezone_offset_min
        ),
    )
