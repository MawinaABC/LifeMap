"""Container for shared backend dependencies injected into aiogram handlers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.config import Settings
    from backend.db.repositories import (
        CheckinRepository,
        PrivacyZoneRepository,
        UserRepository,
        WishlistRepository,
    )
    from backend.services.checkin_service import CheckinService
    from backend.services.memories_service import MemoriesService
    from backend.services.poster_service import PosterService
    from backend.services.wishlist_service import WishlistService


@dataclass(slots=True)
class AppContext:
    settings: Settings
    users: UserRepository
    checkins: CheckinRepository
    wishlist: WishlistRepository
    privacy_zones: PrivacyZoneRepository
    checkin_service: CheckinService
    wishlist_service: WishlistService
    memories_service: MemoriesService
    poster_service: PosterService
