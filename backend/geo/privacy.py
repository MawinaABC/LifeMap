"""Privacy zone masking so Home/Work locations are hidden on shared posters by default."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from backend.geo.grid import GridCell, cell_id_to_cell
from backend.geo.metrics import haversine_km

if TYPE_CHECKING:
    from backend.db.repositories import CheckinRow, PrivacyZoneRow


@dataclass(slots=True)
class FilteredPosterData:
    visible_checkins: list[CheckinRow]
    hidden_count: int
    visible_cell_ids: set[str]
    hidden_cell_count: int


def is_in_privacy_zone(
    lat: float,
    lon: float,
    zones: list[PrivacyZoneRow],
) -> PrivacyZoneRow | None:
    for zone in zones:
        if haversine_km(lat, lon, zone.lat, zone.lon) * 1000.0 <= zone.radius_m:
            return zone
    return None


def cell_intersects_privacy_zones(cell: GridCell, zones: list[PrivacyZoneRow]) -> bool:
    if not zones:
        return False
    probe_points = (
        (cell.center_lat, cell.center_lon),
        (cell.min_lat, cell.min_lon),
        (cell.min_lat, cell.max_lon),
        (cell.max_lat, cell.min_lon),
        (cell.max_lat, cell.max_lon),
    )
    for zone in zones:
        # Small extra margin prevents half-overlapping rectangles from pinpointing a zone center
        threshold_m = zone.radius_m + 150.0
        for plat, plon in probe_points:
            if haversine_km(plat, plon, zone.lat, zone.lon) * 1000.0 <= threshold_m:
                return True
    return False


def filter_for_public_poster(
    checkins: list[CheckinRow],
    zones: list[PrivacyZoneRow],
) -> FilteredPosterData:
    all_cells = {c.grid_cell_id for c in checkins if c.grid_cell_id}
    if not zones:
        return FilteredPosterData(
            visible_checkins=list(checkins),
            hidden_count=0,
            visible_cell_ids=all_cells,
            hidden_cell_count=0,
        )

    visible_checkins: list[CheckinRow] = []
    hidden_count = 0
    for chk in checkins:
        if is_in_privacy_zone(chk.lat, chk.lon, zones) is not None:
            hidden_count += 1
        else:
            visible_checkins.append(chk)

    visible_cells: set[str] = set()
    hidden_cell_count = 0
    for cid in all_cells:
        try:
            cell = cell_id_to_cell(cid)
        except ValueError:
            continue
        if cell_intersects_privacy_zones(cell, zones):
            hidden_cell_count += 1
        else:
            visible_cells.add(cid)

    return FilteredPosterData(
        visible_checkins=visible_checkins,
        hidden_count=hidden_count,
        visible_cell_ids=visible_cells,
        hidden_cell_count=hidden_cell_count,
    )
