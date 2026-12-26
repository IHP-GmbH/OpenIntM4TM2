#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""
Generate the TopMetal1 DRC unit testcase (`topmetal1.gds`) for the interposer.

  - topmetal1_viol : each rule missed by one 5 nm grid step -> {TM1.a, TM1.b}
  - topmetal1_clean: the same structures exactly at the limit -> {}

TM1.b is a space and a notch rule, so it has one structure of each.

Regenerate with:  python gen_topmetal1_testcase.py   (writes topmetal1.gds next to this file)
"""

from pathlib import Path

import klayout.db as db

# GDS layer/datatype (must match layers_def.drc); 63/0 = annotation text (inert for the deck)
L_TOPMETAL1 = (126, 0)
L_TEXT = (63, 0)

WIDTH = 1.64     # TM1_a
SPACE = 1.64     # TM1_b
ARM = 2.0        # width of the lines that are not about width
RUN = 10.0
STEP = 0.005     # manufacturing grid
STRIDE = 20.0    # structures are too far apart to interact


def _box(cell, idx, x0, y0, x1, y1):
    cell.shapes(idx).insert(db.DBox(x0, y0, x1, y1))


def _text(cell, idx, x, y, s):
    cell.shapes(idx).insert(db.DText(s, db.DTrans(db.DVector(x, y))))


def _structures(cell, met, tx, off):
    """A line, a pair of lines and a U, `off` past the limit (0 = exactly at it)."""
    _box(cell, met, 0.0, 0.0, WIDTH - off, RUN)
    _text(cell, tx, 0.0, -1.0, f"TM1.a: width {WIDTH - off:.3f}")
    gap = SPACE - off
    x = STRIDE
    _box(cell, met, x, 0.0, x + ARM, RUN)
    _box(cell, met, x + ARM + gap, 0.0, x + 2 * ARM + gap, RUN)
    _text(cell, tx, x, -1.0, f"TM1.b: space {gap:.3f}")
    x = 2 * STRIDE
    _box(cell, met, x, 0.0, x + 2 * ARM + gap, ARM)
    _box(cell, met, x, 0.0, x + ARM, RUN)
    _box(cell, met, x + ARM + gap, 0.0, x + 2 * ARM + gap, RUN)
    _text(cell, tx, x, -1.0, f"TM1.b: notch {gap:.3f}")


def build():
    layout = db.Layout()
    layout.dbu = 0.001
    met = layout.layer(*L_TOPMETAL1)
    tx = layout.layer(*L_TEXT)
    _structures(layout.create_cell("topmetal1_viol"), met, tx, STEP)
    _structures(layout.create_cell("topmetal1_clean"), met, tx, 0.0)
    return layout


def main():
    out = Path(__file__).resolve().parent / "topmetal1.gds"
    layout = build()
    layout.write(str(out))
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
