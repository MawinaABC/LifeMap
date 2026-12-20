"""Cyrillic-safe TrueType font loader for Pillow poster & memory card rendering."""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

log = logging.getLogger(__name__)

_DEFAULT_REGULAR_CANDIDATES = (
    Path("assets/fonts/DejaVuSans.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    Path(r"C:\Windows\Fonts\segoeui.ttf"),
    Path(r"C:\Windows\Fonts\arial.ttf"),
)

_DEFAULT_BOLD_CANDIDATES = (
    Path("assets/fonts/DejaVuSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path(r"C:\Windows\Fonts\segoeuib.ttf"),
    Path(r"C:\Windows\Fonts\arialbd.ttf"),
)


def resolve_font_path(fonts_dir: Path | str | None, *, bold: bool = False) -> str | None:
    target_name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    candidates: list[Path] = []
    if fonts_dir is not None:
        candidates.append(Path(fonts_dir) / target_name)
    candidates.extend(_DEFAULT_BOLD_CANDIDATES if bold else _DEFAULT_REGULAR_CANDIDATES)
    for path in candidates:
        if path.exists():
            return str(path)
    return None


@lru_cache(maxsize=64)
def load_font(
    size: int,
    *,
    bold: bool = False,
    fonts_dir: str | None = None,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = resolve_font_path(fonts_dir, bold=bold)
    if path is not None:
        try:
            return ImageFont.truetype(path, size=size)
        except OSError as exc:
            log.warning("Failed to load font %s: %s", path, exc)
    return ImageFont.load_default()
