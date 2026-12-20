"""/privacy handler — manage private Home/Work zones hidden on exported posters."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from backend.bot.context import AppContext
from backend.bot.keyboards import (
    BTN_PRIVACY,
    location_prompt_kb,
    main_reply_kb,
    privacy_menu_kb,
    privacy_radius_kb,
)
from backend.bot.states import PrivacyStates

router = Router(name="privacy")


async def _render_privacy_menu(
    user_id: int, ctx: AppContext
) -> tuple[str, list[tuple[int, str, int]]]:
    zones = await ctx.privacy_zones.list_by_user(user_id)
    compact = [(z.id, z.label, z.radius_m) for z in zones]
    if zones:
        lines = [
            "🛡 <b>Приватные зоны</b>",
            "Твоя карта всегда видна только тебе. При генерации постера для соцсетей "
            "точки внутри этих кругов автоматически скрываются (счётчики остаются честными):",
            "",
        ]
        for z in zones:
            lines.append(f"• <b>{z.label}</b> — радиус {z.radius_m} м")
    else:
        lines = [
            "🛡 <b>Приватные зоны</b>",
            "Пока зон нет. Добавь «Дом» или «Работа» — и постеры для друзей будут автоматически "
            "скрывать точные координаты и квадраты рядом с ними.",
        ]
    return ("\n".join(lines), compact)


@router.message(Command("privacy"))
@router.message(F.text == BTN_PRIVACY)
async def cmd_privacy(message: Message, state: FSMContext, ctx: AppContext) -> None:
    await state.clear()
    if not message.from_user:
        return
    await ctx.users.upsert_user(message.from_user.id)
    text, compact = await _render_privacy_menu(message.from_user.id, ctx)
    await message.answer(text, parse_mode="HTML", reply_markup=privacy_menu_kb(compact))


@router.callback_query(F.data.startswith("priv_add:"))
async def cb_privacy_add(call: CallbackQuery, state: FSMContext) -> None:
    if not call.data:
        return
    label = call.data.split(":", 1)[1]
    await state.set_state(PrivacyStates.waiting_location)
    await state.update_data(privacy_label=label)
    await call.answer()
    if call.message:
        await call.message.answer(
            f"Отправь геопозицию центра зоны «<b>{label}</b>» "
            "(координаты хранятся только в твоём приватном профиле):",
            parse_mode="HTML",
            reply_markup=location_prompt_kb(),
        )


@router.message(PrivacyStates.waiting_location, F.location | F.venue)
async def privacy_receive_location(message: Message, state: FSMContext) -> None:
    loc = message.venue.location if message.venue else message.location
    if loc is None:
        return
    await state.update_data(privacy_lat=loc.latitude, privacy_lon=loc.longitude)
    await state.set_state(PrivacyStates.waiting_radius)
    await message.answer(
        "Выбери радиус скрытия вокруг этой точки:", reply_markup=privacy_radius_kb()
    )


@router.callback_query(PrivacyStates.waiting_radius, F.data.startswith("priv_r:"))
async def cb_privacy_radius(call: CallbackQuery, state: FSMContext, ctx: AppContext) -> None:
    if not call.from_user or not call.data:
        return
    radius_m = int(call.data.split(":", 1)[1])
    data = await state.get_data()
    lat = data.get("privacy_lat")
    lon = data.get("privacy_lon")
    label = str(data.get("privacy_label") or "Дом")
    await state.clear()
    if lat is None or lon is None:
        await call.answer("Не найдены координаты, попробуй ещё раз.", show_alert=True)
        return
    await ctx.users.upsert_user(call.from_user.id)
    await ctx.privacy_zones.create(
        user_id=call.from_user.id,
        label=label,
        lat=float(lat),
        lon=float(lon),
        radius_m=radius_m,
    )
    await call.answer("Зона сохранена")
    if call.message:
        await call.message.answer(
            f"🛡 Зона «<b>{label}</b>» (радиус {radius_m} м) добавлена! "
            "Теперь постеры будут скрывать точки внутри этого круга по умолчанию.",
            parse_mode="HTML",
            reply_markup=main_reply_kb(ctx.settings.effective_webapp_url),
        )


@router.callback_query(F.data.startswith("priv_del:"))
async def cb_privacy_delete(call: CallbackQuery, ctx: AppContext) -> None:
    if not call.from_user or not call.data:
        return
    zone_id = int(call.data.split(":", 1)[1])
    await ctx.privacy_zones.delete(call.from_user.id, zone_id)
    await call.answer("Зона удалена")
    if call.message:
        text, compact = await _render_privacy_menu(call.from_user.id, ctx)
        await call.message.edit_text(text, parse_mode="HTML", reply_markup=privacy_menu_kb(compact))
