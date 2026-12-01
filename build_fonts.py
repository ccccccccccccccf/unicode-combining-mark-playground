#!/usr/bin/env python3
"""
build_fonts.py — map every combining mark to every installed font that can
actually draw it.

The dataset records one source font per mark. That is the face the outline was
taken from, not the set of faces a browser could use. On this machine there are
hundreds of faces, many of them script-specific, and a browser will happily
fall back to tofu because it was never told they exist.

This script answers, for every mark: *which families on this machine have a
real glyph for it?* A "real" glyph means the cmap points at something that has
outline, is not .notdef, and is not a placeholder box copied from .notdef.

Output
------
data/font_coverage.json   {fonts: [...], cover: {cp: [font indices, best first]}}
data/font_faces.css       @font-face rules that alias each family to CMF<n>,
                          resolved through local() so the page can name a font
                          the browser would otherwise never pick.

    python3 build_fonts.py
"""

from __future__ import annotations

import json
import os
import time
from collections import defaultdict

from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTCollection, TTFont

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data", "combining_marks.json")
UCD = os.path.join(HERE, "ucd", "UnicodeData.txt")
BLOCKS_TXT = os.path.join(HERE, "ucd", "Blocks.txt")
OUT_JSON = os.path.join(HERE, "data", "font_coverage.json")
OUT_CSS = os.path.join(HERE, "data", "font_faces.css")

FONT_DIRS = [
    "/System/Library/Fonts",
    "/System/Library/Fonts/Supplemental",
    "/Library/Fonts",
    os.path.expanduser("~/Library/Fonts"),
]

SKIP = ("LastResort", "Apple Color Emoji", "AppleColorEmoji")

# Preferred rendering order. A normal text face first so `a + mark` looks like
# text; script faces next; pan-Unicode coverers after; pixel faces last.
TIER1 = ["Gentium Plus", "Gentium Book Plus", "GentiumPlus-Regular", "CODE2000",
         "Arial Unicode MS", "Symbola"]
TIER2 = ["Plangothic P1", "Plangothic P2", "Plangothic", "Sun-ExtA", "Jigmo",
         "Jigmo2", "Jigmo3", "FusedFont", "HanaMinA", "HanaMinB", "BabelStone Han",
         "HAN NOM A", "HAN NOM B"]
BITMAP_HINT = ("unifont", "Unifont", "uf0f00", "GnuUnifont")

BAD_GLYPHS = {".notdef", "glyph00000", "space", "uni00A0", "nbspace", "NULL"}


# Scripts worth a preview letter. Base letters are derived from UnicodeData.txt,
# not hard-coded, so the stage can pick a base from a *font family name*.
BASE_SCRIPTS = [
    "Latin", "Greek", "Cyrillic", "Armenian", "Hebrew", "Arabic", "Syriac",
    "Thaana", "NKo", "Devanagari", "Bengali", "Gurmukhi", "Gujarati", "Oriya",
    "Tamil", "Telugu", "Kannada", "Malayalam", "Sinhala", "Thai", "Lao",
    "Tibetan", "Myanmar", "Georgian", "Hangul", "Ethiopic", "Cherokee", "Khmer",
    "Mongolian", "Hiragana", "Katakana", "CJK", "Vithkuqi", "Soyombo", "Marchen",
    "Kawi", "Nag Mundari", "Medefaidrin", "SignWriting", "Tangut", "Nushu",
    "Balinese", "Javanese", "Sundanese", "Batak", "Cham", "Lepcha", "Saurashtra",
    "Grantha", "Tirhuta", "Modi", "Ahom", "Chakma", "Newa", "Sharada", "Brahmi",
    "Kaithi", "Samaritan", "Old Turkic", "Old Hungarian", "Osage", "Coptic",
    "Glagolitic", "Runic", "Ogham", "Tifinagh", "Bamum", "Vai",
]


