#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""
Generate the TopVia1 DRC unit testcase (`topvia1.gds`) for the interposer.

  - topvia1_viol : each rule missed by one 5 nm grid step
                   -> {TV1.a, TV1.b, TV1.c, TV1.d}
  - topvia1_clean: the same structures exactly at the limit -> {}
  - topvia1_miss_viol : cuts with no metal on one side or both, or partly off it
                   -> {TV1.c, TV1.d}
  - topvia1_flush_viol: a cut flush with Metal5 on one side and with TopMetal1 on two
  - topvia1_vmim_viol, topvia1_vmim_clean: TV1.d on Vmim, the via of a MIM
                   -> {TV1.d}, {}
  - topvia1_miss_clean: a cut in EdgeSeal, which these rules leave out, and one on a MIM
                   -> {}

TV1.a is a minimum and a maximum, so it has two cuts with one side off each: one
side short, one side long. Each half of the rule sees only its own cut.
The TV1.c cut is short of Metal5 on one side and has ample TopMetal1; the
TV1.d cut is the other way round, so neither rule can stand in for the other.

Regenerate with:  python gen_topvia1_testcase.py   (writes topvia1.gds next to this file)
"""

from pathlib import Path

import klayout.db as db

# GDS layer/datatype (must match layers_def.drc); 63/0 = annotation text (inert for the deck)
L_VIA = (125, 0)      # TopVia1
L_LOWER = (67, 0)     # Metal5
L_UPPER = (126, 0)    # TopMetal1
L_EDGESEAL = (39, 0)
L_MIM = (36, 0)
L_VMIM = (129, 0)
L_TEXT = (63, 0)

SIZE = 0.42       # TV1_a
SPACE = 0.42      # TV1_b
ENC_LOWER = 0.10  # TV1_c
ENC_UPPER = 0.42  # TV1_d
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
    _text(cell, tx, 0.0, 3.0, f"TV1.a: one side {SIZE - off:.3f}")
    cut(STRIDE, w=SIZE + off)
    _text(cell, tx, STRIDE, 3.0, f"TV1.a: one side {SIZE + off:.3f}")
    cut(2 * STRIDE)
    cut(2 * STRIDE + SIZE + SPACE - off)
    _text(cell, tx, 2 * STRIDE, 3.0, f"TV1.b: space {SPACE - off:.3f}")
    cut(3 * STRIDE, enc_lower=ENC_LOWER - off)
    _text(cell, tx, 3 * STRIDE, 3.0, f"TV1.c: Metal5 enclosure {ENC_LOWER - off:.3f}")
    cut(4 * STRIDE, enc_upper=ENC_UPPER - off)
    _text(cell, tx, 4 * STRIDE, 3.0, f"TV1.d: TopMetal1 enclosure {ENC_UPPER - off:.3f}")


def _missing_metal(layout):
    """Cuts that Metal5 or TopMetal1 covers only in part, or not at all."""
    via, lower, upper, tx = (layout.layer(*lay) for lay in (L_VIA, L_LOWER, L_UPPER, L_TEXT))
    cell = layout.create_cell("topvia1_miss_viol")
    full, half = SIZE + MARGIN, SIZE / 2      # right edge of the metal, from the cut
    shapes = (("no metal", None, None), ("no Metal5", None, full), ("no TopMetal1", full, None),
              ("half off Metal5", half, full), ("half off TopMetal1", full, half))
    for k, (label, *edges) in enumerate(shapes):
        x = k * STRIDE
        _box(cell, via, x, 0.0, x + SIZE, SIZE)
        for metal, edge in zip((lower, upper), edges):
            if edge is not None:
                _box(cell, metal, x - MARGIN, -MARGIN, x + edge, SIZE + MARGIN)
        _text(cell, tx, x, 3.0, label)
    # One more on Metal5, so that the two rules differ in number: a quarter of the cut.
    x = len(shapes) * STRIDE
    _box(cell, via, x, 0.0, x + SIZE, SIZE)
    _box(cell, lower, x - MARGIN, -MARGIN, x + half, half)
    _box(cell, upper, x - MARGIN, -MARGIN, x + full, full)
    _text(cell, tx, x, 3.0, "a quarter on Metal5")

    # A cut flush with its metals: on one side with Metal5, on two with TopMetal1.
    cell = layout.create_cell("topvia1_flush_viol")
    _box(cell, via, 0.0, 0.0, SIZE, SIZE)
    _box(cell, lower, -MARGIN, -MARGIN, SIZE, SIZE + MARGIN)
    _box(cell, upper, 0.0, -MARGIN, SIZE, SIZE + MARGIN)
    _text(cell, tx, 0.0, 3.0, "flush with its metals")


def _legal_cuts(layout):
    """Cuts that must stay clean."""
    via, lower, upper, tx = (layout.layer(*lay) for lay in (L_VIA, L_LOWER, L_UPPER, L_TEXT))
    cell = layout.create_cell("topvia1_miss_clean")
    _box(cell, layout.layer(*L_EDGESEAL), -2.0, -2.0, SIZE + 2.0, SIZE + 2.0)
    _box(cell, via, 0.0, 0.0, SIZE, SIZE)
    _text(cell, tx, 0.0, 3.0, "in EdgeSeal, no metal")

    # On a MIM the bottom plate is Metal5, so the cut still has metal on both sides.
    x = STRIDE
    _box(cell, layout.layer(*L_MIM), x - 1.0, -1.0, x + SIZE + 1.0, SIZE + 1.0)
    _box(cell, via, x, 0.0, x + SIZE, SIZE)
    _box(cell, lower, x - 2.0, -2.0, x + SIZE + 2.0, SIZE + 2.0)
    _box(cell, upper, x - 0.5, -0.5, x + SIZE + 0.5, SIZE + 0.5)
    _text(cell, tx, x, 3.0, "on a MIM")


def _vmim_cuts(layout):
    """TV1.d on Vmim, which takes the place of TopVia1 on a MIM: the right edge of
    TopMetal1 from the right edge of the cut, or None for no TopMetal1."""
    vmim, lower, upper, mim, tx = (layout.layer(*lay)
                                   for lay in (L_VMIM, L_LOWER, L_UPPER, L_MIM, L_TEXT))
    for name, edges in (("topvia1_vmim_viol", (ENC_UPPER - STEP, 0.0, -SIZE / 2, None)),
                        ("topvia1_vmim_clean", (ENC_UPPER,))):
        cell = layout.create_cell(name)
        for k, edge in enumerate(edges):
            x = k * STRIDE
            _box(cell, vmim, x, 0.0, x + SIZE, SIZE)
            _box(cell, mim, x - 1.0, -1.0, x + SIZE + 1.0, SIZE + 1.0)
            _box(cell, lower, x - 2.0, -2.0, x + SIZE + 2.0, SIZE + 2.0)
            if edge is not None:
                _box(cell, upper, x - MARGIN, -MARGIN, x + SIZE + edge, SIZE + MARGIN)
            _text(cell, tx, x, 3.0, "no TopMetal1" if edge is None else f"TopMetal1 {edge:.3f}")


def build():
    layout = db.Layout()
    layout.dbu = 0.001
    _structures(layout, "topvia1_viol", STEP)
    _structures(layout, "topvia1_clean", 0.0)
    _missing_metal(layout)
    _legal_cuts(layout)
    _vmim_cuts(layout)
    return layout


def main():
    out = Path(__file__).resolve().parent / "topvia1.gds"
    layout = build()
    layout.write(str(out))
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
