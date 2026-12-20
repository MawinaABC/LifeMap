"""Offline cartographic poster & memory card renderer powered by Pillow + Natural Earth."""

from __future__ import annotations

import io
import math
from typing import Literal

from PIL import Image, ImageDraw
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from backend.db.repositories import CheckinRow, PrivacyZoneRow
from backend.geo.grid import cell_id_to_cell
from backend.geo.metrics import AtlasMetrics, compute_atlas_metrics, haversine_km
from backend.geo.natural_earth import NaturalEarthIndex
from backend.geo.privacy import filter_for_public_poster
from backend.services.fonts import load_font
from backend.services.memories_service import years_ago_label_ru

PosterFormat = Literal["stories", "feed"]
PosterTheme = Literal["dark", "light"]

_THEMES = {
    "dark": {
        "bg_top": (11, 20, 32),
        "bg_bottom": (15, 34, 44),
        "map_bg": (15, 29, 44),
        "map_border": (45, 78, 102),
        "land_fill": (28, 49, 68),
        "land_outline": (52, 82, 108),
        "unlocked_fill": (34, 158, 134),
        "unlocked_outline": (106, 235, 204),
        "grid_fill": (40, 198, 164),
        "grid_outline": (146, 248, 224),
        "route": (245, 196, 81),
        "pin_outer": (255, 214, 102),
        "pin_inner": (16, 28, 42),
        "card_bg": (20, 37, 54),
        "card_border": (42, 74, 96),
        "text_main": (242, 248, 252),
        "text_muted": (154, 179, 198),
        "accent": (72, 222, 187),
        "accent_warm": (246, 197, 89),
        "badge_bg": (24, 58, 66),
    },
    "light": {
        "bg_top": (245, 241, 232),
        "bg_bottom": (232, 238, 236),
        "map_bg": (219, 232, 240),
        "map_border": (175, 192, 204),
        "land_fill": (246, 243, 236),
        "land_outline": (184, 194, 200),
        "unlocked_fill": (42, 157, 143),
        "unlocked_outline": (24, 114, 103),
        "grid_fill": (42, 157, 143),
        "grid_outline": (24, 114, 103),
        "route": (231, 111, 81),
        "pin_outer": (231, 111, 81),
        "pin_inner": (255, 252, 246),
        "card_bg": (255, 253, 249),
        "card_border": (215, 218, 214),
        "text_main": (25, 38, 51),
        "text_muted": (96, 112, 126),
        "accent": (27, 128, 116),
        "accent_warm": (214, 88, 58),
        "badge_bg": (222, 240, 235),
    },
}


def _vertical_gradient(
    w: int, h: int, top: tuple[int, int, int], bottom: tuple[int, int, int]
) -> Image.Image:
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        color = (
            int(top[0] + (bottom[0] - top[0]) * t),
            int(top[1] + (bottom[1] - top[1]) * t),
            int(top[2] + (bottom[2] - top[2]) * t),
        )
        draw.line([(0, y), (w, y)], fill=color)
    return img


