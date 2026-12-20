"""Distance, compass bearing, and atlas statistics computed with pure geometry."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

from backend.geo.grid import DistrictStats, district_coverage

if TYPE_CHECKING:
    from backend.db.repositories import CheckinRow, PrivacyZoneRow

EARTH_RADIUS_KM = 6371.0088

_COMPASS_RU: list[tuple[str, str]] = [
    ("↑", "С"),
    ("↗", "СВ"),
    ("→", "В"),
    ("↘", "ЮВ"),
    ("↓", "Ю"),
    ("↙", "ЮЗ"),
    ("←", "З"),
    ("↖", "СЗ"),
]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def bearing_compass_ru(lat1: float, lon1: float, lat2: float, lon2: float) -> tuple[str, str]:
    if abs(lat1 - lat2) < 1e-6 and abs(lon1 - lon2) < 1e-6:
        return ("•", "рядом")
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    deg = (math.degrees(math.atan2(y, x)) + 360.0) % 360.0
    idx = int((deg + 22.5) // 45.0) % 8
    return _COMPASS_RU[idx]


def format_distance_ru(km: float) -> str:
    if km < 1.0:
        return f"{int(round(km * 1000))} м"
    if km < 10.0:
        return f"{km:.1f} км"
    return f"{int(round(km))} км"


@dataclass(slots=True, frozen=True)
class ExtremePoint:
    checkin_id: int
    label: str
    lat: float
    lon: float
    local_date: str


@dataclass(slots=True, frozen=True)
class AtlasMetrics:
    countries_count: int
    regions_count: int
    cities_count: int
    checkins_count: int
    grid_cells_count: int
    total_route_km: float
    northernmost: ExtremePoint | None
    southernmost: ExtremePoint | None
    top_places: list[tuple[str, int]]
    district: DistrictStats | None


def _point_label(c: CheckinRow) -> str:
    if c.city_name:
        return c.city_name
    if c.place_name:
        return c.place_name
    if c.region_name:
        return c.region_name
    if c.country_name:
        return c.country_name
    return f"{c.lat:.2f}, {c.lon:.2f}"


def _pick_district_anchor(
    checkins: list[CheckinRow],
    privacy_zones: list[PrivacyZoneRow],
) -> tuple[float, float] | None:
    home_zone = next(
        (z for z in privacy_zones if "дом" in z.label.lower() or "home" in z.label.lower()),
        None,
    )
    if home_zone is not None:
        return (home_zone.lat, home_zone.lon)
    if not checkins:
        return None
    city_counts = Counter(c.city_name for c in checkins if c.city_name)
    if city_counts:
        top_city = city_counts.most_common(1)[0][0]
        pts = [c for c in checkins if c.city_name == top_city]
        return (sum(p.lat for p in pts) / len(pts), sum(p.lon for p in pts) / len(pts))
    latest = checkins[-1]
    return (latest.lat, latest.lon)


def compute_atlas_metrics(
    checkins: list[CheckinRow],
    privacy_zones: list[PrivacyZoneRow] | None = None,
    *,
    district_radius_m: float = 3000.0,
) -> AtlasMetrics:
    zones = privacy_zones or []
    ordered = sorted(checkins, key=lambda r: (r.created_at, r.id))

    countries = {c.country_code for c in ordered if c.country_code}
    regions = {c.region_code for c in ordered if c.region_code}
    cities = {c.city_name for c in ordered if c.city_name}
    cells = {c.grid_cell_id for c in ordered if c.grid_cell_id}

    total_km = 0.0
    for prev, curr in zip(ordered, ordered[1:], strict=False):
        step = haversine_km(prev.lat, prev.lon, curr.lat, curr.lon)
        if step >= 0.05:  # ignore GPS micro-jitter < 50m
            total_km += step

    north: ExtremePoint | None = None
    south: ExtremePoint | None = None
    if ordered:
        n = max(ordered, key=lambda r: r.lat)
        s = min(ordered, key=lambda r: r.lat)
        north = ExtremePoint(n.id, _point_label(n), n.lat, n.lon, n.local_date)
        south = ExtremePoint(s.id, _point_label(s), s.lat, s.lon, s.local_date)

    top_counter = Counter(_point_label(c) for c in ordered)
    top_places = top_counter.most_common(5)

    anchor = _pick_district_anchor(ordered, zones)
    district = (
        district_coverage(cells, anchor[0], anchor[1], radius_m=district_radius_m)
        if anchor is not None
        else None
    )

    return AtlasMetrics(
        countries_count=len(countries),
        regions_count=len(regions),
        cities_count=len(cities),
        checkins_count=len(ordered),
        grid_cells_count=len(cells),
        total_route_km=round(total_km, 1),
        northernmost=north,
        southernmost=south,
        top_places=top_places,
        district=district,
    )
