"""Tests for true-ground-size 500m grid, district coverage, and fog cutouts."""

from __future__ import annotations

from shapely.geometry import Point, shape

from backend.geo.grid import (
    build_grid_fog_geojson,
    cell_id_to_cell,
    district_coverage,
    lat_lon_to_cell,
)
from backend.geo.metrics import haversine_km


def test_grid_cell_roundtrip_and_ground_size() -> None:
    for lat, lon in [(0.0, 0.0), (55.7558, 37.6173)]:
        cell = lat_lon_to_cell(lat, lon)
        restored = cell_id_to_cell(cell.cell_id)
        assert restored == cell
        height_m = haversine_km(cell.min_lat, cell.center_lon, cell.max_lat, cell.center_lon) * 1000
        width_m = haversine_km(cell.center_lat, cell.min_lon, cell.center_lat, cell.max_lon) * 1000
        assert 480 <= height_m <= 520
        assert 480 <= width_m <= 520


def test_district_coverage_percent() -> None:
    c1 = lat_lon_to_cell(55.7558, 37.6173)
    c2 = lat_lon_to_cell(55.7608, 37.6173)
    far = lat_lon_to_cell(55.90, 37.90)  # > 3 km away
    stats = district_coverage(
        {c1.cell_id, c2.cell_id, far.cell_id}, 55.7558, 37.6173, radius_m=3000
    )
    assert stats.unlocked_in_district == 2
    assert 95 <= stats.total_in_district <= 130
    assert 1.0 <= stats.percent <= 3.0


def test_grid_fog_fuses_adjacent_cells() -> None:
    c1 = lat_lon_to_cell(55.7558, 37.6173)
    c2 = lat_lon_to_cell(55.7558, 37.6255)
    c3 = lat_lon_to_cell(55.7603, 37.6173)
    fog_fc = build_grid_fog_geojson({c1.cell_id, c2.cell_id, c3.cell_id})
    fog_geom = shape(fog_fc["features"][0]["geometry"])
    assert fog_geom.is_valid
    assert not fog_geom.contains(Point(c1.center_lon, c1.center_lat))
    assert not fog_geom.contains(Point(c3.center_lon, c3.center_lat))
    assert fog_geom.contains(Point(2.3522, 48.8566))
