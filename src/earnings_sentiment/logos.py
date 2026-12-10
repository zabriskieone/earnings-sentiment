"""Company logos for the dashboard and reports.

Logos are downloaded once per ticker from Financial Modeling Prep's public image
URL (no account or key needed; only the ticker symbol is sent), cached on disk
and embedded as data URIs so reports work offline. When no logo is available
the company gets a gradient monogram tile instead.
"""

from __future__ import annotations

import base64
import html
import time
from pathlib import Path

import requests

from . import config
from .brand import GRADIENT

LOGO_URL = "https://financialmodelingprep.com/image-stock/{ticker}.png"
MISSING_RETRY_DAYS = 7


def _cache_dir() -> Path:
    d = Path(config.CACHE_DIR) / "logos"
    d.mkdir(parents=True, exist_ok=True)
    return d


def logo_png(ticker: str, timeout: float = 6.0) -> bytes | None:
    """PNG bytes of the company logo, or None if there isn't one."""
    t = ticker.upper().replace("/", "-")
    path = _cache_dir() / f"{t}.png"
    missing = _cache_dir() / f"{t}.missing"
    if path.exists() and path.stat().st_size > 0:
        return path.read_bytes()
    if missing.exists() and (time.time() - missing.stat().st_mtime) < MISSING_RETRY_DAYS * 86400:
        return None
    try:
        resp = requests.get(LOGO_URL.format(ticker=t), timeout=timeout,
                            headers={"User-Agent": "EarningsPulse/1.0"})
        data = resp.content
        if resp.status_code == 200 and data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 200:
            config.atomic_write(path, data)
            return data
        missing.touch()
    except requests.RequestException:
        pass  # offline: show the monogram, try again next time
    return None


def trim(data: bytes, margin: float = 0.04) -> bytes:
    """Crop the empty border round a logo (transparent or plain white), leaving a thin margin.

    Many source logos sit small in the middle of a large square, so they looked tiny on their tile.
    """
    from io import BytesIO

    from PIL import Image, ImageChops

    im = Image.open(BytesIO(data)).convert("RGBA")
    solid = im.getchannel("A").point(lambda a: 255 if a > 24 else 0)
    ink = ImageChops.difference(im.convert("RGB"), Image.new("RGB", im.size, (255, 255, 255))).convert("L")
    content = ImageChops.multiply(ink.point(lambda v: 255 if v > 18 else 0), solid)
    box = content.getbbox() or solid.getbbox()  # an all-white logo on transparency: keep its shape
    if not box:
        return data
    pad = int(max(box[2] - box[0], box[3] - box[1]) * margin)
    box = (max(0, box[0] - pad), max(0, box[1] - pad), min(im.width, box[2] + pad), min(im.height, box[3] + pad))
    if box == (0, 0, im.width, im.height):
        return data
    out = BytesIO()
    im.crop(box).save(out, "PNG", optimize=True)
    return out.getvalue()


def trimmed_png(ticker: str) -> bytes | None:
    """The logo with its empty border removed (cached next to the original)."""
    data = logo_png(ticker)
    if not data:
        return None
    t = ticker.upper().replace("/", "-")
    path = _cache_dir() / f"{t}.trim.png"
    src = _cache_dir() / f"{t}.png"
    if path.exists() and src.exists() and path.stat().st_mtime >= src.stat().st_mtime:
        return path.read_bytes()
    try:
        out = trim(data)
    except Exception:  # an odd image: show it as it is
        return data
    config.atomic_write(path, out)
    return out


def logo_data_uri(ticker: str) -> str | None:
    data = trimmed_png(ticker)
    return f"data:image/png;base64,{base64.b64encode(data).decode()}" if data else None


def monogram(ticker: str) -> str:
    letters = "".join(ch for ch in ticker.upper() if ch.isalpha())[:2] or ticker[:2].upper()
    return letters


def logo_html(ticker: str, size: int = 56, radius: int = 16) -> str:
    """Logo on a white tile, or a gradient monogram tile when no logo exists."""
    uri = logo_data_uri(ticker)
    common = (f"width:{size}px;height:{size}px;border-radius:{radius}px;flex:0 0 auto;"
              "display:grid;place-items:center;box-shadow:0 6px 18px rgba(15,13,31,0.25);")
    if uri:
        pad = max(3, size // 10)
        return (f'<div class="ep-logo-tile" style="{common}background:#fff;padding:{pad}px;">'
                f'<img src="{uri}" alt="{html.escape(ticker)} logo" '
                f'style="max-width:100%;max-height:100%;object-fit:contain;"></div>')
    g0, g1, g2 = GRADIENT
    return (f'<div class="ep-logo-tile" style="{common}background:linear-gradient(135deg,#c4b5fd,#f0abfc);'
            f'color:{g0};font-weight:800;font-size:{int(size * 0.36)}px;letter-spacing:-0.02em;">'
            f"{html.escape(monogram(ticker))}</div>")
