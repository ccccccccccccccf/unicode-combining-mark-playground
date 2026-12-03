# Unicode combining marks — geometry dataset

Every combining mark in Unicode 15.1 (general category **Mn**, plus **Mc** and
**Me** so the spacing split is complete) as a Python dict, with a real vector
outline, an advance width, and an offset — measured from actual fonts on this
machine, not estimated.

```
2450 marks  ·  119 blocks  ·  2185 with vector outlines  ·  1998 overlay + 452 spacing
82 source fonts  ·  only 4 marks fall back to a pixel font  ·  265 invisible by definition
```

## Files

The repository root holds **only what is served**. Everything needed to build
lives in `src/`.

**Served** (built artefacts, do not edit — they are overwritten):

| file | what it is |
|---|---|
| `index.html` | the atlas — entry page |
| `stage.html` | the four-sided stage: attach marks to one letter, live text |
| `painter.html` | draws a sketch out of marks |
| `sitemap.xml` | GitHub Pages sitemap |

**Source** (edit these):

| file | what it is |
|---|---|
| `src/templates/viewer_template.html` | → `index.html` |
| `src/templates/stage_template.html` | → `stage.html` |
| `src/templates/painter_template.html` | → `painter.html` |
| `src/build_viewer.py` | inlines data + coverage + CSS into all three pages |
| `src/data/combining_marks.json` | the dataset (1.9 MB, the deliverable) |
| `src/data/font_coverage.json` | which installed families can draw each mark |
| `src/data/font_faces.css` | `@font-face` aliases (`local()` only) for those families |
| `src/data/block_fonts.json` | Unicode block → embedded face from `FONTS.zip` |
| `src/data/block_faces.css` | embedded faces + one CSS class per block |
| `src/fonts/` | the 17 extracted block faces, for reference |
| `src/combining_marks.py` | importable API: lookup, flatten, transform, SVG, CLI |
| `src/svgpath.py` | shared SVG path parser (`M L H V Q C Z`, absolute + relative) |
| `src/build_dataset.py` | regenerates the JSON from UCD + local fonts |
| `src/build_fonts.py` | scans every installed face → coverage + CSS |
| `src/build_block_fonts.py` | embeds block-named faces from `FONTS.zip` |
| `src/verify.py` | rebuilds precomposed letters from the dataset and diffs them |
| `src/render_check.py` | contact sheet of rasterised vectors |
| `src/test/smoke.js` | headless checks: pages load, nav agrees, physics moves every side |
| `src/ucd/` | `Blocks.txt`, `UnicodeData.txt` (v15.1.0) |

`viewer.html` no longer exists — the atlas is `index.html`, and the build no
longer emits a second copy.

## The two types

```python
from combining_marks import OVERLAY, SPACING, get

OVERLAY  # type 1 — nonspacing (Mn / Me). advance == 0.
         # Paints on top of the previous character, consumes no horizontal room.
SPACING  # type 2 — spacing (Mc). advance > 0.
         # Consumes horizontal room; occupies cell (i, j) = (advance, ink height).
```

## Entry fields

```python
e = get("0300")   # accepts "0300", 0x0300, 768, or "\u0300"
```