def _compute_fit_bbox(
    points: list[tuple[float, float]],
    box_w: int,
    box_h: int,
) -> tuple[float, float, float, float, float]:
    """Return (min_lon, min_lat, max_lon, max_lat, cos_lat) matching frame aspect ratio."""
    if not points:
        return (-18.0, 28.0, 88.0, 68.0, math.cos(math.radians(50.0)))

    lats = [p[0] for p in points]
    lons = [p[1] for p in points]
    mean_lat = max(-70.0, min(70.0, sum(lats) / len(lats)))
    cos_lat = max(math.cos(math.radians(mean_lat)), 0.2)

    min_lat, max_lat = min(lats), max(lats)
    min_lon, max_lon = min(lons), max(lons)

    # Ensure sensible minimum span for 1 point or tight neighborhood walk
    lat_span = max(max_lat - min_lat, 0.04)
    lon_span = max(max_lon - min_lon, 0.04 / cos_lat)

    # Add generous cartographic padding
    lat_pad = lat_span * 0.22
    lon_pad = lon_span * 0.22
    min_lat -= lat_pad
    max_lat += lat_pad
    min_lon -= lon_pad
    max_lon += lon_pad

    # Adjust span to preserve aspect ratio without stretching continents or 500m squares
    frame_ratio = box_w / max(1, box_h)
    cur_w = (max_lon - min_lon) * cos_lat
    cur_h = max_lat - min_lat
    cur_ratio = cur_w / max(1e-6, cur_h)

    mid_lon = (min_lon + max_lon) * 0.5
    mid_lat = (min_lat + max_lat) * 0.5
    if cur_ratio < frame_ratio:
        target_w = cur_h * frame_ratio
        half_dlon = (target_w / cos_lat) * 0.5
        min_lon = mid_lon - half_dlon
        max_lon = mid_lon + half_dlon
    else:
        target_h = cur_w / frame_ratio
        half_dlat = target_h * 0.5
        min_lat = mid_lat - half_dlat
        max_lat = mid_lat + half_dlat

    min_lat = max(-82.0, min_lat)
    max_lat = min(82.0, max_lat)
    min_lon = max(-179.9, min_lon)
    max_lon = min(179.9, max_lon)
    return (min_lon, min_lat, max_lon, max_lat, cos_lat)


def _iter_polygons(geom: BaseGeometry):
    if isinstance(geom, Polygon):
        yield geom
    elif isinstance(geom, MultiPolygon):
        yield from geom.geoms
    elif hasattr(geom, "geoms"):
        for sub in geom.geoms:
            yield from _iter_polygons(sub)


def _draw_shapely_geom(
    draw: ImageDraw.ImageDraw,
    geom: BaseGeometry,
    project,
    *,
    fill: tuple[int, int, int] | tuple[int, int, int, int] | None,
    outline: tuple[int, int, int] | tuple[int, int, int, int] | None,
    width: int = 1,
) -> None:
    for poly in _iter_polygons(geom):
        coords = [project(lat, lon) for lon, lat in poly.exterior.coords]
        if len(coords) >= 3:
            draw.polygon(coords, fill=fill, outline=outline)
            if outline and width > 1:
                draw.line(coords, fill=outline, width=width)
        for interior in poly.interiors:
            hole = [project(lat, lon) for lon, lat in interior.coords]
            if len(hole) >= 3 and outline:
                draw.line(hole, fill=outline, width=1)


def _format_lat(lat: float) -> str:
    hemi = "с.ш." if lat >= 0 else "ю.ш."
    return f"{abs(lat):.2f}° {hemi}"


