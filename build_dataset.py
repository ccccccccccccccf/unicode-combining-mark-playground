#!/usr/bin/env python3
"""
build_dataset.py — generate a complete geometric dataset of every Unicode
combining mark (general category Mn, plus Mc / Me for the spacing split).

Pipeline
--------
1. Parse the official UCD (Blocks.txt + UnicodeData.txt, v15.1.0).
2. For every codepoint with category Mn/Mc/Me pick the best font on this
   machine that carries a *real* glyph (placeholder faces such as LastResort,
   and full-advance "box" glyphs for nonspacing marks, are rejected).
3. Convert the outline to vector path commands on a universal N x N canvas
   (N = 1000 = 1 em), y-axis UP, origin at the glyph's pen position.
4. Shape `U+25CC + mark` with HarfBuzz to read the real GPOS attachment
   displacement, so `gpos` / `anchor` describe what actually happens when the
   mark is applied to a base character.
5. Classify each mark as `overlay` (consumes no horizontal room) or `spacing`
   (consumes room) and record the cell it occupies.
6. Emit data/combining_marks.json.

Run:  python3 build_dataset.py
"""

from __future__ import annotations

import bisect
import json
import os
import re
import time
from collections import Counter, defaultdict

import svgpath
import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTCollection, TTFont

# --------------------------------------------------------------------------
# Universal canvas
# --------------------------------------------------------------------------
N = 1000
"""Universal canvas size, in canvas units.

Every glyph is normalised to N x N units per em regardless of the source
font's unitsPerEm (64, 1000, 1024, 2048 ...).  The canvas is anchored at the
glyph's pen position: x grows right, y grows UP, (0, 0) is the baseline.
Ink may legitimately fall outside [0, N] - marks hanging below the baseline
do exactly that - which is why `offset` is recorded explicitly.
"""

HERE = os.path.dirname(os.path.abspath(__file__))
UCD = os.path.join(HERE, "ucd")
OUT = os.path.join(HERE, "data", "combining_marks.json")

