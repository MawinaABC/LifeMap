"""Tests for Natural Earth offline spatial lookups and fog-of-war polygons."""

from __future__ import annotations

from shapely.geometry import Point, shape

from backend.geo.natural_earth import NaturalEarthIndex


def test_resolve_inside_country_region_city(geo_index: NaturalEarthIndex) -> None:
    loc = geo_index.resolve(55.7558, 37.6173)
    assert loc.country_code == "RU"
    assert loc.country_name == "Россия"
    assert loc.region_code == "RUS-2365"
    assert loc.region_name == "Москва"
    assert loc.city_name == "Москва"


def test_resolve_coastal_fallback(geo_index: NaturalEarthIndex) -> None:
    # Slightly outside France box (west of -5.0 by 0.08 deg ~8 km)
    loc = geo_index.resolve(48.85, -5.08)
    assert loc.country_code == "FR"
    assert loc.country_name == "Франция"


def test_resolve_open_ocean_returns_none(geo_index: NaturalEarthIndex) -> None:
    loc = geo_index.resolve(0.0, -30.0)
    assert loc.country_code is None
    assert loc.region_code is None
    assert loc.city_name is None


def test_fog_geojson_cuts_out_unlocked_country(geo_index: NaturalEarthIndex) -> None:
    ru_geoms = geo_index.get_country_display_geoms({"RU"})
    fog_fc = geo_index.build_fog_geojson([g for _, g in ru_geoms.values()])
    assert len(fog_fc["features"]) == 1
    fog_geom = shape(fog_fc["features"][0]["geometry"])
    assert fog_geom.is_valid
    # Moscow is unlocked -> NOT covered by fog
    assert not fog_geom.contains(Point(37.6173, 55.7558))
    # Paris is locked -> covered by fog
    assert fog_geom.contains(Point(2.3522, 48.8566))
