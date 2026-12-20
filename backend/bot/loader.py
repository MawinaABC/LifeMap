"""Factory for aiogram Bot and Dispatcher with properly ordered routers."""

from __future__ import annotations

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from backend.bot.context import AppContext
from backend.bot.handlers import checkin, memories, poster, privacy, start, wishlist


def build_dispatcher(ctx: AppContext) -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    dp.workflow_data["ctx"] = ctx

    # Specific command & FSM routers MUST precede the fallback default-state checkin router
    dp.include_router(start.router)
    dp.include_router(wishlist.router)
    dp.include_router(privacy.router)
    dp.include_router(poster.router)
    dp.include_router(memories.router)
    dp.include_router(checkin.router)
    return dp


def build_bot(token: str) -> Bot:
    return Bot(
        token=token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
