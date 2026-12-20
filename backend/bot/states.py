"""FSM states for optional multi-step bot flows (wishlist add, nearby search, privacy zone)."""

from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class WishlistStates(StatesGroup):
    waiting_location = State()
    waiting_note = State()


class NearbyStates(StatesGroup):
    waiting_location = State()


class PrivacyStates(StatesGroup):
    waiting_location = State()
    waiting_radius = State()
