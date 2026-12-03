#!/usr/bin/env python3
"""Lodge town sprite generator (GUL-2601 / B-tool of GUL-2572).

One image in, one house or prop sprite out, with the provenance the art rules require
(AGENTS.md: model, prompt, seed, post-process, next to every generated file).

    # what it would cost, and the exact prompts - no key, no network, no files
    uv run python scripts/art/generate.py --backend gemini \\
        --kinds cottage,manor --batch b0 --variants 2 --dry-run

    # the real thing (the key is read from the environment, never a flag)
    GEMINI_API_KEY=... uv run python scripts/art/generate.py \\
        --backend gemini --kinds cottage --batch b0 --variants 2

    # FLUX fallback: runs scripts/art/flux_worker.py under the Mac venv interpreter
    SOU_FLUX_PYTHON=~/.venvs/sou-flux/bin/python \\
        uv run python scripts/art/generate.py --backend flux --kinds cottage --batch f0

Backends: Gemini first (gemini-3.1-flash-image held the camera in 6/6 calls, GUL-2581),
FLUX.2-klein-4B as the fallback that needs no network and no paid key.

Output, per image, under <out-root>/<batch>/:
    <kind>_v<n>.png             the sprite: keyed, fitted to 320x256, set-1 palette
    <kind>_v<n>.raw.png         the untouched generation
    <kind>_v<n>.png.manifest.json   model, prompt, seed, size, palette, camera faults

A batch directory is write-once. A second run into the same batch refuses (exit 1)
BEFORE it calls the backend: re-running a batch must never silently mix two generations
under one manifest set, and it must never cost money for images it then overwrites.

Prompts are data, not code: scripts/art/prompts.json holds the camera block, the roof
nudge, the props add and one subject line per house kind / prop. The camera block is
repeated verbatim in every prompt on purpose - that repetition IS the style lock.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from PIL import Image

ART_DIR = Path(__file__).resolve().parent
REPO_ROOT = ART_DIR.parents[1]
PROMPTS_PATH = ART_DIR / "prompts.json"
DEFAULT_OUT_ROOT = REPO_ROOT / "assets" / "generated" / "town" / "batches"

from postprocess import (  # noqa: E402  (same directory, plain module import)
    HOUSE_FOOTPRINT,
    PALETTE_NAME,
    check_sprite,
    postprocess,
)
from perspective import perspective_faults  # noqa: E402

# Measured, not guessed: GUL-2581 spent ~$0.40 on six gemini-3.1-flash-image calls.
PRICE_PER_IMAGE_USD = 0.067

GEMINI_MODEL = "gemini-3.1-flash-image"
FLUX_MODEL = "black-forest-labs/FLUX.2-klein-4B"
DEFAULT_FLUX_PYTHON = "~/.venvs/sou-flux/bin/python"

PROMPT_KEYS = ("camera", "roof", "prop_add", "houses", "props")


def _die(message: str):
    """Exit 1 with the message on stderr.

    SystemExit(1) rather than SystemExit(message): the factory's checks compare the exit
    code, and a string makes the code the string.
    """
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


# ---------------------------------------------------------------------------
# prompts
# ---------------------------------------------------------------------------

def load_prompts(path=PROMPTS_PATH) -> dict:
    path = Path(path)
    if not path.is_file():
        _die(f"{path} is missing - the prompts are data, see scripts/art/prompts.json")
    data = json.loads(path.read_text())
    missing = [key for key in PROMPT_KEYS if key not in data]
    if missing:
        _die(f"{path.name} is missing {missing}")
    if not data["houses"]:
        _die(f"{path.name} has no house prompts")
    return data


def prompt_for(prompts: dict, name: str) -> str:
    text = prompts["houses"].get(name) or prompts["props"].get(name)
    if not text:
        known = sorted(list(prompts["houses"]) + list(prompts["props"]))
        _die(f"no prompt for {name!r}; known kinds and props: {', '.join(known)}")
    return text


def _kind_list(raw, prompts):
    if raw:
        names = [part.strip() for part in raw.split(",") if part.strip()]
    else:
        names = list(prompts["houses"])
    unknown = [n for n in names if n not in prompts["houses"] and n not in prompts["props"]]
    if unknown:
        _die(f"unknown kind(s) {unknown} - see scripts/art/prompts.json")
    return names


# ---------------------------------------------------------------------------
# backends
# ---------------------------------------------------------------------------

class FluxBackend:
    """FLUX fallback: one worker subprocess per image, under its own interpreter.

    The interpreter is checked in __init__, i.e. before any batch directory exists, so a
    missing venv is a clear error and never a half-written batch.
    """

    name = "flux"
    model = FLUX_MODEL

    def __init__(self, python=None, worker=None):
        python = python or os.environ.get("SOU_FLUX_PYTHON") or DEFAULT_FLUX_PYTHON
        python = os.path.expanduser(python)
        if not (Path(python).is_file() and os.access(python, os.X_OK)):
            _die(
                f"flux backend needs its interpreter at {python} - set SOU_FLUX_PYTHON "
                f"to the venv python that has torch + diffusers (the interpreter is "
                f"missing or not executable)"
            )
        self.python = python
        self.worker = Path(worker) if worker else ART_DIR / "flux_worker.py"

    def generate(self, prompt: str, seed: int) -> bytes:
        with tempfile.TemporaryDirectory(prefix="sou-art-flux-") as tmp:
            job = Path(tmp) / "job.json"
            out = Path(tmp) / "raw.png"
            job.write_text(
                json.dumps(
                    {"prompt": prompt, "seed": seed, "size": list(HOUSE_FOOTPRINT)}
                )
            )
            proc = subprocess.run(
                [self.python, str(self.worker), "--job", str(job), "--out", str(out)],
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0 or not out.is_file():
                detail = (proc.stderr or proc.stdout or "").strip()[-600:]
                _die(f"flux worker failed (exit {proc.returncode}): {detail}")
            return out.read_bytes()


def make_backend(name: str):
    if name == "flux":
        return FluxBackend()
    if name == "gemini":
        from gemini_backend import GeminiBackend  # imported late: a dry run needs no key

        return GeminiBackend(os.environ.get("GEMINI_API_KEY", ""))
    _die(f"unknown backend {name!r}")


# ---------------------------------------------------------------------------
# the run
# ---------------------------------------------------------------------------

def _seed_for(seed: int, index: int, variant: int) -> int:
    """Deterministic and readable: kind index * 100 + variant."""
    return seed + index * 100 + (variant - 1)


def run(backend, kinds, out_root, batch, variants=1, prompts=None, seed=0) -> list[dict]:
    """Generate `variants` images per kind into <out_root>/<batch>; return the manifests.

    Raises SystemExit(1) when the batch already holds files, before any generate() call.
    """
    prompts = prompts or load_prompts()
    out_root = Path(out_root)
    batch_dir = out_root / batch

    if batch_dir.exists():
        existing = [p for p in batch_dir.rglob("*") if p.is_file()]
        if existing:
            _die(
                f"{batch_dir} already holds {len(existing)} file(s); a batch is "
                f"write-once - use a new --batch name instead of overwriting generation"
            )
    batch_dir.mkdir(parents=True, exist_ok=True)

    manifests: list[dict] = []
    for index, kind in enumerate(kinds):
        text = prompt_for(prompts, kind)
        for variant in range(1, variants + 1):
            image_seed = _seed_for(seed, index, variant)
            data = backend.generate(text, image_seed)

            raw = Image.open(BytesIO(data))
            raw.load()
            raw_name = f"{kind}_v{variant}.raw.png"
            raw.save(batch_dir / raw_name)

            sprite = postprocess(data, size=HOUSE_FOOTPRINT)
            png_name = f"{kind}_v{variant}.png"
            sprite.save(batch_dir / png_name)

            faults = check_sprite(sprite, size=HOUSE_FOOTPRINT)
            faults += perspective_faults(sprite)

            manifest = {
                "kind": kind,
                "variant": variant,
                "backend": backend.name,
                "model": backend.model,
                "prompt": text,
                "seed": image_seed,
                "size": list(HOUSE_FOOTPRINT),
                "raw": raw_name,
                "png": png_name,
                "palette": PALETTE_NAME,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "faults": faults,
            }
            manifest_path = batch_dir / f"{png_name}.manifest.json"
            manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
            manifests.append(manifest)

            flag = "" if not faults else f"  [{len(faults)} fault(s): {faults[0]}]"
            print(f"[out] {batch_dir / png_name}  seed={image_seed}{flag}")

    return manifests


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def dry_run(prompts, kinds, variants, backend, out_root, batch) -> int:
    count = len(kinds) * variants
    print(f"# backend: {backend}   batch: {Path(out_root) / batch}")
    print(f"# {count} image(s) = {len(kinds)} kind(s) x {variants} variant(s)")
    for kind in kinds:
        section = "house" if kind in prompts["houses"] else "prop"
        print(f"\n== {kind} ({section})")
        print(prompt_for(prompts, kind))
    print(
        f"\nESTIMATE: {count} images, "
        f"{count * PRICE_PER_IMAGE_USD:.2f} USD "
        f"(gemini at {PRICE_PER_IMAGE_USD:.3f} USD/image, GUL-2581)"
    )
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--backend", choices=("gemini", "flux"), default="gemini")
    parser.add_argument(
        "--kinds", default=None, help="comma separated kinds/props; default: every house"
    )
    parser.add_argument("--batch", required=True, help="batch name under --out-root")
    parser.add_argument("--variants", type=int, default=1)
    parser.add_argument("--out-root", default=str(DEFAULT_OUT_ROOT))
    parser.add_argument("--seed", type=int, default=0, help="base seed (kind i, variant n -> seed + 100i + n - 1)")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print every prompt and the cost estimate; no key, no network, no files",
    )
    args = parser.parse_args(argv)

    prompts = load_prompts()
    kinds = _kind_list(args.kinds, prompts)
    if args.variants < 1:
        _die("--variants must be at least 1")

    if args.dry_run:
        return dry_run(prompts, kinds, args.variants, args.backend, args.out_root, args.batch)

    # The flux interpreter check happens here, before run() creates the batch directory.
    backend = make_backend(args.backend)
    manifests = run(
        backend,
        kinds,
        out_root=args.out_root,
        batch=args.batch,
        variants=args.variants,
        prompts=prompts,
        seed=args.seed,
    )

    faults = sum(1 for m in manifests if m["faults"])
    print(
        f"\n{len(manifests)} sprite(s) in {Path(args.out_root) / args.batch}; "
        f"{len(manifests) - faults} clean, {faults} with camera/palette faults"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