| field | meaning |
|---|---|
| `cp`, `ch`, `name` | code point, the character, Unicode name |
| `cat`, `ccc` | general category (Mn/Mc/Me), canonical combining class |
| `block` | Unicode block name |
| `type` | `overlay` or `spacing` |
| `band` | `above` / `below` / `through` / `enclosing` / `none` |
| `advance` | horizontal room consumed, canvas units — **i** |
| `offset` | `[dx, dy]` ink origin in glyph space — **the offset value** |
| `cell` | `[i, j]` = (advance, ink height) — the box it occupies |
| `bbox` | `[x0, y0, x1, y1]` ink box in glyph space |
| `gpos` | `[dx, dy]` HarfBuzz GPOS displacement when attached to a base |
| `anchor` | `[x, y]` ink origin once attached over the reference base |
| `base_advance` | advance of that reference base, canvas units |
| `self_stack` | **measured** stacking of two copies: `{mode: offset\|overlap, delta: [dx,dy]}`, or `null` |
| `path` | SVG path commands (`M L Q C Z`), y-up, integers |
| `displayable` | true if a preset normal font carries a real glyph |
| `nf` | bitmask over `meta.displayable_fonts` |
| `src` | which font the outline came from |
| `family` | that font's real CSS family name, for rendering the preview |
| `bitmap` | true when only a pixel-derived face had the glyph (last resort) |
| `flags` | e.g. `advance_zero` for an Mc mark whose font advances nothing |

## The canvas

Universal **N = 1000** units per em for every glyph, regardless of the source
font's own `unitsPerEm` (64, 1000, 1024, 2048 …). x grows right, **y grows up**,
`(0, 0)` is the glyph's pen position on the baseline.

Ink may fall outside `[0, 1000]` — that is the point. A nonspacing mark is
drawn *back over* the preceding character, so its `bbox` is typically at
negative x. That is exactly what `offset` records.

## Usage

```python
from combining_marks import get, flatten, svg_d, area, attach

e = get("0300")
e["offset"]        # [-355, 511]  ink starts 355 units left of the pen, 511 above the baseline
e["cell"]          # [0, 216]     consumes no width, is 216 units tall
e["band"]          # "above"

flatten(e["path"]) # -> [[(x, y), ...], ...]  polygons, for hit-testing
area("0300")       # ink area in canvas units
svg_d("0300", x=100, y=200, scale=0.5)   # path data ready for SVG / Path2D

attach("a", "0308")   # "ä"
```

Drawing a mark over a base, the way a shaper does it:

```python
pen = base_advance
path = svg_d(mark, x=pen + gpos_x, y=baseline - gpos_y, flip_y=True)
```

## The viewer

`viewer.html` is standalone (data inlined, no server). Each card opens a detail
panel with:

- **vector** — the mark applied over a schematic 1 em base
- **`a` + mark** — rendered in the *source font* (`family`), i.e. the same face
  the outline was taken from, not a system fallback
- **editable text** — the real characters in an input you can select, retype,
  copy or paste elsewhere
- **stack / fuse demo** — slider 1–12 copies. It **defaults to the measured**
  mode; the two buttons are a simulation, not a setting. Tall stacks grow
  naturally instead of being clipped — the modal scrolls. Try
  `viewer.html#0300&n=12`.

Deep links: `viewer.html#0308`, `#0308&mode=fuse&n=8`.

## Every font on this machine

The dataset records one source font per mark — the face the outline came from.
That is not the set of faces a *browser* can use, and a browser will not look for
a font merely because it is installed. `build_fonts.py` closes that gap:

- scans all 713 faces in the system and user font directories;
- keeps a glyph only if the cmap points at real outline — not `.notdef`, not a
  placeholder box copied from `.notdef`, not one glyph shared by every code point;
- groups by CSS family: **312 families** cover **2185 of 2185** marks that have
  ink (the other 265 are invisible by definition, so no font is claimed for them);
- **1937 marks** are drawable by more than one family, 4.13 on average.

`data/font_faces.css` then declares each family as `CMF<n>` through `local()`
with its PostScript name, full name and family name, so the page can name a font
the browser would otherwise never pick. The viewer renders `a + mark` with the
whole chain, reports how many local fonts can draw the mark, and lets you force
any one of them from a dropdown.

Two findings worth keeping:

- **A combining mark takes its base's colour.** They are one composed glyph, so
  a mark can never be coloured independently by wrapping it in a `<span>` — the
  span boundary does not split the cluster. Anything that needs a differently
  coloured mark has to blend a second copy of the whole string instead.
