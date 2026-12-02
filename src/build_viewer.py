#!/usr/bin/env python3
"""Inline the dataset, the font coverage map and the @font-face CSS into the
standalone HTML pages.

Layout: everything for building lives in ``src/``; the repository root holds
only what is served.

    src/templates/*.html   source templates
    src/data/*             payloads that get inlined
    ./index.html           built, served
    ./stage.html           built, served
    ./painter.html         built, served

Placeholders inside the templates:
    /*__DATA__*/   the combining-marks document
    /*__FONTS__*/  {fonts, cover, meta} from font_coverage.json
    /*__FACES__*/  the @font-face rules from font_faces.css
"""

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))      # src/
ROOT = os.path.dirname(HERE)                           # served root
TPL = os.path.join(HERE, "templates")

DATA = os.path.join(HERE, "data", "combining_marks.json")
COVER = os.path.join(HERE, "data", "font_coverage.json")
FACES = os.path.join(HERE, "data", "font_faces.css")
BLOCKFACES = os.path.join(HERE, "data", "block_faces.css")
BLOCKS = os.path.join(HERE, "data", "block_fonts.json")

# (template, output) — output lands in the served root
PAGES = [
    ("viewer_template.html", "index.html"),
    ("stage_template.html", "stage.html"),
    ("painter_template.html", "painter.html"),
]

with open(DATA, encoding="utf-8") as fh:
    doc = json.load(fh)
with open(COVER, encoding="utf-8") as fh:
    fonts = json.load(fh)
with open(FACES, encoding="utf-8") as fh:
    faces = fh.read()
with open(BLOCKFACES, encoding="utf-8") as fh:
    blockfaces = fh.read()
with open(BLOCKS, encoding="utf-8") as fh:
    blocks = json.load(fh)

payload = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
fontpayload = json.dumps(fonts, ensure_ascii=False, separators=(",", ":"))
blockpayload = json.dumps(blocks, ensure_ascii=False, separators=(",", ":"))

for src_name, out_name in PAGES:
    src = os.path.join(TPL, src_name)
    if not os.path.exists(src):
        print(f"[skip] {src_name} not present")
        continue
    with open(src, encoding="utf-8") as fh:
        html = fh.read()
    if "/*__DATA__*/" not in html:
        raise SystemExit(f"{src_name}: placeholder /*__DATA__*/ not found")
    # the painter only needs the dataset; the other pages also want coverage
    html = (html
            .replace("/*__FACES__*/", faces)
            .replace("/*__BLOCKFACES__*/", blockfaces)
            .replace("/*__FONTS__*/", fontpayload)
            .replace("/*__BLOCKS__*/", blockpayload)
            .replace("/*__DATA__*/", payload))
    out = os.path.join(ROOT, out_name)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(html)
    print(f"[out] {out} ({os.path.getsize(out) / 1e6:.2f} MB)")