def base_letters():
    """script -> a plain letter from that script, taken from UnicodeData."""
    letters = []
    with open(UCD, encoding="utf-8") as fh:
        for line in fh:
            f = line.split(";")
            if len(f) > 1 and f[2] in ("Lu", "Ll", "Lo"):
                letters.append((int(f[0], 16), f[1].upper()))
    bases = {}
    for script in BASE_SCRIPTS:
        prefix = script.upper() + " "
        cand = [(cp, nm) for cp, nm in letters if nm.startswith(prefix)]
        if not cand:
            continue

        prefer = ["SMALL LETTER A", "LETTER ALEF", "LETTER ALAPH",
                  "LETTER KA", "LETTER KAF", "SYLLABLE KA", "SYLLABLE GA",
                  "IDEOGRAPH-4E00", "CAPITAL LETTER A"]

        exact = (script.upper() + " SMALL LETTER A",
                 script.upper() + " LETTER ALEF",
                 script.upper() + " LETTER KA")

        def score(item):
            nm, cp = item[1], item[0]
            if nm in exact:
                return -2
            if script == "CJK" and cp == 0x4E00:
                return -2
            for rank, token in enumerate(prefer):
                if token in nm:
                    return rank
            return len(prefer)

        cand.sort(key=lambda x: (score(x), x[0]))
        bases[script] = chr(cand[0][0])
    # UnicodeData lists CJK unified ideographs as range markers, so the plain
    # ideograph never appears as a candidate; use the conventional one.
    bases["CJK"] = "\u4E00"
    return bases



def block_bases(block_names):
    """block -> a plain letter from that exact block.

    A mark in a script-specific block generally attaches only to a base from
    that same block; a mark in "Combining Diacritical Marks" is universal and
    gets no base here. Ranges come from Blocks.txt so the letter is guaranteed
    to live in the block, not merely in a similarly named script.
    """
    ranges = []
    with open(BLOCKS_TXT, encoding="utf-8") as fh:
        for line in fh:
            line = line.split("#")[0].strip()
            if not line or ".." not in line:
                continue
            rng, name = line.split(";")
            lo, hi = rng.strip().split("..")
            ranges.append((int(lo, 16), int(hi, 16), name.strip()))

    letters = []
    with open(UCD, encoding="utf-8") as fh:
        for line in fh:
            f = line.split(";")
            if len(f) > 1 and f[2] in ("Lu", "Ll", "Lo"):
                letters.append((int(f[0], 16), f[1].upper()))

    out = {}
    for block in sorted(block_names):
        rng = next(((lo, hi) for lo, hi, nm in ranges if nm == block), None)
        if not rng:
            continue
        lo, hi = rng
        cand = [(cp, nm) for cp, nm in letters if lo <= cp <= hi]
        if not cand:
            continue
        u = block.upper()

        def score(item):
            cp, nm = item
            if nm in (u + " LETTER A", u + " SMALL LETTER A"): return -3
            if nm in (u + " LETTER KA", u + " LETTER ALEF", u + " LETTER ALAPH"): return -2
            if "LETTER KA" in nm: return 0
            if "LETTER ALEF" in nm or "LETTER ALAPH" in nm: return 1
            if "SMALL LETTER A" in nm: return 2
            return 9

        cand.sort(key=lambda x: (score(x), x[0]))
        out[block] = chr(cand[0][0])
    return out

# Letter ranges per script. Used to answer a different question from the mark
# coverage: which families actually carry the *base* letters of a script, so a
# Devanagari base can be drawn by a Devanagari face instead of a pan-Unicode
# coverer that happens to contain the codepoint.
SCRIPT_RANGES = [
    ("Latin", [(0x41, 0x5A), (0x61, 0x7A), (0xC0, 0x24F), (0x1E00, 0x1EFF)]),
    ("Greek", [(0x370, 0x3FF), (0x1F00, 0x1FFF)]),
    ("Cyrillic", [(0x400, 0x52F)]),
    ("Armenian", [(0x530, 0x58F)]),
    ("Hebrew", [(0x590, 0x5FF)]),
    ("Arabic", [(0x600, 0x6FF), (0x750, 0x77F), (0x8A0, 0x8FF)]),
    ("Syriac", [(0x700, 0x74F)]),
    ("Thaana", [(0x780, 0x7BF)]),
    ("NKo", [(0x7C0, 0x7FF)]),
    ("Devanagari", [(0x900, 0x97F)]),
    ("Bengali", [(0x980, 0x9FF)]),
    ("Gurmukhi", [(0xA00, 0xA7F)]),
    ("Gujarati", [(0xA80, 0xAFF)]),
    ("Oriya", [(0xB00, 0xB7F)]),
    ("Tamil", [(0xB80, 0xBFF)]),
    ("Telugu", [(0xC00, 0xC7F)]),
    ("Kannada", [(0xC80, 0xCFF)]),
    ("Malayalam", [(0xD00, 0xD7F)]),
    ("Sinhala", [(0xD80, 0xDFF)]),
    ("Thai", [(0xE00, 0xE7F)]),
    ("Lao", [(0xE80, 0xEFF)]),
    ("Tibetan", [(0xF00, 0xFFF)]),
    ("Myanmar", [(0x1000, 0x109F)]),
    ("Georgian", [(0x10A0, 0x10FF)]),
    ("Hangul", [(0x1100, 0x11FF), (0x3130, 0x318F), (0xAC00, 0xD7AF)]),
    ("Ethiopic", [(0x1200, 0x137F)]),
    ("Cherokee", [(0x13A0, 0x13FF)]),
    ("Khmer", [(0x1780, 0x17FF)]),
    ("Mongolian", [(0x1800, 0x18AF)]),
    ("Hiragana", [(0x3040, 0x309F)]),
    ("Katakana", [(0x30A0, 0x30FF)]),
    ("CJK", [(0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF)]),
]