- **`◌` + mark renders as black bars in Chrome.** Use a real letter as the
  reference base.

## Block fonts embedded from `FONTS.zip`

Some marks need a face that has no business being *installed* — a notation font
for one small block. `build_block_fonts.py` takes only faces whose name plainly
names a Unicode block and whose block actually contains marks in the dataset:
**17 faces, 1.45 MB**, including Mezenets Unicode for *Znamenny Musical
Notation*, Noto Serif Old Uyghur, Noto Serif Dogra, Noto Sans Syriac, NKo,
Ethiopic, and a handful of others. The big pan-Unicode packs (HanaMin, Han NOM,
Sun-Ext, Plangothic, Unifont, CJK-H) are excluded — their names describe how
much they cover, not a script, and they are already on the machine.

They are embedded as `data:` URIs rather than external files: the preview panel
serves the HTML alone, so a relative `url(...)` would 404. Each block gets its
own CSS class (`.bf-znamenny-musical-notation`, `.bf-syriac`, …) and the viewer
prepends the block's `BF<n>` alias to the native preview, the editable input and
the stacked-text demo. The font dropdown offers the block face explicitly.

Two bugs found the hard way while wiring this:

- **Quote your family names.** A stack built with double quotes and injected
  into `style="..."` terminates the attribute; the element then has no
  font-family at all and falls back to Times. Single quotes work. This affected
  the viewer's native preview for the whole project's life until now.
- **`.textrow input{font-family:inherit}` outranks a plain block class.** The
  generator emits `input.bf-…` alongside `.bf-…` so the copyable box uses the
  embedded face too.

## The editable text and the "best base"

The copyable input now uses **the same font stack as the preview**, and it
follows the font dropdown — forcing Symbola in the detail panel makes the box
draw a real keycap around `a` instead of a barcode.

Some marks cannot attach to a Latin `a` at all: a Coptic accent or a Mandaic
vocalization next to `a` produces a dotted circle. Above the input there is a
second preview and a second copy box using a **base letter from that exact
Unicode block**, derived from `Blocks.txt` + `UnicodeData.txt`: `ࡗ` for
Mandaic, `Ⲕ` for Coptic, `ܐ` for Syriac, `ا` for Arabic. The rule is the one
the blocks themselves encode — marks in a "Combining Diacritical Marks" block
are universal and work on `a`; marks inside a script block normally need a
base from that same block.

Coverage: **1622** inked marks get a same-block base, **78** fall back to a
script-level letter, and **485** have no letter in their block (universal
diacritics and symbol blocks), where `a` is the right answer. The second row
appears only when the base differs from `a`.

The stack slider shows both samples **side by side**, so dragging `n` updates
`a + N marks` and `<same-block base> + N marks` at the same time.

Either copy box can be edited: type a different base (or any text) and the
native preview, the caption and both stack rows update live. The next mark you
open starts again from `a` and the block's base.

## Choose-box composer

The bar under the header turns the atlas into a small composition tool:

1. type any word into **attach to word**;
2. click **choose box** — the input becomes read-only and each grapheme becomes
   a selectable box; click the one you want to mark;
3. click any card in the grid — that mark is appended to the highlighted
   grapheme (the detail modal does not open while choosing);
4. **reverse** undoes the last attached mark, not the last character;
5. **copy** takes the composed text.

Each grapheme keeps its own mark stack, so `καλ` with a grave on `α` is stored
as three units and renders as `κὰλ`. The result uses the block-specific faces
where a mark has one. Click **edit box** to go back to typing.

All three pages have an **atlas / stage / painter** nav strip in the header
with the current page highlighted, so you can move between them directly.

Both pages explain themselves in the UI: the viewer has a one-line workflow
under the composer bar, and the stage has a **?** button with a full controls
card plus an expanded one-line hint at the bottom.

## The stage — `stage.html`

