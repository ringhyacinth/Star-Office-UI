#!/usr/bin/env python3
"""Generate Lodge town art set 4: house interiors, furniture and small loops (GUL-2502).

Interior floor/wall tiles are DRAWN from the declared palette (repeating tiles).
Furniture, hobby props and loop frames are FLUX-generated.

Usage:
    $VENV/bin/python scripts/v3/gen_town_art_set4.py generate [--only id,...] [--force] [--seed-shift N]
    python3 scripts/v3/gen_town_art_set4.py assemble
    python3 scripts/v3/gen_town_art_set4.py clean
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
SET = "set4"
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
# Kind -> interior material
# --------------------------------------------------------------------------------------
KIND_MATERIAL = {
    "manor":      ("cream", "tan_dark", "wood_light"),
    "mystery":    ("slate_500", "slate_700", "slate_300"),
    "ops":        ("slate_300", "slate_500", "steel_100"),
    "workshop":   ("tan", "wood", "wood_light"),
    "watchtower": ("slate_500", "slate_700", "steel_200"),
    "library":    ("cream", "wood", "wood_light"),
    "writer":     ("tan", "wood_dark", "wood_light"),
    "career":     ("steel_100", "slate_500", "paper"),
    "atelier":    ("sand_light", "tan_dark", "wood_light"),
    "sandstone":  ("sand", "tan", "sand_light"),
    "cottage":    ("cream", "wood", "wood_light"),
}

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

def _loop(lid, subject, fw, fh, frames, note=""):
    return {"id": lid, "kind": "loop", "subject": subject,
            "frames": frames, "footprint_px": [fw, fh],
            "texture_px": [fw, fh], "note": note}

CATALOGUE = []
# interior tiles per kind
for k in KIND_MATERIAL:
    CATALOGUE += [_tile(f"floor_{k}", f"interior floor ({k})"),
                  _tile(f"wall_{k}", f"inner wall ({k})")]

# shared furniture
SHARED_FURN = [
    ("bed", "a wooden bed with a pillow and blanket, top-down 3/4 view", 64, 48, 16, "shared bed"),
    ("couch", "a small fabric couch / sofa, top-down 3/4 view", 64, 32, 16, "shared couch"),
    ("armchair", "a small armchair, top-down 3/4 view", 32, 32, 16, "shared armchair"),
    ("table_2chairs", "a small table with two chairs, top-down 3/4 view", 64, 48, 12, "shared table + 2 chairs"),
    ("stove", "a small iron stove / cooking range, top-down 3/4 view", 32, 48, 16, "shared stove"),
    ("tv", "a small CRT television on a stand, top-down 3/4 view", 48, 48, 16, "shared TV"),
    ("plant_a", "a small potted house plant, top-down 3/4 view", 32, 48, 16, "shared plant A"),
    ("plant_b", "a larger potted house plant, top-down 3/4 view", 32, 48, 16, "shared plant B"),
    ("cat_basket", "a small round cat basket with a cushion, top-down 3/4 view", 32, 32, 12, "shared cat basket"),
    ("rug_red", "a small red patterned rug, top-down view, flat on floor", 64, 48, 4, "rug (red)"),
    ("rug_blue", "a small blue patterned rug, top-down view, flat on floor", 64, 48, 4, "rug (blue)"),
    ("rug_green", "a small green patterned rug, top-down view, flat on floor", 64, 48, 4, "rug (green)"),
    ("shelf", "a wooden wall shelf with small items, top-down 3/4 view", 64, 32, 16, "shared shelf"),
]
for pid, subj, fw, fh, lift, note in SHARED_FURN:
    CATALOGUE.append(_prop(pid, subj, fw, fh, lift, note))

# hobby props per kind
HOBBY = [
    ("piano", "a small upright piano, top-down 3/4 view", 64, 48, 16, "manor"),
    ("writing_desk", "a writing desk with a lamp and papers, top-down 3/4 view", 64, 48, 16, "manor"),
    ("cauldron", "an iron cauldron with a lid, top-down 3/4 view", 32, 32, 12, "mystery"),
    ("old_map", "an old rolled map on a table, top-down 3/4 view", 48, 32, 8, "mystery"),
    ("monitors", "a desk with two CRT monitors, top-down 3/4 view", 64, 48, 16, "ops"),
    ("soldering_bench", "a soldering bench with tools, top-down 3/4 view", 64, 48, 16, "ops"),
    ("workbench", "a wooden workbench with tools, top-down 3/4 view", 64, 48, 16, "workshop"),
    ("telescope_window", "a telescope at a window, top-down 3/4 view", 32, 48, 16, "watchtower"),
    ("logbook_desk", "a desk with an open logbook, top-down 3/4 view", 64, 48, 16, "watchtower"),
    ("book_piles", "piles of books on the floor, top-down 3/4 view", 48, 32, 8, "library"),
    ("window_seat", "a window seat with cushions, top-down 3/4 view", 64, 32, 12, "library"),
    ("typewriter_desk", "a desk with a typewriter, top-down 3/4 view", 64, 48, 16, "writer"),
    ("cork_board", "a cork board on a wall, top-down 3/4 view", 32, 48, 16, "writer"),
    ("ironing_board", "an ironing board with an iron, top-down 3/4 view", 48, 32, 12, "career"),
    ("lectern", "a wooden lectern with notes, top-down 3/4 view", 32, 48, 16, "career"),
    ("easel", "a painter's easel with a canvas, top-down 3/4 view", 32, 48, 16, "atelier"),
    ("sketch_table", "a sketch table with drawings, top-down 3/4 view", 64, 48, 16, "atelier"),
    ("scroll_table", "a table with scrolls, top-down 3/4 view", 64, 48, 16, "sandstone"),
    ("potted_palms", "two small potted palm plants, top-down 3/4 view", 48, 64, 24, "sandstone"),
    ("knitting_chair", "a chair with knitting yarn, top-down 3/4 view", 32, 32, 16, "cottage"),
]
for pid, subj, fw, fh, lift, kind in HOBBY:
    CATALOGUE.append(_prop(pid, subj, fw, fh, lift, f"hobby prop ({kind})"))

# loops: 2-4 frames each
LOOPS = [
    ("steam_pot", "steam rising from a cooking pot, frame", 32, 32, 3, "steam from pot"),
    ("tv_flicker", "a CRT TV screen flickering, frame", 48, 48, 3, "TV flicker"),
    ("paint_dots", "paint dots appearing on an easel canvas, frame", 32, 48, 3, "paint dots on easel"),
    ("cauldron_bubbles", "bubbles in a cauldron, frame", 32, 32, 3, "cauldron bubbles"),
    ("monitor_glow", "a monitor screen glowing, frame", 48, 32, 3, "monitor glow"),
    ("cat_basket_loop", "a cat sitting in a basket, slight movement, frame", 32, 32, 3, "cat in basket"),
]
for lid, subj, fw, fh, nframes, note in LOOPS:
    for f in range(nframes):
        CATALOGUE.append(_prop(f"{lid}_{f}", f"{subj} {f+1} of {nframes}", fw, fh, 0 if fh <= TILE else 8, f"{note} (frame {f+1}/{nframes})"))

# --------------------------------------------------------------------------------------
# Drawn tiles
# --------------------------------------------------------------------------------------
def _draw_floor(kind):
    fc, wc, ac = KIND_MATERIAL[kind]
    img = Image.new("RGBA", (TILE, TILE), C(fc))
    d = ImageDraw.Draw(img)
    rng = random.Random(hash(kind) & 0xffff)
    for y in range(TILE):
        for x in range(TILE):
            if rng.random() < 0.05:
                d.point((x, y), fill=C(ac))
            elif rng.random() < 0.04:
                d.point((x, y), fill=C(wc))
    # plank lines
    for y in (10, 21):
        for x in range(TILE):
            d.point((x, y), fill=C(wc))
    return img

def _draw_wall(kind):
    fc, wc, ac = KIND_MATERIAL[kind]
    img = Image.new("RGBA", (TILE, TILE), C(wc))
    d = ImageDraw.Draw(img)
    for y in range(0, TILE, 8):
        for x in range(TILE):
            d.point((x, y), fill=C(fc))
    for y in range(4, TILE, 8):
        for x in range(0, TILE, 8):
            for xx in range(x, min(x + 4, TILE)):
                d.point((xx, y), fill=C(fc))
    rng = random.Random((hash(kind) >> 8) & 0xffff)
    for y in range(TILE):
        for x in range(TILE):
            if rng.random() < 0.06:
                d.point((x, y), fill=C(ac))
    return img

DRAWN = {}
for k in KIND_MATERIAL:
    DRAWN[f"floor_{k}"] = lambda k=k: _draw_floor(k)
    DRAWN[f"wall_{k}"] = lambda k=k: _draw_wall(k)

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
    todo = [a for a in CATALOGUE if a["kind"] in ("prop", "loop")]
    if args.only:
        wanted = set(args.only.split(","))
        todo = [a for a in todo if a["id"] in wanted]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "props").mkdir(exist_ok=True)
    (OUT / "tiles").mkdir(exist_ok=True)
    (OUT / "loops").mkdir(exist_ok=True)
    pipe = None
    torch_mod = None
    sys.path.insert(0, str(REPO / "scripts"))
    import flux_room_gen as frg

    for index, asset in enumerate(todo):
        aid = asset["id"]
        raw = OUT / f"{aid}.raw.png"
        if raw.exists() and not args.force:
            print(f"[skip] {aid:20s} raw already on disk")
            continue
        if pipe is None:
            pipe, torch_mod = frg.load_pipe()
        tw, th = asset["texture_px"]
        scale = max(1, 256 // max(tw, th))
        gw, gh = tw * scale, th * scale
        long = max(gw, gh)
        if long > 640:
            f = 640 / long
            gw, gh = int(gw * f), int(gh * f)
            gw = max(tw, (gw // tw) * tw) if tw else gw
            gh = max(th, (gh // th) * th) if th else gh
        seed = 250200 + index * 7 + args.seed_shift
        prompt = compose_prompt(asset)
        print(f"[gen ] {aid:20s} {gw}x{gh} seed={seed}", flush=True)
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
    (OUT / "loops").mkdir(exist_ok=True)
    (OUT / "palette.json").write_text(json.dumps({
        "hex": PALETTE_HEX, "name": "office-01", "colors": len(PALETTE_HEX),
    }, indent=2) + "\n")

    by_id = {a["id"]: a for a in CATALOGUE}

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
            print(f"[asm ] {aid:24s} tile drawn")
            continue

        if asset["kind"] == "loop":
            # handled as group below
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
        print(f"[asm ] {aid:24s} prop {asset['texture_px']}")

    # loops: group frames into strips
    for lid, subj, fw, fh, nframes, note in LOOPS:
        frames = []
        ok = True
        for f in range(nframes):
            aid = f"{lid}_{f}"
            p = OUT / "props" / f"{aid}.png"
            if not p.exists():
                ok = False
                break
            frames.append(Image.open(p).convert("RGBA"))
        if not ok or not frames:
            print(f"[miss] loop {lid}")
            continue
        strip = Image.new("RGBA", (fw * len(frames), fh), (0, 0, 0, 0))
        for i, fr in enumerate(frames):
            # resize frame to fw x fh if needed
            if fr.size != (fw, fh):
                fr = fr.resize((fw, fh), Image.NEAREST)
            strip.alpha_composite(fr, (i * fw, 0))
        out_path = OUT / "loops" / f"{lid}.png"
        out_path.parent.mkdir(exist_ok=True)
        strip.save(out_path)
        # manifest
        manifest = _manifest({"id": lid, "kind": "loop", "note": note}, seed=None,
                             prompt=f"{subj} (loop, {nframes} frames)",
                             source_file="props/* frames", output_file=f"loops/{lid}.png",
                             output_dims=[fw * nframes, fh], extra={"frames": nframes, "frame_px": [fw, fh]})
        (OUT / "loops" / f"{lid}.png.manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        results[lid] = {"kind": "loop", "path": f"loops/{lid}.png"}
        print(f"[asm ] {lid:24s} loop strip {nframes} frames")

    make_contact_sheet()
    make_mockup()
    print("ASSEMBLE_DONE")

def make_contact_sheet():
    files = []
    for sub in ("tiles", "props", "loops"):
        d = OUT / sub
        if d.exists():
            for p in sorted(d.glob("*.png")):
                if p.name.endswith(".raw.png"):
                    continue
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
    # 3 furnished interiors side by side: workshop, atelier, cottage; each ~6x5 tiles
    grid_w, grid_h = 6 * 3 + 2, 7
    canvas = Image.new("RGBA", (grid_w * TILE, grid_h * TILE), C("moss"))
    # grass base
    grass = Image.new("RGBA", (TILE, TILE), C("moss"))
    for gy in range(grid_h):
        for gx in range(grid_w):
            canvas.alpha_composite(grass, (gx * TILE, gy * TILE))

    def paste_tile(name, gx, gy):
        p = OUT / "tiles" / f"{name}.png"
        if p.exists():
            im = Image.open(p).convert("RGBA")
            canvas.alpha_composite(im, (gx * TILE, gy * TILE))

    def paste_prop(name, gx, gy):
        p = OUT / "props" / f"{name}.png"
        if p.exists():
            im = Image.open(p).convert("RGBA")
            canvas.alpha_composite(im, (gx * TILE, gy * TILE - (im.height - TILE)))

    interiors = [
        ("workshop", ["workbench", "stove", "table_2chairs", "shelf", "plant_a", "tool_shed" if False else "workbench"]),
        ("atelier", ["easel", "sketch_table", "plant_a", "plant_b", "shelf"]),
        ("cottage", ["bed", "couch", "armchair", "cat_basket", "rug_red", "plant_a"]),
    ]
    x0 = 1
    for kind, props in interiors:
        # floor
        for gy in range(1, 6):
            for gx in range(x0, x0 + 6):
                paste_tile(f"floor_{kind}", gx, gy)
        # walls (top + sides)
        for gx in range(x0, x0 + 6):
            paste_tile(f"wall_{kind}", gx, 0)
        for gy in range(1, 6):
            paste_tile(f"wall_{kind}", x0 - 1, gy)
            paste_tile(f"wall_{kind}", x0 + 6, gy)
        # furniture
        # place props in a simple grid
        px, py = x0 + 1, 1
        for pn in props:
            paste_prop(pn, px, py)
            px += 2
            if px >= x0 + 6:
                px = x0 + 1
                py += 2
        # loop strip at bottom of this interior
        strip_x = x0
        strip_y = 6
        for lid in ("steam_pot", "tv_flicker", "paint_dots"):
            lp = OUT / "loops" / f"{lid}.png"
            if lp.exists():
                im = Image.open(lp).convert("RGBA")
                # scale down to tile height
                h = TILE
                w = int(im.width * h / im.height)
                imr = im.resize((w, h), Image.NEAREST)
                canvas.alpha_composite(imr, (strip_x * TILE, strip_y * TILE))
                strip_x += (w // TILE) + 1
        x0 += 8

    canvas.save(OUT / "mockup.png")
    print(f"[mockup] mockup.png {canvas.size}")

def cmd_clean(args):
    for sub in ("props", "tiles", "loops"):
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
