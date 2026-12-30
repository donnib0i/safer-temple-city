"""Link-preview images (1200 x 630 PNG) for Safer SGV: one true number, what it counts, and the place. No browser needed."""
from __future__ import annotations

import io
from functools import lru_cache
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

FONTS = Path(__file__).resolve().parent.parent / "site_src" / "sgv_city" / "fonts"
W, H, PAD = 1200, 630, 84
NIGHT, LAMP, MOON, DIM = "#1a2350", "#ffd28a", "#e9edff", "#b3bce6"


@lru_cache
def _ttf(name: str) -> bytes:
    f = TTFont(next(FONTS.glob(f"{name}*.woff2")))
    f.flavor = None
    b = io.BytesIO()
    f.save(b)
    return b.getvalue()


@lru_cache
def font(name: str, size: int, weight: int) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(io.BytesIO(_ttf(name)), size)
    axes = f.get_variation_axes()
    f.set_variation_by_axes([weight if b"eight" in a["name"] or a["maximum"] >= 400 and a["minimum"] >= 100 else min(max(size, a["minimum"]), a["maximum"]) for a in axes])
    return f


def wrap(d: ImageDraw.ImageDraw, text: str, f, width: int) -> list[str]:
    out = [""]
    for w in text.split():
        t = f"{out[-1]} {w}".strip()
        if d.textlength(t, font=f) <= width or not out[-1]:
            out[-1] = t
        else:
            out.append(w)
    return out


@lru_cache
def _ground() -> Image.Image:
    im = Image.new("RGB", (W, H), NIGHT)
    d = ImageDraw.Draw(im)
    for y in range(H - 150, H):             # first light along the bottom, like the site
        t = (y - H + 150) / 150
        a, b = (26, 35, 80), (143, 76, 105)
        d.line([(0, y), (W, y)], fill=tuple(round(p + (q - p) * t * .75) for p, q in zip(a, b)))
    return im


def card(number: str, what: str, place: str, foot: str) -> bytes:
    im = _ground().copy()
    d = ImageDraw.Draw(im)
    d.ellipse((PAD, 74, PAD + 16, 90), fill="#ffb35c")
    d.text((PAD + 32, 82), "Safer SGV", font=font("literata", 34, 500), fill=MOON, anchor="lm")
    d.text((PAD - 8, 226), number, font=font("literata", 190, 400), fill=LAMP, anchor="lm")
    y = 370
    d.text((PAD, y), what, font=font("albert", 36, 400), fill=DIM, anchor="lm")
    for size in (66, 58, 50, 42, 36):       # the longest school name still fits on two lines
        f = font("literata", size, 400)
        lines = wrap(d, place, f, W - 2 * PAD)
        if len(lines) <= (1 if size > 58 else 2):
            break
    lines = lines[:2] if len(lines) <= 2 else [lines[0], lines[1].rstrip(" /") + "…"]
    y += 62 if len(lines) == 1 else 50
    for ln in lines:
        d.text((PAD, y), ln, font=f, fill=MOON, anchor="lm")
        y += round(size * 1.14)
    d.text((PAD, H - 56), foot, font=font("albert", 30, 500), fill=MOON, anchor="lm")
    b = io.BytesIO()
    im.quantize(96, dither=Image.Dither.NONE).save(b, "PNG", optimize=True)
    return b.getvalue()