One base character, four sides, and a live grey ghost of the mark you are about
to attach. Move to a side of the letter, scroll the list, right-click to attach.
Repeat to stack. The result is real text in a real font, selectable and copyable.

**Left-drag anywhere on the stage moves the letter; double-click recentres it.**
The pan is clamped so the letter cannot be dragged out of view.

The list opens **on the side you are already on, just past the cursor**, so
moving outward walks straight into it with the letter never in between. The
letter decides which side; **the painted extent decides how far** — the list is
parked `pad + gap` beyond the *ghost's* ink, not the letter's box, so a tall
stack or a wide spacing mark can never end up under the panel. The highlighted
row is lined up with the cursor, so entering the list does not jump the
selection to whatever happens to be under the pointer. Crossing the letter keeps
the current side rather than rebuilding the list half way across.

**The wheel changes the mark without touching the list at all** — over the stage
it moves the highlight, over the list it scrolls as usual. It is damped to about
**one row per 46 px of scroll**, so a trackpad flick advances a few rows instead
of racing through the list; a discrete mouse notch still moves exactly one.

One limitation worth knowing: the ghost is blended with `multiply`, so it is
invisible where it lands exactly on ink that is already attached. That is the
honest answer — the mark really will land there — but it means an overlapping
stack previews as no change. The row preview in the list still shows the mark.

### Build mode

The mark list appears **only in build mode**, off by default. Toggle it with
the **build mode** button or press **B**. With it off, moving the cursor over
the letter does nothing — no panel jumping out — so the stage stays out of the
way while you play with the physics. With it on, hover a side to open the list,
scroll to choose, right-click to attach.

Build mode is independent of gravity, collision and rotation: you can add marks
while they are moving. After each attach (or a size/base change) the list is
re-parked beside the new ink extent, so it keeps clearing the stack as it grows
instead of staying where the old, smaller letter used to be. It stays on the
side your cursor chose and clamps at the viewport edge rather than flipping
across the letter. In multi mode the extent is measured from the actual drawn
boxes — using `#mdraw.getBBox()` used to include a spacing mark's hidden base
and the transient ghost, which inflated it and threw the list to the other side.

### Pile, and why only some marks can pile

Unicode splits combining marks into three general categories, and it decides
what can stack:

| cat | name | advance | what it does |
|---|---|---|---|
| **Mn** | nonspacing mark | 0 | sits on the base without moving the pen — **this is what piles** |
| **Me** | enclosing mark | 0 | surrounds the base, also zero width |
| **Mc** | spacing combining mark | > 0 | advances the pen, so it cannot share a spot |

The dataset records this as `type: overlay` (Mn/Me) versus `type: spacing`
(Mc), with `cat` holding the exact letter. In the stage, **auto-pile** is **on by default**: every Mn/Me mark goes to one
home, while spacing marks still advance because that is what makes them
spacing. The button toggles it off if you want the auto-stacked layout back.
Turn **collision** on with a pile and the overlapped marks shove each other
apart into a burst, then settle in the exploded arrangement.

The dotted circles you may see are **not** shaping artefacts or missing glyphs.
They are real `Me` marks — `U+20DD COMBINING ENCLOSING CIRCLE` is literally a
dotted circle, `U+20DE` a dashed square, `U+20E0` a slashed circle. The dataset
records them with `band: enclosing`.

### Spinning hammer

**hammer** adds an arm rotating around the letter, with a **spin** slider for
speed (negative reverses direction). Collision is computed against the entire
arm, not just its tip — a head-only test misses everything once the arm is long
enough to reach past the letter. The arm shoves marks radially and tangentially;
free rotation makes them swirl, and the elastic tethers pull them home after the
arm passes. It parks itself when switched off.

### Three things you can drag

- **a mark** — with any force on, stretch its tether and release to snap home
- **the base letter** — grab the `a` itself; the whole composition follows
- **the hammer grip** — the orange dot at the pivot moves the rotation centre
  independently of the arm's angle

