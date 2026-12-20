"""HMAC-signed photo URLs + in-memory bounded LRU/TTL cache (0 MB user photos on disk)."""

from __future__ import annotations

import hashlib
import hmac
import io
import logging
import time
from collections import OrderedDict
from typing import Any

from PIL import Image, ImageDraw

from backend.services.fonts import load_font

log = logging.getLogger(__name__)


def sign_photo_url(
    checkin_id: int,
    user_id: int,
    secret: str,
    *,
    ttl_sec: int = 1800,
    now_ts: int | None = None,
) -> str:
    exp = (int(time.time()) if now_ts is None else int(now_ts)) + ttl_sec
    payload = f"{checkin_id}:{user_id}:{exp}".encode()
    sig = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return f"/api/v1/photos/{checkin_id}?u={user_id}&exp={exp}&sig={sig}"


def verify_photo_signature(
    checkin_id: int,
    user_id: int,
    exp: int,
    sig: str,
    secret: str,
    *,
    now_ts: int | None = None,
) -> bool:
    current = int(time.time()) if now_ts is None else int(now_ts)
    if exp < current or not sig:
        return False
    payload = f"{checkin_id}:{user_id}:{exp}".encode()
    expected = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig)


class PhotoCache:
    """Thread/asyncio-friendly in-memory LRU cache bounded by byte size and TTL."""

    def __init__(self, max_mb: int = 64, ttl_sec: int = 1800) -> None:
        self.max_bytes = max(1, max_mb) * 1024 * 1024
        self.ttl_sec = ttl_sec
        self._items: OrderedDict[str, tuple[float, bytes, str]] = OrderedDict()
        self._current_bytes = 0

    def get(self, key: str) -> tuple[bytes, str] | None:
        entry = self._items.get(key)
        if entry is None:
            return None
        expires_at, data, media_type = entry
        if expires_at < time.monotonic():
            self._remove(key)
            return None
        self._items.move_to_end(key)
        return (data, media_type)

    def put(self, key: str, data: bytes, media_type: str = "image/jpeg") -> None:
        size = len(data)
        if size > self.max_bytes:
            return
        if key in self._items:
            self._remove(key)
        expires_at = time.monotonic() + self.ttl_sec
        self._items[key] = (expires_at, data, media_type)
        self._current_bytes += size
        self._evict()

    def _remove(self, key: str) -> None:
        entry = self._items.pop(key, None)
        if entry is not None:
            self._current_bytes -= len(entry[1])

    def _evict(self) -> None:
        now = time.monotonic()
        expired = [k for k, (exp, _, _) in self._items.items() if exp < now]
        for k in expired:
            self._remove(k)
        while self._current_bytes > self.max_bytes and self._items:
            oldest_key, (_, data, _) = self._items.popitem(last=False)
            self._current_bytes -= len(data)


def _guess_media_type(file_path: str | None) -> str:
    if not file_path:
        return "image/jpeg"
    lower = file_path.lower()
    if lower.endswith(".png"):
        return "image/png"
    if lower.endswith(".webp"):
        return "image/webp"
    return "image/jpeg"


def _render_dev_sample_jpeg(tag: str, fonts_dir: str | None = None) -> bytes:
    """Render an atmospheric synthetic postcard strictly for DEV_MODE local preview."""
    w, h = 800, 520
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    # Warm sunset gradient
    for y in range(h):
        t = y / h
        if "paris" in tag:
            r = int(28 + 185 * (t**1.4))
            g = int(42 + 110 * (t**1.2))
            b = int(86 + 68 * (1 - t * 0.4))
        elif "almaty" in tag:
            r = int(20 + 60 * t)
            g = int(68 + 115 * t)
            b = int(125 + 65 * (1 - t * 0.5))
        else:
            r = int(38 + 205 * (t**0.9))
            g = int(24 + 98 * (t**1.15))
            b = int(78 + 45 * (1 - t))
        draw.line([(0, y), (w, y)], fill=(min(255, r), min(255, g), min(255, b)))

    # Glowing sun & layered horizon silhouettes
    draw.ellipse((w // 2 - 75, 130, w // 2 + 75, 280), fill=(255, 224, 150))
    draw.polygon(
        [
            (0, 360),
            (140, 290),
            (290, 350),
            (460, 265),
            (640, 345),
            (800, 285),
            (800, 520),
            (0, 520),
        ],
        fill=(24, 29, 48),
    )
    draw.polygon(
        [
            (0, 400),
            (180, 355),
            (360, 405),
            (540, 345),
            (720, 395),
            (800, 370),
            (800, 520),
            (0, 520),
        ],
        fill=(14, 18, 30),
    )

    label_map = {
        "sunset": "Самый странный закат за всю осень",
        "paris": "Огни набережной Сены",
        "almaty": "Вид на горы над Алматы",
    }
    subtitle = label_map.get(tag, "Демо-фото из архива LifeMap")
    title_font = load_font(22, bold=True, fonts_dir=fonts_dir)
    sub_font = load_font(26, bold=False, fonts_dir=fonts_dir)
    draw.text((40, 36), "LIFEMAP · DEMO PHOTO", fill=(255, 255, 255), font=title_font)
    draw.text((40, 444), subtitle, fill=(242, 246, 255), font=sub_font)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    return buf.getvalue()


async def fetch_photo_bytes(
    *,
    bot: Any | None,
    file_id: str,
    cache: PhotoCache,
    dev_mode: bool = False,
    fonts_dir: str | None = None,
) -> tuple[bytes, str]:
    cached = cache.get(file_id)
    if cached is not None:
        return cached

    if dev_mode and file_id.startswith("dev_sample:"):
        tag = file_id.split(":", 1)[1]
        data = _render_dev_sample_jpeg(tag, fonts_dir=fonts_dir)
        cache.put(file_id, data, "image/jpeg")
        return (data, "image/jpeg")

    if bot is None:
        raise RuntimeError("Telegram bot is not configured to fetch photo")

    tg_file = await bot.get_file(file_id)
    if not tg_file.file_path:
        raise RuntimeError("Telegram returned empty file_path")
    buf = io.BytesIO()
    await bot.download_file(tg_file.file_path, destination=buf)
    data = buf.getvalue()
    media_type = _guess_media_type(tg_file.file_path)
    cache.put(file_id, data, media_type)
    return (data, media_type)
