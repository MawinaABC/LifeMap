"""Shared offline pytest fixtures (synthetic Natural Earth GeoJSON + temp SQLite DB)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from shapely.geometry import box, mapping

from backend.config import Settings
from backend.db.database import Database
from backend.db.repositories import (
    CheckinRepository,
    PrivacyZoneRepository,
    UserRepository,
    WishlistRepository,
)
from backend.geo.natural_earth import NaturalEarthIndex
from backend.services.checkin_service import CheckinService
from backend.services.memories_service import MemoriesService
from backend.services.poster_service import PosterService
from backend.services.wishlist_service import WishlistService


@pytest.fixture
def synthetic_geo_dir(tmp_path: Path) -> Path:
    geo_dir = tmp_path / "geo"
    geo_dir.mkdir(parents=True)

    countries = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"code": "RU", "name_ru": "Россия", "name_en": "Russia"},
                "geometry": mapping(box(30.0, 50.0, 55.0, 65.0)),
            },
            {
                "type": "Feature",
                "properties": {"code": "FR", "name_ru": "Франция", "name_en": "France"},
                "geometry": mapping(box(-5.0, 42.0, 8.0, 51.0)),
            },
            {
                "type": "Feature",
                "properties": {"code": "KZ", "name_ru": "Казахстан", "name_en": "Kazakhstan"},
                "geometry": mapping(box(60.0, 40.0, 85.0, 55.0)),
            },
        ],
    }
    regions = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "code": "RUS-2365",
                    "country_code": "RU",
                    "name_ru": "Москва",
                    "name_en": "Moscow",
                },
                "geometry": mapping(box(37.0, 55.2, 38.2, 56.2)),
            },
            {
                "type": "Feature",
                "properties": {
                    "code": "FRA-5333",
                    "country_code": "FR",
                    "name_ru": "Париж",
                    "name_en": "Paris",
                },
                "geometry": mapping(box(1.8, 48.5, 2.8, 49.2)),
            },
        ],
    }
    cities = [
        {
            "name_ru": "Москва",
            "name_en": "Moscow",
            "country_code": "RU",
            "lat": 55.7558,
            "lon": 37.6173,
            "pop": 12000000,
        },
        {
            "name_ru": "Санкт-Петербург",
            "name_en": "Saint Petersburg",
            "country_code": "RU",
            "lat": 59.9343,
            "lon": 30.3351,
            "pop": 5000000,
        },
        {
            "name_ru": "Париж",
            "name_en": "Paris",
            "country_code": "FR",
            "lat": 48.8566,
            "lon": 2.3522,
            "pop": 11000000,
        },
        {
            "name_ru": "Алма-Ата",
            "name_en": "Almaty",
            "country_code": "KZ",
            "lat": 43.2389,
            "lon": 76.8897,
            "pop": 2000000,
        },
    ]

    for fname in ("countries_index.geojson", "countries_display.geojson"):
        (geo_dir / fname).write_text(json.dumps(countries, ensure_ascii=False), encoding="utf-8")
    for fname in ("regions_index.geojson", "regions_display.geojson"):
        (geo_dir / fname).write_text(json.dumps(regions, ensure_ascii=False), encoding="utf-8")
    (geo_dir / "cities.json").write_text(json.dumps(cities, ensure_ascii=False), encoding="utf-8")
    return geo_dir


@pytest.fixture
def geo_index(synthetic_geo_dir: Path) -> NaturalEarthIndex:
    return NaturalEarthIndex(synthetic_geo_dir)


@pytest.fixture
async def db(tmp_path: Path) -> Database:
    database = Database(tmp_path / "test.db")
    await database.connect()
    try:
        yield database
    finally:
        await database.close()


@pytest.fixture
def test_settings(tmp_path: Path, synthetic_geo_dir: Path) -> Settings:
    return Settings(
        bot_token="123456:TEST_BOT_TOKEN_SECRET",
        bot_mode="polling",
        webhook_secret="wh_secret_123",
        webapp_url="https://lifemap-test.up.railway.app",
        db_path=tmp_path / "app.db",
        geo_data_dir=synthetic_geo_dir,
        fonts_dir=Path("assets/fonts"),
        webapp_dist_dir=tmp_path / "empty_dist",
        dev_mode=False,
    )


@pytest.fixture
def services(db: Database, geo_index: NaturalEarthIndex):
    users = UserRepository(db)
    checkins = CheckinRepository(db)
    wishlist = WishlistRepository(db)
    zones = PrivacyZoneRepository(db)
    memories = MemoriesService(checkins, users)
    checkin_svc = CheckinService(
        users=users,
        checkins=checkins,
        wishlist=wishlist,
        privacy_zones=zones,
        geo_index=geo_index,
        memories=memories,
    )
    wishlist_svc = WishlistService(
        wishlist=wishlist,
        geo_index=geo_index,
        checkin_service=checkin_svc,
    )
    poster_svc = PosterService(geo_index, fonts_dir="assets/fonts")
    return {
        "users": users,
        "checkins": checkins,
        "wishlist": wishlist,
        "zones": zones,
        "memories": memories,
        "checkin_service": checkin_svc,
        "wishlist_service": wishlist_svc,
        "poster_service": poster_svc,
    }
