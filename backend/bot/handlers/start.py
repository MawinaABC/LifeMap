"""/start, /help, and fallback 'Моя карта' button handlers."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from backend.bot.context import AppContext
from backend.bot.keyboards import BTN_MAP, main_reply_kb

router = Router(name="start")


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, ctx: AppContext) -> None:
    await state.clear()
    if message.from_user:
        await ctx.users.upsert_user(
            message.from_user.id,
            username=message.from_user.username,
            first_name=message.from_user.first_name,
        )
    text = (
        "🗺 <b>LifeMap — твоя «Скретч-карта жизни»</b>\n\n"
        "Никаких нейросетей и платных API: только открытые карты Natural Earth, "
        "честная геометрия и твои реальные отметки.\n\n"
        "<b>Как пользоваться за 5 секунд:</b>\n"
        "• Просто отправь мне геопозицию (или нажми <i>📍 Отметиться здесь</i>) — "
        "сразу засчитаю точку, открою страну/регион и квадрат 500×500 м.\n"
        "• Хочешь добавить фото или заметку? Дошли их следующим сообщением в течение 10 минут "
        "(или ответь реплаем на карточку метки).\n\n"
        "<b>Что ещё внутри:</b>\n"
        "📌 <b>Хочу зайти</b> — сохраняй места «на потом», а потом жми <i>🎲 Случайное рядом</i>.\n"
        "🕰 <b>В этот день год назад</b> — /memories\n"
        "🖼 <b>Постер итогов</b> — /poster (0 ₽, с защитой приватных зон)\n"
        "🛡 <b>Приватность</b> — /privacy (скрывает Дом/Работа на постерах)"
    )
    await message.answer(
        text,
        parse_mode="HTML",
        reply_markup=main_reply_kb(ctx.settings.effective_webapp_url),
    )


@router.message(Command("help"))
async def cmd_help(message: Message, ctx: AppContext) -> None:
    await message.answer(
        "📍 Отправь геопозицию — мгновенный чек-ин.\n"
        "📸 Фото или текст в течение 10 мин — прикрепится к последней метке.\n"
        "↩️ Реплай на карточку старой метки — обновит именно её.\n\n"
        "Команды: /wishlist, /nearby, /poster, /memories, /privacy",
        reply_markup=main_reply_kb(ctx.settings.effective_webapp_url),
    )


@router.message(F.text == BTN_MAP)
async def btn_map_fallback(message: Message, ctx: AppContext) -> None:
    url = ctx.settings.effective_webapp_url
    if url and url.startswith("https://"):
        await message.answer(
            f"Открывай свою интерактивную скретч-карту: {url}",
            reply_markup=main_reply_kb(url),
        )
    else:
        await message.answer(
            "Интерактивная карта (Telegram Mini App) заработает сразу после указания HTTPS-адреса "
            "в <code>WEBAPP_URL</code> (на Railway подставится автоматически из домена).",
            parse_mode="HTML",
            reply_markup=main_reply_kb(url),
        )


@router.message(F.text == "↩️ Отмена")
async def cancel_any(message: Message, state: FSMContext, ctx: AppContext) -> None:
    await state.clear()
    await message.answer(
        "Действие отменено.",
        reply_markup=main_reply_kb(ctx.settings.effective_webapp_url),
    )
