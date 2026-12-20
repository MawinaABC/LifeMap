"""Idempotent script to fetch and prepare Natural Earth CC0-1.0 offline GIS datasets & fonts.

Outputs baked read-only assets into ``assets/geo/`` and ``assets/fonts/`` so a Railway Volume
mounted at ``/data`` never shadows them.
"""

from __future__ import annotations

import json
import logging
import shutil
import sys
from pathlib import Path
from typing import Any

import httpx
from shapely.geometry import mapping, shape
from shapely.validation import make_valid

ROOT_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT_DIR / ".cache" / "natural_earth"
GEO_OUT_DIR = ROOT_DIR / "assets" / "geo"
FONTS_OUT_DIR = ROOT_DIR / "assets" / "fonts"

NE_BASE = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson"
NE_FILES = {
    "countries": f"{NE_BASE}/ne_10m_admin_0_countries.geojson",
    "regions": f"{NE_BASE}/ne_10m_admin_1_states_provinces.geojson",
    "places": f"{NE_BASE}/ne_10m_populated_places.geojson",
}

FONT_SOURCES = {
    "DejaVuSans.ttf": (
        "https://cdn.jsdelivr.net/npm/dejavu-fonts-ttf@2.37.3/ttf/DejaVuSans.ttf",
        [
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path(r"C:\Windows\Fonts\segoeui.ttf"),
            Path(r"C:\Windows\Fonts\arial.ttf"),
        ],
    ),
    "DejaVuSans-Bold.ttf": (
        "https://cdn.jsdelivr.net/npm/dejavu-fonts-ttf@2.37.3/ttf/DejaVuSans-Bold.ttf",
        [
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path(r"C:\Windows\Fonts\segoeuib.ttf"),
            Path(r"C:\Windows\Fonts\arialbd.ttf"),
        ],
    ),
}

INVALID_CODES = {"", "-99", "-1", "none", "null"}

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger("fetch_geodata")


def _prop(props: dict[str, Any], *keys: str) -> Any:
    """Case-insensitive Natural Earth property lookup."""
    lowered = {k.lower(): v for k, v in props.items()}
    for key in keys:
        val = lowered.get(key.lower())
        if val is not None:
            text = str(val).strip()
            if text and text.lower() != "null":
                return val
    return None


def _clean_code(props: dict[str, Any], *keys: str) -> str | None:
    lowered = {k.lower(): v for k, v in props.items()}
    for key in keys:
        val = lowered.get(key.lower())
        if val is None:
            continue
        code = str(val).strip().upper()
        if code and code.lower() not in INVALID_CODES:
            return code
    return None


def _round_coords(obj: Any, precision: int = 4) -> Any:
    """Recursively round GeoJSON coordinate floats to shrink output payloads."""
    if isinstance(obj, float):
        return round(obj, precision)
    if isinstance(obj, list):
        return [_round_coords(item, precision) for item in obj]
    if isinstance(obj, dict):
        return {k: _round_coords(v, precision) for k, v in obj.items()}
    return obj


