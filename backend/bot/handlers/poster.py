"""/poster handler — renders local Pillow PNG posters (0 RUB) with privacy masking toggle."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from backend.bot.context import AppContext
from backend.bot.keyboards import BTN_POSTER, poster_options_kb
from backend.services.memories_service import user_local_datetime

router = Router(name="poster")

_MONTHS_RU = (
    "",
    "Январь",
    "Февраль",
    "Март",
    "Апрель",
    "Май",
    "Июнь",
    "Июль",
    "Август",
    "Сентябрь",
    "Октябрь",
    "Ноябрь",
    "Декабрь",
)


def _poster_prompt_text() -> str:
    return (
        "🖼 <b>Постер итогов (0 ₽, оффлайн-рендер)</b>\n"
        "Выбери период, формат и защиту приватных зон «Дом/Работа» (по умолчанию включена):"
    )


@router.message(Command("poster"))
@router.message(F.text == BTN_POSTER)
async def cmd_poster(message: Message) -> None:
    await message.answer(
        _poster_prompt_text(),
        parse_mode="HTML",
        reply_markup=poster_options_kb(period="year", fmt="stories", mask_private=True),
    )


@router.callback_query(F.data.startswith("pst_set:"))
async def cb_poster_set(call: CallbackQuery) -> None:
    if not call.data or not call.message:
        return
    _, period, fmt, m_flag = call.data.split(":")
    await call.answer()
    await call.message.edit_reply_markup(
        reply_markup=poster_options_kb(period=period, fmt=fmt, mask_private=(m_flag == "1"))
    )


@router.callback_query(F.data.startswith("pst_go:"))
async def cb_poster_generate(call: CallbackQuery, ctx: AppContext) -> None:
    if not call.from_user or not call.data or not call.message:
        return
    _, period, fmt, m_flag = call.data.split(":")
    mask_private = m_flag == "1"
    await call.answer("Рисую постер локально…")

    user = await ctx.users.upsert_user(call.from_user.id)
    local_dt = user_local_datetime(user.timezone_offset_min, datetime.now(UTC))

    if period == "month":
        since = f"{local_dt.year:04d}-{local_dt.month:02d}-01"
        checkins = await ctx.checkins.list_by_user(
            user.telegram_id, since_date=since, ascending=True
        )
        label = f"{_MONTHS_RU[local_dt.month]} {local_dt.year}"
    elif period == "year":
        checkins = await ctx.checkins.list_by_user(
            user.telegram_id, year=local_dt.year, ascending=True
        )
        label = f"ИТОГИ {local_dt.year}"
    else:
        checkins = await ctx.checkins.list_by_user(user.telegram_id, ascending=True)
        label = "АТЛАС ЖИЗНИ"

    zones = await ctx.privacy_zones.list_by_user(user.telegram_id)
    png_bytes = await asyncio.to_thread(
        ctx.poster_service.render_summary_poster,
        checkins=checkins,
        privacy_zones=zones,
        period_label=label,
        fmt=("feed" if fmt == "feed" else "stories"),
        theme="dark",
        mask_private=mask_private,
    )
    privacy_note = " · зоны «Дом/Работа» скрыты" if (mask_private and zones) else ""
    await call.message.answer_photo(
        photo=BufferedInputFile(png_bytes, filename=f"lifemap_{period}_{fmt}.png"),
        caption=f"🗺 LifeMap — {label}{privacy_note}\nNatural Earth (CC0) · 0 ₽ без ИИ.",
    )