There is **no range limit** on any of them. The old pan clamp (which kept the
letter within 70 px of the viewport edge) and the old 3 em tether clamp are
gone. Double-click still recentres.

### Physics playground

Three optional forces, off by default. They only move the *view* — the text
output never changes, because a mark's home is the position the compositor
chose and physics never writes back to it.

- **gravity** + **pull** — every mark falls, but each is on an elastic tether
  whose stiffness grows with distance (`k ∝ 1 + (d/L)²`). Displacement therefore
  **saturates** instead of running away: at pull 20/50/100 a 190 px base gives
  about 63/95/124 px. More pull stretches further; nothing can detach.
  The stiffness is **capped** below the explicit-Euler stability limit
  (`k·dt² < 4`), which is what makes an unlimited pull safe: the old unbounded
  `k ∝ d²` blew up to `NaN` on a 1400 px pull and locked the page in a loop
  that could never be "at rest". Velocity is capped too, so a long pull cannot
  tunnel through the stack.
- **collision** — marks separate instead of overlapping. Separation is
  positional only, and its direction comes from the **home** centres, not the
  live ones: with live centres a deep overlap pushes the pair straight through
  each other, after which they are stuck swapped and the tether can never win.
  A burst impulse fires once when contact *begins*, not every frame — otherwise
  the stack pumps energy and never settles.
- **rotation** — `locked`, `elastic` (springs back to 0) or `free` (keeps
  spinning, damped). Dragging a mark off-centre applies a torque, so pulling one
  end spins it like an elastic band.

**Drag a mark** to stretch its tether and release to snap it back; **drag the
background** to move the whole scene. While any force is on, the hover list is
suppressed — it would sit on top of the marks you are trying to grab — and marks
get an invisible hit box, because a thin accent only answers clicks on its own
ink. Turn every force off to go back to editing.

The loop parks itself after ~18 still frames; gravity's resting offset counts as
still, so an idle page costs nothing. Releasing the pointer outside the window
still ends the drag — the release listener is on `window`, not the scene, because
a leaked pointer capture retargets every later `pointerdown` and panning stops
working.

### Two font modes

The header switches between **mono** and **multi**.

- **mono** — one face for the whole string, shaped as real text. If that face
  lacks a mark the browser falls back to another family (or a `.notdef` box),
  and two marks on one side collide exactly as the font says they do.
- **multi** — the base stays in the chosen *primary* face; every mark is drawn
  in a face that actually carries it, placed from the dataset's measured anchor
  and sized by the glyph's real ink. A chosen primary face is tried for the
  marks first, so a universal pack covers what it can and only the rest borrow
  another family. Marks in the same band are stacked by their measured ink
  height, and spacing marks queue to the right with the base clipped out of
  their run, so they never become a dotted circle or a box. If no face has a
  mark, its vector outline is drawn instead.

The switch is a preview choice, not a change to the copied text: both modes
export the same Unicode string.

The string is built in a fixed order:

```
ZWSP + left* + base + attached* + right*
```

Every group before the cursor has zero advance, so appending to any group never
moves anything already drawn. That is what lets the ghost layer be *the same
string with one extra character* — no measurement, no positioning.

- **right** — spacing marks (Mc). They consume horizontal room, so they land to
  the right. In mono a second one cannot follow the first: a spacing mark needs
  its own base, and the shaper will insert a dotted circle. In multi each one
  gets its own clipped base, so they queue cleanly.
- **above / below** — nonspacing marks whose band is above / below. In mono they
  stack through the font's `mkmk`, or overlap if the font has none. In multi
  they are stacked by their measured ink height.
- **left** — any nonspacing mark. In mono it hangs off a zero-width space
  *before* the letter; the mark attaches to nothing, so copies share one anchor
  and overlap. In multi it is composited beside the letter and queued
  horizontally, centred on the letter's ink.