def _download_file(client: httpx.Client, url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 1024:
        log.info("Using cached %s (%.1f MB)", dest.name, dest.stat().st_size / 1_048_576)
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    log.info("Downloading %s ...", url)
    with client.stream("GET", url, follow_redirects=True) as resp:
        resp.raise_for_status()
        with tmp.open("wb") as fh:
            for chunk in resp.iter_bytes(chunk_size=131_072):
                fh.write(chunk)
    tmp.replace(dest)
    log.info("Saved %s (%.1f MB)", dest.name, dest.stat().st_size / 1_048_576)
    return dest


def _prepare_geom(
    raw_geom: dict[str, Any], tolerance: float, precision: int
) -> dict[str, Any] | None:
    if not raw_geom:
        return None
    geom = shape(raw_geom)
    if not geom.is_valid:
        geom = make_valid(geom)
    if tolerance > 0:
        geom = geom.simplify(tolerance, preserve_topology=True)
    if geom.is_empty:
        return None
    if not geom.is_valid:
        geom = make_valid(geom)
    # Keep only polygonal geometries
    if geom.geom_type == "GeometryCollection":
        polys = [g for g in geom.geoms if g.geom_type in ("Polygon", "MultiPolygon")]
        if not polys:
            return None
        from shapely.ops import unary_union

        geom = unary_union(polys)
    if geom.geom_type not in ("Polygon", "MultiPolygon"):
        return None
    mapped = mapping(geom)
    mapped["coordinates"] = _round_coords(mapped["coordinates"], precision)
    return mapped


def build_countries(src_path: Path, out_dir: Path) -> int:
    log.info("Processing countries from %s ...", src_path.name)
    data = json.loads(src_path.read_text(encoding="utf-8"))
    index_features: list[dict[str, Any]] = []
    display_features: list[dict[str, Any]] = []

    for feat in data.get("features", []):
        props = feat.get("properties") or {}
        code = _clean_code(props, "ISO_A2", "ISO_A2_EH", "ADM0_A3", "SOV_A3")
        if not code:
            continue
        name_en = str(_prop(props, "NAME_EN", "NAME", "ADMIN") or code)
        name_ru = str(_prop(props, "NAME_RU", "NAME_LOCAL") or name_en)
        clean_props = {"code": code, "name_ru": name_ru, "name_en": name_en}

        idx_geom = _prepare_geom(feat.get("geometry"), tolerance=0.002, precision=4)
        dsp_geom = _prepare_geom(feat.get("geometry"), tolerance=0.025, precision=3)
        if idx_geom:
            index_features.append(
                {"type": "Feature", "properties": clean_props, "geometry": idx_geom}
            )
        if dsp_geom:
            display_features.append(
                {"type": "Feature", "properties": clean_props, "geometry": dsp_geom}
            )

    (out_dir / "countries_index.geojson").write_text(
        json.dumps(
            {"type": "FeatureCollection", "features": index_features},
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    (out_dir / "countries_display.geojson").write_text(
        json.dumps(
            {"type": "FeatureCollection", "features": display_features},
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    log.info("Wrote %d countries (index & display)", len(index_features))
    return len(index_features)


def build_regions(src_path: Path, out_dir: Path) -> int:
    log.info("Processing regions (admin-1) from %s ...", src_path.name)
    data = json.loads(src_path.read_text(encoding="utf-8"))
    index_features: list[dict[str, Any]] = []
    display_features: list[dict[str, Any]] = []

    for feat in data.get("features", []):
        props = feat.get("properties") or {}
        region_code = _clean_code(props, "adm1_code", "iso_3166_2", "gn_a1_code")
        country_code = _clean_code(props, "iso_a2", "adm0_a3", "sov_a3")
        if not region_code:
            continue
        name_en = str(_prop(props, "name_en", "name", "woe_name") or region_code)
        name_ru = str(_prop(props, "name_ru", "name_local") or name_en)
        clean_props = {
            "code": region_code,
            "country_code": country_code or "",
            "name_ru": name_ru,
            "name_en": name_en,
        }

        idx_geom = _prepare_geom(feat.get("geometry"), tolerance=0.002, precision=4)
        dsp_geom = _prepare_geom(feat.get("geometry"), tolerance=0.015, precision=3)
        if idx_geom:
            index_features.append(
                {"type": "Feature", "properties": clean_props, "geometry": idx_geom}
            )
        if dsp_geom:
            display_features.append(
                {"type": "Feature", "properties": clean_props, "geometry": dsp_geom}
            )

    (out_dir / "regions_index.geojson").write_text(
        json.dumps(
            {"type": "FeatureCollection", "features": index_features},
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    (out_dir / "regions_display.geojson").write_text(
        json.dumps(
            {"type": "FeatureCollection", "features": display_features},
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    log.info("Wrote %d regions (index & display)", len(index_features))
    return len(index_features)


def build_cities(src_path: Path, out_dir: Path) -> int:
    log.info("Processing populated places from %s ...", src_path.name)
    data = json.loads(src_path.read_text(encoding="utf-8"))
    cities: list[dict[str, Any]] = []

    for feat in data.get("features", []):
        geom = feat.get("geometry") or {}
        coords = geom.get("coordinates")
        if not coords or len(coords) < 2:
            continue
        props = feat.get("properties") or {}
        name_en = str(_prop(props, "name", "nameascii") or "").strip()
        if not name_en:
            continue
        name_ru = str(_prop(props, "name_ru", "namealt") or name_en).strip()
        # Filter out non-Russian `namealt` fallbacks (sometimes pipe-delimited latin strings)
        if not _prop(props, "name_ru"):
            name_ru = name_en
        country_code = _clean_code(props, "iso_a2", "adm0_a3") or ""
        try:
            pop = int(float(_prop(props, "pop_max", "pop_min") or 0))
        except (TypeError, ValueError):
            pop = 0
        cities.append(
            {
                "name_ru": name_ru,
                "name_en": name_en,
                "country_code": country_code,
                "lat": round(float(coords[1]), 4),
                "lon": round(float(coords[0]), 4),
                "pop": pop,
            }
        )

    cities.sort(key=lambda c: c["pop"], reverse=True)
    (out_dir / "cities.json").write_text(
        json.dumps(cities, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    log.info("Wrote %d cities", len(cities))
    return len(cities)


def ensure_fonts(client: httpx.Client, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for filename, (url, local_candidates) in FONT_SOURCES.items():
        dest = out_dir / filename
        if dest.exists() and dest.stat().st_size > 10_000:
            log.info("Font %s already present", filename)
            continue
        # Prefer system DejaVu first (fast in Docker with fonts-dejavu-core)
        dejavu_sys = next(
            (p for p in local_candidates if p.exists() and "dejavu" in p.name.lower()),
            None,
        )
        if dejavu_sys is not None:
            shutil.copy2(dejavu_sys, dest)
            log.info("Copied system font %s -> %s", dejavu_sys, dest)
            continue
        try:
            _download_file(client, url, dest)
            continue
        except Exception as exc:
            log.warning("Could not download %s (%s); trying local fallback", url, exc)
        fallback = next((p for p in local_candidates if p.exists()), None)
        if fallback is not None:
            shutil.copy2(fallback, dest)
            log.info("Copied fallback font %s -> %s", fallback, dest)
        else:
            log.warning("No font found for %s — Pillow will use runtime fallback", filename)


def main() -> int:
    GEO_OUT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    with httpx.Client(timeout=httpx.Timeout(120.0, connect=20.0)) as client:
        raw_paths = {
            key: _download_file(client, url, CACHE_DIR / Path(url).name)
            for key, url in NE_FILES.items()
        }
        build_countries(raw_paths["countries"], GEO_OUT_DIR)
        build_regions(raw_paths["regions"], GEO_OUT_DIR)
        build_cities(raw_paths["places"], GEO_OUT_DIR)
        ensure_fonts(client, FONTS_OUT_DIR)

    # Print asset sizes
    for folder in (GEO_OUT_DIR, FONTS_OUT_DIR):
        for p in sorted(folder.iterdir()):
            if p.is_file():
                log.info(
                    "Asset ready: %s (%.2f MB)",
                    p.relative_to(ROOT_DIR),
                    p.stat().st_size / 1_048_576,
                )
    return 0


if __name__ == "__main__":
    sys.exit(main())