def script_of(cp):
    for name, rs in SCRIPT_RANGES:
        for lo, hi in rs:
            if lo <= cp <= hi:
                return name
    return None


def script_profile(cmap):
    """How many letters of each script this face carries."""
    counts = {}
    for cp in cmap:
        s = script_of(cp)
        if s:
            counts[s] = counts.get(s, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: -kv[1])[:10])


def names(font):
    """(family, full name, postscript name) from the name table."""
    fam = full = ps = None
    try:
        recs = font["name"].names
    except Exception:
        return fam, full, ps

    def pick(nid, lang=0x409):
        for rec in recs:
            if rec.nameID == nid and rec.platformID == 3 and rec.langID == lang:
                try:
                    return rec.toUnicode()
                except Exception:
                    pass
        return None

    fam = pick(16) or pick(1)
    full = pick(4) or fam
    ps = pick(6)
    if not fam:
        for rec in recs:
            if rec.nameID == 1:
                try:
                    fam = rec.toUnicode()
                    break
                except Exception:
                    pass
    return fam, full, ps


def outline_sig(font, gs, gname):
    """(contours, bbox) signature, or None when the glyph has no ink."""
    try:
        if "glyf" in font:
            gl = font["glyf"][gname]
            n = gl.numberOfContours
            if n == 0:
                return None
            gl.recalcBounds(font["glyf"])
            if gl.xMin is None:
                return None
            return (n, (gl.xMin, gl.yMin, gl.xMax, gl.yMax))
        pen = BoundsPen(gs)
        gs[gname].draw(pen)
        return (1, pen.bounds) if pen.bounds else None
    except Exception:
        return None


def load_faces(cps):
    faces = []
    seen = set()
    for d in FONT_DIRS:
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.lower().endswith((".ttf", ".otf", ".ttc")):
                continue
            if any(s in fn for s in SKIP):
                continue
            path = os.path.join(d, fn)
            if path in seen:
                continue
            seen.add(path)
            try:
                if fn.lower().endswith(".ttc"):
                    items = list(enumerate(TTCollection(path, lazy=True).fonts))
                else:
                    items = [(0, TTFont(path, lazy=True))]
            except Exception:
                continue
            for idx, font in items:
                try:
                    cmap = font.getBestCmap() or {}
                    hits = {cp: g for cp, g in cmap.items() if cp in cps}
                    if not hits:
                        continue
                    if len(set(hits.values())) / len(hits) < 0.6:
                        continue  # placeholder face: one glyph for everything
                    fam, full, ps = names(font)
                    if not fam:
                        continue
                    faces.append({
                        "scripts": script_profile(cmap),
                        "font": font,
                        "path": path,
                        "index": idx,
                        "file": fn,
                        "family": fam,
                        "full": full,
                        "ps": ps,
                        "cmap": hits,
                        "upm": font["head"].unitsPerEm,
                        "glyphset": font.getGlyphSet(),
                        "bitmap": (
                            any(s in fn for s in BITMAP_HINT)
                            or any(t in font for t in ("EBDT", "CBDT", "sbix"))
                        ),
                    })
                except Exception:
                    pass
    return faces


def rank(family, src_family, bitmap):
    base = family
    if src_family and base == src_family:
        return 0
    for i, t in enumerate(TIER1):
        if base.startswith(t) or t.startswith(base):
            return 1 + i
    if base.startswith("Noto"):
        return 10
    for i, t in enumerate(TIER2):
        if t.lower() in base.lower() or base.lower() in t.lower():
            return 20 + i
    if bitmap:
        return 90
    return 40


