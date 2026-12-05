#!/usr/bin/env python3
"""
make_assets.py — regenerate the raster brand assets from the source of truth.

The SVG rasteriser is not available on this host, so the icon mark is
redrawn with Pillow primitives using the exact coordinates and colours
from icon.svg. Everything is supersampled 2x (4x for the tiny favicon)
and downsampled, which is what gives the hairlines clean edges.

Fonts are converted out of the self-hosted woff2 subsets with fontTools,
so the Open Graph card is set in the real Space Grotesk / JetBrains Mono
rather than a system fallback.

  python3 scripts/make_assets.py

Outputs:
  favicon.ico                16 / 32 / 48 / 64
  apple-touch-icon.png       180x180
  assets/images/og.png       1200x630
"""

from __future__ import annotations

import math
import random
import tempfile
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "assets" / "fonts"

GROUND = (4, 6, 10)          # --ink-000  #04060a
HAIRLINE = (30, 39, 49)      # --border   #1e2731
ACCENT = (0, 216, 255)       # --brand-cyan #00d8ff
INK = (238, 242, 247)        # --text     #eef2f7
MUTED = (139, 154, 171)      # --text-muted #8b9aab
FAINT = (22, 30, 38)         # panel fill / faint rules


# ── font helpers ──────────────────────────────────────────────────
def _to_ttf(woff2: Path, out: Path) -> Path:
    """decompress a woff2 subset to a plain ttf Pillow can open"""
    font = TTFont(str(woff2))
    font.flavor = None
    font.save(str(out))
    return out


def load(name: str, size: int, weight: int | None = None) -> ImageFont.FreeTypeFont:
    """load a brand font at `size`, pinning the wght axis when variable"""
    src = FONTS / name
    key = f"{src.stem}-{size}-{weight}.ttf"
    cache = Path(tempfile.gettempdir()) / f"nexus-{key}"
    if not cache.exists():
        _to_ttf(src, cache)
    font = ImageFont.truetype(str(cache), size)
    if weight is not None:
        try:
            font.set_variation_by_axes([weight])
        except Exception:
            try:
                font.set_variation_by_name("Bold" if weight >= 600 else "Regular")
            except Exception:
                pass  # static subset: keep the single instance it shipped
    return font


# ── the icon mark (mirrors the Nexus ribbon SVG) ──────────────────
def draw_mark(size: int) -> Image.Image:
    """Rasterize the vector ribbon mark for square platform icon formats."""
    scale = size * 4 / 96
    canvas_size = size * 4
    img = Image.new("RGBA", (canvas_size, canvas_size), GROUND + (255,))
    draw = ImageDraw.Draw(img)

    def points(coords):
        return [(round(x * scale), round(y * scale)) for x, y in coords]

    ribbon = points([(17, 77), (17, 28), (20, 20), (24, 18), (31, 21), (72, 58), (72, 17)])
    draw.line(ribbon, fill=(0, 111, 145, 255), width=max(2, round(20 * scale)), joint="curve")
    draw.line(ribbon, fill=(0, 216, 255, 255), width=max(2, round(15 * scale)), joint="curve")
    draw.line(points([(25, 25), (67, 63)]), fill=(0, 121, 157, 255), width=max(1, round(4 * scale)))
    draw.line(points([(72, 21), (72, 56)]), fill=(138, 245, 255, 255), width=max(1, round(2 * scale)))

    for x, y in (ribbon[0], ribbon[-1]):
        radius = max(1, round(7.5 * scale))
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=(0, 216, 255, 255))
    return img.resize((size, size), Image.LANCZOS)


def make_favicon() -> None:
    sizes = [16, 32, 48, 64]
    images = [draw_mark(s) for s in sizes]
    images[-1].save(
        ROOT / "favicon.ico",
        format="ICO",
        sizes=[(s, s) for s in sizes],
        append_images=images[:-1],
    )
    print(f"[assets] favicon.ico  {sizes}")


def make_apple_touch() -> None:
    # iOS masks its own corners; ship a flat square, no transparency
    mark = draw_mark(180).convert("RGBA")
    out = Image.new("RGBA", (180, 180), GROUND + (255,))
    out.alpha_composite(mark)
    out.convert("RGB").save(ROOT / "apple-touch-icon.png")
    print("[assets] apple-touch-icon.png 180x180")


# ── the Open Graph card ───────────────────────────────────────────
def outline_text(
    base: Image.Image, xy: tuple[int, int], text: str, font, color, width: int
) -> None:
    """stamp outline-only text (Pillow cannot stroke with a hollow fill)"""
    probe = ImageDraw.Draw(base)
    box = probe.textbbox((0, 0), text, font=font)
    w, h = box[2] - box[0] + width * 4, box[3] - box[1] + width * 4
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).text(
        (width * 2 - box[0], width * 2 - box[1]), text, font=font, fill=255
    )
    ring = ImageChops.subtract(mask.filter(ImageFilter.MaxFilter(width * 2 + 1)), mask)
    base.paste(Image.new("RGBA", (w, h), color + (255,)), (xy[0] - width * 2, xy[1] - width * 2), ring)


