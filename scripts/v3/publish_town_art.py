#!/usr/bin/env python3
"""Publish Lodge town art set 1 into the served v3 static tree (GUL-2336).

Same shape as `publish_cats_art.py` and `publish_lodge_art.py`: `assets/generated/town/set1/`
is the record (a PNG and its `.manifest.json` next to it), and the browser can only load what
the Flask app serves out of `frontend/`, so this copies every tile and prop into
`frontend/v3/assets/town/{tiles,props}/` and writes `frontend/v3/assets/town/index.json`.

The copy is byte-identical; `--check` writes nothing and exits 1 on any missing or changed
file, so the gate can prove the served set still matches the generated one. `index.json` holds
only what both sides derive from the files (sha256, byte size, pixel size), so it does not
change just because the check ran again.

Usage::

    python3 scripts/v3/publish_town_art.py           # copy + verify + index
    python3 scripts/v3/publish_town_art.py --check    # verify only, write nothing
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(REPO, "assets", "generated", "town", "set1")
DST = os.path.join(REPO, "frontend", "v3", "assets", "town")
KINDS = ("tiles", "props")


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def pairs():
    """(source, destination) relative paths, for every PNG and its manifest."""
    out = []
    for kind in KINDS:
        folder = os.path.join(SRC, kind)
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".png"):
                continue
            out.append((f"{kind}/{name}", f"{kind}/{name}"))
            manifest = f"{name}.manifest.json"
            if os.path.exists(os.path.join(folder, manifest)):
                out.append((f"{kind}/{manifest}", f"{kind}/{manifest}"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="verify the served copy, write nothing")
    args = ap.parse_args()

    if not os.path.isdir(SRC):
        print(f"no generated set at {SRC}", file=sys.stderr)
        return 2

    from PIL import Image

    entries = []
    mismatches = []
    for src_rel, dst_rel in pairs():
        src = os.path.join(SRC, src_rel)
        dst = os.path.join(DST, dst_rel)
        if not args.check:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
        if not os.path.exists(dst):
            mismatches.append(f"not published: {dst_rel}")
            continue
        if sha256(src) != sha256(dst):
            mismatches.append(f"byte mismatch: {dst_rel}")
        if not src_rel.endswith(".png"):
            continue
        width, height = Image.open(src).size
        kind, name = src_rel.split("/", 1)
        entries.append({
            "name": name[:-4],
            "kind": kind[:-1],  # tiles -> tile, props -> prop
            "folder": kind,
            "file": f"assets/town/{dst_rel}",
            "source": f"assets/generated/town/set1/{src_rel}",
            "sha256": sha256(src),
            "bytes": os.path.getsize(src),
            "width": width,
            "height": height,
        })

    index = {
        "pack": "town-set1",
        "set": "town",
        "issue": "GUL-2336",
        "consumer": "frontend/v3/src/town-view.js (ground tiles, props, fountain sheet)",
        "generated_from": "assets/generated/town/set1",
        "model": "black-forest-labs/FLUX.2-klein-4B",
        "view": "top-down 3/4",
        "tile_px": [32, 32],
        "palette": "office-01 (assets/generated/town/set1/palette.json)",
        "fountain_sheet": {
            "file": "assets/town/props/fountain_anim.png",
            "frames": 3,
            "frame_px": [32, 32],
            "note": "96x32 strip: load as a spritesheet and play it on the fountain",
        },
        "files": entries,
    }

    index_path = os.path.join(DST, "index.json")
    if args.check:
        if not os.path.exists(index_path):
            mismatches.append("index.json is missing")
        else:
            with open(index_path) as fh:
                have = json.load(fh)
            listed = {(f["folder"], f["name"]): f for f in have.get("files", [])}
            for entry in entries:
                got = listed.get((entry["folder"], entry["name"]))
                if got is None:
                    mismatches.append(f"index.json does not list {entry['folder']}/{entry['name']}")
                    continue
                for field in ("file", "sha256", "bytes", "width", "height"):
                    if got.get(field) != entry[field]:
                        mismatches.append(
                            f"index.json {entry['folder']}/{entry['name']}: {field} "
                            f"is {got.get(field)!r}, expected {entry[field]!r}"
                        )
            if len(listed) != len(entries):
                mismatches.append(f"index.json lists {len(listed)} files, expected {len(entries)}")
    else:
        with open(index_path, "w") as fh:
            json.dump(index, fh, indent=2)
            fh.write("\n")
        print(f"published {len(entries)} files to {DST}")

    if mismatches:
        print("MISMATCH:")
        for m in mismatches:
            print(f"  - {m}")
        return 1
    print(f"OK: {len(entries)} files, every served copy byte-identical to its source")
    return 0


if __name__ == "__main__":
    sys.exit(main())
