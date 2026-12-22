#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""
Generate the Passiv DRC unit testcase (`passiv.gds`) for the interposer.

  - passiv_viol : each rule missed by one 5 nm grid step -> {Pas.a, Pas.b, Pas.c}
  - passiv_clean: the same structures exactly at the limit -> {}
  - passiv_flush_viol: TopMetal2 flush with the opening -> {Pas.c}

Pas.b is a space and a notch rule, so it has one structure of each. Pas.c is only
checked inside an EdgeSeal ring, so its openings sit in one, and the others do not:
one opening short of TopMetal2 on one side and, in passiv_viol, one with no
TopMetal2 at all.

Regenerate with:  python gen_passiv_testcase.py   (writes passiv.gds next to this file)
"""

from pathlib import Path

import klayout.db as db

# GDS layer/datatype (must match layers_def.drc); 63/0 = annotation text (inert for the deck)
L_PASSIV = (9, 0)
L_EDGESEAL = (39, 0)
L_TOPMETAL2 = (134, 0)
L_TEXT = (63, 0)

WIDTH = 2.1      # Pas_a
SPACE = 3.5      # Pas_b
ENC = 2.1        # Pas_c
ARM = 5.0        # width of the openings that are not about width
RUN = 20.0
STEP = 0.005     # manufacturing grid
STRIDE = 40.0    # structures are too far apart to interact


def _box(cell, idx, x0, y0, x1, y1):
    cell.shapes(idx).insert(db.DBox(x0, y0, x1, y1))


def _text(cell, idx, x, y, s):
    cell.shapes(idx).insert(db.DText(s, db.DTrans(db.DVector(x, y))))


def _structures(cell, met, tx, off):
    """A line, a pair of lines and a U, `off` past the limit (0 = exactly at it)."""
    _box(cell, met, 0.0, 0.0, WIDTH - off, RUN)
    _text(cell, tx, 0.0, -1.0, f"Pas.a: width {WIDTH - off:.3f}")
    gap = SPACE - off
    x = STRIDE
    _box(cell, met, x, 0.0, x + ARM, RUN)
    _box(cell, met, x + ARM + gap, 0.0, x + 2 * ARM + gap, RUN)
    _text(cell, tx, x, -1.0, f"Pas.b: space {gap:.3f}")
    x = 2 * STRIDE
    _box(cell, met, x, 0.0, x + 2 * ARM + gap, ARM)
    _box(cell, met, x, 0.0, x + ARM, RUN)
    _box(cell, met, x + ARM + gap, 0.0, x + 2 * ARM + gap, RUN)
    _text(cell, tx, x, -1.0, f"Pas.b: notch {gap:.3f}")


def _ring(cell, es, x, y):
    """An EdgeSeal ring, 10 wide, around a 100 x 60 hole at (x, y)."""
    _box(cell, es, x - 10.0, y - 10.0, x + 110.0, y)
    _box(cell, es, x - 10.0, y + 60.0, x + 110.0, y + 70.0)
    _box(cell, es, x - 10.0, y - 10.0, x, y + 70.0)
    _box(cell, es, x + 100.0, y - 10.0, x + 110.0, y + 70.0)


def _in_ring(cell, passiv, es, tm2, tx, off):
    """Openings inside an EdgeSeal ring."""
    x, y = 0.0, 60.0
    _ring(cell, es, x, y)
    _box(cell, passiv, x + 20.0, y + 20.0, x + 30.0, y + 30.0)
    _box(cell, tm2, x + 15.0, y + 15.0, x + 30.0 + ENC - off, y + 35.0)
    _text(cell, tx, x + 20.0, y + 40.0, f"Pas.c: TopMetal2 enclosure {ENC - off:.3f}")
    if off:      # an opening with no metal has no form at the limit
        _box(cell, passiv, x + 60.0, y + 20.0, x + 70.0, y + 30.0)
        _text(cell, tx, x + 60.0, y + 40.0, "Pas.c: no TopMetal2")


def build():
    layout = db.Layout()
    layout.dbu = 0.001
    passiv = layout.layer(*L_PASSIV)
    es = layout.layer(*L_EDGESEAL)
    tm2 = layout.layer(*L_TOPMETAL2)
    tx = layout.layer(*L_TEXT)
    for name, off in (("passiv_viol", STEP), ("passiv_clean", 0.0)):
        cell = layout.create_cell(name)
        _structures(cell, passiv, tx, off)
        _in_ring(cell, passiv, es, tm2, tx, off)

    # TopMetal2 flush with the opening: on one side, and on all four.
    cell = layout.create_cell("passiv_flush_viol")
    _ring(cell, es, 0.0, 0.0)
    _box(cell, passiv, 20.0, 20.0, 30.0, 30.0)
    _box(cell, tm2, 15.0, 15.0, 30.0, 35.0)
    _text(cell, tx, 20.0, 40.0, "Pas.c: TopMetal2 flush on one side")
    _box(cell, passiv, 60.0, 20.0, 70.0, 30.0)
    _box(cell, tm2, 60.0, 20.0, 70.0, 30.0)
    _text(cell, tx, 60.0, 40.0, "Pas.c: TopMetal2 flush on all sides")
    return layout


def main():
    out = Path(__file__).resolve().parent / "passiv.gds"
    layout = build()
    layout.write(str(out))
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
