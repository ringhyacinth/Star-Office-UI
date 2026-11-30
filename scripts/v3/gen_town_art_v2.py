#!/usr/bin/env python3
"""Generate Lodge town art set 1 v2: dirt road, soft edges, props at full size (GUL-2383).

Mac-side FLUX.2-klein-4B pipeline, adapted from gen_office01_art.py.
Palette: office-01 (the existing generated art palette) - 32 colours.
Tiles that repeat are DRAWN from the palette; props are FLUX-generated.
Outputs *_v2.png next to the v1 files; never overwrites v1.

Usage:
    VENV=~/.venvs/sou-flux
    $VENV/bin/python scripts/v3/gen_town_art_v2.py generate [--only id,...] [--force]
    python3 scripts/v3/gen_town_art_v2.py assemble
    python3 scripts/v3/gen_town_art_v2.py clean
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import gen_office01_art as base  # noqa: E402

from gen_office01_art import (  # noqa: E402
    KEY, NO_TEXT, STYLE, VIEW, _label, _nearest, _dither_none,
    base_row_coverage, best_tile_crop, content_bbox, content_bottom_row,
    despeckle_outline, drop_stray_islands, fill_interior_holes, fit_to_canvas,
    key_magenta, quantise, seam_ratio, substantial_bbox,
)

REPO = HERE.parent.parent
SET = "set1"
OUT = REPO / "assets" / "generated" / "town" / SET
SERVED = None

MODEL_ID = base.MODEL_ID
STEPS = base.STEPS
GUIDANCE = base.GUIDANCE

TILE = 32
PALETTE = base.PALETTE
PALETTE_HEX = base.PALETTE_HEX
PALETTE_RGB = base.PALETTE_RGB

# colour name lookup
_BY_NAME = {name: hexv for name, hexv in PALETTE}
def C(name):
    return _BY_NAME[name]

LOOK = ("Cozy top-down 3/4 pixel-art town, autumn daylight, warm muted palette of ochre, "
        "cream, weathered grey and deep indigo with muted sage-green grass. ")

STYLE_TOWN = LOOK + VIEW + STYLE + KEY + NO_TEXT

# --------------------------------------------------------------------------------------
# Catalogue
# --------------------------------------------------------------------------------------
def _tile(tid, note=""):
    return {"id": tid, "kind": "tile", "texture_px": [TILE, TILE], "note": note}

def _prop(pid, subject, fw, fh, lift, note=""):
    return {"id": pid, "kind": "prop", "subject": subject,
            "footprint_tiles": [fw // TILE, fh // TILE],
            "footprint_px": [fw, fh],
            "texture_px": [fw, fh + lift], "flat": False, "note": note}

CATALOGUE = []
# ground
for i in ("a", "b", "c"):
    CATALOGUE.append(_tile(f"grass_{i}", "ground tile"))
CATALOGUE += [_tile("flowers_grass_a"), _tile("flowers_grass_b"), _tile("dirt")]
# dirt road wang set (13)
CATALOGUE += [_tile("road_center")]
for d in ("n", "s", "e", "w"):
    CATALOGUE.append(_tile(f"road_edge_{d}"))
for a in ("nw", "ne", "sw", "se"):
    CATALOGUE.append(_tile(f"road_outer_{a}"))
for a in ("nw", "ne", "sw", "se"):
    CATALOGUE.append(_tile(f"road_inner_{a}"))
# plaza
CATALOGUE += [_tile("plaza_a"), _tile("plaza_b")]
for d in ("n", "s", "e", "w"):
    CATALOGUE.append(_tile(f"plaza_edge_{d}"))
for a in ("nw", "ne", "sw", "se"):
    CATALOGUE.append(_tile(f"plaza_corner_{a}"))
# fence
CATALOGUE += [_tile("fence_h"), _tile("fence_v"), _tile("fence_post"), _tile("fence_gate")]
# pond
for d in ("n", "s", "e", "w"):
    CATALOGUE.append(_tile(f"pond_edge_{d}"))
for a in ("nw", "ne", "sw", "se"):
    CATALOGUE.append(_tile(f"pond_corner_{a}"))
CATALOGUE.append(_tile("pond_water"))
# props
CATALOGUE += [
    _prop("fountain", "a small stone fountain with a water basin and a central spout, top-down 3/4 view", 64, 64, 16),
    _prop("notice_board", "a blank wooden notice board on a post, top-down 3/4 view", 32, 48, 16),
    _prop("lamp_lit", "a lamp post with a glowing lantern on top, top-down 3/4 view", 32, 48, 24),
    _prop("lamp_unlit", "a lamp post with an unlit lantern on top, top-down 3/4 view", 32, 48, 24),
    _prop("bench", "a wooden park bench, top-down 3/4 view", 64, 32, 12),
    _prop("well", "a stone well with a bucket, top-down 3/4 view", 32, 32, 20),
    _prop("flower_bed_a", "a small flower bed with colourful flowers, top-down 3/4 view", 64, 32, 8),
    _prop("flower_bed_b", "a small flower bed with different flowers, top-down 3/4 view", 64, 32, 8),
    _prop("tree_a", "a small round tree with green leaves, top-down 3/4 view", 32, 64, 32),
    _prop("tree_b", "a small pointed tree, top-down 3/4 view", 32, 64, 32),
    _prop("tree_c", "a small bushy tree, top-down 3/4 view", 32, 64, 32),
    _prop("bush_a", "a small green bush, top-down 3/4 view", 32, 32, 8),
    _prop("bush_b", "a small flowering bush, top-down 3/4 view", 32, 32, 8),
]
# fountain frames handled specially (3 frames)
for i in range(3):
    CATALOGUE.append({"id": f"fountain_frame_{i}", "kind": "skip", "texture_px": [32, 32], "note": "derived"})

DRAWN_TILES = {
    "grass_a": ("grass", C("moss"), C("moss_dark"), C("moss"), C("moss")),
    "grass_b": ("grass", C("moss_dark"), C("moss"), C("moss_dark"), C("moss")),
    "grass_c": ("grass", C("moss"), C("moss"), C("moss_dark"), C("moss_light") if "moss_light" in _BY_NAME else C("moss")),
}
# fix moss_light may not exist
if "moss_light" not in _BY_NAME:
    _BY_NAME["moss_light"] = C("moss")

# --------------------------------------------------------------------------------------
# Tile drawing helpers
# --------------------------------------------------------------------------------------
def _img(px):
    return Image.new("RGBA", (TILE, TILE), (0, 0, 0, 0))

def draw_grass(variant=0):
    img = _img(None) if False else Image.new("RGBA", (TILE, TILE), C("moss"))
    d = ImageDraw.Draw(img)
    cols = [C("moss"), C("moss_dark"), C("moss"), C("moss")]
    basec = C("moss")
    img = Image.new("RGBA", (TILE, TILE), basec)
    d = ImageDraw.Draw(img)
    rng = random.Random(42 + variant)
    for y in range(TILE):
        for x in range(TILE):
            if rng.random() < 0.18:
                c = rng.choice([C("moss_dark"), C("moss"), C("moss_dark")])
                d.point((x, y), fill=c)
    # occasional flower dots
    if variant == 2:
        for _ in range(6):
            x, y = rng.randrange(TILE), rng.randrange(TILE)
            d.point((x, y), fill=C("gold"))
    return img

def draw_flowers_grass(variant=0):
    img = draw_grass(variant)
    d = ImageDraw.Draw(img)
    rng = random.Random(7 + variant)
    flower_cols = [C("gold"), C("rust_light") if "rust_light" in _BY_NAME else C("rust"), C("ice")]
    for _ in range(10):
        x, y = rng.randrange(TILE), rng.randrange(TILE)
        d.point((x, y), fill=rng.choice(flower_cols))
        d.point((x+1, y), fill=rng.choice(flower_cols))
    return img

def draw_dirt():
    img = Image.new("RGBA", (TILE, TILE), C("tan"))
    d = ImageDraw.Draw(img)
    rng = random.Random(99)
    for y in range(TILE):
        for x in range(TILE):
            if rng.random() < 0.25:
                d.point((x, y), fill=C("tan_dark"))
            elif rng.random() < 0.1:
                d.point((x, y), fill=C("wood_dark"))
    return img

def draw_road_mask(mask_fn):
    # mask_fn(x,y) -> True if road (dirt). Grass base + dirt road, uneven wavy edge + shadow.
    img = Image.new("RGBA", (TILE, TILE), C("moss"))
    d = ImageDraw.Draw(img)
    rng = random.Random(1)
    for y in range(TILE):
        for x in range(TILE):
            if rng.random() < 0.15:
                d.point((x, y), fill=C("moss_dark"))
    # dirt road colour (browns of dirt tile) with texture
    road_base = C("tan")
    road_dark = C("tan_dark")
    road_stone = C("wood_dark")
    rng2 = random.Random(7)
    ruts = [rng2.randrange(TILE) for _ in range(3)]
    for y in range(TILE):
        for x in range(TILE):
            if mask_fn(x, y):
                c = road_base
                if y in ruts and rng2.random() < 0.6:
                    c = road_dark
                elif rng2.random() < 0.06:
                    c = road_stone
                d.point((x, y), fill=c)
    # 1px shadow line where grass meets dirt (road side, away from light top-left)
    for y in range(TILE):
        for x in range(TILE):
            if mask_fn(x, y):
                # neighbour above or left is grass -> shadow on this road pixel
                up_grass = (y > 0 and not mask_fn(x, y - 1))
                left_grass = (x > 0 and not mask_fn(x - 1, y))
                if up_grass or left_grass:
                    if rng.random() < 0.85:
                        d.point((x, y), fill=road_dark)
    return img

def road_center_mask(x, y):
    return True

def road_edge_n_mask(x, y):
    return y >= TILE // 2  # road on bottom half (edge north means road to south)

def _w(x):
    # wavy boundary offset (period 32 so adjacent tiles align)
    return int(round(1.5 * math.sin(2 * math.pi * x / 32.0)))

def make_road_masks():
    m = {}
    m["road_center"] = lambda x, y: True
    m["road_edge_n"] = lambda x, y: y >= TILE // 2 + _w(x)
    m["road_edge_s"] = lambda x, y: y < TILE // 2 + _w(x)
    m["road_edge_e"] = lambda x, y: x < TILE // 2 + _w(y)
    m["road_edge_w"] = lambda x, y: x >= TILE // 2 + _w(y)
    m["road_outer_nw"] = lambda x, y: (x >= TILE // 2 + _w(y)) or (y >= TILE // 2 + _w(x))
    m["road_outer_ne"] = lambda x, y: (x < TILE // 2 + _w(y)) or (y >= TILE // 2 + _w(x))
    m["road_outer_sw"] = lambda x, y: (x >= TILE // 2 + _w(y)) or (y < TILE // 2 + _w(x))
    m["road_outer_se"] = lambda x, y: (x < TILE // 2 + _w(y)) or (y < TILE // 2 + _w(x))
    m["road_inner_nw"] = lambda x, y: not (x < TILE // 2 + _w(y) and y < TILE // 2 + _w(x))
    m["road_inner_ne"] = lambda x, y: not (x >= TILE // 2 + _w(y) and y < TILE // 2 + _w(x))
    m["road_inner_sw"] = lambda x, y: not (x < TILE // 2 + _w(y) and y >= TILE // 2 + _w(x))
    m["road_inner_se"] = lambda x, y: not (x >= TILE // 2 + _w(y) and y >= TILE // 2 + _w(x))
    return m

ROAD_MASKS = make_road_masks()

def draw_plaza(variant=0):
    basec = C("cream") if "cream" in _BY_NAME else C("paper")
    img = Image.new("RGBA", (TILE, TILE), C("sand"))
    d = ImageDraw.Draw(img)
    # grid lines
    for i in range(0, TILE + 1, 8):
        d.line([(i, 0), (i, TILE - 1)], fill=C("tan_dark"), width=1)
        d.line([(0, i), (TILE - 1, i)], fill=C("tan_dark"), width=1)
    # subtle texture
    rng = random.Random(5 + variant)
    for y in range(TILE):
        for x in range(TILE):
            if rng.random() < 0.08:
                d.point((x, y), fill=C("sand_light") if "sand_light" in _BY_NAME else C("sand"))
    if variant == 1:
        # darker variant
        img2 = Image.new("RGBA", (TILE, TILE), C("tan"))
        d2 = ImageDraw.Draw(img2)
        for i in range(0, TILE + 1, 8):
            d2.line([(i, 0), (i, TILE - 1)], fill=C("wood_deep"), width=1)
            d2.line([(0, i), (TILE - 1, i)], fill=C("wood_deep"), width=1)
        return img2
    return img

def draw_plaza_edge(side):
    # stone meets grass: uneven border + 1px shadow
    img = Image.new("RGBA", (TILE, TILE), C("moss"))
    d = ImageDraw.Draw(img)
    rng = random.Random(21)
    for y in range(TILE):
        for x in range(TILE):
            if rng.random() < 0.15:
                d.point((x, y), fill=C("moss_dark"))
    sand = C("sand")
    sand_dark = C("tan_dark")
    def in_plaza(x, y):
        if side == "n":
            return y < TILE // 2 + _w(x)
        if side == "s":
            return y >= TILE // 2 + _w(x)
        if side == "e":
            return x < TILE // 2 + _w(y)
        if side == "w":
            return x >= TILE // 2 + _w(y)
        return False
    for y in range(TILE):
        for x in range(TILE):
            if in_plaza(x, y):
                d.point((x, y), fill=sand)
    # 1px shadow on stone side where grass meets stone
    for y in range(TILE):
        for x in range(TILE):
            if in_plaza(x, y):
                ng = (y > 0 and not in_plaza(x, y - 1)) or (x > 0 and not in_plaza(x - 1, y))
                if ng:
                    d.point((x, y), fill=sand_dark)
    # grid lines
    for i in range(0, TILE + 1, 8):
        for y in range(TILE):
            if in_plaza(i if i < TILE else TILE - 1, y):
                d.point((min(i, TILE - 1), y), fill=C("tan_dark"))
    return img

def draw_plaza_corner(corner):
    img = Image.new("RGBA", (TILE, TILE), C("moss"))
    d = ImageDraw.Draw(img)
    rng = random.Random(22)
    for y in range(TILE):
        for x in range(TILE):
            if rng.random() < 0.15:
                d.point((x, y), fill=C("moss_dark"))
    sand = C("sand")
    sand_dark = C("tan_dark")
    regions = {
        "nw": lambda x, y: not (x < TILE // 2 + _w(y) and y < TILE // 2 + _w(x)),
        "ne": lambda x, y: not (x >= TILE // 2 + _w(y) and y < TILE // 2 + _w(x)),
        "sw": lambda x, y: not (x < TILE // 2 + _w(y) and y >= TILE // 2 + _w(x)),
        "se": lambda x, y: not (x >= TILE // 2 + _w(y) and y >= TILE // 2 + _w(x)),
    }
    fn = regions[corner]
    for y in range(TILE):
        for x in range(TILE):
            if fn(x, y):
                d.point((x, y), fill=sand)
    # shadow
    for y in range(TILE):
        for x in range(TILE):
            if fn(x, y):
                ng = (y > 0 and not fn(x, y - 1)) or (x > 0 and not fn(x - 1, y))
                if ng:
                    d.point((x, y), fill=sand_dark)
    return img

def draw_fence(kind):
    img = Image.new("RGBA", (TILE, TILE), C("moss"))
    d = ImageDraw.Draw(img)
    rng = random.Random(31)
    for y in range(TILE):
        for x in range(TILE):
            if rng.random() < 0.12:
                d.point((x, y), fill=C("moss_dark"))
    wood = C("wood")
    woodl = C("wood_light")
    woodd = C("wood_dark")
    wooddeep = C("wood_deep")
    if kind == "h":
        # posts at left/right edges, two rails
        for x in (2, 3, 4, 5, 6):
            for y in range(TILE):
                d.point((x, y), fill=woodd if (y % 5 == 0) else wood)
        for x in (26, 27, 28, 29, 30):
            for y in range(TILE):
                d.point((x, y), fill=woodd if (y % 5 == 0) else wood)
        for yy in (8, 9, 22, 23):
            for x in range(6, 26):
                d.point((x, yy), fill=woodl if (x % 7 != 0) else wood)
        # shadow under rails
        for x in range(6, 26):
            d.point((x, 10), fill=wooddeep)
            d.point((x, 24), fill=wooddeep)
    elif kind == "v":
        for y in (2, 3, 4, 5, 6):
            for x in range(TILE):
                d.point((x, y), fill=woodd if (x % 5 == 0) else wood)
        for y in (26, 27, 28, 29, 30):
            for x in range(TILE):
                d.point((x, y), fill=woodd if (x % 5 == 0) else wood)
        for xx in (8, 9, 22, 23):
            for y in range(6, 26):
                d.point((xx, y), fill=woodl if (y % 7 != 0) else wood)
        for y in range(6, 26):
            d.point((10, y), fill=wooddeep)
            d.point((24, y), fill=wooddeep)
    elif kind == "post":
        for x in range(TILE // 2 - 4, TILE // 2 + 5):
            for y in range(TILE):
                d.point((x, y), fill=woodd if (y % 4 == 0) else wood)
        # cap
        for x in range(TILE // 2 - 5, TILE // 2 + 6):
            for yy in (0, 1):
                d.point((x, yy), fill=wooddeep)
    elif kind == "gate":
        for x in range(4, 8):
            for y in range(TILE):
                d.point((x, y), fill=wood)
        for x in range(24, 28):
            for y in range(TILE):
                d.point((x, y), fill=wood)
        for x in range(8, 24):
            for yy in (6, 7, 24, 25):
                d.point((x, yy), fill=woodd)
        for x in range(8, 24):
            d.point((x, 8), fill=wooddeep)
            d.point((x, 26), fill=wooddeep)
    return img

def _pw(x):
    # pond wave: gentler, longer period for a rounder outline
    return int(round(2.5 * math.sin(2 * math.pi * x / 64.0)))

def draw_pond_edge(side):
    # water + bank (sand) on every edge + grass, uneven outline + shadow
    img = Image.new("RGBA", (TILE, TILE), C("moss"))
    d = ImageDraw.Draw(img)
    rng = random.Random(51)
    for y in range(TILE):
        for x in range(TILE):
            if rng.random() < 0.15:
                d.point((x, y), fill=C("moss_dark"))
    water = C("teal")
    water_light = C("teal_light")
    bank = C("sand")
    bank_dark = C("tan_dark")
    def in_water(x, y):
        if side == "n":
            return y < TILE // 2 + _pw(x) - 3
        if side == "s":
            return y >= TILE // 2 + _pw(x) + 3
        if side == "e":
            return x < TILE // 2 + _pw(y) - 3
        if side == "w":
            return x >= TILE // 2 + _pw(y) + 3
        return False
    def in_bank(x, y):
        if side == "n":
            return (TILE // 2 + _pw(x) - 3) <= y < (TILE // 2 + _pw(x))
        if side == "s":
            return (TILE // 2 + _pw(x)) <= y < (TILE // 2 + _pw(x) + 3)
        if side == "e":
            return (TILE // 2 + _pw(y) - 3) <= x < (TILE // 2 + _pw(y))
        if side == "w":
            return (TILE // 2 + _pw(y)) <= x < (TILE // 2 + _pw(y) + 3)
        return False
    rng2 = random.Random(52)
    for y in range(TILE):
        for x in range(TILE):
            if in_water(x, y):
                c = water
                if rng2.random() < 0.18:
                    c = water_light
                if rng2.random() < 0.05:
                    c = C("ice")
                d.point((x, y), fill=c)
            elif in_bank(x, y):
                d.point((x, y), fill=bank)
    # shadow on bank where grass meets bank
    for y in range(TILE):
        for x in range(TILE):
            if in_bank(x, y):
                ng = (y > 0 and not in_bank(x, y - 1) and not in_water(x, y - 1)) or (x > 0 and not in_bank(x - 1, y) and not in_water(x - 1, y))
                if ng:
                    d.point((x, y), fill=bank_dark)
    return img

def draw_pond_corner(corner):
    img = Image.new("RGBA", (TILE, TILE), C("moss"))
    d = ImageDraw.Draw(img)
    rng = random.Random(53)
    for y in range(TILE):
        for x in range(TILE):
            if rng.random() < 0.15:
                d.point((x, y), fill=C("moss_dark"))
    water = C("teal")
    water_light = C("teal_light")
    bank = C("sand")
    bank_dark = C("tan_dark")
    regions_water = {
        "nw": lambda x, y: not (x < TILE // 2 + _pw(y) - 3 and y < TILE // 2 + _pw(x) - 3),
        "ne": lambda x, y: not (x >= TILE // 2 + _pw(y) + 3 and y < TILE // 2 + _pw(x) - 3),
        "sw": lambda x, y: not (x < TILE // 2 + _pw(y) - 3 and y >= TILE // 2 + _pw(x) + 3),
        "se": lambda x, y: not (x >= TILE // 2 + _pw(y) + 3 and y >= TILE // 2 + _pw(x) + 3),
    }
    fw = regions_water[corner]
    rng2 = random.Random(54)
    for y in range(TILE):
        for x in range(TILE):
            if fw(x, y):
                c = water
                if rng2.random() < 0.18:
                    c = water_light
                if rng2.random() < 0.05:
                    c = C("ice")
                d.point((x, y), fill=c)
    # bank ring
    for y in range(TILE):
        for x in range(TILE):
            if not fw(x, y):
                near = False
                for dx, dy in ((1,0),(-1,0),(0,1),(0,-1)):
                    nx, ny = x+dx, y+dy
                    if 0 <= nx < TILE and 0 <= ny < TILE and fw(nx, ny):
                        near = True
                if near:
                    d.point((x, y), fill=bank)
    # shadow
    for y in range(TILE):
        for x in range(TILE):
            if not fw(x, y):
                near = False
                for dx, dy in ((1,0),(-1,0),(0,1),(0,-1)):
                    nx, ny = x+dx, y+dy
                    if 0 <= nx < TILE and 0 <= ny < TILE and fw(nx, ny):
                        near = True
                if near:
                    d.point((x, y), fill=bank_dark)
    return img

def draw_pond_water():
    img = Image.new("RGBA", (TILE, TILE), C("teal"))
    d = ImageDraw.Draw(img)
    rng = random.Random(123)
    for y in range(TILE):
        for x in range(TILE):
            c = C("teal")
            if rng.random() < 0.18:
                c = C("teal_light")
            if rng.random() < 0.05:
                c = C("ice")
            d.point((x, y), fill=c)
    return img

DRAWN = {
    "grass_a": lambda: draw_grass(0),
    "grass_b": lambda: draw_grass(1),
    "grass_c": lambda: draw_grass(2),
    "flowers_grass_a": lambda: draw_flowers_grass(0),
    "flowers_grass_b": lambda: draw_flowers_grass(1),
    "dirt": draw_dirt,
}
for rid, mf in ROAD_MASKS.items():
    DRAWN[rid] = (lambda m: (lambda: draw_road_mask(m)))(mf)
DRAWN["plaza_a"] = lambda: draw_plaza(0)
DRAWN["plaza_b"] = lambda: draw_plaza(1)
for d in ("n", "s", "e", "w"):
    DRAWN[f"plaza_edge_{d}"] = (lambda s: (lambda: draw_plaza_edge(s)))(d)
for a in ("nw", "ne", "sw", "se"):
    DRAWN[f"plaza_corner_{a}"] = (lambda c: (lambda: draw_plaza_corner(c)))(a)
DRAWN["fence_h"] = lambda: draw_fence("h")
DRAWN["fence_v"] = lambda: draw_fence("v")
DRAWN["fence_post"] = lambda: draw_fence("post")
DRAWN["fence_gate"] = lambda: draw_fence("gate")
for d in ("n", "s", "e", "w"):
    DRAWN[f"pond_edge_{d}"] = (lambda s: (lambda: draw_pond_edge(s)))(d)
for a in ("nw", "ne", "sw", "se"):
    DRAWN[f"pond_corner_{a}"] = (lambda c: (lambda: draw_pond_corner(c)))(a)
DRAWN["pond_water"] = draw_pond_water

# --------------------------------------------------------------------------------------
# Prompts
# --------------------------------------------------------------------------------------
def compose_prompt(asset):
    subject = asset.get("subject", asset["id"])
    return (f"{subject}, {STYLE_TOWN}, 32-pixel tiles, light from top-left, "
            f"muted sage-green and warm ochre palette, isolated floating object, no base, no platform, "
            f"no pedestal, no stand, no ground plane, no floor tile, no shadow, no dark square, "
            f"transparent magenta background, no text, no logos")

# --------------------------------------------------------------------------------------
# Generate
# --------------------------------------------------------------------------------------
def cmd_generate(args):
    todo = [a for a in CATALOGUE if a["kind"] == "prop"]
    if args.only:
        wanted = set(args.only.split(","))
        todo = [a for a in todo if a["id"] in wanted]
    # fountain frames: generate 3
    fountain_frames = [a for a in CATALOGUE if a["id"].startswith("fountain_frame")]
    # treat fountain base as prop already; frames derived from fountain? We'll generate 3 fountain raws
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "props").mkdir(exist_ok=True)
    (OUT / "tiles").mkdir(exist_ok=True)
    pipe = None
    torch_mod = None
    import gen_office01_art as base_mod
    frg = None
    # import flux_room_gen
    sys.path.insert(0, str(REPO / "scripts"))
    import flux_room_gen as frg

    for index, asset in enumerate(todo):
        aid = asset["id"]
        raw = OUT / f"{aid}_v2.raw.png"
        if raw.exists() and not args.force:
            print(f"[skip] {aid:14s} raw already on disk")
            continue
        if pipe is None:
            pipe, torch_mod = frg.load_pipe()
        tw, th = asset["texture_px"]
        gw, gh = tw, th  # generate at target size (small) but FLUX prefers ~640 long side; keep aspect
        # scale up to ~256 min for quality
        scale = max(1, 256 // max(tw, th))
        gw, gh = tw * scale, th * scale
        seed = 238300 + index * 7 + args.seed_shift
        prompt = compose_prompt(asset)
        print(f"[gen ] {aid:14s} {gw}x{gh} seed={seed}", flush=True)
        img = frg.generate(pipe, torch_mod, prompt, gw, gh, seed=seed, steps=STEPS, guidance=GUIDANCE)
        img.save(raw)
        (OUT / f"{aid}_v2.seed.txt").write_text(f"{seed}\n")
        (OUT / f"{aid}_v2.mode.txt").write_text("text-only generation")
        (OUT / f"{aid}_v2.prompt.txt").write_text(prompt + "\n")

    # fountain frames: 3 separate generations
    for i in range(3):
        aid = f"fountain_frame_{i}"
        raw = OUT / f"{aid}_v2.raw.png"
        if raw.exists() and not args.force:
            print(f"[skip] {aid:14s} raw already on disk")
            continue
        if pipe is None:
            pipe, torch_mod = frg.load_pipe()
        seed = 238300 + 100 + i * 7 + args.seed_shift
        prompt = compose_prompt({"id": aid, "subject": f"a small stone fountain with water splashing, animation frame {i+1} of 3, top-down 3/4 view"})
        gw, gh = 512, 512
        print(f"[gen ] {aid:14s} {gw}x{gh} seed={seed}", flush=True)
        img = frg.generate(pipe, torch_mod, prompt, gw, gh, seed=seed, steps=STEPS, guidance=GUIDANCE)
        img.save(raw)
        (OUT / f"{aid}_v2.seed.txt").write_text(f"{seed}\n")
        (OUT / f"{aid}_v2.mode.txt").write_text("text-only generation")
        (OUT / f"{aid}_v2.prompt.txt").write_text(prompt + "\n")

    print("GENERATE_DONE")

# --------------------------------------------------------------------------------------
# Assemble
# --------------------------------------------------------------------------------------
def _manifest(asset, *, seed, prompt, source_file, output_file, output_dims, extra):
    return {
        "model": MODEL_ID,
        "lora": "not used (collapses to black in diffusers - ADR-060)",
        "lora_strength": 0.0,
        "steps": STEPS,
        "guidance": GUIDANCE,
        "prompt": prompt,
        "seed": seed,
        "source_file": source_file,
        "output_file": output_file,
        "output_dims": list(output_dims),
        "palette_colors": len(PALETTE_HEX),
        "palette": PALETTE_HEX,
        "palette_name": "office-01",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "asset_key": asset["id"],
        "kind": asset["kind"],
        "view": "top-down 3/4",
        "note": asset.get("note", ""),
        **extra,
    }

def cmd_assemble(args):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "props").mkdir(exist_ok=True)
    (OUT / "tiles").mkdir(exist_ok=True)
    (OUT / "palette.json").write_text(json.dumps({
        "hex": PALETTE_HEX,
        "name": "office-01",
        "colors": len(PALETTE_HEX),
    }, indent=2) + "\n")

    results = {}
    for asset in CATALOGUE:
        aid = asset["id"]
        if asset["kind"] == "skip":
            continue
        if aid in DRAWN:
            quant = quantise(DRAWN[aid]())
            out_path = OUT / "tiles" / f"{aid}_v2.png"
            quant.save(out_path)
            meta = {"derivation": "drawn from the declared palette, no FLUX pass",
                    "seam": seam_ratio(quant)}
            manifest = _manifest(asset, seed=None,
                                 prompt="drawn from the declared palette - no FLUX pass",
                                 source_file="none - drawn",
                                 output_file=f"tiles/{aid}_v2.png",
                                 output_dims=asset["texture_px"], extra=meta)
            (OUT / "tiles" / f"{aid}_v2.png.manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
            results[aid] = {"kind": "tile", "path": f"tiles/{aid}_v2.png"}
            print(f"[asm ] {aid:18s} tile drawn")
            continue

        if asset["kind"] == "tile":
            # generated tile path (none in this set are generated) - skip if no raw
            raw = OUT / f"{aid}_v2.raw.png"
            if not raw.exists():
                print(f"[miss] {aid}: no raw")
                continue
            src = Image.open(raw)
            tile_src, crop_meta = best_tile_crop(src, size=asset["texture_px"][0])
            quant = quantise(tile_src.convert("RGBA"))
            out_path = OUT / "tiles" / f"{aid}_v2.png"
            quant.save(out_path)
            seed = int((OUT / f"{aid}_v2.seed.txt").read_text().strip()) if (OUT / f"{aid}_v2.seed.txt").exists() else None
            prompt = (OUT / f"{aid}_v2.prompt.txt").read_text().strip() if (OUT / f"{aid}_v2.prompt.txt").exists() else ""
            meta = {"seam": seam_ratio(quant), **crop_meta}
            manifest = _manifest(asset, seed=seed, prompt=prompt, source_file=raw.name,
                                 output_file=f"tiles/{aid}_v2.png", output_dims=asset["texture_px"], extra=meta)
            (OUT / "tiles" / f"{aid}_v2.png.manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
            results[aid] = {"kind": "tile", "path": f"tiles/{aid}_v2.png"}
            print(f"[asm ] {aid:18s} tile generated")
            continue

        # prop
        raw = OUT / f"{aid}_v2.raw.png"
        if not raw.exists():
            print(f"[miss] {aid}: no raw")
            continue
        src = Image.open(raw)
        keyed_img, key = key_magenta(src)
        keyed_img.save(OUT / f"{aid}_v2.keyed.png")
        canvas, fit = fit_to_canvas(keyed_img, asset["texture_px"], anchor="bottom")
        quant = quantise(canvas)
        out_path = OUT / "props" / f"{aid}_v2.png"
        quant.save(out_path)
        seed = int((OUT / f"{aid}_v2.seed.txt").read_text().strip()) if (OUT / f"{aid}_v2.seed.txt").exists() else None
        prompt = (OUT / f"{aid}_v2.prompt.txt").read_text().strip() if (OUT / f"{aid}_v2.prompt.txt").exists() else ""
        meta = {"footprint_tiles": asset["footprint_tiles"],
                "footprint_px": asset["footprint_px"],
                "texture_px": fit["canvas_px"],
                "fit": fit, "key_colour": list(key)}
        manifest = _manifest(asset, seed=seed, prompt=prompt, source_file=raw.name,
                             output_file=f"props/{aid}_v2.png", output_dims=asset["texture_px"], extra=meta)
        (OUT / "props" / f"{aid}_v2.png.manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        results[aid] = {"kind": "prop", "path": f"props/{aid}_v2.png"}
        print(f"[asm ] {aid:18s} prop {asset['texture_px']}")

    # fountain frames -> 3-frame strip 96x32 (use first frame size)
    frames = []
    for i in range(3):
        aid = f"fountain_frame_{i}"
        raw = OUT / f"{aid}_v2.raw.png"
        if not raw.exists():
            raw = OUT / "fountain_v2.raw.png"
        if not raw.exists():
            continue
        src = Image.open(raw)
        keyed_img, key = key_magenta(src)
        canvas, fit = fit_to_canvas(keyed_img, [64, 64], anchor="bottom")
        quant = quantise(canvas)
        frames.append(quant)
    if frames:
        fw, fh = frames[0].size
        strip = Image.new("RGBA", (fw * len(frames), fh), (0, 0, 0, 0))
        for i, f in enumerate(frames):
            strip.alpha_composite(f, (i * fw, 0))
        strip.save(OUT / "props" / "fountain_anim_v2.png")
        print(f"[asm ] fountain_anim {strip.size}")

    # contact sheet
    make_contact_sheet_v2(results)
    make_mockup_v2()
    print("ASSEMBLE_DONE")

def make_contact_sheet_v2(results):
    # gather all v2 pngs
    files = []
    for p in sorted((OUT / "tiles").glob("*_v2.png")):
        if p.name.endswith(".manifest.json"):
            continue
        files.append(p)
    for p in sorted((OUT / "props").glob("*_v2.png")):
        files.append(p)
    cols = 8
    rows = (len(files) + cols - 1) // cols
    cell = 48
    # light chequer backdrop
    sheet = Image.new("RGBA", (cols * cell, rows * cell), (230, 230, 236, 255))
    for idx, f in enumerate(files):
        im = Image.open(f).convert("RGBA")
        im.thumbnail((cell - 4, cell - 4), Image.NEAREST)
        x = (idx % cols) * cell + (cell - im.width) // 2
        y = (idx // cols) * cell + (cell - im.height) // 2
        sheet.alpha_composite(im, (x, y))
    sheet.save(OUT / "contact_sheet_v2.png")
    print(f"[sheet] contact_sheet_v2.png {sheet.size} ({len(files)} items)")

def make_mockup_v2():
    # 12x12 tile grid mockup: 1-tile-wide roads with soft (wavy) edges, solid dirt
    # crossing, plaza with edge/corner tiles, round pond, fence, props.
    grid_w, grid_h = 12, 12
    canvas = Image.new("RGBA", (grid_w * TILE, grid_h * TILE), C("moss"))
    grass = DRAWN["grass_a"]()
    for gy in range(grid_h):
        for gx in range(grid_w):
            canvas.alpha_composite(grass, (gx * TILE, gy * TILE))
    def paste_tile(name, gx, gy):
        t = DRAWN[name]() if name in DRAWN else None
        if t is None:
            p = OUT / "tiles" / f"{name}_v2.png"
            if p.exists():
                t = Image.open(p)
        if t is not None:
            canvas.alpha_composite(t.convert("RGBA"), (gx * TILE, gy * TILE))
    # horizontal road: 1 tile wide (rows 5-6 as edge_n/edge_s) cols 0..11
    for gx in range(grid_w):
        if gx == 0:
            paste_tile("road_edge_w", gx, 5)
            paste_tile("road_edge_w", gx, 6)
        elif gx == grid_w - 1:
            paste_tile("road_edge_e", gx, 5)
            paste_tile("road_edge_e", gx, 6)
        else:
            paste_tile("road_edge_n", gx, 5)
            paste_tile("road_edge_s", gx, 6)
    # vertical road: 1 tile wide (cols 5-6 as edge_w/edge_e) rows 0..11
    for gy in range(grid_h):
        if gy == 0:
            paste_tile("road_edge_n", 5, gy)
            paste_tile("road_edge_n", 6, gy)
        elif gy == grid_h - 1:
            paste_tile("road_edge_s", 5, gy)
            paste_tile("road_edge_s", 6, gy)
        elif gy not in (5, 6):
            paste_tile("road_edge_w", 5, gy)
            paste_tile("road_edge_e", 6, gy)
    # crossing: solid dirt (road_center) overrides the 2x2 intersection
    for gx in (5, 6):
        for gy in (5, 6):
            paste_tile("road_center", gx, gy)
    # inner corner (bend) demo: road turns east at row 9
    paste_tile("road_inner_se", 6, 9)
    # plaza block bottom-right with edge + corner tiles
    for gx in range(7, 10):
        for gy in range(7, 10):
            if gx == 7 and gy == 7:
                paste_tile("plaza_corner_nw", gx, gy)
            elif gx == 9 and gy == 7:
                paste_tile("plaza_corner_ne", gx, gy)
            elif gx == 7 and gy == 9:
                paste_tile("plaza_corner_sw", gx, gy)
            elif gx == 9 and gy == 9:
                paste_tile("plaza_corner_se", gx, gy)
            elif gy == 7:
                paste_tile("plaza_edge_n", gx, gy)
            elif gy == 9:
                paste_tile("plaza_edge_s", gx, gy)
            elif gx == 7:
                paste_tile("plaza_edge_w", gx, gy)
            elif gx == 9:
                paste_tile("plaza_edge_e", gx, gy)
            else:
                paste_tile("plaza_a", gx, gy)
    # pond top-left: 3x3 round-ish with corners + edges + water center
    paste_tile("pond_corner_nw", 1, 1)
    paste_tile("pond_edge_n", 2, 1)
    paste_tile("pond_corner_ne", 3, 1)
    paste_tile("pond_edge_w", 1, 2)
    paste_tile("pond_water", 2, 2)
    paste_tile("pond_edge_e", 3, 2)
    paste_tile("pond_corner_sw", 1, 3)
    paste_tile("pond_edge_s", 2, 3)
    paste_tile("pond_corner_se", 3, 3)
    # fence line
    for gx in range(0, 5):
        paste_tile("fence_h", gx, 9)
    # props
    def paste_prop(name, gx, gy):
        p = OUT / "props" / f"{name}_v2.png"
        if p.exists():
            im = Image.open(p).convert("RGBA")
            canvas.alpha_composite(im, (gx * TILE, gy * TILE - (im.height - TILE)))
    paste_prop("fountain", 7, 7)
    paste_prop("bench", 8, 9)
    paste_prop("lamp_lit", 6, 5)
    paste_prop("tree_a", 10, 2)
    paste_prop("tree_b", 1, 10)
    paste_prop("bush_a", 4, 4)
    canvas.save(OUT / "mockup_v2.png")
    print(f"[mockup] mockup_v2.png {canvas.size}")

def cmd_clean(args):
    import shutil
    # remove v2 derived only, keep raws? clean removes derived pngs but keep raws
    for sub in ("props", "tiles"):
        d = OUT / sub
        if d.exists():
            for f in d.glob("*_v2.png"):
                if not f.name.endswith(".raw.png"):
                    f.unlink()
    for f in OUT.glob("contact_sheet_v2.png"):
        f.unlink()
    for f in OUT.glob("mockup_v2.png"):
        f.unlink()
    print("CLEAN_DONE (raws kept)")

def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--only", default=None)
    g.add_argument("--force", action="store_true")
    g.add_argument("--seed-shift", type=int, default=0)
    g.set_defaults(func=cmd_generate)
    a = sub.add_parser("assemble")
    a.set_defaults(func=cmd_assemble)
    c = sub.add_parser("clean")
    c.set_defaults(func=cmd_clean)
    args = ap.parse_args()
    args.func(args)

if __name__ == "__main__":
    main()