# Fonts that count as "a preset normal font" for the `displayable` tag.
NORMAL_FONTS = [
    ("Helvetica", "/System/Library/Fonts/Helvetica.ttc", 0),
    ("Arial", "/System/Library/Fonts/Supplemental/Arial.ttf", 0),
    ("Times New Roman", "/System/Library/Fonts/Supplemental/Times New Roman.ttf", 0),
    ("Arial Unicode MS", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf", 0),
    ("Apple Symbols", "/System/Library/Fonts/Apple Symbols.ttf", 0),
]

# Font tiers. Within a tier, earlier = preferred. Script-specific Noto faces
# sit above the pan-Unicode coverers so Arabic/Tibetan/etc. marks come from a
# face designed for that script rather than from a CJK super-coverer.
TIER1 = [
    "GentiumPlus-Regular.ttf",
    "GentiumBookPlus-Regular.ttf",
    "CODE2000.TTF",
    "Arial Unicode.ttf",
    "Symbola.ttf",
]
TIER2 = [
    "PlangothicP2-Regular.ttf",
    "PlangothicP1-Regular.ttf",
    "Sun-ExtA.ttf",
    "Jigmo3.ttf",
    "FusedFont.ttf",
    "HanaMinA.ttf",
    "HanaMinB.ttf",
    "BabelStoneHan.ttf",
]

BITMAP_NAMES = ("unifont", "Unifont", "uf0f00", "GnuUnifont")

SKIP_FONTS = ("LastResort",)

FONT_DIRS = [
    "/System/Library/Fonts",
    "/System/Library/Fonts/Supplemental",
    "/Library/Fonts",
    os.path.expanduser("~/Library/Fonts"),
]

BASES = ("\u25CC", "a", "o")  # reference bases, in order of preference
DEGENERATE = re.compile(r"M-?\d+ -?\d+Z")


# --------------------------------------------------------------------------
# UCD
# --------------------------------------------------------------------------
def parse_blocks():
    blocks = []
    with open(os.path.join(UCD, "Blocks.txt"), encoding="utf-8") as fh:
        for line in fh:
            line = line.split("#")[0].strip()
            if not line:
                continue
            rng, name = line.split(";")
            lo, hi = rng.strip().split("..")
            blocks.append((int(lo, 16), int(hi, 16), name.strip()))
    blocks.sort()
    return blocks


def make_block_lookup(blocks):
    starts = [b[0] for b in blocks]

    def lookup(cp):
        i = bisect.bisect_right(starts, cp) - 1
        if i >= 0:
            lo, hi, name = blocks[i]
            if lo <= cp <= hi:
                return name
        return "No_Block"

    return lookup


def parse_default_ignorable():
    """Code points that never have a visible glyph (Default_Ignorable)."""
    out = set()
    path = os.path.join(UCD, "DerivedCoreProperties.txt")
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.split("#")[0].strip()
            if not line or "Default_Ignorable_Code_Point" not in line:
                continue
            rng = line.split(";")[0].strip()
            if ".." in rng:
                lo, hi = rng.split("..")
                out.update(range(int(lo, 16), int(hi, 16) + 1))
            else:
                out.add(int(rng, 16))
    return out


def parse_unicodedata():
    marks = {}
    with open(os.path.join(UCD, "UnicodeData.txt"), encoding="utf-8") as fh:
        for line in fh:
            f = line.rstrip("\n").split(";")
            if len(f) >= 15 and f[2] in ("Mn", "Mc", "Me"):
                marks[int(f[0], 16)] = (f[1], f[2], int(f[3]))
    return marks


# --------------------------------------------------------------------------
# Fonts
# --------------------------------------------------------------------------
def font_family(font):
    """Real CSS family name, preferring the typographic family (nameID 16)."""
    try:
        names = font["name"].names
    except Exception:
        return None
    for nid in (16, 1):
        for rec in names:
            if rec.nameID == nid and rec.platformID == 3 and rec.langID == 0x409:
                try:
                    return rec.toUnicode()
                except Exception:
                    pass
    for rec in names:
        if rec.nameID == 1:
            try:
                return rec.toUnicode()
            except Exception:
                pass
    return None


class FontPool:
    def __init__(self, marks):
        self.marks = marks
        self.faces = {}
        self._discover()

    @staticmethod
    def _rank(path, bitmap=False):
        base = os.path.basename(path)
        if base in TIER1:
            return TIER1.index(base)
        if base.startswith("Noto"):
            return 10                     # script-specific, generally best fit
        if base in TIER2:
            return 20 + TIER2.index(base)
        if bitmap:
            return 90                     # last resort: pixel-derived outlines
        return 40

    def _discover(self):
        seen = set()
        for d in FONT_DIRS:
            if not os.path.isdir(d):
                continue
            for fn in sorted(os.listdir(d)):
                if not fn.lower().endswith((".ttf", ".otf", ".ttc")):
                    continue
                if any(s in fn for s in SKIP_FONTS):
                    continue
                path = os.path.join(d, fn)
                if path in seen:
                    continue
                seen.add(path)
                try:
                    if fn.lower().endswith(".ttc"):
                        coll = TTCollection(path, lazy=True)
                        items = list(enumerate(coll.fonts))
                    else:
                        items = [(0, TTFont(path, lazy=True))]
                except Exception:
                    continue
                for idx, font in items:
                    key = f"{path}#{idx}" if idx else path
                    try:
                        cmap = font.getBestCmap() or {}
                        hits = {cp: g for cp, g in cmap.items() if cp in self.marks}
                        if not hits:
                            font.close()
                            continue
                        if len(set(hits.values())) / len(hits) < 0.85:
                            font.close()  # placeholder face
                            continue
                        bitmap = (
                            any(s in os.path.basename(path) for s in BITMAP_NAMES)
                            or any(t in font for t in ("EBDT", "CBDT", "sbix"))
                        )
                        self.faces[key] = {
                            "font": font,
                            "cmap": hits,
                            "upm": font["head"].unitsPerEm,
                            "hmtx": font["hmtx"],
                            "glyphset": font.getGlyphSet(),
                            "rank": self._rank(path, bitmap),
                            "name": os.path.basename(path).rsplit(".", 1)[0],
                            "family": font_family(font),
                            "path": path,
                            "index": idx,
                        }
                    except Exception:
                        pass

    def candidates(self, cp):
        out = []
        for key, face in self.faces.items():
            gn = face["cmap"].get(cp)
            if not gn or gn in (".notdef", "glyph00000"):
                continue
            try:
                adv = face["hmtx"][gn][0]
            except Exception:
                adv = 0
            out.append((face["rank"], key, gn, adv))
        out.sort()
        return out

    def close(self):
        for f in self.faces.values():
            try:
                f["font"].close()
            except Exception:
                pass


class Shaper:
    """Cached HarfBuzz fonts, used to read real GPOS mark attachment."""

    def __init__(self):
        self.cache = {}

    def get(self, path, index=0):
        key = (path, index)
        if key not in self.cache:
            try:
                blob = hb.Blob.from_file_path(path)
                face = hb.Face(blob, index)
                self.cache[key] = hb.Font(face)
            except Exception:
                self.cache[key] = None
        return self.cache[key]

    def self_stack(self, path, index, cp):
        """Shape base + mark + mark and report where the 2nd copy lands.

        Stackability is NOT an intrinsic property of a mark: it depends on the
        font's mark-to-mark attachment and the shaper. What we can do is
        *measure* it for the source font. Returns (dx, dy) in font units, or
        None when the sequence could not be shaped.
        """
        font = self.get(path, index)
        if font is None:
            return None
        for base in BASES:
            buf = hb.Buffer()
            buf.add_str(base + chr(cp) * 2)
            buf.guess_segment_properties()
            try:
                hb.shape(font, buf)
            except Exception:
                continue
            infos, poss = buf.glyph_infos, buf.glyph_positions
            if len(infos) != 3:
                continue
            if any(i.codepoint == 0 for i in infos):
                continue
            p1, p2 = poss[1], poss[2]
            # pen advances by p1's advance before the 2nd copy is placed
            dx = p1.x_advance + p2.x_offset - p1.x_offset
            dy = p1.y_advance + p2.y_offset - p1.y_offset
            return (dx, dy)
        return None

    def attach(self, path, index, cp):
        """Return (base_advance, x_offset, y_offset, mark_advance) in font units."""
        font = self.get(path, index)
        if font is None:
            return None
        for base in BASES:
            buf = hb.Buffer()
            buf.add_str(base + chr(cp))
            buf.guess_segment_properties()
            try:
                hb.shape(font, buf)
            except Exception:
                continue
            infos = buf.glyph_infos
            poss = buf.glyph_positions
            if len(infos) != 2 or infos[0].codepoint == 0:
                continue
            if infos[1].codepoint == 0:
                continue
            return (
                poss[0].x_advance,
                poss[1].x_offset,
                poss[1].y_offset,
                poss[1].x_advance,
            )
        return None


def num(v):
    return str(int(round(v)))


def extract(face, glyphname, want_nonspacing):
    """Return (path, bbox, advance, quality) for one glyph."""
    gs = face["glyphset"]
    scale = N / face["upm"]
    try:
        glyph = gs[glyphname]
    except Exception:
        return None

    spen = SVGPathPen(gs, ntos=num)
    try:
        glyph.draw(TransformPen(spen, (scale, 0, 0, scale, 0, 0)))
        path = spen.getCommands()
    except Exception:
        return None

    if path:
        path = DEGENERATE.sub("", path) or None

    # bounds are derived from the cleaned path, so the two can never disagree
    bbox = svgpath.bounds(path) if path else None
    if bbox is None:
        path = None  # no ink at all (empty or degenerate contours)

    adv = face["hmtx"][glyphname][0] * scale

    # NOTE: no "full-em box" heuristic here. Legitimate overlay marks do fill
    # the em square (Egyptian hieroglyph modifiers, SignWriting fill modifiers),
    # so placeholder detection is done via Default_Ignorable_Code_Point instead.

    quality = 0
    if want_nonspacing:
        # A mark should not consume a full em. Small nonzero advances are
        # normal in real text faces; only full-width glyphs are penalised.
        if adv <= 0.15 * N:
            quality += 100
        elif adv >= 0.6 * N:
            quality -= 150
    else:
        if adv > 0.02 * N:
            quality += 100
    return path, bbox, adv, quality


# --------------------------------------------------------------------------
# Build
# --------------------------------------------------------------------------
def build():
    t0 = time.time()
    blocks = parse_blocks()
    blk = make_block_lookup(blocks)
    marks = parse_unicodedata()
    ignorable = parse_default_ignorable()
    print(f"[ucd] {len(marks)} mark codepoints (Mn/Mc/Me), UCD 15.1.0")
    print(f"[ucd] {len([c for c in marks if c in ignorable])} are Default_Ignorable (no glyph by definition)")

    pool = FontPool(marks)
    shaper = Shaper()
    print(f"[font] {len(pool.faces)} usable faces")

    nf_maps = []
    for label, path, idx in NORMAL_FONTS:
        try:
            if path.lower().endswith(".ttc"):
                f = TTCollection(path, lazy=True).fonts[idx]
            else:
                f = TTFont(path, lazy=True)
            nf_maps.append((label, f.getBestCmap() or {}))
        except Exception:
            print(f"[warn] normal font unavailable: {label}")

    overlay, spacing = {}, {}
    by_block = defaultdict(lambda: {"overlay": [], "spacing": []})
    invisible, gpos_fail = [], 0

    for cp in sorted(marks):
        name, cat, ccc = marks[cp]
        block = blk(cp)
        key = f"{cp:04X}"
        want_nonspacing = cat in ("Mn", "Me")

        best = None
        tried = 0
        cands = pool.candidates(cp) if cp not in ignorable else []
        for rank, fkey, gn, _raw in cands:
            face = pool.faces[fkey]
            res = extract(face, gn, want_nonspacing)
            if res is None:
                continue
            path, bbox, adv, quality = res
            # font tier dominates: a proper outline face always beats a
            # bitmap-derived one, whatever the metrics say
            score = quality - rank * 20
            if best is None or score > best[0]:
                best = (score, path, bbox, adv, fkey, gn)
            tried += 1
            if tried >= 5:
                break

        path = bbox = src = family = None
        bitmap_src = False
        self_stack = None
        gpos = [0, 0]
        anchor = None
        hb_adv = 0.0
        base_adv_c = 0

        if best:
            _, path, bbox, adv, fkey, gn = best
            face = pool.faces[fkey]
            scale = N / face["upm"]
            att = shaper.attach(face["path"], face["index"], cp)
            if att is None:
                gpos_fail += 1
            else:
                base_adv, xo, yo, madv = att
                gpos = [int(round(xo * scale)), int(round(yo * scale))]
                hb_adv = madv * scale
                base_adv_c = int(round(base_adv * scale))
            st = shaper.self_stack(face["path"], face["index"], cp)
            if st is not None:
                dx, dy = int(round(st[0] * scale)), int(round(st[1] * scale))
                self_stack = {
                    "mode": "overlap" if dx == 0 and dy == 0 else "offset",
                    "delta": [dx, dy],
                }
            if path is not None:
                src = face["name"]
                family = face["family"]
                bitmap_src = face["rank"] >= 90
        if path is None or bbox is None:
            path = None

        # ---- classify -------------------------------------------------
        if want_nonspacing:
            kind = "overlay"
            advance = 0
        else:
            kind = "spacing"
            advance = int(round(hb_adv if hb_adv else (adv if best else 0)))

        if path is None:
            invisible.append(key)
            offset = [0, 0]
            box = None
            cell = [advance, 0]
            band = "none"
        else:
            x0, y0, x1, y1 = bbox
            offset = [int(round(x0)), int(round(y0))]
            box = [int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1))]
            cell = [advance, int(round(y1 - y0))]
            anchor = [offset[0] + gpos[0], offset[1] + gpos[1]]
            if want_nonspacing and att:
                anchor[0] += int(round(base_adv * scale))
            # vertical band: where the mark sits relative to the baseline
            if cat == "Me":
                band = "enclosing"
            elif y0 >= 0:
                band = "above"
            elif y1 <= 0:
                band = "below"
            else:
                band = "through"

        nf = 0
        for i, (_label, cmap) in enumerate(nf_maps):
            g = cmap.get(cp)
            if g and g not in (".notdef", "glyph00000"):
                nf |= 1 << i

        entry = {
            "cp": cp,
            "ch": chr(cp),
            "name": name,
            "cat": cat,
            "ccc": ccc,
            "block": block,
            "type": kind,
            "band": band,
            "displayable": nf != 0,
            "nf": nf,
            "advance": advance,
            "offset": offset,
            "cell": cell,
            "bbox": box,
            "gpos": gpos,
            "anchor": anchor,
            "base_advance": base_adv_c,
            "self_stack": self_stack,
            "path": path,
            "src": src,
            "family": family,
            "bitmap": bitmap_src,
        }
        if kind == "spacing" and advance == 0:
            entry["flags"] = ["advance_zero"]

        if kind == "overlay":
            overlay[key] = entry
            by_block[block]["overlay"].append(key)
        else:
            spacing[key] = entry
            by_block[block]["spacing"].append(key)

    stats = {
        "total": len(marks),
        "overlay": len(overlay),
        "spacing": len(spacing),
        "with_vector": len(marks) - len(invisible),
        "without_vector": len(invisible),
        "by_category": dict(Counter(m[1] for m in marks.values())),
        "blocks": len(by_block),
        "displayable": sum(
            1
            for e in list(overlay.values()) + list(spacing.values())
            if e["displayable"]
        ),
        "gpos_measured": len(marks) - gpos_fail,
    }

    doc = {
        "meta": {
            "unicode_version": "15.1.0",
            "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "canvas": {
                "n": N,
                "unit": "1/%d em" % N,
                "origin": "glyph pen position, on the baseline",
                "x_axis": "right",
                "y_axis": "up",
                "note": (
                    "Outlines are normalised to one em square of N x N canvas "
                    "units. Ink may extend outside [0, N]; read `offset` for "
                    "the ink origin."
                ),
            },
            "fields": {
                "type": "overlay = nonspacing (Mn/Me, advance 0); spacing = Mc",
                "band": "above / below / through / enclosing / none - vertical band",
                "advance": "horizontal room consumed, canvas units (0 = overlay)",
                "offset": "[dx, dy] ink origin in glyph space (= bbox[0:2])",
                "cell": "[i, j] = (advance, ink height) the box the mark occupies",
                "bbox": "[x0, y0, x1, y1] ink box in glyph space",
                "gpos": "[dx, dy] HarfBuzz GPOS displacement when attached to a base",
                "anchor": (
                    "[x, y] ink origin once attached over the reference base; "
                    "informational only, real placement is base-dependent"
                ),
                "path": "SVG path commands, glyph space, y-up, integers",
                "base_advance": "advance of the reference base, canvas units",
                "nf": "bitmask over displayable_fonts",
                "flags": "e.g. advance_zero = Mc mark whose font advances nothing",
            },
            "displayable_fonts": [label for label, _ in nf_maps],
            "reference_base": "U+25CC DOTTED CIRCLE (falls back to 'a', then 'o')",
            "stats": stats,
        },
        "overlay": overlay,
        "spacing": spacing,
        "by_block": {
            b: {
                "range": next(
                    (f"{lo:04X}..{hi:04X}" for lo, hi, nm in blocks if nm == b), ""
                ),
                **v,
            }
            for b, v in sorted(
                by_block.items(),
                key=lambda kv: min(
                    int(k, 16) for k in kv[1]["overlay"] + kv[1]["spacing"]
                ),
            )
        },
    }

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, separators=(",", ":"))

    print(f"[out] {OUT} ({os.path.getsize(OUT) / 1e6:.2f} MB)")
    print(f"[stats] {stats}")
    if invisible:
        print(f"[info] no ink ({len(invisible)}): {invisible[:12]}")
    pool.close()
    print(f"[time] {time.time() - t0:.1f}s")
    return doc


if __name__ == "__main__":
    build()
