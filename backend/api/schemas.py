"""Pydantic v2 request/response DTOs for the LifeMap Mini App REST API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class UserProfileDTO(BaseModel):
    telegram_id: int
    username: str | None = None
    first_name: str | None = None
    timezone_offset_min: int
    reminder_hour: int
    reminders_enabled: bool
    dev_mode: bool = False


class ExtremePointDTO(BaseModel):
    checkin_id: int
    label: str
    lat: float
    lon: float
    local_date: str


class DistrictStatsDTO(BaseModel):
    anchor_lat: float
    anchor_lon: float
    radius_m: float
    unlocked_in_district: int
    total_in_district: int
    percent: float


class TopPlaceDTO(BaseModel):
    label: str
    count: int


class StatsDTO(BaseModel):
    countries_count: int
    regions_count: int
    cities_count: int
    checkins_count: int
    grid_cells_count: int
    total_route_km: float
    northernmost: ExtremePointDTO | None = None
    southernmost: ExtremePointDTO | None = None
    top_places: list[TopPlaceDTO]
    district: DistrictStatsDTO | None = None


class CheckinDTO(BaseModel):
    id: int
    lat: float
    lon: float
    place_name: str | None = None
    note: str | None = None
    has_photo: bool
    photo_url: str | None = None
    country_code: str | None = None
    country_name: str | None = None
    region_code: str | None = None
    region_name: str | None = None
    city_name: str | None = None
    grid_cell_id: str
    created_at: str
    local_date: str


class WishlistDTO(BaseModel):
    id: int
    lat: float
    lon: float
    title: str | None = None
    note: str | None = None
    country_code: str | None = None
    city_name: str | None = None
    status: str
    created_at: str


class PrivacyZoneDTO(BaseModel):
    id: int
    label: str
    lat: float
    lon: float
    radius_m: int


class MemoryDTO(BaseModel):
    checkin: CheckinDTO
    years_ago: int
    label_ru: str


class MapStateDTO(BaseModel):
    user: UserProfileDTO
    selected_year: str
    available_years: list[int]
    stats: StatsDTO
    unlocked_countries_geojson: dict[str, Any]
    unlocked_regions_geojson: dict[str, Any]
    unlocked_grid_geojson: dict[str, Any]
    fog_countries_geojson: dict[str, Any]
    fog_grid_geojson: dict[str, Any]
    checkins: list[CheckinDTO]
    wishlist: list[WishlistDTO]
    privacy_zones: list[PrivacyZoneDTO]
    memories_today: list[MemoryDTO]


class CreateCheckinRequest(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    place_name: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=1000)


class UpdateCheckinRequest(BaseModel):
    place_name: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=1000)


class CreateCheckinResponse(BaseModel):
    checkin: CheckinDTO
    is_new_country: bool
    is_new_region: bool
    is_new_city: bool
    is_new_cell: bool
    summary_text: str


class CreateWishlistRequest(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    title: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=500)


class NearbyPickDTO(BaseModel):
    item: WishlistDTO
    distance_km: float
    distance_label: str
    bearing_arrow: str
    bearing_label: str
    total_candidates: int


class CreatePrivacyZoneRequest(BaseModel):
    label: str = Field(default="Дом", min_length=1, max_length=40)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    radius_m: int = Field(default=1000, ge=100, le=10000)


class UpdateReminderSettingsRequest(BaseModel):
    reminders_enabled: bool | None = None
    reminder_hour: int | None = Field(default=None, ge=0, le=23)
    timezone_offset_min: int | None = Field(default=None, ge=-720, le=840)
