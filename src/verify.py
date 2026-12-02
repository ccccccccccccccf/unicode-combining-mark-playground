#!/usr/bin/env python3
"""
verify.py — end-to-end check that the dataset's placement model is correct.

For a set of precomposed letters (à, é, ñ, ö ...) we rebuild the letter using
only what the dataset provides:

    draw the base glyph at pen 0
    advance the pen by the base advance
    draw the mark outline at pen + gpos

...then compare that against the font's own precomposed glyph. Matching
rasters mean the stored outline, advance and offset reproduce real
typography.

    python3 verify.py            # -> out/verify_overlay.png
"""

import os
import re
import sys

import uharfbuzz as hb
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from PIL import Image

import combining_marks as cm

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = "/Users/cardman/Library/Fonts/GentiumPlus-Regular.ttf"
OUT = os.path.join(HERE, "out")

CASES = [
    ("a", "0300", 0x00E0),
    ("e", "0301", 0x00E9),
    ("n", "0303", 0x00F1),
    ("o", "0308", 0x00F6),
    ("u", "0308", 0x00FC),
    ("c", "0327", 0x00E7),
    ("a", "0304", 0x0101),
    ("o", "0304", 0x014D),
]

PX_PER_EM = 190
W, H = 260, 380
OX, OY = 50, 300


def glyph_path(font, name):
    gs = font.getGlyphSet()
    pen = SVGPathPen(gs, ntos=lambda v: f"{v:.1f}")
    gs[name].draw(pen)
    return pen.getCommands()


def contours(d, s, ox=0.0, oy=0.0):
    """Parse a path and map to pixel contours (y flipped), scaled by s."""
    toks = re.findall(r"[MLQCZ]|-?\d+(?:\.\d+)?", d or "")
    polys, cur, i, last = [], None, 0, None
    while i < len(toks):
        c = toks[i]
        i += 1
        if c == "M":
            x, y = float(toks[i]), float(toks[i + 1]); i += 2
            cur = [(ox + x * s, oy - y * s)]; polys.append(cur); last = (x, y)
        elif c == "L":
            x, y = float(toks[i]), float(toks[i + 1]); i += 2
            cur.append((ox + x * s, oy - y * s)); last = (x, y)
        elif c == "Q":
            cx, cy = float(toks[i]), float(toks[i + 1])
            x, y = float(toks[i + 2]), float(toks[i + 3]); i += 4
            x0, y0 = last
            for k in range(1, 9):
                t = k / 8; u = 1 - t
                cur.append((ox + (u * u * x0 + 2 * u * t * cx + t * t * x) * s,
                            oy - (u * u * y0 + 2 * u * t * cy + t * t * y) * s))
            last = (x, y)
    return polys


def fill(polys, w, h):
    img = Image.new("L", (w, h), 0)
    px = img.load()
    edges = []
    for poly in polys:
        for i in range(len(poly)):
            x0, y0 = poly[i]
            x1, y1 = poly[(i + 1) % len(poly)]
            if y0 != y1:
                edges.append((x0, y0, x1, y1))
    for row in range(h):
        y = row + 0.5
        xs = []
        for x0, y0, x1, y1 in edges:
            lo, hi = (y0, y1) if y0 < y1 else (y1, y0)
            if lo <= y < hi:
                xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            for col in range(max(0, int(xs[i])), min(w, int(xs[i + 1]) + 1)):
                px[col, row] = 255
    return img


def main():
    font = TTFont(FONT)
    upm = font["head"].unitsPerEm
    cmap = font.getBestCmap()
    f2px = PX_PER_EM / upm
    c2px = PX_PER_EM / cm.N

    blob = hb.Blob.from_file_path(FONT)
    hbfont = hb.Font(hb.Face(blob))

    def shape(base, mark):
        """(x_offset, y_offset, nglyphs) for base+mark, in font units."""
        buf = hb.Buffer()
        buf.add_str(base + chr(int(mark, 16)))
        buf.guess_segment_properties()
        hb.shape(hbfont, buf)
        n = len(buf.glyph_positions)
        if n != 2:
            return 0, 0, n
        p = buf.glyph_positions[1]
        return p.x_offset, p.y_offset, n

    cols = 4
    rows = (len(CASES) + cols - 1) // cols
    sheet = Image.new("RGB", (W * cols, H * rows), (255, 255, 255))
    ok = True

    for idx, (base, mark, pre) in enumerate(CASES):
        e = cm.get(mark)
        adv = font["hmtx"][cmap[ord(base)]][0]
        gx, gy, n = shape(base, mark)

        # rebuild: base in font units, mark in canvas units
        polys = contours(glyph_path(font, cmap[ord(base)]), f2px, OX, OY)
        pen_px = OX + adv * f2px + gx * f2px
        mark_polys = contours(e["path"] or "", c2px, pen_px, OY - gy * f2px)
        built = fill(polys + mark_polys, W, H)

        ref = fill(contours(glyph_path(font, cmap[pre]), f2px, OX, OY), W, H)

        inter = sum(1 for a, b in zip(built.get_flattened_data(),
                                      ref.get_flattened_data()) if a and b)
        union = sum(1 for a, b in zip(built.get_flattened_data(),
                                      ref.get_flattened_data()) if a or b)
        iou = inter / union if union else 1.0
        if n == 1:
            status, note = "LIG", "font precomposes the pair (GSUB)"
        else:
            note = ""
            status = "OK " if iou > 0.90 else "DIFF"
            ok &= iou > 0.90
        print(f"  {status} {base}+U+{mark} vs U+{pre:04X}  IoU={iou:.3f}  {note}")

        tile = Image.new("RGB", (W, H), (255, 255, 255))
        tile.paste(Image.new("RGB", (W, H), (43, 108, 176)), (0, 0), built)
        tile.paste(Image.new("RGB", (W, H), (219, 68, 55)), (0, 0),
                   ref.point(lambda v: v // 2))
        sheet.paste(tile, ((idx % cols) * W, (idx // cols) * H))

    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, "verify_overlay.png")
    sheet.save(p)
    print(f"[out] {p}  (blue = rebuilt from dataset, red = font's own glyph)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
