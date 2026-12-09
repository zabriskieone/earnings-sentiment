"""Logos: the empty border round a logo is trimmed so it fills its tile."""

import io

from PIL import Image

from earnings_sentiment import logos


def _png(im: Image.Image) -> bytes:
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def test_trim_removes_white_and_transparent_borders():
    white = Image.new("RGBA", (100, 100), (255, 255, 255, 255))
    white.paste((20, 20, 20, 255), (40, 30, 60, 80))  # a 20x50 mark on a white square
    out = Image.open(io.BytesIO(logos.trim(_png(white))))
    assert out.size == (24, 54)  # the mark plus a 4% margin each side

    clear = Image.new("RGBA", (200, 100), (0, 0, 0, 0))
    clear.paste((255, 255, 255, 255), (50, 40, 150, 60))  # an all-white logo on transparency keeps its shape
    assert Image.open(io.BytesIO(logos.trim(_png(clear)))).size == (108, 28)


def test_trim_leaves_full_bleed_logos_alone():
    full = _png(Image.new("RGBA", (64, 64), (0, 120, 212, 255)))
    assert logos.trim(full) == full
