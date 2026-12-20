"""Wishlist ('Хочу зайти') and 'Случайное место рядом' bot handlers."""

from __future__ import annotations

import re

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from backend.bot.context import AppContext
from backend.bot.keyboards import (
    BTN_NEARBY,
    BTN_WISHLIST,
    location_prompt_kb,
    main_reply_kb,
    nearby_result_kb,
    radius_picker_kb,
    wishlist_menu_kb,
)
from backend.bot.states import NearbyStates, WishlistStates

router = Router(name="wishlist")

_COORDS_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*[,;\s]\s*(-?\d+(?:\.\d+)?)(?:\s+(.+))?\s*$")


@router.message(Command("wishlist"))
@router.message(F.text == BTN_WISHLIST)
async def show_wishlist(message: Message, state: FSMContext, ctx: AppContext) -> None:
    await state.clear()
    if not message.from_user:
        return
    items = await ctx.wishlist.list_by_user(message.from_user.id, status="planned")
    if not items:
        await message.answer(
            "📌 Список «Хочу зайти» пока пуст.\n"
            "Нажми «➕ Добавить место» и скинь координаты кафе, смотровой или района из переписки.",
            reply_markup=wishlist_menu_kb(),
        )
        return
    lines = [f"📌 <b>Хочу зайти ({len(items)})</b>", ""]
    for idx, item in enumerate(items[:8], start=1):
        city = (
            f" · {item.city_name}"
            if item.city_name and item.city_name not in (item.title or "")
            else ""
        )
        note = f" — <i>{item.note[:50]}</i>" if item.note else ""
        lines.append(f"{idx}. <b>{item.title}</b>{city}{note}")
    if len(items) > 8:
        lines.append(f"\n…и ещё {len(items) - 8} на карте в Mini App.")
    await message.answer("\n".join(lines), parse_mode="HTML", reply_markup=wishlist_menu_kb())