Candidates are grouped by what can actually draw them: **universal** (a normal
text font has it), **block-specific** (only a script font here has it), and
**no font here** (invisible in mono, drawn as a vector in multi). A `≠` marks a
mark whose script differs from the base's — the shaper will insert a dotted
circle, which is correct but not what you wanted.

Font choice is asked of the renderer rather than assumed: a family that lacks a
glyph falls back to the same font a bare fallback would, so identical metrics
mean the glyph is missing. The stack prefers a family that covers the base *and*
every attached mark, so the mark keeps its attachment.

Two rules keep the list honest:

- **A pixel face never wins.** Unifont covers everything, so it always scores
  best on "covers the most characters" and turns every mark into a barcode. It
  is dropped from the candidate pool unless nothing else has ink.
- **The preview letter comes from the font family name.** `Noto Sans Arabic`
  gives `ا`, `Noto Sans Kannada` gives `ಕ`, `Kohinoor Devanagari` gives `क`.
  That keeps the base and the mark in the same face, which is what lets the
  mark attach. The 67 base letters are derived from `UnicodeData.txt` by
  `build_fonts.py`, not hard-coded. The first non-pixel covering family whose
  name identifies a script wins; if none does, the mark's Unicode block is the
  fallback. Pan-Unicode coverers (Plangothic, HanaMin, Sun-Ext, BabelStone Han)
  are deliberately **not** treated as script fonts — their names describe how
  much they cover, not which script they belong to, and mapping them to CJK
  would preview a Tagalog mark on `一`.

One trap worth remembering if you edit this file: the font stack is injected
into a `style="..."` attribute, so family names must be **single**-quoted. With
double quotes the attribute terminates at the first one, the row is left with
`font-family:` and no font at all, and every mark becomes a `.notdef` bar —
while Latin marks still look fine, because the system font happens to carry
them. That is what makes the failure so misleading.


## Stacking is measured, not a property

A combining mark has **no intrinsic "stackable" bit**. Its only intrinsic data
is the outline, the (zero) advance and the design offset. Whether two copies
stack depends on the font's mark-to-mark attachment (`mkmk`) and the shaper —
so it is a property of *(mark, mark, font, renderer)*, not of the mark.

`self_stack` records what the source font actually does when you type the mark
twice, measured with HarfBuzz: `offset` (the 2nd copy is displaced, delta given)
or `overlap` (it lands exactly on the 1st). Across the set: **957 offset,
1047 overlap, 446 unmeasurable** (no attachment for that pair).

The viewer defaults its stack/fuse demo to the measured mode; the buttons are a
simulation, not a setting.

## Drawing with marks — `painter.html`

A drawing tool that rebuilds a sketch out of combining marks. Open it and draw.

How it works: the text is a grid of cells, each one invisible base character
plus N combining marks. A mark has zero advance, so it costs no width — but its
position inside the cell is fixed by the font. **This is a mosaic of fixed
stamps, not a brush.** The only decisions are which stamps go in which cell.

Per cell the fit is a maximum-coverage problem — maximise
`ink ∩ target − λ · ink \ target` — which is NP-hard, so the code uses the
standard greedy (1−1/e). Cell width comes from the base character's advance
(1 em / ½ em / ¼ em spaces), which is what controls horizontal pitch.

**Two output modes** (`painter.html`, or `painter.html?mode=image`):

- **1 — copyable text**: the real Unicode string — invisible base characters
  plus combining marks — in an editable box with a Copy button, and a
  rendered-text preview.
- **2 — artwork**: the same solved marks redrawn on a dark canvas with
  additive blending, so overlaps accumulate brightness. A glow slider adjusts
  the accumulation and **Download PNG** exports it.

Limits worth knowing before you try:

- **Vertical resolution is not free.** A mark cannot be translated vertically,
  so height comes only from the marks' own offsets. One line of text covers
  ~1.3 em; a taller drawing needs several lines, i.e. an **n columns × m lines**
  grid. It is not n×n, and you do not need every cell to be a different width.