class PosterService:
    def __init__(self, geo_index: NaturalEarthIndex, fonts_dir: str | None = None) -> None:
        self.geo_index = geo_index
        self.fonts_dir = fonts_dir

    def _font(self, size: int, *, bold: bool = False):
        return load_font(size, bold=bold, fonts_dir=self.fonts_dir)

    def render_summary_poster(
        self,
        *,
        checkins: list[CheckinRow],
        privacy_zones: list[PrivacyZoneRow],
        period_label: str = "АТЛАС ЖИЗНИ",
        fmt: PosterFormat = "stories",
        theme: PosterTheme = "dark",
        mask_private: bool = True,
    ) -> bytes:
        palette = _THEMES.get(theme, _THEMES["dark"])
        is_stories = fmt == "stories"
        width, height = (1080, 1920) if is_stories else (1080, 1350)

        img = _vertical_gradient(width, height, palette["bg_top"], palette["bg_bottom"]).convert(
            "RGBA"
        )
        draw = ImageDraw.Draw(img, "RGBA")

        # Real metrics always preserve full counts (even when private dots are hidden on map)
        metrics: AtlasMetrics = compute_atlas_metrics(checkins, privacy_zones)

        if mask_private and privacy_zones:
            filtered = filter_for_public_poster(checkins, privacy_zones)
            visible_checkins = filtered.visible_checkins
            visible_cells = filtered.visible_cell_ids
            hidden_count = filtered.hidden_count
        else:
            visible_checkins = list(checkins)
            visible_cells = {c.grid_cell_id for c in checkins if c.grid_cell_id}
            hidden_count = 0

        pad_x = 64
        top_y = 66 if is_stories else 48

        # Header
        draw.text(
            (pad_x, top_y),
            "LIFEMAP · СКРЕТЧ-КАРТА ЖИЗНИ",
            fill=palette["accent"],
            font=self._font(24, bold=True),
        )
        title_y = top_y + 42
        draw.text(
            (pad_x, title_y),
            period_label.upper()[:28],
            fill=palette["text_main"],
            font=self._font(58 if is_stories else 48, bold=True),
        )

        badge_y = title_y + (76 if is_stories else 64)
        if mask_private and privacy_zones:
            badge_text = (
                f"Зоны «Дом/Работа» скрыты ({hidden_count} т.)"
                if hidden_count > 0
                else "Приватный режим: зоны скрыты"
            )
            bf = self._font(20, bold=False)
            bbox = draw.textbbox((0, 0), badge_text, font=bf)
            bw = bbox[2] - bbox[0] + 32
            draw.rounded_rectangle(
                (pad_x, badge_y, pad_x + bw, badge_y + 38),
                radius=19,
                fill=palette["badge_bg"],
                outline=palette["accent"],
                width=1,
            )
            draw.text((pad_x + 16, badge_y + 7), badge_text, fill=palette["accent"], font=bf)

        # Central map canvas
        map_top = badge_y + (58 if (mask_private and privacy_zones) else 14)
        map_h = 840 if is_stories else 540
        map_w = width - pad_x * 2
        self._draw_map_frame(
            img=img,
            box_rect=(pad_x, map_top, pad_x + map_w, map_top + map_h),
            visible_checkins=visible_checkins,
            visible_cells=visible_cells,
            palette=palette,
        )

        # Stats cards (2x3 grid)
        cards_top = map_top + map_h + (42 if is_stories else 28)
        cols, rows = 3, 2
        gap = 18
        card_w = (map_w - gap * (cols - 1)) // cols
        card_h = 136 if is_stories else 112
        district_pct = f"{metrics.district.percent:.1f}%" if metrics.district else "0%"
        km_val = f"{int(round(metrics.total_route_km)):,}".replace(",", " ")
        stat_items = [
            (str(metrics.countries_count), "СТРАН"),
            (str(metrics.regions_count), "РЕГИОНОВ"),
            (str(metrics.cities_count), "ГОРОДОВ"),
            (str(metrics.checkins_count), "ОТМЕТОК"),
            (f"{km_val} км", "МАРШРУТ"),
            (district_pct, "СЕТКА РАЙОНА"),
        ]
        for idx, (value, label) in enumerate(stat_items):
            r = idx // cols
            c = idx % cols
            x0 = pad_x + c * (card_w + gap)
            y0 = cards_top + r * (card_h + gap)
            draw.rounded_rectangle(
                (x0, y0, x0 + card_w, y0 + card_h),
                radius=22,
                fill=palette["card_bg"],
                outline=palette["card_border"],
                width=2,
            )
            val_font = self._font(42 if is_stories else 34, bold=True)
            lbl_font = self._font(17 if is_stories else 15, bold=True)
            val_color = (
                palette["accent"]
                if idx == 5
                else (palette["accent_warm"] if idx == 4 else palette["text_main"])
            )
            draw.text(
                (x0 + 24, y0 + (26 if is_stories else 20)), value, fill=val_color, font=val_font
            )
            draw.text(
                (x0 + 24, y0 + (86 if is_stories else 70)),
                label,
                fill=palette["text_muted"],
                font=lbl_font,
            )

        # Extremes + Top places panel
        info_top = cards_top + rows * card_h + gap + (34 if is_stories else 24)
        ext_h = 128 if is_stories else 104
        draw.rounded_rectangle(
            (pad_x, info_top, pad_x + map_w, info_top + ext_h),
            radius=22,
            fill=palette["card_bg"],
            outline=palette["card_border"],
            width=2,
        )
        half_w = map_w // 2
        draw.line(
            [(pad_x + half_w, info_top + 22), (pad_x + half_w, info_top + ext_h - 22)],
            fill=palette["card_border"],
            width=2,
        )

        north_name = metrics.northernmost.label if metrics.northernmost else "—"
        north_lat = _format_lat(metrics.northernmost.lat) if metrics.northernmost else ""
        south_name = metrics.southernmost.label if metrics.southernmost else "—"
        south_lat = _format_lat(metrics.southernmost.lat) if metrics.southernmost else ""
        draw.text(
            (pad_x + 26, info_top + 18),
            "↑ САМАЯ СЕВЕРНАЯ ТОЧКА",
            fill=palette["text_muted"],
            font=self._font(15, bold=True),
        )
        draw.text(
            (pad_x + 26, info_top + 48),
            north_name[:22],
            fill=palette["text_main"],
            font=self._font(25 if is_stories else 22, bold=True),
        )
        if north_lat:
            draw.text(
                (pad_x + 26, info_top + (84 if is_stories else 74)),
                north_lat,
                fill=palette["accent"],
                font=self._font(18, bold=False),
            )
        draw.text(
            (pad_x + half_w + 26, info_top + 18),
            "↓ САМАЯ ЮЖНАЯ ТОЧКА",
            fill=palette["text_muted"],
            font=self._font(15, bold=True),
        )
        draw.text(
            (pad_x + half_w + 26, info_top + 48),
            south_name[:22],
            fill=palette["text_main"],
            font=self._font(25 if is_stories else 22, bold=True),
        )
        if south_lat:
            draw.text(
                (pad_x + half_w + 26, info_top + (84 if is_stories else 74)),
                south_lat,
                fill=palette["accent_warm"],
                font=self._font(18, bold=False),
            )

        # Top places strip
        top_y_panel = info_top + ext_h + (26 if is_stories else 18)
        if metrics.top_places and (height - top_y_panel) > 130:
            draw.text(
                (pad_x, top_y_panel),
                "ТОП МЕСТ",
                fill=palette["text_muted"],
                font=self._font(18, bold=True),
            )
            chips = metrics.top_places[:3]
            cx = pad_x
            cy = top_y_panel + 36
            chip_font = self._font(22, bold=False)
            for label, count in chips:
                chip_txt = f"{label[:18]} · {count}"
                cb = draw.textbbox((0, 0), chip_txt, font=chip_font)
                cw = cb[2] - cb[0] + 36
                if cx + cw > width - pad_x:
                    break
                draw.rounded_rectangle(
                    (cx, cy, cx + cw, cy + 50),
                    radius=25,
                    fill=palette["badge_bg"],
                    outline=palette["card_border"],
                    width=2,
                )
                draw.text((cx + 18, cy + 11), chip_txt, fill=palette["text_main"], font=chip_font)
                cx += cw + 14

        # Footer attribution
        footer_y = height - 62
        draw.text(
            (pad_x, footer_y),
            "Natural Earth (CC0) · LifeMap · 0 ₽ без ИИ и платных API",
            fill=palette["text_muted"],
            font=self._font(20, bold=False),
        )

        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="PNG", optimize=True)
        return buf.getvalue()

    def _draw_map_frame(
        self,
        *,
        img: Image.Image,
        box_rect: tuple[int, int, int, int],
        visible_checkins: list[CheckinRow],
        visible_cells: set[str],
        palette: dict[str, tuple[int, int, int]],
    ) -> None:
        x0, y0, x1, y1 = box_rect
        mw, mh = x1 - x0, y1 - y0
        map_layer = Image.new("RGBA", (mw, mh), (*palette["map_bg"], 255))
        mdraw = ImageDraw.Draw(map_layer, "RGBA")

        pts = [(c.lat, c.lon) for c in visible_checkins]
        min_lon, min_lat, max_lon, max_lat, cos_lat = _compute_fit_bbox(pts, mw, mh)

        def project(lat: float, lon: float) -> tuple[float, float]:
            px = (lon - min_lon) / max(1e-6, max_lon - min_lon) * mw
            py = (1.0 - (lat - min_lat) / max(1e-6, max_lat - min_lat)) * mh
            return (px, py)

        # Subtle graticule lines
        span_deg = max(max_lon - min_lon, max_lat - min_lat)
        if span_deg > 25:
            lon_step, lat_step = 10.0, 10.0
        elif span_deg > 4:
            lon_step, lat_step = 2.0, 2.0
        elif span_deg > 0.2:
            lon_step, lat_step = 0.05, 0.05
        else:
            lon_step, lat_step = 0.01, 0.005
        glon = math.floor(min_lon / lon_step) * lon_step
        while glon <= max_lon:
            px, _ = project(min_lat, glon)
            mdraw.line([(px, 0), (px, mh)], fill=(*palette["map_border"], 55), width=1)
            glon += lon_step
        glat = math.floor(min_lat / lat_step) * lat_step
        while glat <= max_lat:
            _, py = project(glat, min_lon)
            mdraw.line([(0, py), (mw, py)], fill=(*palette["map_border"], 55), width=1)
            glat += lat_step

        # Base landmasses
        outlines = self.geo_index.all_country_outlines_for_bbox(min_lon, min_lat, max_lon, max_lat)
        for geom in outlines:
            _draw_shapely_geom(
                mdraw,
                geom,
                project,
                fill=(*palette["land_fill"], 255),
                outline=(*palette["land_outline"], 210),
                width=1,
            )

        # Determine scale: city walk vs regional/world map
        span_km = haversine_km(min_lat, min_lon, max_lat, max_lon) if pts else 5000.0
        is_city_scale = span_km < 120.0

        # Unlocked countries (subtle highlight on world/regional scale)
        if not is_city_scale and visible_checkins:
            country_codes = {c.country_code for c in visible_checkins if c.country_code}
            for _, geom in self.geo_index.get_country_display_geoms(country_codes).values():
                _draw_shapely_geom(
                    mdraw,
                    geom,
                    project,
                    fill=(*palette["unlocked_fill"], 155),
                    outline=(*palette["unlocked_outline"], 240),
                    width=2,
                )

        # Draw faint neighboring 500m grid backdrop on tight city zooms for scratch-atlas feel
        if is_city_scale and span_km < 25.0 and visible_cells:
            try:
                sample_cell = cell_id_to_cell(next(iter(visible_cells)))
                for dy in range(-5, 6):
                    for dx in range(-5, 6):
                        cid = f"g500:{sample_cell.iy + dy}:{sample_cell.ix + dx}"
                        ncell = cell_id_to_cell(cid)
                        ncoords = [project(lat, lon) for lon, lat in ncell.ring_lonlat()]
                        mdraw.polygon(ncoords, fill=None, outline=(*palette["map_border"], 90))
            except ValueError:
                pass

        # Unlocked 500m cells (emphasized on city scale, subtle dot halo on wider scale)
        for cid in sorted(visible_cells):
            try:
                cell = cell_id_to_cell(cid)
            except ValueError:
                continue
            if (
                cell.max_lon < min_lon
                or cell.min_lon > max_lon
                or cell.max_lat < min_lat
                or cell.min_lat > max_lat
            ):
                continue
            if is_city_scale:
                coords = [project(lat, lon) for lon, lat in cell.ring_lonlat()]
                mdraw.polygon(
                    coords,
                    fill=(*palette["grid_fill"], 135),
                    outline=(*palette["grid_outline"], 235),
                )
            else:
                cx, cy = project(cell.center_lat, cell.center_lon)
                mdraw.ellipse((cx - 8, cy - 8, cx + 8, cy + 8), fill=(*palette["grid_fill"], 75))

        # Chronological route trace
        ordered = sorted(visible_checkins, key=lambda r: (r.created_at, r.id))
        if len(ordered) >= 2:
            route_pts = [project(c.lat, c.lon) for c in ordered]
            mdraw.line(route_pts, fill=(*palette["route"], 100), width=7, joint="curve")
            mdraw.line(route_pts, fill=(*palette["route"], 235), width=3, joint="curve")

        # Check-in markers
        for chk in ordered:
            px, py = project(chk.lat, chk.lon)
            mdraw.ellipse((px - 10, py - 10, px + 10, py + 10), fill=(*palette["pin_outer"], 95))
            mdraw.ellipse((px - 6, py - 6, px + 6, py + 6), fill=(*palette["pin_outer"], 255))
            mdraw.ellipse((px - 2, py - 2, px + 2, py + 2), fill=(*palette["pin_inner"], 255))

        # Empty-state overlay if all points are hidden or none exist
        if not visible_checkins:
            msg = "Нет публичных точек для показа на карте"
            mf = self._font(26, bold=True)
            mb = mdraw.textbbox((0, 0), msg, font=mf)
            tw, th = mb[2] - mb[0], mb[3] - mb[1]
            mdraw.rounded_rectangle(
                (
                    (mw - tw) // 2 - 26,
                    (mh - th) // 2 - 16,
                    (mw + tw) // 2 + 26,
                    (mh + th) // 2 + 18,
                ),
                radius=18,
                fill=(*palette["card_bg"], 220),
                outline=(*palette["card_border"], 255),
                width=2,
            )
            mdraw.text(
                ((mw - tw) // 2, (mh - th) // 2 - 2), msg, fill=palette["text_main"], font=mf
            )

        # Rounded mask & composite onto main poster
        mask = Image.new("L", (mw, mh), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, mw - 1, mh - 1), radius=30, fill=255)
        img.paste(map_layer, (x0, y0), mask)
        ImageDraw.Draw(img, "RGBA").rounded_rectangle(
            (x0, y0, x1 - 1, y1 - 1),
            radius=30,
            outline=(*palette["map_border"], 255),
            width=3,
        )

    def render_memory_card(self, checkin: CheckinRow, years_ago: int) -> bytes:
        palette = _THEMES["dark"]
        w, h = 800, 450
        img = _vertical_gradient(w, h, palette["bg_top"], palette["bg_bottom"]).convert("RGBA")
        draw = ImageDraw.Draw(img, "RGBA")

        # Local mini-map on left side
        self._draw_map_frame(
            img=img,
            box_rect=(26, 26, 370, h - 26),
            visible_checkins=[checkin],
            visible_cells={checkin.grid_cell_id} if checkin.grid_cell_id else set(),
            palette=palette,
        )

        tx = 402
        badge = f"{years_ago_label_ru(years_ago).upper()} · {checkin.local_date}"
        bf = self._font(16, bold=True)
        bb = draw.textbbox((0, 0), badge, font=bf)
        draw.rounded_rectangle(
            (tx, 48, tx + bb[2] - bb[0] + 28, 86),
            radius=19,
            fill=palette["badge_bg"],
            outline=palette["accent"],
            width=1,
        )
        draw.text((tx + 14, 57), badge, fill=palette["accent"], font=bf)

        place = (
            checkin.place_name
            or checkin.city_name
            or checkin.region_name
            or checkin.country_name
            or "Точка на карте"
        )
        draw.text(
            (tx, 118), "В ЭТОТ ДЕНЬ", fill=palette["text_muted"], font=self._font(18, bold=True)
        )
        place_font = self._font(28 if len(place) > 13 else 32, bold=True)
        draw.text((tx, 148), place[:22], fill=palette["text_main"], font=place_font)

        sub = ", ".join(
            p
            for p in (
                checkin.city_name if checkin.city_name != place else None,
                checkin.country_name,
            )
            if p
        )
        if sub:
            draw.text(
                (tx, 198), sub[:32], fill=palette["accent_warm"], font=self._font(20, bold=False)
            )

        note_text = (
            f"«{checkin.note}»" if checkin.note else "Отметка из твоего личного атласа LifeMap."
        )
        wrapped = _wrap_text(draw, note_text, self._font(22), max_width=w - tx - 36)
        ny = 250
        for line in wrapped[:4]:
            draw.text((tx, ny), line, fill=palette["text_main"], font=self._font(22))
            ny += 32

        draw.text(
            (tx, h - 54),
            "LifeMap · Natural Earth (CC0)",
            fill=palette["text_muted"],
            font=self._font(16),
        )

        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="PNG", optimize=True)
        return buf.getvalue()


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for word in words[1:]:
        trial = f"{cur} {word}"
        if draw.textlength(trial, font=font) <= max_width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return lines
