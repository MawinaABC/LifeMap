"""Tests for privacy zone masking on exported posters."""

from __future__ import annotations

from backend.db.repositories import CheckinRow, PrivacyZoneRow
from backend.geo.grid import lat_lon_to_cell
from backend.geo.privacy import filter_for_public_poster


def _mk_checkin(cid: int, lat: float, lon: float) -> CheckinRow:
    return CheckinRow(
        id=cid,
        user_id=1,
        lat=lat,
        lon=lon,
        place_name=None,
        note=None,
        photo_file_id=None,
        country_code="RU",
        country_name="Россия",
        region_code="RUS-2365",
        region_name="Москва",
        city_name="Москва",
        grid_cell_id=lat_lon_to_cell(lat, lon).cell_id,
        bot_message_id=None,
        created_at="2026-06-01T10:00:00+00:00",
        local_date="2026-06-01",
        local_month_day="06-01",
    )


def test_filter_hides_home_zone_points_and_cells() -> None:
    home = PrivacyZoneRow(
        id=1,
        user_id=1,
        label="Дом",
        lat=55.7510,
        lon=37.6000,
        radius_m=1000,
        created_at="2026-01-01T00:00:00+00:00",
    )
    inside = _mk_checkin(1, 55.7520, 37.6020)  # ~170m from home
    outside = _mk_checkin(2, 55.7900, 37.6800)  # ~6.6 km away

    filtered = filter_for_public_poster([inside, outside], [home])
    assert filtered.hidden_count == 1
    assert [c.id for c in filtered.visible_checkins] == [2]
    assert inside.grid_cell_id not in filtered.visible_cell_ids
    assert outside.grid_cell_id in filtered.visible_cell_ids
