#!/usr/bin/env python3
"""Generate Lodge town art set 2: 11 house exteriors (GUL-2333).

Each kind -> 4 aligned 192x160 layers: base, roof, tint, lit.
FLUX generates base + roof; tint and lit are derived from them.

Usage:
    $VENV/bin/python scripts/v3/gen_town_art_set2.py generate [--only kind,...] [--force] [--seed-shift N]
    python3 scripts/v3/gen_town_art_set2.py assemble
    python3 scripts/v3/gen_town_art_set2.py clean
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import gen_office01_art as base  # noqa: E402
from gen_office01_art import (  # noqa: E402
    KEY, NO_TEXT, STYLE, _nearest, _dither_none, content_bbox,
    key_magenta, quantise,
)

REPO = HERE.parent.parent
SET = "set2"
OUT = REPO / "assets" / "generated" / "town" / SET

MODEL_ID = base.MODEL_ID
STEPS = base.STEPS
GUIDANCE = base.GUIDANCE

TILE = 32
CANVAS = (192, 160)  # 6x5 tiles
GEN_W, GEN_H = 640, 533  # ~target aspect, long side ~640

PALETTE_HEX = base.PALETTE_HEX
PALETTE_RGB = base.PALETTE_RGB

# game-name-free view description (plan rule 5)
VIEW = (
    "drawn in a top-down 3/4 view: the camera is about 45 degrees above the object "
    "looking down and slightly forward, so the TOP surface is visible and foreshortened "
    "and the FRONT face is visible directly below it as a rectangle. Vertical edges of "
    "the object stay perfectly vertical. The base of the object is an axis-aligned "
    "rectangle (screen-parallel edges), NOT a diamond and NOT a rhombus. This is NOT an "
    "isometric view and NOT a side view. Do NOT draw the floor, the tile the object "
    "stands on, or any ground plane outline for it. "
)

LOOK = ("Cozy top-down 3/4 pixel-art town, autumn daylight, warm muted palette of ochre, "
        "cream, weathered grey and deep indigo with muted sage-green grass. ")

STYLE_TOWN = LOOK + VIEW + STYLE + KEY + NO_TEXT

HOUSES = {
    "manor": "a big two-storey house with a flag and a bay window with a desk inside",
    "mystery": "a crooked cabin with green lanterns and odd shrubs around it",
    "ops": "a low bunker with a radio mast, an antenna dish and server racks behind a window",
    "workshop": "a garage house with a roller door, a boxy van in the drive and a tool shed",
    "watchtower": "a stone tower with a lookout window and a telescope",
    "library": "a cottage with book-filled windows and a reading bench outside",
    "writer": "a small loft cottage with paper piles in the window and a cork board on the porch",
    "career": "a neat townhouse with a ficus at the door and a small plaque",
    "atelier": "a glass-roof studio with easels in the yard",
    "sandstone": "a sandstone villa with a small obelisk garden and palms",
    "cottage": "a plain farm cottage",
}

HOUSE_ORDER = ["manor", "mystery", "ops", "workshop", "watchtower", "library",
               "writer", "career", "atelier", "sandstone", "cottage"]

LIGHT_GREY = (195, 202, 217, 255)  # #c3cad9
GLOW = (255, 234, 153, 200)  # #ffea99


def compose_prompt(kind, layer):
    look = HOUSES[kind]
    if layer == "base":
        subject = (f"a cozy top-down 3/4 pixel-art house exterior, {look}, without roof, "
                   f"showing walls, front door, windows and porch, top-down 3/4 view")
    else:
        subject = (f"a cozy top-down 3/4 pixel-art roof of a house, {look}, roof alone isolated, "
                   f"top-down 3/4 view")
    return (f"{subject}, {STYLE_TOWN}, light from top-left, "
            f"muted sage-green and warm ochre palette, no text, no logos")


def _house_dir(kind):
    d = OUT / "houses" / kind
    d.mkdir(parents=True, exist_ok=True)
    return d


def cmd_generate(args):
    import gen_office01_art as base_mod
    sys.path.insert(0, str(REPO / "scripts"))
    import flux_room_gen as frg

    wanted = set(args.only.split(",")) if args.only else None
    todo_kinds = [k for k in HOUSE_ORDER if (wanted is None or k in wanted)]

    pipe = None
    torch_mod = None
    for idx, kind in enumerate(todo_kinds):
        hd = _house_dir(kind)
        for layer in ("base", "roof"):
            raw = hd / f"{layer}.raw.png"
            if raw.exists() and not args.force:
                print(f"[skip] {kind:12s} {layer} raw already on disk")
                continue
            if pipe is None:
                pipe, torch_mod = frg.load_pipe()
            seed = 233300 + idx * 13 + (0 if layer == "base" else 1000) + args.seed_shift
            prompt = compose_prompt(kind, layer)
            print(f"[gen ] {kind:12s} {layer:4s} {GEN_W}x{GEN_H} seed={seed}", flush=True)
            img = frg.generate(pipe, torch_mod, prompt, GEN_W, GEN_H, seed=seed,
                               steps=STEPS, guidance=GUIDANCE)
            img.save(raw)
            (hd / f"{layer}.seed.txt").write_text(f"{seed}\n")
            (hd / f"{layer}.mode.txt").write_text("text-only generation")
            (hd / f"{layer}.prompt.txt").write_text(prompt + "\n")
    print("GENERATE_DONE")


def _key_and_fit(img):
    keyed, key = key_magenta(img)
    # whole-frame nearest resize to canvas, preserving alignment between layers
    nearest = _nearest()
    fitted = keyed.resize(CANVAS, nearest)
    return fitted, key


def _detect_door(base_img):
    """Return (x0,y0,x1,y1) bbox of the door in the 192x160 base, or None."""
    w, h = base_img.size
    alpha = base_img.getchannel("A")
    # bottom 45%, center 40%
    xs = list(range(int(w * 0.3), int(w * 0.7)))
    ys = list(range(int(h * 0.55), h))
    pts = []
    for y in ys:
        for x in xs:
            if alpha.getpixel((x, y)) == 0:
                continue
            r, g, b, a = base_img.getpixel((x, y))
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            if lum < 95:
                pts.append((x, y))
    if not pts:
        return None
    xs_ = [p[0] for p in pts]; ys_ = [p[1] for p in pts]
    return (min(xs_), min(ys_), max(xs_) + 1, max(ys_) + 1)


def _make_tint(base_img, roof_img):
    w, h = CANVAS
    tint = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    # roof -> light grey
    ralpha = roof_img.getchannel("A")
    for y in range(h):
        for x in range(w):
            if ralpha.getpixel((x, y)) > 0:
                tint.putpixel((x, y), LIGHT_GREY)
    # door -> light grey
    db = _detect_door(base_img)
    if db is not None:
        x0, y0, x1, y1 = db
        for y in range(y0, y1):
            for x in range(x0, x1):
                if base_img.getpixel((x, y))[3] > 0:
                    tint.putpixel((x, y), LIGHT_GREY)
    return quantise(tint)


def _make_lit(base_img):
    w, h = CANVAS
    lit = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    alpha = base_img.getchannel("A")
    for y in range(int(h * 0.1), int(h * 0.75)):
        for x in range(w):
            if alpha.getpixel((x, y)) == 0:
                continue
            r, g, b, a = base_img.getpixel((x, y))
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            if lum > 145:
                lit.putpixel((x, y), GLOW)
    return quantise(lit)


def _manifest(kind, layer, *, seed, prompt, source_file, output_file, output_dims, extra):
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
        "asset_key": f"town-house-{kind}-{layer}",
        "kind": "house",
        "view": "top-down 3/4",
        "note": HOUSES[kind],
        **extra,
    }


def cmd_assemble(args):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "houses").mkdir(exist_ok=True)
    (OUT / "palette.json").write_text(json.dumps({
        "hex": PALETTE_HEX, "name": "office-01", "colors": len(PALETTE_HEX),
    }, indent=2) + "\n")

    results = {}
    for kind in HOUSE_ORDER:
        hd = _house_dir(kind)
        base_raw = hd / "base.raw.png"
        roof_raw = hd / "roof.raw.png"
        if not base_raw.exists() or not roof_raw.exists():
            print(f"[miss] {kind}: missing raw")
            continue
        base_src = Image.open(base_raw).convert("RGBA")
        roof_src = Image.open(roof_raw).convert("RGBA")
        base_keyed, bkey = key_magenta(base_src)
        roof_keyed, rkey = key_magenta(roof_src)
        base_fit, _ = _key_and_fit(base_keyed)
        roof_fit, _ = _key_and_fit(roof_keyed)
        base_q = quantise(base_fit)
        roof_q = quantise(roof_fit)
        tint_q = _make_tint(base_fit, roof_fit)
        lit_q = _make_lit(base_fit)

        # save
        base_q.save(hd / "base.png")
        roof_q.save(hd / "roof.png")
        tint_q.save(hd / "tint.png")
        lit_q.save(hd / "lit.png")

        # manifests
        base_seed = int((hd / "base.seed.txt").read_text().strip()) if (hd / "base.seed.txt").exists() else None
        roof_seed = int((hd / "roof.seed.txt").read_text().strip()) if (hd / "roof.seed.txt").exists() else None
        base_prompt = (hd / "base.prompt.txt").read_text().strip() if (hd / "base.prompt.txt").exists() else ""
        roof_prompt = (hd / "roof.prompt.txt").read_text().strip() if (hd / "roof.prompt.txt").exists() else ""

        for layer, img, seed, prompt, src_name in (
            ("base", base_q, base_seed, base_prompt, "base.raw.png"),
            ("roof", roof_q, roof_seed, roof_prompt, "roof.raw.png"),
        ):
            m = _manifest(kind, layer, seed=seed, prompt=prompt,
                          source_file=src_name,
                          output_file=f"houses/{kind}/{layer}.png",
                          output_dims=CANVAS,
                          extra={"key_colour": list(bkey if layer == "base" else rkey)})
            (hd / f"{layer}.png.manifest.json").write_text(json.dumps(m, indent=2) + "\n")

        # tint manifest (derived)
        tm = _manifest(kind, "tint", seed=None, prompt="derived: roof mask + door mask in light grey",
                       source_file="derived from base.raw.png + roof.raw.png",
                       output_file=f"houses/{kind}/tint.png",
                       output_dims=CANVAS,
                       extra={"derivation": "roof alpha -> light grey + detected door region"})
        (hd / "tint.png.manifest.json").write_text(json.dumps(tm, indent=2) + "\n")

        # lit manifest
        lm = _manifest(kind, "lit", seed=None, prompt="derived: lit-window glow overlay",
                       source_file="derived from base.raw.png",
                       output_file=f"houses/{kind}/lit.png",
                       output_dims=CANVAS,
                       extra={"derivation": "bright base pixels (windows) -> warm glow"})
        (hd / "lit.png.manifest.json").write_text(json.dumps(lm, indent=2) + "\n")

        results[kind] = True
        print(f"[asm ] {kind:12s} base/roof/tint/lit")

    make_contact_sheet()
    make_mockup()
    print("ASSEMBLE_DONE")


def make_contact_sheet():
    files = []
    for kind in HOUSE_ORDER:
        hd = OUT / "houses" / kind
        for layer in ("base", "roof", "tint", "lit"):
            p = hd / f"{layer}.png"
            if p.exists():
                files.append(p)
    cols = 8
    rows = (len(files) + cols - 1) // cols
    cell = 64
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
    # load set1 grass
    grass_path = REPO / "assets" / "generated" / "town" / "set1" / "tiles" / "grass_a.png"
    grass = Image.open(grass_path).convert("RGBA") if grass_path.exists() else None

    n = len(HOUSE_ORDER)
    margin = 16
    cell_w = CANVAS[0] + 8
    grid_w = n * cell_w + margin * 2
    grid_h = CANVAS[1] + 64
    canvas = Image.new("RGBA", (grid_w, grid_h), (230, 220, 200, 255))
    # grass background
    if grass is not None:
        for gy in range(0, grid_h, grass.height):
            for gx in range(0, grid_w, grass.width):
                canvas.alpha_composite(grass, (gx, gy))

    idx_drawn = 0
    for i, kind in enumerate(HOUSE_ORDER):
        hd = OUT / "houses" / kind
        if not (hd / "base.png").exists():
            continue
        base_img = Image.open(hd / "base.png").convert("RGBA")
        roof_img = Image.open(hd / "roof.png").convert("RGBA")
        lit_img = Image.open(hd / "lit.png").convert("RGBA")
        x = margin + idx_drawn * cell_w
        y = 32
        canvas.alpha_composite(base_img, (x, y))
        # one house without roof -> skip roof (choose workshop if present)
        if kind != "workshop":
            canvas.alpha_composite(roof_img, (x, y))
        # two with lit overlay: mystery and library
        if kind in ("mystery", "library"):
            canvas.alpha_composite(lit_img, (x, y))
        idx_drawn += 1
    canvas.save(OUT / "mockup.png")
    print(f"[mockup] mockup.png {canvas.size}")


def cmd_clean(args):
    import shutil
    for kind in HOUSE_ORDER:
        hd = OUT / "houses" / kind
        if hd.exists():
            for f in hd.glob("*.png"):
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
