#!/usr/bin/env python3
"""The camera guard for generated Lodge houses (GUL-2601, AC-3).

Why a guard at all: GUL-2579 measured the image model returning an ISOMETRIC cottage -
a diamond-shaped base, two walls meeting at a corner - when the prompt asked for a
top-down 3/4 town building. A prompt alone is not a specification, so every generated
sprite is measured before it is accepted, and the two failure shapes are named:

  bottom_edge  the footprint is not a screen-parallel rectangle. A straight-on 3/4 town
               house stands on a horizontal base that reaches the bottom of its
               silhouette across most of its width; an isometric house stands on one
               vertex, so its lowest row is a few pixels wide.
  roof_skew    the roof is a box seen from a corner: its ridge runs diagonally, so the
               horizontal centre of the silhouette walks sideways as you go down the
               roof band. A symmetric gable keeps that centre fixed.

Both checks are heuristics over the alpha silhouette, not a geometric proof - they are
here to catch the two measured regressions, and they are reported as named faults so a
reviewer can see WHICH one fired. Input is an RGBA sprite (what postprocess.py returns).
"""

from __future__ import annotations

from PIL import Image

# A straight base covers at least half the silhouette's widest row.
BOTTOM_MIN_SHARE = 0.5

# The roof band: the top 60% of the silhouette's height. Below that sits the wall, whose
# centre may legitimately differ from the roof's (an annex, a porch).
ROOF_BAND = 0.6

# A symmetric gable's row centres stay within a few pixels; the measured isometric-box
# failure (GUL-2579) walked ~25% of the width. 12% is between the two with margin.
ROOF_DRIFT_SHARE = 0.12

# Rows narrower than this are a ridge tip or noise, not a measurable span.
MIN_SPAN = 4


def _spans(img: Image.Image) -> dict[int, tuple[int, int]]:
    """row -> (left, right) of the opaque pixels in that row."""
    img = img.convert("RGBA")
    w, h = img.size
    px = img.load()
    rows: dict[int, tuple[int, int]] = {}
    for y in range(h):
        left = None
        right = None
        for x in range(w):
            if px[x, y][3] > 0:
                if left is None:
                    left = x
                right = x
        if left is not None:
            rows[y] = (left, right)
    return rows


def perspective_faults(img: Image.Image) -> list[str]:
    """Named camera faults for one sprite: [] means it passes the guard."""
    rows = _spans(img)
    if not rows:
        return ["empty: the sprite has no opaque pixels"]

    faults: list[str] = []
    top = min(rows)
    bottom = max(rows)
    widest = max(r - l + 1 for l, r in rows.values())

    # --- bottom edge: is the base a wide, horizontal run? --------------------------
    base_left, base_right = rows[bottom]
    base_run = base_right - base_left + 1
    if base_run < BOTTOM_MIN_SHARE * widest:
        faults.append(
            f"bottom_edge: the lowest row is {base_run}px wide of a {widest}px "
            f"silhouette - the footprint is not a screen-parallel rectangle"
        )
    else:
        # A horizontal base keeps its centre: compare the bottom row with the row a few
        # pixels up. A slanted base (the near edge of an isometric plot) shifts it.
        probe = bottom - 8
        while probe > top and probe not in rows:
            probe -= 1
        if probe in rows and probe != bottom:
            left, right = rows[probe]
            if abs((left + right) - (base_left + base_right)) > 0.2 * widest:
                faults.append(
                    f"bottom_edge: the base centre shifts "
                    f"{abs((left + right) - (base_left + base_right)) // 2}px over the "
                    f"last 8 rows - the base is not horizontal"
                )

    # --- roof skew: does the silhouette's centre walk sideways in the roof band? ---
    band_end = top + int(round(ROOF_BAND * (bottom - top)))
    centres = [
        (left + right) / 2
        for y, (left, right) in rows.items()
        if top <= y <= band_end and right - left + 1 >= MIN_SPAN
    ]
    if centres:
        drift = max(centres) - min(centres)
        if drift > ROOF_DRIFT_SHARE * widest:
            faults.append(
                f"roof_skew: the silhouette's centre drifts {drift:.0f}px across the "
                f"roof band - the ridge runs diagonally, not parallel to the base"
            )
    return faults
