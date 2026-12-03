#!/usr/bin/env python3
"""Turn one generated JPEG into a Lodge town house sprite (GUL-2601, AC-2).

The three steps are deliberately separate, because each has its own failure mode:

  key      flood fill from the frame border over the near-white background, so the
           white INSIDE a window frame (unreachable from the border) survives. A plain
           "make white transparent" pass eats every window pane - the fixture in
           scripts/art/tests/test_artgen.py has an enclosed white window for exactly
           that reason.
  fit      NEAREST resize into the house footprint, aspect preserved, bottom-anchored,
           with one transparent pixel of margin on every edge. Nearest only: a bilinear
           downscale of pixel art is a smear, and the checker would then find colours
           that are not in the palette.
  palette  the shared set-1 palette, applied by the existing quantiser in
           scripts/v3/gen_office01_art.py - imported, never copied. That module owns
           the palette (it is what the shipped office/town art was quantised through),
           so a second copy here would be a second source of truth.

House footprint: the renderer draws a house on a PLOT_W x PLOT_H tile lot with a one
tile inset on each side (`frontend/v3/src/town.js`, HOUSE_INSET = 1), so the sprite is
(PLOT_W - 2) x (PLOT_H - 2) tiles = 10 x 8 tiles at TILE = 32 px = 320 x 256.
"""

from __future__ import annotations

import sys
from io import BytesIO
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
V3_SCRIPTS = REPO_ROOT / "scripts" / "v3"
if str(V3_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(V3_SCRIPTS))

# The one palette. `gen_office01_art` declares it once for every v3 asset (AC3 of SOU-158).
import gen_office01_art as base  # noqa: E402  (path set up above)

HOUSE_FOOTPRINT = (320, 256)

PALETTE = {name: rgb for (name, _hex), rgb in zip(base.PALETTE, base.PALETTE_RGB)}
PALETTE_RGB = list(PALETTE.values())
PALETTE_NAME = "office-01 set 1 (scripts/v3/gen_office01_art.py PALETTE, 32 colours)"

# A pixel counts as background when it is (nearly) white. 232 rather than 255: a JPEG
# background is not flat, and the generator's "pure white" is never quite pure. The
# flood fill is what keeps this safe - the tolerance only ever reaches pixels connected
# to the frame border.
WHITE_MIN = 232

# The previous town art set (GUL-2494) asked FLUX for a magenta key instead of white.
# Kept as a fallback so a backend that ignores the white instruction still keys out.
MAGENTA = (255, 0, 255)
MAGENTA_TOL = 60


def _is_background(rgb) -> bool:
    r, g, b = rgb[:3]
    if r >= WHITE_MIN and g >= WHITE_MIN and b >= WHITE_MIN:
        return True
    return (
        abs(r - MAGENTA[0]) <= MAGENTA_TOL
        and g <= MAGENTA_TOL
        and abs(b - MAGENTA[2]) <= MAGENTA_TOL
    )


def key_background(img: Image.Image) -> Image.Image:
    """Flood fill the background from the frame border and make it transparent.

    Only background-coloured pixels CONNECTED to the border are cleared, so an enclosed
    white window pane (surrounded by a dark frame) stays opaque.
    """
    img = img.convert("RGBA")
    px = img.load()
    w, h = img.size

    seen = bytearray(w * h)
    stack = [(x, 0) for x in range(w)]
    stack += [(x, h - 1) for x in range(w)]
    stack += [(0, y) for y in range(h)]
    stack += [(w - 1, y) for y in range(h)]

    while stack:
        x, y = stack.pop()
        if not (0 <= x < w and 0 <= y < h):
            continue
        i = y * w + x
        if seen[i]:
            continue
        seen[i] = 1
        if not _is_background(px[x, y]):
            continue
        px[x, y] = (0, 0, 0, 0)
        stack.append((x + 1, y))
        stack.append((x - 1, y))
        stack.append((x, y + 1))
        stack.append((x, y - 1))
    return img


def fit(img: Image.Image, size=HOUSE_FOOTPRINT) -> Image.Image:
    """Scale the content into `size` with NEAREST, bottom-anchored, 1 px transparent border.

    The border is part of the sprite contract: the renderer puts the house on a tile lot,
    and an opaque edge pixel would bleed over the grass when the sprite is placed on a
    tile boundary. So the content is fitted into (w - 2, h - 2) and pasted one pixel in.
    """
    img = img.convert("RGBA")
    w, h = size
    inner_w, inner_h = max(1, w - 2), max(1, h - 2)

    bbox = img.getchannel("A").getbbox()
    content = img.crop(bbox) if bbox else img
    cw, ch = content.size
    if cw == 0 or ch == 0:  # pragma: no cover - an empty image has no bbox
        return Image.new("RGBA", size, (0, 0, 0, 0))

    scale = min(inner_w / cw, inner_h / ch)
    nw = max(1, min(inner_w, int(round(cw * scale))))
    nh = max(1, min(inner_h, int(round(ch * scale))))

    resized = content.resize((nw, nh), Image.NEAREST)
    out = Image.new("RGBA", size, (0, 0, 0, 0))
    out.paste(resized, (max(1, (w - nw) // 2), h - 1 - nh), resized)
    return out


def postprocess(jpeg_bytes: bytes, size=HOUSE_FOOTPRINT) -> Image.Image:
    """JPEG bytes -> keyed, fitted, palette-locked RGBA sprite of exactly `size`."""
    raw = Image.open(BytesIO(jpeg_bytes))
    raw.load()
    keyed = key_background(raw)
    fitted = fit(keyed, size)
    # quantise() also binarises alpha, so no semi-transparent halo can survive as an
    # off-palette blend, and it zeroes the RGB of transparent pixels.
    return base.quantise(fitted, palette=PALETTE_RGB)


def check_sprite(img: Image.Image, size=HOUSE_FOOTPRINT) -> list[str]:
    """Report "size" / "border" / "colour" faults. Empty list means the sprite is usable."""
    faults: list[str] = []

    if tuple(img.size) != tuple(size):
        faults.append(
            f"size: {img.size[0]}x{img.size[1]}, want {size[0]}x{size[1]}"
        )
        # Border and palette checks on a wrong-sized canvas are noise, not evidence.
        return faults

    img = img.convert("RGBA")
    w, h = img.size
    px = img.load()

    border = [(x, 0) for x in range(w)]
    border += [(x, h - 1) for x in range(w)]
    border += [(0, y) for y in range(h)]
    border += [(w - 1, y) for y in range(h)]
    opaque_border = [p for p in border if px[p[0], p[1]][3] != 0]
    if opaque_border:
        faults.append(
            f"border: {len(opaque_border)} border pixel(s) are not transparent, "
            f"e.g. {opaque_border[0]}"
        )

    palette = set(PALETTE_RGB)
    off = []
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a == 0:
                continue
            if (r, g, b) not in palette:
                off.append(((x, y), (r, g, b)))
    if off:
        faults.append(
            f"colour: {len(off)} pixel(s) outside the set-1 palette, e.g. {off[0]}"
        )
    return faults