def main():
    t0 = time.time()
    doc = json.load(open(DATA, encoding="utf-8"))
    marks = {**doc["overlay"], **doc["spacing"]}
    cps = {int(k, 16) for k in marks}
    src_family = {int(k, 16): (v.get("family") or "") for k, v in marks.items()}
    # A mark with no ink in the dataset is invisible by design (Default_Ignorable
    # or a deliberately blank virama). A font may still map it to a glyph, but a
    # shaper drops it, so claiming coverage would be a lie.
    invisible = {int(k, 16) for k, v in marks.items() if v.get("path") is None}
    print(f"[data] {len(invisible)} invisible by definition")
    print(f"[data] {len(cps)} mark codepoints")

    faces = load_faces(cps)
    print(f"[font] {len(faces)} faces carry at least one mark")

    # family -> {cp: (rank, face)}
    by_family = defaultdict(dict)
    for f in faces:
        notdef = outline_sig(f["font"], f["glyphset"], ".notdef")
        for cp, gname in f["cmap"].items():
            if gname in BAD_GLYPHS:
                continue
            sig = outline_sig(f["font"], f["glyphset"], gname)
            if sig is None:
                continue
            if notdef and sig == notdef:
                continue                      # tofu box copied from .notdef
            r = rank(f["family"], src_family.get(cp), f["bitmap"])
            prev = by_family[f["family"]].get(cp)
            if prev is None or r < prev[0]:
                by_family[f["family"]][cp] = (r, f)

    # stable, useful order for the font list itself
    fam_rank = {}
    for fam, cov in by_family.items():
        best = min(v[0] for v in cov.values())
        anybitmap = any(v[1]["bitmap"] for v in cov.values())
        fam_rank[fam] = (best, -len(cov), fam.lower())

    families = sorted(by_family, key=lambda f: fam_rank[f])
    fidx = {fam: i for i, fam in enumerate(families)}

    fonts = []
    for fam in families:
        sample = next(iter(by_family[fam].values()))[1]
        fonts.append({
            "i": fidx[fam],
            "family": fam,
            "full": sample["full"],
            "ps": sample["ps"],
            "file": sample["file"],
            "sys": sample["path"].startswith("/System"),
            "scripts": sample["scripts"],
            "bitmap": any(v[1]["bitmap"] for v in by_family[fam].values()),
            "marks": len(by_family[fam]),
        })

    # per-mark ordered list, capped
    CAP = 8
    cover = {}
    for cp in sorted(cps):
        if cp in invisible:
            continue
        cand = [(v[0], fidx[fam]) for fam, cov in by_family.items()
                if (v := cov.get(cp))]
        cand.sort()
        if cand:
            cover[f"{cp:04X}"] = [i for _, i in cand[:CAP]]

    multi = sum(1 for v in cover.values() if len(v) > 1)
    nowhere = len(cps) - len(invisible) - len(cover)
    stats = {
        "marks": len(cps),
        "covered": len(cover),
        "no_font": nowhere,
        "invisible": len(invisible),
        "multi_font": multi,
        "families": len(fonts),
        "faces_scanned": len(faces),
        "avg_fonts_per_mark": round(sum(len(v) for v in cover.values()) / max(1, len(cover)), 2),
    }

    bases = base_letters()
    bbases = block_bases(set(doc["by_block"]))
    out = {"meta": stats, "fonts": fonts, "cover": cover,
           "script_bases": bases, "block_bases": bbases}
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))

    # ---- CSS aliases -----------------------------------------------------
    lines = ["/* generated by build_fonts.py — do not edit */"]
    for f in fonts:
        locs = []
        for n in (f["ps"], f["full"], f["family"]):
            if not n:
                continue
            q = n.replace('"', '\\"')
            if f'local("{q}")' not in locs:
                locs.append(f'local("{q}")')
        lines.append(
            f'@font-face{{font-family:"CMF{f["i"]}";src:{",".join(locs)};'
            f'font-display:swap}}'
        )
    with open(OUT_CSS, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    print(f"[out] {OUT_JSON} ({os.path.getsize(OUT_JSON)/1e3:.0f} KB)")
    print(f"[out] {OUT_CSS} ({os.path.getsize(OUT_CSS)/1e3:.0f} KB)")
    print(f"[stats] {stats}")
    print(f"[bases] {len(bases)} script preview letters")
    print(f"[bases] {len(bbases)} of {len(doc['by_block'])} blocks have a same-block base")
    print(f"[time] {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
