"""Offline Natural Earth CC0-1.0 spatial index powered by Shapely STRtree."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shapely import prepare
from shapely.geometry import Point, box, mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from shapely.strtree import STRtree
from shapely.validation import make_valid

from backend.geo.metrics import haversine_km

log = logging.getLogger(__name__)

WORLD_BOX = box(-179.9, -84.9, 179.9, 84.9)


@dataclass(slots=True, frozen=True)
class GeoLocation:
    country_code: str | None = None
    country_name: str | None = None
    region_code: str | None = None
    region_name: str | None = None
    city_name: str | None = None


@dataclass(slots=True, frozen=True)
class _IndexedPoly:
    code: str
    name_ru: str
    name_en: str
    country_code: str
    geom: BaseGeometry


@dataclass(slots=True, frozen=True)
class _CityEntry:
    name_ru: str
    name_en: str
    country_code: str
    lat: float
    lon: float
    pop: int


def _load_polys(path: Path, *, is_region: bool = False) -> list[_IndexedPoly]:
    if not path.exists():
        log.warning("Geodata file not found: %s", path)
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    items: list[_IndexedPoly] = []
    for feat in raw.get("features", []):
        props = feat.get("properties") or {}
        geom_raw = feat.get("geometry")
        if not geom_raw:
            continue
        geom = shape(geom_raw)
        if not geom.is_valid:
            geom = make_valid(geom)
        if geom.is_empty:
            continue
        code = str(props.get("code") or "").strip().upper()
        if not code:
            continue
        name_en = str(props.get("name_en") or code)
        name_ru = str(props.get("name_ru") or name_en)
        country_code = str(props.get("country_code") or ("" if is_region else code)).strip().upper()
        items.append(
            _IndexedPoly(
                code=code,
                name_ru=name_ru,
                name_en=name_en,
                country_code=country_code,
                geom=geom,
            )
        )
    return items


class NaturalEarthIndex:
    """In-memory offline spatial lookup for countries, regions, and nearest cities."""

    def __init__(self, geo_dir: Path | str) -> None:
        self.geo_dir = Path(geo_dir)

        self._countries = _load_polys(self.geo_dir / "countries_index.geojson", is_region=False)
        self._regions = _load_polys(self.geo_dir / "regions_index.geojson", is_region=True)

        self._countries_display: dict[str, tuple[str, list[BaseGeometry]]] = {}
        for item in _load_polys(self.geo_dir / "countries_display.geojson", is_region=False):
            entry = self._countries_display.setdefault(item.code, (item.name_ru, []))
            entry[1].append(item.geom)

        self._regions_display: dict[str, tuple[str, list[BaseGeometry]]] = {}
        for item in _load_polys(self.geo_dir / "regions_display.geojson", is_region=True):
            entry = self._regions_display.setdefault(item.code, (item.name_ru, []))
            entry[1].append(item.geom)

        self._country_geoms = [c.geom for c in self._countries]
        for g in self._country_geoms:
            prepare(g)
        self._country_tree = STRtree(self._country_geoms) if self._country_geoms else None

        self._region_geoms = [r.geom for r in self._regions]
        for g in self._region_geoms:
            prepare(g)
        self._region_tree = STRtree(self._region_geoms) if self._region_geoms else None

        self._display_country_geoms = [
            geom for _, geoms in self._countries_display.values() for geom in geoms
        ]
        self._display_country_tree = (
            STRtree(self._display_country_geoms) if self._display_country_geoms else None
        )

        self._cities: list[_CityEntry] = []
        cities_path = self.geo_dir / "cities.json"
        if cities_path.exists():
            raw_cities = json.loads(cities_path.read_text(encoding="utf-8"))
            for c in raw_cities:
                self._cities.append(
                    _CityEntry(
                        name_ru=str(c.get("name_ru") or c.get("name_en") or ""),
                        name_en=str(c.get("name_en") or ""),
                        country_code=str(c.get("country_code") or "").strip().upper(),
                        lat=float(c["lat"]),
                        lon=float(c["lon"]),
                        pop=int(c.get("pop") or 0),
                    )
                )
        self._city_points = [Point(c.lon, c.lat) for c in self._cities]
        self._city_tree = STRtree(self._city_points) if self._city_points else None

        log.info(
            "Loaded NaturalEarthIndex: %d countries, %d regions, %d cities from %s",
            len(self._countries),
            len(self._regions),
            len(self._cities),
            self.geo_dir,
        )

    @property
    def is_loaded(self) -> bool:
        return bool(self._countries)

    def resolve(self, lat: float, lon: float) -> GeoLocation:
        pt = Point(float(lon), float(lat))

        country = self._lookup_country(pt)
        country_code = country.code if country else None
        country_name = country.name_ru if country else None

        region = self._lookup_region(pt, country_code)
        region_code = region.code if region else None
        region_name = region.name_ru if region else None

        city_name = self._lookup_nearest_city(lat, lon, country_code)
        return GeoLocation(
            country_code=country_code,
            country_name=country_name,
            region_code=region_code,
            region_name=region_name,
            city_name=city_name,
        )

    def _lookup_country(self, pt: Point) -> _IndexedPoly | None:
        if self._country_tree is None:
            return None
        hit_indices = self._country_tree.query(pt, predicate="covers")
        if len(hit_indices) > 0:
            return self._countries[int(hit_indices[0])]
        # Coastal/island fallback (~15 km)
        near_idx = self._country_tree.nearest(pt)
        if near_idx is not None:
            candidate = self._countries[int(near_idx)]
            if candidate.geom.distance(pt) <= 0.15:
                return candidate
        return None

    def _lookup_region(self, pt: Point, country_code: str | None) -> _IndexedPoly | None:
        if self._region_tree is None:
            return None
        hit_indices = self._region_tree.query(pt, predicate="covers")
        if len(hit_indices) > 0:
            hits = [self._regions[int(i)] for i in hit_indices]
            if country_code:
                matched = next((h for h in hits if h.country_code == country_code), None)
                if matched:
                    return matched
            return hits[0]
        # Nearest region fallback (~10 km), strictly preferring matched country
        search_box = pt.buffer(0.10)
        cand_indices = self._region_tree.query(search_box)
        best: tuple[float, _IndexedPoly] | None = None
        for idx in cand_indices:
            cand = self._regions[int(idx)]
            if country_code and cand.country_code and cand.country_code != country_code:
                continue
            dist = float(cand.geom.distance(pt))
            if dist <= 0.10 and (best is None or dist < best[0]):
                best = (dist, cand)
        return best[1] if best else None

    def _lookup_nearest_city(
        self,
        lat: float,
        lon: float,
        country_code: str | None,
        max_km: float = 60.0,
    ) -> str | None:
        if self._city_tree is None:
            return None
        pt = Point(float(lon), float(lat))
        # Wide enough degree envelope for 60 km at mid/high latitudes
        search_env = box(lon - 1.5, lat - 0.7, lon + 1.5, lat + 0.7)
        indices = self._city_tree.query(search_env)
        if len(indices) == 0:
            nearest_idx = self._city_tree.nearest(pt)
            if nearest_idx is None:
                return None
            city = self._cities[int(nearest_idx)]
            if haversine_km(lat, lon, city.lat, city.lon) <= max_km:
                return city.name_ru
            return None

        best_same_country: tuple[float, _CityEntry] | None = None
        best_any: tuple[float, _CityEntry] | None = None
        for idx in indices:
            city = self._cities[int(idx)]
            dist = haversine_km(lat, lon, city.lat, city.lon)
            if dist > max_km:
                continue
            if best_any is None or dist < best_any[0]:
                best_any = (dist, city)
            if country_code and city.country_code == country_code:
                if best_same_country is None or dist < best_same_country[0]:
                    best_same_country = (dist, city)

        if best_same_country is not None:
            return best_same_country[1].name_ru
        if best_any is not None:
            return best_any[1].name_ru
        return None

    def get_country_display_geoms(self, codes: set[str]) -> dict[str, tuple[str, BaseGeometry]]:
        result: dict[str, tuple[str, BaseGeometry]] = {}
        for code in sorted(codes):
            key = code.upper()
            entry = self._countries_display.get(key)
            if not entry:
                continue
            name_ru, geoms = entry
            merged = geoms[0] if len(geoms) == 1 else make_valid(unary_union(geoms))
            result[key] = (name_ru, merged)
        return result

    def get_region_display_geoms(self, codes: set[str]) -> dict[str, tuple[str, BaseGeometry]]:
        result: dict[str, tuple[str, BaseGeometry]] = {}
        for code in sorted(codes):
            key = code.upper()
            entry = self._regions_display.get(key)
            if not entry:
                continue
            name_ru, geoms = entry
            merged = geoms[0] if len(geoms) == 1 else make_valid(unary_union(geoms))
            result[key] = (name_ru, merged)
        return result

    @staticmethod
    def geoms_to_geojson(
        named_geoms: dict[str, tuple[str, BaseGeometry]],
        *,
        prop_name: str = "code",
    ) -> dict[str, Any]:
        features = []
        for code, (name_ru, geom) in named_geoms.items():
            if geom.is_empty:
                continue
            features.append(
                {
                    "type": "Feature",
                    "properties": {prop_name: code, "name_ru": name_ru},
                    "geometry": mapping(geom),
                }
            )
        return {"type": "FeatureCollection", "features": features}

    @staticmethod
    def build_fog_geojson(unlocked_geoms: list[BaseGeometry]) -> dict[str, Any]:
        """Compute topologically valid world fog with unlocked country/region polygons cut out."""
        if not unlocked_geoms:
            return {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"layer": "fog"},
                        "geometry": mapping(WORLD_BOX),
                    }
                ],
            }
        clipped = [make_valid(g).intersection(WORLD_BOX) for g in unlocked_geoms if not g.is_empty]
        clipped = [g for g in clipped if not g.is_empty]
        if not clipped:
            return {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"layer": "fog"},
                        "geometry": mapping(WORLD_BOX),
                    }
                ],
            }
        merged = make_valid(unary_union(clipped))
        fog = make_valid(WORLD_BOX.difference(merged))
        if fog.is_empty:
            return {"type": "FeatureCollection", "features": []}
        return {
            "type": "FeatureCollection",
            "features": [
                {"type": "Feature", "properties": {"layer": "fog"}, "geometry": mapping(fog)}
            ],
        }

    def all_country_outlines_for_bbox(
        self,
        min_lon: float,
        min_lat: float,
        max_lon: float,
        max_lat: float,
    ) -> list[BaseGeometry]:
        if self._display_country_tree is None:
            return []
        bbox_geom = box(min_lon, min_lat, max_lon, max_lat)
        indices = self._display_country_tree.query(bbox_geom)
        outlines: list[BaseGeometry] = []
        for idx in indices:
            geom = self._display_country_geoms[int(idx)]
            clipped = geom.intersection(bbox_geom)
            if not clipped.is_empty:
                outlines.append(clipped)
        return outlines
