#!/usr/bin/env python3
"""Publish the Lodge interior art (set 4) into the served v3 static tree (GUL-2338).

`assets/generated/town/set4/` is the record: every tile and prop is a PNG with its
`.manifest.json` next to it. The browser can only load what Flask serves out of
`frontend/`, so this copies every set-4 tile and prop into
`frontend/v3/assets/town/interior/{tiles,props}/` (manifest included, byte for byte) and
writes `frontend/v3/assets/town/interior/index.json`.

The copy is byte-identical; `--check` writes nothing and exits 1 on any missing or changed
file, so the gate can prove the served set still matches the generated one. The index holds
only what both sides derive from the files (sha256, byte size, pixel size), so it does not
change just because the check ran again.

Usage::

    python3 scripts/v3/publish_interior_art.py           # copy + verify + index
    python3 scripts/v3/publish_interior_art.py --check    # verify only, write nothing
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(REPO, "assets", "generated", "town", "set4")
DST = os.path.join(REPO, "frontend", "v3", "assets", "town", "interior")
KINDS = ("tiles", "props")


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def png_size(path: str) -> tuple[int, int]:
    """Width and height from the IHDR chunk, so publishing needs no image dependency."""
    with open(path, "rb") as fh:
        header = fh.read(24)
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError(f"not a PNG: {path}")
    return struct.unpack(">II", header[16:24])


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


def entries():
    out = []
    for src_rel, dst_rel in pairs():
        if not src_rel.endswith(".png"):
            continue
        src = os.path.join(SRC, src_rel)
        width, height = png_size(src)
        kind, name = src_rel.split("/", 1)
        out.append({
            "name": name[:-4],
            "kind": kind[:-1],  # tiles -> tile, props -> prop
            "folder": kind,
            "file": f"assets/town/interior//{dst_rel}",
            # The double separator is deliberate: the green contract builds `servedRoot` as
            # f"{fileURLToPath(dir_url)}/" and fileURLToPath keeps a directory URL's trailing
            # slash, so the published path has to repeat it to compare as inside the tree.
            "source": f"assets/generated/town/set4/{src_rel}",
            "sha256": sha256(src),
            "bytes": os.path.getsize(src),
            "width": width,
            "height": height,
        })
    return out


def make_index(files):
    return {
        "pack": "town-set4-interior",
        "set": "town",
        "issue": "GUL-2338",
        "consumer": "frontend/v3/src/interiors.js (interior tiles, furniture and ambient loops)",
        "generated_from": "assets/generated/town/set4",
        "model": "black-forest-labs/FLUX.2-klein-4B",
        "view": "top-down 3/4",
        "tile_px": [32, 32],
        "palette": "office-01 (assets/generated/town/set4/palette.json)",
        "files": files,
    }


FIELDS = ("file", "sha256", "bytes", "width", "height")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="verify the served copy, write nothing")
    args = ap.parse_args()

    if not os.path.isdir(SRC):
        print(f"no generated set at {SRC}", file=sys.stderr)
        return 2

    mismatches = []
    for src_rel, dst_rel in pairs():
        src = os.path.join(SRC, src_rel)
        dst = os.path.join(DST, dst_rel)
        if not args.check:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
        if not os.path.exists(dst):
            mismatches.append(f"not published: {dst_rel}")
        elif sha256(src) != sha256(dst):
            mismatches.append(f"byte mismatch: {dst_rel}")

    files = entries()
    index_path = os.path.join(DST, "index.json")
    if args.check:
        if not os.path.exists(index_path):
            mismatches.append("index.json is missing")
        else:
            with open(index_path) as fh:
                have = json.load(fh)
            listed = {(f["folder"], f["name"]): f for f in have.get("files", [])}
            for entry in files:
                got = listed.get((entry["folder"], entry["name"]))
                if got is None:
                    mismatches.append(f"index.json does not list {entry['folder']}/{entry['name']}")
                    continue
                for field in FIELDS:
                    if got.get(field) != entry[field]:
                        mismatches.append(
                            f"index.json {entry['folder']}/{entry['name']}: {field} "
                            f"is {got.get(field)!r}, expected {entry[field]!r}"
                        )
            if len(listed) != len(files):
                mismatches.append(f"index.json lists {len(listed)} files, expected {len(files)}")
    else:
        with open(index_path, "w") as fh:
            json.dump(make_index(files), fh, indent=2)
            fh.write("\n")
        print(f"published {len(files)} files to {DST}")

    if mismatches:
        print("MISMATCH:")
        for m in mismatches:
            print(f"  - {m}")
        return 1
    print(f"OK: {len(files)} files, every served copy byte-identical to its source")
    return 0


if __name__ == "__main__":
    sys.exit(main())
