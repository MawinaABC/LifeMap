"""Wishlist ('Хочу зайти') and Haversine random-nearby spot picker."""

from __future__ import annotations

import random
from dataclasses import dataclass

from backend.db.repositories import WishlistRepository, WishlistRow
from backend.geo.metrics import bearing_compass_ru, format_distance_ru, haversine_km
from backend.geo.natural_earth import NaturalEarthIndex
from backend.services.checkin_service import CheckinResult, CheckinService


@dataclass(slots=True)
class NearbyPick:
    item: WishlistRow
    distance_km: float
    distance_label: str
    bearing_arrow: str
    bearing_label: str
    total_candidates: int


class WishlistService:
    def __init__(
        self,
        *,
        wishlist: WishlistRepository,
        geo_index: NaturalEarthIndex,
        checkin_service: CheckinService,
    ) -> None:
        self.wishlist = wishlist
        self.geo_index = geo_index
        self.checkin_service = checkin_service

    async def add_item(
        self,
        *,
        user_id: int,
        lat: float,
        lon: float,
        title: str | None = None,
        note: str | None = None,
        photo_file_id: str | None = None,
    ) -> WishlistRow:
        geo = self.geo_index.resolve(lat, lon)
        clean_title = title.strip() if title else None
        if not clean_title:
            clean_title = geo.city_name or geo.region_name or geo.country_name or "Точка на потом"
        return await self.wishlist.create(
            user_id=user_id,
            lat=float(lat),
            lon=float(lon),
            title=clean_title,
            note=(note.strip() if note else None),
            photo_file_id=photo_file_id,
            country_code=geo.country_code,
            city_name=geo.city_name,
        )

    async def pick_random_nearby(
        self,
        *,
        user_id: int,
        lat: float,
        lon: float,
        radius_km: float | None = 3.0,
        exclude_id: int | None = None,
        rng: random.Random | None = None,
    ) -> NearbyPick | None:
        planned = await self.wishlist.list_by_user(user_id, status="planned")
        if not planned:
            return None

        candidates: list[tuple[WishlistRow, float]] = []
        for item in planned:
            dist = haversine_km(lat, lon, item.lat, item.lon)
            if radius_km is None or radius_km <= 0 or dist <= radius_km:
                candidates.append((item, dist))

        if not candidates:
            return None

        total = len(candidates)
        pool = candidates
        if exclude_id is not None and total >= 2:
            filtered = [c for c in candidates if c[0].id != exclude_id]
            if filtered:
                pool = filtered

        picker = rng or random.Random()
        chosen, dist_km = picker.choice(pool)
        arrow, dir_label = bearing_compass_ru(lat, lon, chosen.lat, chosen.lon)
        return NearbyPick(
            item=chosen,
            distance_km=round(dist_km, 2),
            distance_label=format_distance_ru(dist_km),
            bearing_arrow=arrow,
            bearing_label=dir_label,
            total_candidates=total,
        )

    async def promote_to_checkin(
        self,
        *,
        user_id: int,
        wishlist_id: int,
        username: str | None = None,
        first_name: str | None = None,
    ) -> CheckinResult | None:
        item = await self.wishlist.get_by_id(user_id, wishlist_id)
        if item is None:
            return None
        result = await self.checkin_service.record_checkin(
            user_id=user_id,
            lat=item.lat,
            lon=item.lon,
            username=username,
            first_name=first_name,
            place_name=item.title,
            note=item.note,
            photo_file_id=item.photo_file_id,
        )
        await self.wishlist.mark_visited(user_id, wishlist_id, result.checkin.id)
        return result
