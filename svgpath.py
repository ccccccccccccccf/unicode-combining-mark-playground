#!/usr/bin/env python3
"""
svgpath.py — minimal SVG path utilities shared by the builder and the API.

Supports the full command set the dataset emits plus what fontTools produces:
M L H V Q C Z, absolute and relative, with implicit repeated arguments.

Coordinates are treated as plain numbers; the caller owns the axis convention.
"""

from __future__ import annotations

import re

_TOKEN = re.compile(r"[MmLlHhVvQqCcZz]|-?\d*\.?\d+")


def commands(d: str):
    """Yield ('M'|'L'|'Q'|'C'|'Z', points...) normalised to absolute coords."""
    toks = _TOKEN.findall(d or "")
    i, n = 0, len(toks)
    cx = cy = sx = sy = 0.0
    cmd = None
    while i < n:
        t = toks[i]
        if t in "MmLlHhVvQqCcZz":
            cmd = t
            i += 1
            if cmd in "Zz":
                yield ("Z",)
                cx, cy = sx, sy
                continue
        if cmd is None:
            raise ValueError(f"path does not start with a command: {t!r}")

        if cmd in "Mm":
            x, y = float(toks[i]), float(toks[i + 1]); i += 2
            if cmd == "m":
                x, y = cx + x, cy + y
            cx, cy = sx, sy = x, y
            yield ("M", (x, y))
            cmd = "L" if cmd == "M" else "l"      # extra pairs are lineto
        elif cmd in "Ll":
            x, y = float(toks[i]), float(toks[i + 1]); i += 2
            if cmd == "l":
                x, y = cx + x, cy + y
            cx, cy = x, y
            yield ("L", (x, y))
        elif cmd in "Hh":
            x = float(toks[i]); i += 1
            if cmd == "h":
                x += cx
            cx = x
            yield ("L", (cx, cy))
        elif cmd in "Vv":
            y = float(toks[i]); i += 1
            if cmd == "v":
                y += cy
            cy = y
            yield ("L", (cx, cy))
        elif cmd in "Qq":
            qx, qy = float(toks[i]), float(toks[i + 1])
            x, y = float(toks[i + 2]), float(toks[i + 3]); i += 4
            if cmd == "q":
                qx, qy, x, y = cx + qx, cy + qy, cx + x, cy + y
            yield ("Q", (qx, qy), (x, y))
            cx, cy = x, y
        elif cmd in "Cc":
            c1x, c1y = float(toks[i]), float(toks[i + 1])
            c2x, c2y = float(toks[i + 2]), float(toks[i + 3])
            x, y = float(toks[i + 4]), float(toks[i + 5]); i += 6
            if cmd == "c":
                c1x, c1y = cx + c1x, cy + c1y
                c2x, c2y = cx + c2x, cy + c2y
                x, y = cx + x, cy + y
            yield ("C", (c1x, c1y), (c2x, c2y), (x, y))
            cx, cy = x, y
        else:
            raise ValueError(f"unsupported command {cmd!r}")


def parse_path(d: str):
    """Split a path into contours: [[('M', p), ('L', p), ('Q', c, p), ...]]."""
    contours, cur = [], None
    for seg in commands(d):
        if seg[0] == "M":
            cur = [seg]
            contours.append(cur)
        elif seg[0] == "Z":
            if cur:
                cur.append(seg)
            cur = None
        else:
            if cur is None:
                cur = [("M", (0.0, 0.0))]
                contours.append(cur)
            cur.append(seg)
    return [c for c in contours if len(c) > 1]


def flatten(d, steps: int = 12):
    """Flatten a path into closed polygons of points."""
    polys = []
    for contour in parse_path(d):
        pts, last = [], None
        for seg in contour:
            if seg[0] == "M":
                if len(pts) > 2:
                    polys.append(pts)
                pts = [seg[1]]
                last = seg[1]
            elif seg[0] == "L":
                pts.append(seg[1]); last = seg[1]
            elif seg[0] == "Q":
                (qx, qy), (x, y) = seg[1], seg[2]
                x0, y0 = last
                for s in range(1, steps + 1):
                    t = s / steps
                    u = 1 - t
                    pts.append((u * u * x0 + 2 * u * t * qx + t * t * x,
                                u * u * y0 + 2 * u * t * qy + t * t * y))
                last = (x, y)
            elif seg[0] == "C":
                c1, c2, (x, y) = seg[1], seg[2], seg[3]
                x0, y0 = last
                for s in range(1, steps + 1):
                    t = s / steps
                    u = 1 - t
                    pts.append((
                        u**3 * x0 + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t**3 * x,
                        u**3 * y0 + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t**3 * y,
                    ))
                last = (x, y)
            elif seg[0] == "Z" and pts:
                if pts[0] != pts[-1]:
                    pts.append(pts[0])
        if len(pts) > 2:
            polys.append(pts)
    return polys


def bounds(d, steps: int = 32):
    """Tight-ish ink bounds [x0, y0, x1, y1], or None when there is no ink."""
    pts = [p for poly in flatten(d, steps) for p in poly]
    if not pts:
        return None
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return [min(xs), min(ys), max(xs), max(ys)]


def transform(d: str, x: float = 0, y: float = 0, scale: float = 1.0,
              flip_y: bool = True, fmt: str = "{:.1f}") -> str:
    """Re-emit a path translated/scaled, optionally flipping the y axis."""
    if not d:
        return ""
    sy = -scale if flip_y else scale

    def p(pt):
        return (fmt.format(pt[0] * scale + x) + " " + fmt.format(pt[1] * sy + y))

    out = []
    for contour in parse_path(d):
        for seg in contour:
            if seg[0] == "M":
                out.append("M" + p(seg[1]))
            elif seg[0] == "L":
                out.append("L" + p(seg[1]))
            elif seg[0] == "Q":
                out.append("Q" + p(seg[1]) + " " + p(seg[2]))
            elif seg[0] == "C":
                out.append("C" + p(seg[1]) + " " + p(seg[2]) + " " + p(seg[3]))
            else:
                out.append("Z")
    return " ".join(out)
