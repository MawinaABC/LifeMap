"""Runtime fallback loader for Natural Earth GIS datasets and Cyrillic TTF fonts.

When static assets exist on disk (local dev, Docker, full Vercel bundles), zero network
calls are made. If a serverless deployment omits the 26 MB ``assets/`` directory, files
are downloaded once into ``/tmp/lifemap_assets`` (atomically) from GitHub raw URLs.
"""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

DEFAULT_ASSETS_BASE_URL = "https://raw.githubusercontent.com/MawinaABC/LifeMap/main/assets"

REQUIRED_GEO_FILES = (
    "countries_index.geojson",
    "countries_display.geojson",
    "regions_index.geojson",
    "regions_display.geojson",
    "cities.json",
)
REQUIRED_FONT_FILES = (
    "DejaVuSans.ttf",
    "DejaVuSans-Bold.ttf",
)


async def _download_one(client: httpx.AsyncClient, url: str, dest: Path) -> None:
    if dest.is_file() and dest.stat().st_size > 1024:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    async with client.stream("GET", url, follow_redirects=True) as resp:
        resp.raise_for_status()
        with tmp.open("wb") as fh:
            async for chunk in resp.aiter_bytes(chunk_size=131_072):
                fh.write(chunk)
    tmp.replace(dest)
    log.info("Downloaded runtime asset %s (%.2f MB)", dest.name, dest.stat().st_size / 1_048_576)


async def ensure_runtime_assets(
    geo_dir: Path,
    fonts_dir: Path,
    *,
    base_url: str | None = None,
) -> tuple[Path, Path]:
    """Return paths containing Natural Earth datasets and fonts, fetching to /tmp if absent."""
    has_geo = (geo_dir / "countries_index.geojson").is_file()
    has_fonts = (fonts_dir / "DejaVuSans.ttf").is_file()
    if has_geo and has_fonts:
        return (geo_dir, fonts_dir)

    root_url = (
        (base_url or os.environ.get("ASSETS_BASE_URL") or DEFAULT_ASSETS_BASE_URL)
        .strip()
        .rstrip("/")
    )
    tmp_root = Path(tempfile.gettempdir()) / "lifemap_assets"
    target_geo = geo_dir if has_geo else (tmp_root / "geo")
    target_fonts = fonts_dir if has_fonts else (tmp_root / "fonts")

    tasks: list[tuple[str, Path]] = []
    if not has_geo:
        for fname in REQUIRED_GEO_FILES:
            dest = target_geo / fname
            if not (dest.is_file() and dest.stat().st_size > 1024):
                tasks.append((f"{root_url}/geo/{fname}", dest))
    if not has_fonts:
        for fname in REQUIRED_FONT_FILES:
            dest = target_fonts / fname
            if not (dest.is_file() and dest.stat().st_size > 1024):
                tasks.append((f"{root_url}/fonts/{fname}", dest))

    if tasks:
        log.info("Bootstrapping %d missing runtime assets from %s ...", len(tasks), root_url)
        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
            await asyncio.gather(*(_download_one(client, url, dest) for url, dest in tasks))

    return (target_geo, target_fonts)
