#!/usr/bin/env python3
"""
combining_marks.py — runtime API over data/combining_marks.json

Every Unicode combining mark (Mn + Mc + Me, UCD 15.1.0) as a dict, split into
two families:

    OVERLAY  -- nonspacing (Mn / Me). advance == 0. Paints on top of the
                previous character without consuming horizontal room.
    SPACING  -- spacing (Mc). advance > 0. Consumes horizontal room and
                occupies cell (i, j) = (advance, ink height).

Geometry lives on a universal N x N canvas (N = 1000 = 1 em), y axis UP,
origin at the glyph's pen position on the baseline.

Quick start
-----------
    from combining_marks import OVERLAY, SPACING, get, svg_d, flatten

    e = get("0300")
    e["advance"]   # 0
    e["offset"]    # [-355, 511]  ink origin in glyph space
    e["cell"]      # [0, 216]     (i, j) = (advance, ink height)
    e["path"]      # "M-156 526Q..."  y-up SVG path, integers

    flatten(e["path"])   # -> [[(x, y), ...], ...] polygons, for hit-testing

CLI
---
    python3 combining_marks.py --stats
    python3 combining_marks.py --info 0300 0301 0903
    python3 combining_marks.py --block "Combining Diacritical Marks"
"""

from __future__ import annotations

import json
import os
import sys

import svgpath

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data", "combining_marks.json")

N = 1000  # universal canvas size, canvas units per em

_cache = {}


def load(path: str | None = None) -> dict:
    """Load (once) and return the raw dataset document."""
    path = path or DATA
    if path not in _cache:
        with open(path, encoding="utf-8") as fh:
            _cache[path] = json.load(fh)
    return _cache[path]


_doc = load()

META: dict = _doc["meta"]
OVERLAY: dict = _doc["overlay"]   # type 1: no horizontal footprint
SPACING: dict = _doc["spacing"]   # type 2: occupies (i, j)
BY_BLOCK: dict = _doc["by_block"]

MARKS: dict = {**OVERLAY, **SPACING}


# --------------------------------------------------------------------------
# Lookup
# --------------------------------------------------------------------------
def key_of(mark) -> str:
    """Normalise any of 0x300 / 768 / '0300' / '\\u0300' to '0300'."""
    if isinstance(mark, int):
        return f"{mark:04X}"
    if len(mark) == 1:
        return f"{ord(mark):04X}"
    return mark.upper().replace("U+", "").zfill(4)


def get(mark) -> dict:
    return MARKS[key_of(mark)]


def find(mark) -> dict | None:
    return MARKS.get(key_of(mark))


def is_overlay(mark) -> bool:
    return key_of(mark) in OVERLAY


def char(mark) -> str:
    return get(mark)["ch"]


def in_block(name: str) -> dict:
    return BY_BLOCK[name]


def blocks() -> list[str]:
    return list(BY_BLOCK)


def attach(base: str, *marks) -> str:
    """Compose a base character with one or more combining marks."""
    return base + "".join(char(m) for m in marks)


# --------------------------------------------------------------------------
# Vector helpers (see svgpath.py for the parser)
# --------------------------------------------------------------------------
parse_path = svgpath.parse_path
flatten = svgpath.flatten


def area(mark) -> float:
    """Signed area of the ink in canvas units (y-up, so CCW is positive)."""
    e = get(mark)
    if not e["path"]:
        return 0.0
    total = 0.0
    for poly in flatten(e["path"], steps=16):
        s = 0.0
        for (x0, y0), (x1, y1) in zip(poly, poly[1:]):
            s += x0 * y1 - x1 * y0
        total += s / 2
    return total


def svg_d(mark, x: float = 0, y: float = 0, scale: float = 1.0, flip_y: bool = True) -> str:
    """Path data for SVG/Canvas: translated to (x, y), y flipped if requested.

    The stored paths are y-up (typographic). SVG and Canvas are y-down, so
    `flip_y=True` (default) returns directly drawable data.
    """
    return transform_path(get(mark)["path"], x, y, scale, flip_y)


def transform_path(d: str, x: float = 0, y: float = 0, scale: float = 1.0, flip_y: bool = True) -> str:
    """Return path data translated/scaled into a drawable coordinate system."""
    return svgpath.transform(d, x, y, scale, flip_y)


def world_bbox(mark, pen_x: float = 0.0, pen_y: float = 0.0):
    """Ink box after placing the glyph at a pen position (y-up)."""
    e = get(mark)
    if not e["bbox"]:
        return None
    x0, y0, x1, y1 = e["bbox"]
    return [x0 + pen_x, y0 + pen_y, x1 + pen_x, y1 + pen_y]


def standalone_svg(mark, size: int = 240, grid: bool = True) -> str:
    """A self-contained SVG snippet showing the mark inside the N x N em box."""
    e = get(mark)
    if not e["path"]:
        return f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}"/>'
    pad = 250
    vb = f"{-pad} {-N - pad} {N + 2 * pad} {2 * N + 2 * pad}"
    grid_svg = ""
    if grid:
        grid_svg = (
            f'<rect x="0" y="0" width="{N}" height="{N}" fill="none" stroke="#d8d8d8"/>'
            f'<line x1="{-pad}" y1="0" x2="{N + pad}" y2="0" stroke="#e88" stroke-width="6"/>'
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="{vb}"><g transform="scale(1,-1)">{grid_svg}'
        f'<path d="{e["path"]}" fill="#2b6cb0" fill-rule="evenodd"/></g></svg>'
    )


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def _main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0

    if argv[0] == "--stats":
        print(json.dumps(META["stats"], indent=2, ensure_ascii=False))
        print("\nblocks:", len(BY_BLOCK))
        return 0

    if argv[0] == "--block":
        name = " ".join(argv[1:])
        b = BY_BLOCK[name]
        print(f"{name}  {b['range']}  overlay={len(b['overlay'])} spacing={len(b['spacing'])}")
        for k in b["overlay"] + b["spacing"]:
            e = MARKS[k]
            print(f"  U+{k} {e['ch']} {e['name'][:44]:44s} {e['type']:8s} adv={e['advance']}")
        return 0

    if argv[0] == "--info":
        for k in argv[1:]:
            e = get(k)
            print(f"U+{e['cp']:04X} {e['ch']}  {e['name']}")
            print(f"  block={e['block']}  cat={e['cat']}  ccc={e['ccc']}  type={e['type']}")
            print(f"  advance={e['advance']}  offset={e['offset']}  cell={e['cell']}")
            print(f"  bbox={e['bbox']}  gpos={e['gpos']}  anchor={e['anchor']}")
            print(f"  displayable={e['displayable']}  src={e['src']}")
        return 0

    print(f"unknown option: {argv[0]}")
    return 2


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
