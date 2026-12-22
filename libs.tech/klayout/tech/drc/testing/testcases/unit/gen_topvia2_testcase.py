#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""
Generate the TopVia2 DRC unit testcase (`topvia2.gds`) for the interposer.

  - topvia2_viol : each rule missed by one 5 nm grid step
                   -> {TV2.a, TV2.b, TV2.c, TV2.d}
  - topvia2_clean: the same structures exactly at the limit -> {}
  - topvia2_miss_viol : cuts with no metal on one side or both, or partly off it
                   -> {TV2.c, TV2.d}
  - topvia2_flush_viol: a cut flush with TopMetal1 on one side and with TopMetal2 on two
  - topvia2_miss_clean: a cut in EdgeSeal, which these rules leave out
                   -> {}

TV2.a is a minimum and a maximum, so it has two cuts with one side off each: one
side short, one side long. Each half of the rule sees only its own cut.
The TV2.c cut is short of TopMetal1 on one side and has ample TopMetal2; the
TV2.d cut is the other way round, so neither rule can stand in for the other.

Regenerate with:  python gen_topvia2_testcase.py   (writes topvia2.gds next to this file)
"""

from pathlib import Path

import klayout.db as db

# GDS layer/datatype (must match layers_def.drc); 63/0 = annotation text (inert for the deck)
L_VIA = (133, 0)      # TopVia2
L_LOWER = (126, 0)     # TopMetal1
L_UPPER = (134, 0)    # TopMetal2
L_EDGESEAL = (39, 0)
L_TEXT = (63, 0)

SIZE = 0.90       # TV2_a
SPACE = 1.06      # TV2_b
ENC_LOWER = 0.50  # TV2_c
ENC_UPPER = 0.50  # TV2_d
MARGIN = 1.0      # ample enclosure where a structure is not about enclosure
STEP = 0.005      # manufacturing grid
STRIDE = 10.0     # structures are too far apart to interact


def _box(cell, idx, x0, y0, x1, y1):
    cell.shapes(idx).insert(db.DBox(x0, y0, x1, y1))


def _text(cell, idx, x, y, s):
    cell.shapes(idx).insert(db.DText(s, db.DTrans(db.DVector(x, y))))


def _structures(layout, name, off):
    """One structure per rule, `off` past the limit (0 = exactly at it)."""
    via, lower, upper, tx = (layout.layer(*lay) for lay in (L_VIA, L_LOWER, L_UPPER, L_TEXT))
    cell = layout.create_cell(name)

    def cut(x, w=SIZE, h=SIZE, enc_lower=MARGIN, enc_upper=MARGIN):
        """A cut at (x, 0); the enclosures given apply to its right side only."""
        _box(cell, via, x, 0.0, x + w, h)
        _box(cell, lower, x - MARGIN, -MARGIN, x + w + enc_lower, h + MARGIN)
        _box(cell, upper, x - MARGIN, -MARGIN, x + w + enc_upper, h + MARGIN)

    cut(0.0, w=SIZE - off)
    _text(cell, tx, 0.0, 3.0, f"TV2.a: one side {SIZE - off:.3f}")
    cut(STRIDE, w=SIZE + off)
    _text(cell, tx, STRIDE, 3.0, f"TV2.a: one side {SIZE + off:.3f}")
    cut(2 * STRIDE)
    cut(2 * STRIDE + SIZE + SPACE - off)
    _text(cell, tx, 2 * STRIDE, 3.0, f"TV2.b: space {SPACE - off:.3f}")
    cut(3 * STRIDE, enc_lower=ENC_LOWER - off)
    _text(cell, tx, 3 * STRIDE, 3.0, f"TV2.c: TopMetal1 enclosure {ENC_LOWER - off:.3f}")
    cut(4 * STRIDE, enc_upper=ENC_UPPER - off)
    _text(cell, tx, 4 * STRIDE, 3.0, f"TV2.d: TopMetal2 enclosure {ENC_UPPER - off:.3f}")


def _missing_metal(layout):
    """Cuts that TopMetal1 or TopMetal2 covers only in part, or not at all."""
    via, lower, upper, tx = (layout.layer(*lay) for lay in (L_VIA, L_LOWER, L_UPPER, L_TEXT))
    cell = layout.create_cell("topvia2_miss_viol")
    full, half = SIZE + MARGIN, SIZE / 2      # right edge of the metal, from the cut
    shapes = (("no metal", None, None), ("no TopMetal1", None, full), ("no TopMetal2", full, None),
              ("half off TopMetal1", half, full), ("half off TopMetal2", full, half))
    for k, (label, *edges) in enumerate(shapes):
        x = k * STRIDE
        _box(cell, via, x, 0.0, x + SIZE, SIZE)
        for metal, edge in zip((lower, upper), edges):
            if edge is not None:
                _box(cell, metal, x - MARGIN, -MARGIN, x + edge, SIZE + MARGIN)
        _text(cell, tx, x, 3.0, label)
    # One more on TopMetal1, so that the two rules differ in number: a quarter of the cut.
    x = len(shapes) * STRIDE
    _box(cell, via, x, 0.0, x + SIZE, SIZE)
    _box(cell, lower, x - MARGIN, -MARGIN, x + half, half)
    _box(cell, upper, x - MARGIN, -MARGIN, x + full, full)
    _text(cell, tx, x, 3.0, "a quarter on TopMetal1")

    # A cut flush with its metals: on one side with TopMetal1, on two with TopMetal2.
    cell = layout.create_cell("topvia2_flush_viol")
    _box(cell, via, 0.0, 0.0, SIZE, SIZE)
    _box(cell, lower, -MARGIN, -MARGIN, SIZE, SIZE + MARGIN)
    _box(cell, upper, 0.0, -MARGIN, SIZE, SIZE + MARGIN)
    _text(cell, tx, 0.0, 3.0, "flush with its metals")


def _legal_cuts(layout):
    """Cuts that must stay clean."""
    via, tx = layout.layer(*L_VIA), layout.layer(*L_TEXT)
    cell = layout.create_cell("topvia2_miss_clean")
    _box(cell, layout.layer(*L_EDGESEAL), -2.0, -2.0, SIZE + 2.0, SIZE + 2.0)
    _box(cell, via, 0.0, 0.0, SIZE, SIZE)
    _text(cell, tx, 0.0, 3.0, "in EdgeSeal, no metal")


def build():
    layout = db.Layout()
    layout.dbu = 0.001
    _structures(layout, "topvia2_viol", STEP)
    _structures(layout, "topvia2_clean", 0.0)
    _missing_metal(layout)
    _legal_cuts(layout)
    return layout


def main():
    out = Path(__file__).resolve().parent / "topvia2.gds"
    layout = build()
    layout.write(str(out))
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