- **The library is small strokes.** Median stamp covers ~3 % of an em², so the
  result is a stipple. Large smooth areas are poorly served.
- **Renderability ≠ data completeness.** Only 429 of 1731 marks exist in normal
  text fonts; the rest become tofu when pasted elsewhere. The "widely
  displayable" toggle restricts the palette to those 429.

## Caveats, honestly

- **265 marks have no ink.** 263 are `Default_Ignorable_Code_Point` — variation
  selectors, Mongolian FVS, the combining grapheme joiner, Khmer inherent
  vowels — which never render. The other two are Masaram Gondi and Gunjala
  Gondi viramas, which are invisible by design. `path` is `null`; they still
  carry `type`/`band`/`advance`.
- **Only 4 marks use a pixel font.** Outline faces are tried first across every
  installed font; `U+09FE`, `U+0D81`, `U+0CF3`, `U+1CF7` exist in no outline
  face on this machine, so Unifont supplies them and `bitmap` is set. The
  viewer flags these with a badge.
- **Font choice is tiered.** Curated text faces (Gentium, CODE2000, Arial
  Unicode, Symbola) → script-specific Noto → pan-Unicode coverers (Plangothic,
  Sun-ExtA, …) → everything else → pixel fonts last. Arabic marks therefore
  come from Noto Sans Arabic, not from a CJK super-coverer.
- **Placement is base-dependent.** A combining mark has no intrinsic position:
  the font positions it per base glyph through GPOS. `gpos`/`anchor` are
  measured against `U+25CC` and are informational. `path`, `advance` and
  `offset` are base-independent and exact.
- **Why `offset` looks "wrong" next to a rendered letter.** In glyph space a
  nonspacing mark sits at negative x and often below the baseline, because it
  is designed to be drawn *back over* the preceding character. Applying it to a
  letter adds the base advance plus the GPOS shift. `viewer.html` therefore
  draws marks at their measured offset from the reference base's **centre**, on
  a schematic 1 em base — not at raw glyph coordinates.
- **`displayable` is a conservative test.** It checks five everyday text faces
  (Helvetica, Arial, Times New Roman, Arial Unicode MS, Apple Symbols), so only
  517 marks pass. Most marks need a script-specific font.
- **Precomposed letters differ slightly.** `verify.py` rebuilds `à é ñ ö ü ç ā ō`
  from the dataset; IoU is 0.74–0.98 rather than 1.0 because fonts hand-tune
  precomposed glyphs differently from the bare mark.
- Outlines come from whichever local font covers the mark best (Gentium,
  Plangothic, CODE2000, Symbola, script-specific Noto …). `src` records it, so
  shapes are not stylistically uniform across blocks.

## Rebuild

```bash
cd src
python3 build_dataset.py     # UCD + fonts  -> data/combining_marks.json  (~31 s)
python3 build_fonts.py       # installed faces -> font_coverage.json + CSS (~36 s)
python3 build_block_fonts.py # FONTS.zip -> embedded block faces + CSS
python3 build_viewer.py      # -> ../index.html, ../stage.html, ../painter.html
python3 verify.py            # placement check -> out/verify_overlay.png
python3 render_check.py      # vector check    -> out/contact_sheet.png
```

Each script resolves `data/`, `ucd/` and `fonts/` relative to its own folder, so
they run from anywhere; `build_viewer.py` is the only one that writes outside
`src/`, into the served root.

`node src/test/smoke.js` loads all three built pages headlessly and checks that
they run without errors, that the nav agrees, and that gravity still moves a
mark on every side. It needs `playwright-core`:

```bash
NODE_PATH=/path/to/node_modules node src/test/smoke.js
```

Requires `fonttools`, `uharfbuzz`, `pillow` for the Python steps.
