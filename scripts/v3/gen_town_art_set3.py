#!/usr/bin/env python3
"""Generate Lodge town art set 3: cowork building, desks and yard props (GUL-2501).

Cowork shell tiles are DRAWN from the declared palette (repeating tiles).
Cowork interior props and yard props are FLUX-generated.

Usage:
    $VENV/bin/python scripts/v3/gen_town_art_set3.py generate [--only id,...] [--force]
    python3 scripts/v3/gen_town_art_set3.py assemble
    python3 scripts/v3/gen_town_art_set3.py clean
"""
from __future__ import annotations

import argparse
import json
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
SET = "set3"
OUT = REPO / "assets" / "generated" / "town" / SET

MODEL_ID = base.MODEL_ID
STEPS = base.STEPS
GUIDANCE = base.GUIDANCE

TILE = 32
PALETTE = base.PALETTE
PALETTE_HEX = base.PALETTE_HEX
PALETTE_RGB = base.PALETTE_RGB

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
            "footprint_tiles": [max(1, fw // TILE), max(1, fh // TILE)],
            "footprint_px": [fw, fh],
            "texture_px": [fw, fh + lift], "flat": False, "note": note}

CATALOGUE = []
# drawn tiles
CATALOGUE += [_tile("floor", "cowork floor tile"), _tile("wall", "cowork wall tile"),
              _tile("floor_alt", "cowork floor alt tile")]
# cowork props
CATALOGUE += [
    _prop("desk", "a wooden desk with a CRT monitor and a blank nameplate, top-down 3/4 view", 64, 48, 16, "cowork desk front"),
    _prop("desk_back", "the back of a wooden desk with a CRT monitor and a blank nameplate, top-down 3/4 view", 64, 48, 16, "cowork desk back"),
    _prop("chair", "an office chair, top-down 3/4 view", 32, 32, 16, "cowork chair"),
    _prop("coffee_bar", "a small coffee bar counter with a coffee machine, top-down 3/4 view", 64, 48, 16, "cowork coffee bar"),
    _prop("rack", "a server rack with blinking lights, top-down 3/4 view", 32, 64, 16, "cowork server rack"),
    _prop("bookshelf", "a wooden bookshelf filled with books, top-down 3/4 view", 64, 48, 16, "cowork bookshelf"),
    _prop("plant", "a potted green plant, top-down 3/4 view", 32, 48, 16, "cowork plant"),
    _prop("plant_b", "a larger potted ficus plant, top-down 3/4 view", 32, 64, 16, "cowork plant b"),
    _prop("build_bay", "a build-bay annex with a roller door, top-down 3/4 view", 64, 64, 16, "cowork build bay"),
]
# yard props per house kind (2-3 each)
YARD = [
    ("van", "a boxy work van, top-down 3/4 view", 64, 32, 12, "workshop"),
    ("tool_shed", "a small wooden tool shed, top-down 3/4 view", 48, 48, 16, "workshop"),
    ("radio_mast", "a radio mast antenna, top-down 3/4 view", 32, 64, 32, "ops"),
    ("dish", "a satellite dish on a stand, top-down 3/4 view", 48, 48, 16, "ops"),
    ("telescope", "a telescope on a tripod, top-down 3/4 view", 32, 48, 16, "watchtower"),
    ("lookout", "a lookout flag and pole, top-down 3/4 view", 32, 64, 32, "watchtower"),
    ("easel", "a wooden painter's easel, top-down 3/4 view", 32, 48, 16, "atelier"),
    ("canvas_stack", "a stack of canvases, top-down 3/4 view", 48, 32, 8, "atelier"),
    ("obelisk", "a small stone obelisk, top-down 3/4 view", 32, 64, 32, "sandstone"),
    ("palms", "a pair of small palm trees, top-down 3/4 view", 48, 64, 32, "sandstone"),
    ("reading_bench", "a wooden reading bench, top-down 3/4 view", 64, 32, 12, "library"),
    ("book_cart", "a small book cart, top-down 3/4 view", 48, 32, 12, "library"),
    ("cork_board", "a cork board on a post, top-down 3/4 view", 32, 48, 16, "writer"),
    ("typewriter", "a small typewriter on a stand, top-down 3/4 view", 32, 32, 12, "writer"),
    ("ficus", "a potted ficus plant, top-down 3/4 view", 32, 48, 16, "career"),
    ("plaque", "a blank stone plaque on a post, top-down 3/4 view", 32, 48, 16, "career"),
    ("green_lantern", "a green glowing lantern on a post, top-down 3/4 view", 32, 48, 24, "mystery"),
    ("odd_shrub", "an odd twisted shrub, top-down 3/4 view", 32, 32, 8, "mystery"),
    ("cauldron", "a small iron cauldron, top-down 3/4 view", 32, 32, 12, "mystery"),
    ("flag", "a flag on a pole, top-down 3/4 view", 32, 64, 32, "manor"),
    ("topiary", "a small topiary bush, top-down 3/4 view", 32, 48, 16, "manor"),
    ("hammock", "a hammock between two posts, top-down 3/4 view", 64, 32, 12, "cottage"),
    ("woodpile", "a small woodpile, top-down 3/4 view", 48, 32, 8, "cottage"),
]
for pid, subject, fw, fh, lift, kind in YARD:
    _p = _prop(pid, subject, fw, fh, lift, f"yard prop ({kind})")
    CATALOGUE.append(_p)

# --------------------------------------------------------------------------------------
# Drawn tiles
# --------------------------------------------------------------------------------------
def _img(px=None):
    return Image.new("RGBA", (TILE, TILE), (0, 0, 0, 0))

def draw_floor():
    img = Image.new("RGBA", (TILE, TILE), C("cream"))
    d = ImageDraw.Draw(img)
    rng = random.Random(11)
    for y in range(TILE):
        for x in range(TILE):
            if rng.random() < 0.06:
                d.point((x, y), fill=C("sand"))
            elif rng.random() < 0.04:
                d.point((x, y), fill=C("wood_light"))
    # plank lines
    for y in (8, 16, 24):
        for x in range(TILE):
            d.point((x, y), fill=C("tan_dark"))
    return img

def draw_floor_alt():
    img = Image.new("RGBA", (TILE, TILE), C("sand"))
    d = ImageDraw.Draw(img)
    rng = random.Random(21)
    for y in range(TILE):
        for x in range(TILE):
            if rng.random() < 0.1:
                d.point((x, y), fill=C("tan"))
    return img

def draw_wall():
    img = Image.new("RGBA", (TILE, TILE), C("slate_500"))
    d = ImageDraw.Draw(img)
    # brick lines
    for y in range(0, TILE, 8):
        for x in range(TILE):
            d.point((x, y), fill=C("slate_700"))
    for y in range(4, TILE, 8):
        for x in range(0, TILE, 8):
            for xx in range(x, x + 4):
                if xx < TILE:
                    d.point((xx, y), fill=C("slate_700"))
    rng = random.Random(31)
    for y in range(TILE):
        for x in range(TILE):
            if rng.random() < 0.05:
                d.point((x, y), fill=C("slate_300"))
    return img

DRAWN = {
    "floor": draw_floor,
    "floor_alt": draw_floor_alt,
    "wall": draw_wall,
}

# --------------------------------------------------------------------------------------
# Prompts
# --------------------------------------------------------------------------------------
def compose_prompt(asset):
    subject = asset.get("subject", asset["id"])
    return (f"{subject}, {STYLE_TOWN}, light from top-left, "
            f"muted sage-green and warm ochre palette, no text, no logos")

# --------------------------------------------------------------------------------------
# Generate
# --------------------------------------------------------------------------------------
def cmd_generate(args):
    todo = [a for a in CATALOGUE if a["kind"] == "prop"]
    if args.only:
        wanted = set(args.only.split(","))
        todo = [a for a in todo if a["id"] in wanted]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "props").mkdir(exist_ok=True)
    (OUT / "tiles").mkdir(exist_ok=True)
    pipe = None
    torch_mod = None
    sys.path.insert(0, str(REPO / "scripts"))
    import flux_room_gen as frg

    for index, asset in enumerate(todo):
        aid = asset["id"]
        raw = OUT / f"{aid}.raw.png"
        if raw.exists() and not args.force:
            print(f"[skip] {aid:14s} raw already on disk")
            continue
        if pipe is None:
            pipe, torch_mod = frg.load_pipe()
        tw, th = asset["texture_px"]
        scale = max(1, 256 // max(tw, th))
        gw, gh = tw * scale, th * scale
        # cap long side ~640
        long = max(gw, gh)
        if long > 640:
            f = 640 / long
            gw, gh = int(gw * f), int(gh * f)
            gw = max(tw, (gw // tw) * tw) if tw else gw
            gh = max(th, (gh // th) * th) if th else gh
        seed = 250100 + index * 7 + args.seed_shift
        prompt = compose_prompt(asset)
        print(f"[gen ] {aid:14s} {gw}x{gh} seed={seed}", flush=True)
        img = frg.generate(pipe, torch_mod, prompt, gw, gh, seed=seed, steps=STEPS, guidance=GUIDANCE)
        img.save(raw)
        (OUT / f"{aid}.seed.txt").write_text(f"{seed}\n")
        (OUT / f"{aid}.mode.txt").write_text("text-only generation")
        (OUT / f"{aid}.prompt.txt").write_text(prompt + "\n")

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
        "hex": PALETTE_HEX, "name": "office-01", "colors": len(PALETTE_HEX),
    }, indent=2) + "\n")

    results = {}
    for asset in CATALOGUE:
        aid = asset["id"]
        if aid in DRAWN:
            quant = quantise(DRAWN[aid]())
            out_path = OUT / "tiles" / f"{aid}.png"
            quant.save(out_path)
            meta = {"derivation": "drawn from the declared palette, no FLUX pass",
                    "seam": seam_ratio(quant)}
            manifest = _manifest(asset, seed=None,
                                 prompt="drawn from the declared palette - no FLUX pass",
                                 source_file="none - drawn",
                                 output_file=f"tiles/{aid}.png",
                                 output_dims=asset["texture_px"], extra=meta)
            (OUT / "tiles" / f"{aid}.png.manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
            results[aid] = {"kind": "tile", "path": f"tiles/{aid}.png"}
            print(f"[asm ] {aid:18s} tile drawn")
            continue

        # prop
        raw = OUT / f"{aid}.raw.png"
        if not raw.exists():
            print(f"[miss] {aid}: no raw")
            continue
        src = Image.open(raw)
        keyed_img, key = key_magenta(src)
        keyed_img.save(OUT / f"{aid}.keyed.png")
        canvas, fit = fit_to_canvas(keyed_img, asset["texture_px"], anchor="bottom")
        quant = quantise(canvas)
        out_path = OUT / "props" / f"{aid}.png"
        quant.save(out_path)
        seed = int((OUT / f"{aid}.seed.txt").read_text().strip()) if (OUT / f"{aid}.seed.txt").exists() else None
        prompt = (OUT / f"{aid}.prompt.txt").read_text().strip() if (OUT / f"{aid}.prompt.txt").exists() else ""
        meta = {"footprint_tiles": asset["footprint_tiles"],
                "footprint_px": asset["footprint_px"],
                "texture_px": fit["canvas_px"],
                "fit": fit, "key_colour": list(key)}
        manifest = _manifest(asset, seed=seed, prompt=prompt, source_file=raw.name,
                             output_file=f"props/{aid}.png", output_dims=fit["canvas_px"], extra=meta)
        (OUT / "props" / f"{aid}.png.manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        results[aid] = {"kind": "prop", "path": f"props/{aid}.png"}
        print(f"[asm ] {aid:18s} prop {asset['texture_px']}")

    make_contact_sheet()
    make_mockup()
    print("ASSEMBLE_DONE")

def make_contact_sheet():
    files = []
    for p in sorted((OUT / "tiles").glob("*.png")):
        files.append(p)
    for p in sorted((OUT / "props").glob("*.png")):
        files.append(p)
    cols = 8
    rows = (len(files) + cols - 1) // cols
    cell = 48
    sheet = Image.new("RGBA", (cols * cell, rows * cell), (244, 234, 210, 255))
    for idx, f in enumerate(files):
        im = Image.open(f).convert("RGBA")
        im.thumbnail((cell - 4, cell - 4), Image.NEAREST)
        x = (idx % cols) * cell + (cell - im.width) // 2
        y = (idx // cols) * cell + (cell - im.height) // 2
        sheet.alpha_composite(im, (x, y))
    sheet.save(OUT / "contact_sheet.png")
    print(f"[sheet] contact_sheet.png {sheet.size} ({len(files)} items)")

def make_mockup():
    # cowork: 6x4 desk block + coffee bar, rack, bookshelf, build bay; plus 3 yards
    grid_w, grid_h = 24, 14
    canvas = Image.new("RGBA", (grid_w * TILE, grid_h * TILE), C("moss"))
    grass = Image.new("RGBA", (TILE, TILE), C("moss"))
    for gy in range(grid_h):
        for gx in range(grid_w):
            canvas.alpha_composite(grass, (gx * TILE, gy * TILE))
    # cowork floor patch
    floor = DRAWN["floor"]()
    for gy in range(2, 8):
        for gx in range(2, 12):
            canvas.alpha_composite(floor, (gx * TILE, gy * TILE))
    # walls
    wall = DRAWN["wall"]()
    for gx in range(2, 12):
        canvas.alpha_composite(wall, (gx * TILE, 1 * TILE))
        canvas.alpha_composite(wall, (gx * TILE, 8 * TILE))
    for gy in range(2, 8):
        canvas.alpha_composite(wall, (1 * TILE, gy * TILE))
        canvas.alpha_composite(wall, (12 * TILE, gy * TILE))
    def paste_prop(name, gx, gy):
        p = OUT / "props" / f"{name}.png"
        if p.exists():
            im = Image.open(p).convert("RGBA")
            canvas.alpha_composite(im, (gx * TILE, gy * TILE - (im.height - TILE)))
    # desk block 6x4
    for r in range(4):
        for c in range(6):
            paste_prop("desk", 3 + c * 2, 3 + r * 2)
    paste_prop("coffee_bar", 3, 2)
    paste_prop("rack", 10, 2)
    paste_prop("bookshelf", 8, 2)
    paste_prop("build_bay", 13, 4)
    paste_prop("plant", 2, 2)
    paste_prop("plant_b", 11, 7)
    # 3 yards
    yards = [
        ["van", "tool_shed", "radio_mast", "dish"],
        ["telescope", "easel", "obelisk", "palms"],
        ["reading_bench", "cork_board", "ficus", "flag"],
    ]
    base_x = 14
    for yi, yprops in enumerate(yards):
        yy = 2 + yi * 4
        for xi, pn in enumerate(yprops):
            paste_prop(pn, base_x + xi * 2, yy)
    canvas.save(OUT / "mockup.png")
    print(f"[mockup] mockup.png {canvas.size}")

def cmd_clean(args):
    for sub in ("props", "tiles"):
        d = OUT / sub
        if d.exists():
            for f in d.glob("*.png"):
                if not f.name.endswith(".raw.png"):
                    f.unlink()
    for f in OUT.glob("*.png"):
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
