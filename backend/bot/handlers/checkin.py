"""Instant 5-second check-in handlers (location/venue + follow-up photo/note attachment)."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.types import CallbackQuery, Message

from backend.bot.context import AppContext
from backend.bot.keyboards import MENU_BUTTON_TEXTS, checkin_card_kb

router = Router(name="checkin")


@router.message(StateFilter(None), F.venue | F.location)
async def handle_instant_checkin(message: Message, ctx: AppContext) -> None:
    if not message.from_user:
        return
    if message.venue is not None:
        lat = message.venue.location.latitude
        lon = message.venue.location.longitude
        place_name = message.venue.title
    elif message.location is not None:
        lat = message.location.latitude
        lon = message.location.longitude
        place_name = None
    else:
        return

    result = await ctx.checkin_service.record_checkin(
        user_id=message.from_user.id,
        lat=lat,
        lon=lon,
        username=message.from_user.username,
        first_name=message.from_user.first_name,
        place_name=place_name,
    )
    sent = await message.answer(
        result.summary_text,
        reply_markup=checkin_card_kb(result.checkin.id, ctx.settings.effective_webapp_url),
    )
    await ctx.checkins.set_bot_message_id(message.from_user.id, result.checkin.id, sent.message_id)


@router.callback_query(F.data.startswith("del_chk:"))
async def cb_delete_checkin(call: CallbackQuery, ctx: AppContext) -> None:
    if not call.from_user or not call.data:
        return
    try:
        checkin_id = int(call.data.split(":", 1)[1])
    except ValueError:
        await call.answer("Некорректный ID", show_alert=True)
        return
    deleted = await ctx.checkins.delete(call.from_user.id, checkin_id)
    if deleted:
        await call.answer("Отметка удалена")
        if call.message:
            await call.message.edit_text("🗑 Отметка удалена.")
    else:
        await call.answer("Отметка уже удалена", show_alert=True)


@router.callback_query(F.data.startswith("mv_wish:"))
async def cb_move_to_wishlist(call: CallbackQuery, ctx: AppContext) -> None:
    if not call.from_user or not call.data:
        return
    try:
        checkin_id = int(call.data.split(":", 1)[1])
    except ValueError:
        await call.answer("Некорректный ID", show_alert=True)
        return
    item = await ctx.checkin_service.move_checkin_to_wishlist(call.from_user.id, checkin_id)
    if item is None:
        await call.answer("Отметка не найдена", show_alert=True)
        return
    await call.answer("Перенесено в «Хочу зайти»")
    if call.message:
        await call.message.edit_text(
            f"📌 Перенесено в «Хочу зайти»: <b>{item.title}</b>\n"
            "Как соберёшься туда — найди через «🎲 Случайное рядом»!",
            parse_mode="HTML",
        )


@router.message(StateFilter(None), F.photo)
async def handle_followup_photo(message: Message, ctx: AppContext) -> None:
    if not message.from_user or not message.photo:
        return
    photo_id = message.photo[-1].file_id
    reply_msg_id = message.reply_to_message.message_id if message.reply_to_message else None
    updated = await ctx.checkin_service.attach_followup(
        user_id=message.from_user.id,
        note=message.caption,
        photo_file_id=photo_id,
        reply_to_bot_msg_id=reply_msg_id,
    )
    if updated is None:
        await message.answer(
            "Чтобы сохранить фото на карту, сначала отправь геопозицию "
            "(или ответь реплаем на карточку нужной метки)."
        )
        return
    extra = " и заметка" if message.caption else ""
    where = updated.city_name or updated.country_name or "точка"
    await message.answer(f"📸 Фото{extra} прикреплено к метке #{updated.id} ({where})!")


@router.message(StateFilter(None), F.text)
async def handle_followup_text(message: Message, ctx: AppContext) -> None:
    if not message.from_user or not message.text:
        return
    text = message.text.strip()
    if not text or text.startswith("/") or text in MENU_BUTTON_TEXTS:
        return
    reply_msg_id = message.reply_to_message.message_id if message.reply_to_message else None
    updated = await ctx.checkin_service.attach_followup(
        user_id=message.from_user.id,
        note=text,
        reply_to_bot_msg_id=reply_msg_id,
    )
    if updated is None:
        await message.answer(
            "Отправь геопозицию — я мгновенно отмечу точку на скретч-карте! "
            "А заметки прикрепляются в течение 10 минут после метки или реплаем на её карточку."
        )
        return
    await message.answer(f"📝 Заметка сохранена к метке #{updated.id}: «{text[:120]}»")
