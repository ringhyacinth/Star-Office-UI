#!/usr/bin/env python3
"""FLUX fallback worker for the Lodge town generator (GUL-2601, AC-6).

FLUX.2-klein-4B runs on the Mac only (ADR-060/061: the homelab GPU is a 3 GB Maxwell
that image generation cannot use), in its own venv - torch and diffusers are NOT
dependencies of this repo. So the worker is a separate process: generate.py shells out
to it under $SOU_FLUX_PYTHON, and this file is what that interpreter runs.

Nothing here re-implements the pipeline. `flux_room_gen` (scripts/) owns load_pipe,
generate, the model id and the steps; the shared set-1 palette and its quantiser live in
scripts/v3/gen_office01_art.py. This module adds only the two things the town needs:
the generation canvas for a 320x256 sprite (`_gen_size`, same 640px long-side rule the
other v3 art uses) and a thin job wrapper.

Usage (under the flux venv):
  $SOU_FLUX_PYTHON scripts/art/flux_worker.py --job job.json --out sprite.png
The job file is {"prompt": str, "seed": int, "size": [320, 256]}.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = REPO_ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import flux_room_gen as frg  # noqa: E402  (path set up above; torch is imported lazily)

HOUSE_FOOTPRINT = (320, 256)


def _gen_size(width: int, height: int, long_side: int = 640, step: int = 16):
    """Generation canvas at the target aspect, long side ~640, on a 16 px grid.

    Same rule as scripts/v3/gen_office01_art.py: generating at the TARGET aspect keeps
    the later fit a pure scale instead of a crop, and FLUX wants multiples of 16.
    (320, 256) -> (640, 512); (256, 320) -> (512, 640).
    """
    scale = long_side / max(width, height)
    w = max(step, int(round(width * scale / step)) * step)
    h = max(step, int(round(height * scale / step)) * step)
    return w, h


def generate_image(prompt: str, seed: int, size=HOUSE_FOOTPRINT, out_path=None, long_side: int = 640):
    """Run the FLUX pipeline once and return its PIL image (optionally saved)."""
    width, height = _gen_size(size[0], size[1], long_side=long_side)
    pipe, torch = frg.load_pipe()
    image = frg.generate(
        pipe, torch, prompt=prompt, width=width, height=height, seed=seed
    )
    if out_path is not None:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        image.save(out_path)
    return image


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", required=True, help="JSON job file: prompt, seed, size")
    parser.add_argument("--out", required=True, help="where to write the raw PNG")
    args = parser.parse_args(argv)

    job = json.loads(Path(args.job).read_text())
    size = tuple(job.get("size") or HOUSE_FOOTPRINT)
    image = generate_image(job["prompt"], int(job["seed"]), size=size, out_path=args.out)
    print(f"[flux] {image.size[0]}x{image.size[1]} -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
