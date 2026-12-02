#!/usr/bin/env python3
"""
render_check.py — rasterise the dataset's vectors into a contact sheet.

This is a verification tool, not part of the pipeline: if the outlines are
correct you should see recognisable diacritics sitting at the right height
relative to the baseline.

    python3 render_check.py            # -> out/contact_sheet.png
"""

import os

from PIL import Image, ImageDraw

import combining_marks as cm

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
SS = 2  # supersampling factor

# x range / y range of the canvas shown per cell (y-up)
X0, X1 = -700, 1400
Y0, Y1 = -400, 1100


def raster(polys, w, h):
    """Even-odd scanline fill of flattened polygons into an L-mode mask."""
    img = Image.new("L", (w, h), 0)
    px = img.load()
    sx = w / (X1 - X0)
    sy = h / (Y1 - Y0)

    edges = []
    for poly in polys:
        n = len(poly)
        for i in range(n):
            x0, y0 = poly[i]
            x1, y1 = poly[(i + 1) % n]
            if y0 == y1:
                continue
            edges.append((x0, y0, x1, y1))

    for row in range(h):
        # pixel centre -> canvas y (flip)
        y = Y1 - (row + 0.5) / sy
        xs = []
        for x0, y0, x1, y1 in edges:
            lo, hi = (y0, y1) if y0 < y1 else (y1, y0)
            if lo <= y < hi:
                xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
        if not xs:
            continue
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            a = int(round((xs[i] - X0) * sx))
            b = int(round((xs[i + 1] - X0) * sx))
            for col in range(max(0, a), min(w, b + 1)):
                px[col, row] = 255
    return img


def cell(mark, cw, ch):
    e = cm.get(mark)
    img = Image.new("RGB", (cw, ch), (255, 255, 255))
    d = ImageDraw.Draw(img)

    # em box + baseline guides
    def sx(x):
        return (x - X0) / (X1 - X0) * cw

    def sy(y):
        return (Y1 - y) / (Y1 - Y0) * ch

    d.rectangle([sx(0), sy(1000), sx(1000), sy(0)], outline=(232, 235, 240))
    d.line([sx(X0), sy(0), sx(X1), sy(0)], fill=(240, 190, 190))

    if e["path"]:
        polys = cm.flatten(e["path"], steps=10)
        mask = raster(polys, cw * SS, ch * SS)
        mask = mask.resize((cw, ch), Image.LANCZOS)
        ink = Image.new("RGB", (cw, ch), (43, 108, 176))
        img.paste(ink, (0, 0), mask)

    d.rectangle([0, 0, cw - 1, ch - 1], outline=(226, 229, 234))
    tag = f"{e['cp']:04X} {e['type'][0].upper()}"
    d.text((4, ch - 12), tag, fill=(120, 128, 140))
    return img


def sheet(marks, cols=8, cw=118, ch=96):
    rows = (len(marks) + cols - 1) // cols
    out = Image.new("RGB", (cols * cw, rows * ch), (255, 255, 255))
    for i, m in enumerate(marks):
        out.paste(cell(m, cw, ch), ((i % cols) * cw, (i // cols) * ch))
    return out


SAMPLES = [
    # core Latin / overlay
    "0300", "0301", "0302", "0303", "0304", "0306", "0307", "0308",
    "030A", "030C", "0323", "0327", "0328", "0331", "0335", "0338",
    # half marks
    "FE20", "FE21", "FE22", "FE23", "FE24", "FE26", "FE27", "FE2D",
    # enclosing
    "20D0", "20D1", "20DD", "20E0", "20E3",
    # Hebrew / Arabic
    "05B0", "05B4", "05B7", "05BC", "064B", "064E", "0650", "0652",
    # Indic (spacing Mc)
    "0903", "093E", "093F", "0940", "0A3E", "0B3E", "0D3E", "0E33",
    # Thai / Tibetan / others
    "0E48", "0E4C", "0F71", "0F72", "0F74", "0F7A",
    # symbols
    "20D6", "20D7", "20E1", "1AB0", "1DC0", "1DCE", "1D165", "A66F",
]


def main():
    os.makedirs(OUT, exist_ok=True)
    img = sheet([m for m in SAMPLES if cm.find(m)])
    p = os.path.join(OUT, "contact_sheet.png")
    img.save(p)
    print(f"[out] {p}  {img.size[0]}x{img.size[1]}")

    # spot-check invariants
    bad = 0
    for k, e in cm.MARKS.items():
        if e["type"] == "overlay" and e["advance"] != 0:
            bad += 1
        if e["bbox"] and e["path"]:
            x0, y0, x1, y1 = e["bbox"]
            if e["offset"] != [x0, y0]:
                bad += 1
    print(f"[check] invariant violations: {bad}")


if __name__ == "__main__":
    main()