def node_field(size: tuple[int, int], seed: int = 7) -> Image.Image:
    """the hero's constellation, frozen — decorative, never the ground"""
    w, h = size
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    rng = random.Random(seed)

    pts = [(rng.uniform(0, w), rng.uniform(0, h)) for _ in range(46)]
    link = min(w, h) * 0.16
    for i, a in enumerate(pts):
        for b in pts[i + 1:]:
            dist = math.dist(a, b)
            if dist > link:
                continue
            fade = 1 - dist / link
            alpha = int(56 * fade)
            d.line([a, b], fill=HAIRLINE + (alpha,), width=1)
    for i, (x, y) in enumerate(pts):
        r = 2 if i % 5 else 3
        d.ellipse([x - r, y - r, x + r, y + r], fill=ACCENT + (70,))
    return layer


def tracked(draw: ImageDraw.ImageDraw, xy, text, font, fill, track: int) -> int:
    """letter-spaced text; returns the x cursor after the last glyph"""
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill)
        x += int(draw.textlength(ch, font=font)) + track
    return x


def make_og() -> None:
    S = 2                                   # supersample
    W, H = 1200 * S, 630 * S
    img = Image.new("RGBA", (W, H), GROUND + (255,))
    img.alpha_composite(node_field((W, H)))
    # the left rail the page reserves on wide screens
    d = ImageDraw.Draw(img)
    rail = 10 * S
    d.rectangle([rail, 0, rail + 1, H], fill=HAIRLINE + (255,))

    pad = 78 * S
    h1 = load("SpaceGrotesk.woff2", 118 * S, 600)
    h1b = load("SpaceGrotesk.woff2", 118 * S, 300)
    mono = load("JetBrainsMono.woff2", 19 * S, 500)
    mono_s = load("JetBrainsMono.woff2", 16 * S, 500)

    # vector brand mark rasterized for the social-preview image
    mark = draw_mark(102 * S)
    mark_x, mark_y = W - pad - mark.width, 56 * S
    img.alpha_composite(mark, (mark_x, mark_y))
    brand_x = mark_x - 355 * S
    brand_font = load("SpaceGrotesk.woff2", 46 * S, 700)
    brand_y = 76 * S
    nexus_x = brand_x
    for part, color in (("NE", INK), ("X", ACCENT), ("US", INK)):
        d.text((nexus_x, brand_y), part, font=brand_font, fill=color + (255,))
        nexus_x += d.textlength(part, font=brand_font)
    d.text((brand_x + 2 * S, 140 * S), "A U T O M A T I O N", font=mono, fill=ACCENT + (255,))

    # eyebrow
    ey = 92 * S
    d.rectangle([pad, ey + 9 * S, pad + 40 * S, ey + 10 * S], fill=ACCENT + (255,))
    tracked(
        d, (pad + 56 * S, ey), "NEXUS AUTOMATION / PORTFOLIO", mono, MUTED + (255,), 3 * S
    )

    # the name — filled first name, outlined surname, same as the hero
    d.text((pad, 148 * S), "Aleem", font=h1, fill=INK + (255,))
    outline_text(img, (pad, 262 * S), "Shahzad", h1b, (60, 74, 90), 2 * S)

    # what he does
    d.text(
        (pad, 414 * S),
        "Technical SEO  /  Python + CDP automation  /  Full-stack",
        font=load("SpaceGrotesk.woff2", 26 * S, 400),
        fill=MUTED + (255,),
    )

    # the three numbers he leads with
    d.rectangle([pad, 484 * S, W - pad, 485 * S], fill=HAIRLINE + (255,))
    x = tracked(d, (pad, 508 * S), "7+ YEARS", mono_s, INK + (255,), 2 * S)
    x = tracked(d, (x + 26 * S, 508 * S), "100+ AUTOMATION BOTS", mono_s, MUTED + (255,), 2 * S)
    tracked(d, (x + 26 * S, 508 * S), "10M+ ORGANIC REACH", mono_s, ACCENT + (255,), 2 * S)

    d.text(
        (pad, 556 * S), "aleemshahad.github.io/portfolio", font=mono_s, fill=(70, 84, 100) + (255,)
    )

    img.convert("RGB").resize((1200, 630), Image.LANCZOS).save(
        ROOT / "assets" / "images" / "og.png"
    )
    print("[assets] og.png 1200x630")


if __name__ == "__main__":
    (ROOT / "assets" / "images").mkdir(parents=True, exist_ok=True)
    make_favicon()
    make_apple_touch()
    make_og()
    print("[assets] done")
