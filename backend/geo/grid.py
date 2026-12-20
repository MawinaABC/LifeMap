"""True-ground-size ~500m x 500m equal-area-approximating square grid.

Unlike Web Mercator squares (which shrink nearly 2x in width at 55-60 deg latitude),
each latitude row computes ``dlon = dlat / max(cos(lat_center), 0.1)`` so every cell
covers roughly 500m x 500m on the ground anywhere outside extreme polar caps.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from shapely.geometry import Polygon, box, mapping
from shapely.ops import unary_union
from shapely.validation import make_valid

CELL_SIZE_M = 500.0
DEG_LAT_PER_M = 1.0 / 111_320.0
DLAT = CELL_SIZE_M * DEG_LAT_PER_M
WORLD_BOX = box(-179.9, -84.9, 179.9, 84.9)


def _row_dlon(iy: int, dlat: float = DLAT) -> float:
    lat_center = (iy + 0.5) * dlat
    cos_lat = max(math.cos(math.radians(lat_center)), 0.1)
    return dlat / cos_lat


@dataclass(slots=True, frozen=True)
class GridCell:
    cell_id: str
    iy: int
    ix: int
    min_lat: float
    max_lat: float
    min_lon: float
    max_lon: float

    @property
    def center_lat(self) -> float:
        return (self.min_lat + self.max_lat) * 0.5

    @property
    def center_lon(self) -> float:
        return (self.min_lon + self.max_lon) * 0.5

    def ring_lonlat(self) -> list[list[float]]:
        return [
            [round(self.min_lon, 6), round(self.min_lat, 6)],
            [round(self.max_lon, 6), round(self.min_lat, 6)],
            [round(self.max_lon, 6), round(self.max_lat, 6)],
            [round(self.min_lon, 6), round(self.max_lat, 6)],
            [round(self.min_lon, 6), round(self.min_lat, 6)],
        ]

    def to_shapely(self) -> Polygon:
        return box(self.min_lon, self.min_lat, self.max_lon, self.max_lat)

    def to_geojson_feature(self, properties: dict[str, Any] | None = None) -> dict[str, Any]:
        return {
            "type": "Feature",
            "properties": {"cell_id": self.cell_id, **(properties or {})},
            "geometry": {
                "type": "Polygon",
                "coordinates": [self.ring_lonlat()],
            },
        }


@dataclass(slots=True, frozen=True)
class DistrictStats:
    anchor_lat: float
    anchor_lon: float
    radius_m: float
    unlocked_in_district: int
    total_in_district: int
    percent: float


def lat_lon_to_cell(lat: float, lon: float) -> GridCell:
    clamped_lat = max(-84.5, min(84.5, float(lat)))
    norm_lon = ((float(lon) + 180.0) % 360.0) - 180.0
    iy = math.floor(clamped_lat / DLAT)
    dlon = _row_dlon(iy)
    ix = math.floor(norm_lon / dlon)
    min_lat = iy * DLAT
    max_lat = (iy + 1) * DLAT
    min_lon = ix * dlon
    max_lon = (ix + 1) * dlon
    return GridCell(
        cell_id=f"g500:{iy}:{ix}",
        iy=iy,
        ix=ix,
        min_lat=min_lat,
        max_lat=max_lat,
        min_lon=min_lon,
        max_lon=max_lon,
    )


def cell_id_to_cell(cell_id: str) -> GridCell:
    parts = cell_id.split(":")
    if len(parts) != 3 or parts[0] != "g500":
        raise ValueError(f"Invalid grid cell_id: {cell_id}")
    iy = int(parts[1])
    ix = int(parts[2])
    dlon = _row_dlon(iy)
    return GridCell(
        cell_id=cell_id,
        iy=iy,
        ix=ix,
        min_lat=iy * DLAT,
        max_lat=(iy + 1) * DLAT,
        min_lon=ix * dlon,
        max_lon=(ix + 1) * dlon,
    )


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def district_coverage(
    unlocked_cell_ids: set[str],
    anchor_lat: float,
    anchor_lon: float,
    radius_m: float = 3000.0,
) -> DistrictStats:
    lat_span = (radius_m + CELL_SIZE_M) * DEG_LAT_PER_M
    iy_min = math.floor((anchor_lat - lat_span) / DLAT)
    iy_max = math.floor((anchor_lat + lat_span) / DLAT)

    total = 0
    unlocked = 0
    for iy in range(iy_min, iy_max + 1):
        dlon = _row_dlon(iy)
        lon_span = (
            (radius_m + CELL_SIZE_M) * DEG_LAT_PER_M / max(math.cos(math.radians(anchor_lat)), 0.1)
        )
        ix_min = math.floor((anchor_lon - lon_span) / dlon)
        ix_max = math.floor((anchor_lon + lon_span) / dlon)
        cell_lat = (iy + 0.5) * DLAT
        for ix in range(ix_min, ix_max + 1):
            cell_lon = (ix + 0.5) * dlon
            if _haversine_m(anchor_lat, anchor_lon, cell_lat, cell_lon) <= radius_m:
                total += 1
                if f"g500:{iy}:{ix}" in unlocked_cell_ids:
                    unlocked += 1

    pct = round((unlocked / total) * 100.0, 1) if total > 0 else 0.0
    pct = max(0.0, min(100.0, pct))
    return DistrictStats(
        anchor_lat=anchor_lat,
        anchor_lon=anchor_lon,
        radius_m=radius_m,
        unlocked_in_district=unlocked,
        total_in_district=total,
        percent=pct,
    )


def cells_to_geojson(cell_ids: set[str]) -> dict[str, Any]:
    features = []
    for cid in sorted(cell_ids):
        try:
            cell = cell_id_to_cell(cid)
        except ValueError:
            continue
        features.append(cell.to_geojson_feature())
    return {"type": "FeatureCollection", "features": features}


def build_grid_fog_geojson(unlocked_cell_ids: set[str]) -> dict[str, Any]:
    """Compute a topologically valid world fog polygon with unlocked 500m cells cut out."""
    if not unlocked_cell_ids:
        return {
            "type": "FeatureCollection",
            "features": [{"type": "Feature", "properties": {}, "geometry": mapping(WORLD_BOX)}],
        }

    polys = []
    for cid in unlocked_cell_ids:
        try:
            cell = cell_id_to_cell(cid)
        except ValueError:
            continue
        # Tiny 1e-6 deg overlap fuses corner/row contacts across varying dlon rows cleanly
        polys.append(cell.to_shapely().buffer(1e-6).intersection(WORLD_BOX))

    if not polys:
        return {
            "type": "FeatureCollection",
            "features": [{"type": "Feature", "properties": {}, "geometry": mapping(WORLD_BOX)}],
        }

    merged = make_valid(unary_union(polys))
    fog = make_valid(WORLD_BOX.difference(merged))
    if fog.is_empty:
        return {"type": "FeatureCollection", "features": []}
    return {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"layer": "fog_grid"}, "geometry": mapping(fog)}
        ],
    }