@router.callback_query(F.data == "wish:add")
async def cb_wishlist_add(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(WishlistStates.waiting_location)
    await call.answer()
    if call.message:
        await call.message.answer(
            "Скинь геопозицию (или Venue) места «на потом».\n"
            "Можно также написать координаты текстом: "
            "<code>55.7558, 37.6173 Кофейня на углу</code>",
            parse_mode="HTML",
            reply_markup=location_prompt_kb(),
        )


@router.message(WishlistStates.waiting_location, F.venue | F.location)
async def wishlist_receive_location(message: Message, state: FSMContext, ctx: AppContext) -> None:
    if not message.from_user:
        return
    if message.venue is not None:
        lat = message.venue.location.latitude
        lon = message.venue.location.longitude
        title = message.venue.title
    elif message.location is not None:
        lat = message.location.latitude
        lon = message.location.longitude
        title = None
    else:
        return
    await ctx.users.upsert_user(
        message.from_user.id,
        username=message.from_user.username,
        first_name=message.from_user.first_name,
    )
    item = await ctx.wishlist_service.add_item(
        user_id=message.from_user.id,
        lat=lat,
        lon=lon,
        title=title,
    )
    await state.set_state(WishlistStates.waiting_note)
    await state.update_data(wishlist_id=item.id)
    await message.answer(
        f"📌 Сохранено в «Хочу зайти»: <b>{item.title}</b>!\n"
        "Хочешь добавить короткую заметку? Напиши одной строкой или отправь /skip.",
        parse_mode="HTML",
        reply_markup=main_reply_kb(ctx.settings.effective_webapp_url),
    )


@router.message(WishlistStates.waiting_location, F.text)
async def wishlist_receive_coords_text(
    message: Message, state: FSMContext, ctx: AppContext
) -> None:
    if not message.from_user or not message.text:
        return
    if message.text.strip() in {"↩️ Отмена", "/cancel"}:
        await state.clear()
        await message.answer(
            "Отменено.", reply_markup=main_reply_kb(ctx.settings.effective_webapp_url)
        )
        return
    match = _COORDS_RE.match(message.text)
    if not match:
        await message.answer(
            "Отправь точку на карте (скрепка → Геопозиция) "
            "или координаты формата `55.75, 37.61 Название`."
        )
        return
    lat = float(match.group(1))
    lon = float(match.group(2))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        await message.answer("Координаты вне диапазона (-90..90, -180..180).")
        return
    title = match.group(3)
    await ctx.users.upsert_user(
        message.from_user.id,
        username=message.from_user.username,
        first_name=message.from_user.first_name,
    )
    item = await ctx.wishlist_service.add_item(
        user_id=message.from_user.id,
        lat=lat,
        lon=lon,
        title=title,
    )
    await state.clear()
    await message.answer(
        f"📌 Сохранено в «Хочу зайти»: <b>{item.title}</b>!",
        parse_mode="HTML",
        reply_markup=main_reply_kb(ctx.settings.effective_webapp_url),
    )


@router.message(WishlistStates.waiting_note, Command("skip"))
async def wishlist_skip_note(message: Message, state: FSMContext, ctx: AppContext) -> None:
    await state.clear()
    await message.answer("Готово!", reply_markup=main_reply_kb(ctx.settings.effective_webapp_url))


@router.message(WishlistStates.waiting_note, F.text)
async def wishlist_save_note(message: Message, state: FSMContext, ctx: AppContext) -> None:
    if not message.from_user or not message.text:
        return
    data = await state.get_data()
    wishlist_id = data.get("wishlist_id")
    await state.clear()
    if wishlist_id:
        await ctx.wishlist.update_note(message.from_user.id, int(wishlist_id), message.text.strip())
    await message.answer(
        "📝 Заметка добавлена к плану!",
        reply_markup=main_reply_kb(ctx.settings.effective_webapp_url),
    )


@router.message(Command("nearby"))
@router.message(F.text == BTN_NEARBY)
async def cmd_nearby(message: Message, state: FSMContext) -> None:
    await state.set_state(NearbyStates.waiting_location)
    await message.answer(
        "🎲 Скинь текущую геопозицию — вытащу случайную сохранёнку из «Хочу зайти» рядом с тобой!",
        reply_markup=location_prompt_kb(),
    )


@router.callback_query(F.data == "wish:nearby")
async def cb_nearby(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(NearbyStates.waiting_location)
    await call.answer()
    if call.message:
        await call.message.answer(
            "🎲 Скинь текущую геопозицию — подберу случайное место рядом!",
            reply_markup=location_prompt_kb(),
        )


@router.message(NearbyStates.waiting_location, F.location | F.venue)
async def nearby_receive_location(message: Message, state: FSMContext, ctx: AppContext) -> None:
    loc = message.venue.location if message.venue else message.location
    if loc is None:
        return
    await state.update_data(nearby_lat=loc.latitude, nearby_lon=loc.longitude)
    await state.set_state(None)
    await message.answer(
        "Выбери радиус поиска:",
        reply_markup=radius_picker_kb(),
    )
    # Restore main keyboard hint discreetly on selection


@router.callback_query(F.data.startswith("nearby_r:"))
@router.callback_query(F.data.startswith("nearby_reroll:"))
async def cb_pick_nearby(call: CallbackQuery, state: FSMContext, ctx: AppContext) -> None:
    if not call.from_user or not call.data:
        return
    parts = call.data.split(":")
    radius_key = parts[1]
    exclude_id = int(parts[2]) if len(parts) >= 3 else None

    data = await state.get_data()
    lat = data.get("nearby_lat")
    lon = data.get("nearby_lon")
    if lat is None or lon is None:
        await call.answer("Сначала отправь геопозицию через «🎲 Случайное рядом»", show_alert=True)
        return

    radius_val = float(radius_key)
    radius_km = None if radius_val <= 0 else radius_val
    pick = await ctx.wishlist_service.pick_random_nearby(
        user_id=call.from_user.id,
        lat=float(lat),
        lon=float(lon),
        radius_km=radius_km,
        exclude_id=exclude_id,
    )
    if pick is None:
        await call.answer("В этом радиусе пока нет планов")
        if call.message:
            r_txt = f"в радиусе {int(radius_val)} км" if radius_km else "в списке"
            await call.message.answer(
                f"😕 {r_txt.capitalize()} сохранённых точек не нашлось. Попробуй расширить радиус!",
                reply_markup=radius_picker_kb(),
            )
        return

    await call.answer()
    item = pick.item
    note_line = f"\n💬 {item.note}" if item.note else ""
    text = (
        f"🎲 <b>Выпало место рядом!</b>\n"
        f"📌 <b>{item.title}</b>\n"
        f"📏 {pick.distance_label} ({pick.bearing_arrow} {pick.bearing_label}) "
        f"· всего вариантов: {pick.total_candidates}"
        f"{note_line}"
    )
    if call.message:
        await call.message.answer(
            text,
            parse_mode="HTML",
            reply_markup=nearby_result_kb(item.id, radius_key),
        )
        await call.message.answer_location(latitude=item.lat, longitude=item.lon)


@router.callback_query(F.data.startswith("wish_visit:"))
async def cb_wish_visit(call: CallbackQuery, ctx: AppContext) -> None:
    if not call.from_user or not call.data:
        return
    wishlist_id = int(call.data.split(":", 1)[1])
    result = await ctx.wishlist_service.promote_to_checkin(
        user_id=call.from_user.id,
        wishlist_id=wishlist_id,
        username=call.from_user.username,
        first_name=call.from_user.first_name,
    )
    if result is None:
        await call.answer("Точка не найдена", show_alert=True)
        return
    await call.answer("Отмечено как посещённое!")
    if call.message:
        await call.message.answer(
            result.summary_text,
            reply_markup=main_reply_kb(ctx.settings.effective_webapp_url),
        )


@router.callback_query(F.data.startswith("wish_del:"))
async def cb_wish_delete(call: CallbackQuery, ctx: AppContext) -> None:
    if not call.from_user or not call.data:
        return
    wishlist_id = int(call.data.split(":", 1)[1])
    deleted = await ctx.wishlist.delete(call.from_user.id, wishlist_id)
    if deleted:
        await call.answer("Удалено")
        if call.message:
            await call.message.edit_text("🗑 Место убрано из списка «Хочу зайти».")
    else:
        await call.answer("Уже удалено", show_alert=True)
