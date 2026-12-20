"""Factory for aiogram Bot and Dispatcher with persistent SQL FSM storage."""

from __future__ import annotations

from typing import TYPE_CHECKING

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from backend.bot.context import AppContext
from backend.bot.fsm_storage import SqlFSMStorage
from backend.bot.handlers import checkin, memories, poster, privacy, start, wishlist

if TYPE_CHECKING:
    from backend.db.database import Database


def build_dispatcher(ctx: AppContext, *, db: Database | None = None) -> Dispatcher:
    storage = SqlFSMStorage(db) if db is not None else MemoryStorage()
    dp = Dispatcher(storage=storage)
    dp.workflow_data["ctx"] = ctx

    # Specific command & FSM routers MUST precede the fallback default-state checkin router
    routers = (
        start.router,
        wishlist.router,
        privacy.router,
        poster.router,
        memories.router,
        checkin.router,
    )
    for router in routers:
        if router._parent_router is not None:
            router._parent_router = None
        dp.include_router(router)
    return dp


def build_bot(token: str) -> Bot:
    return Bot(
        token=token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
