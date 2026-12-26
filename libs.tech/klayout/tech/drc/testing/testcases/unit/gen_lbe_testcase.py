#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""
Generate the LBE (Localized Backside Etch) DRC unit testcase (`lbe.gds`) for the
interposer, following the IHP-SG13G2 `testing/testcases/unit/` convention: one
table GDS with intentional PASS / FAIL structures labeled by text on layer 63/0.

The layout has these top cells, each checked as a whole by run_regression.py:
  - lbe_viol : one violating structure per new rule -> expects
               {LBE.b2, LBE.e.dfPad, LBE.e.Passiv}
  - lbe_clean: near-limit legal versions            -> expects {} (also guards the
               pre-existing LBE.a/b/b1/c/d/h rules and exercises LBE.b2 at its
               legal area limit of exactly 30000 um^2)
  - lbe_basic_viol, lbe_basic_limit: LBE.a, .b, .b1 and .c (a space and a notch)
    5 nm past the limit and at it, and LBE.h with a closed ring; the U of LBE.c at
    its limit is the open twin of that ring
    -> {LBE.a, LBE.b, LBE.b1, LBE.c, LBE.h}, {}
  - lbe_seal_viol, lbe_seal_limit: LBE.d 5 nm past the limit and at it -> {LBE.d}, {}
  - lbe_on_seal_viol: an LBE that overlaps the EdgeSeal ring from inside, one that
    crosses it and one that overlaps it from outside -> {LBE.d}
  - lbe_seal_touch: an LBE that touches the ring from inside, reported once
    -> {LBE.d}
  - lbe_outside_seal_viol: an LBE outside the ring, touching it, near it and far
    from it -> {LBE.d}
  - lbe_inner_seal_viol: an LBE over an EdgeSeal strip and one over a second ring,
    both inside the ring -> {LBE.d}
  - lbe_open_seal_clean: an LBE near an EdgeSeal that does not close -> {}
  - lbe_on_pad_viol: a pad inside an LBE and across its edge, and a Passiv that
    touches one -> {LBE.e.dfPad, LBE.e.Passiv}

CAUTION on the pre-existing rules of the deck:
  LBE.a  min LBE width      = 100 um   -> all LBE boxes are >= 120 um wide
  LBE.b  max LBE width      = 1500 um  -> all LBE boxes are 200 um (well below)
  LBE.b1 max LBE area       = 250000   -> all LBE boxes are <= 40000 um^2
  LBE.c  min LBE space      = 100 um   -> LBE boxes kept >= 100 um apart
  LBE.d  space to EdgeSeal  = 150 um   -> NO edgeseal drawn (rule cannot fire)
  LBE.h  no LBE ring        -> only solid boxes, no holes

Only the three new rules are meant to fire in lbe_viol:
  LBE.b2      : LBE area < 30000 um^2         (120 x 200 = 24000 box)
  LBE.e.dfPad : LBE-to-dfpad space < 50 um    (200 x 200 box, gap 30 to dfpad)
  LBE.e.Passiv: LBE-to-passiv space < 50 um   (200 x 200 box, gap 30 to passiv)

Regenerate with:  python gen_lbe_testcase.py   (writes lbe.gds next to this file)
"""

from pathlib import Path

import klayout.db as db

# GDS layer/datatype (must match layers_def.drc); 63/0 = annotation text (inert for the deck)
L_LBE = (157, 0)
L_DFPAD = (41, 0)
L_PASSIV = (9, 0)
L_EDGESEAL = (39, 0)
L_TEXT = (63, 0)

LBE_A = 100.0     # min. width
LBE_B = 1500.0    # max. length
LBE_B1 = 250000.0  # max. area (um2)
LBE_C = 100.0     # min. space and notch
LBE_D = 150.0     # min. space to the inner edge of EdgeSeal
STEP = 0.005      # manufacturing grid


def _box(cell, idx, x0, y0, x1, y1):
    cell.shapes(idx).insert(db.DBox(x0, y0, x1, y1))


def _text(cell, idx, x, y, s):
    cell.shapes(idx).insert(db.DText(s, db.DTrans(db.DVector(x, y))))


def _ring(cell, idx, x0, y0, x1, y1, width):
    """A closed ring of the given width around the hole (x0, y0, x1, y1)."""
    ring = db.DPolygon(db.DBox(x0 - width, y0 - width, x1 + width, y1 + width))
    ring.insert_hole(db.DBox(x0, y0, x1, y1))
    cell.shapes(idx).insert(ring)


def build():
    layout = db.Layout()
    layout.dbu = 0.001
    lbe = layout.layer(*L_LBE)
    dfpad = layout.layer(*L_DFPAD)
    passiv = layout.layer(*L_PASSIV)
    tx = layout.layer(*L_TEXT)

    # ---- violating structures -------------------------------------------- #
    viol = layout.create_cell("lbe_viol")
    _text(viol, tx, 0.0, -30.0, "9.1 LBE - FAIL")

    # LBE.b2 FAIL: 120 x 200 LBE -> area 24000 < 30000 (width 120 >= 100 keeps LBE.a quiet).
    _box(viol, lbe, 0.0, 0.0, 120.0, 200.0)
    _text(viol, tx, 0.0, 210.0, "LBE.b2 FAIL (area 24000 < 30000)")

    # LBE.e.dfPad FAIL: 200 x 200 LBE, dfpad 30 um to the right (< 50) -> area 40000 keeps LBE.b2 quiet.
    _box(viol, lbe, 500.0, 0.0, 700.0, 200.0)
    _box(viol, dfpad, 730.0, 0.0, 830.0, 100.0)
    _text(viol, tx, 500.0, 210.0, "LBE.e.dfPad FAIL (gap 30 < 50)")

    # LBE.e.Passiv FAIL: 200 x 200 LBE, passiv 30 um to the right (< 50).
    _box(viol, lbe, 1100.0, 0.0, 1300.0, 200.0)
    _box(viol, passiv, 1330.0, 0.0, 1430.0, 100.0)
    _text(viol, tx, 1100.0, 210.0, "LBE.e.Passiv FAIL (gap 30 < 50)")

    # ---- clean structures ------------------------------------------------ #
    clean = layout.create_cell("lbe_clean")
    _text(clean, tx, 0.0, -180.0, "9.1 LBE - PASS")

    # LBE box (150 x 200, area EXACTLY 30000): width 150 >= LBE.a 100 and bbox 200 <= LBE.b 1500,
    # area 30000 <= LBE.b1 250000, and area is at the LBE.b2 limit -- with_area(nil, 30000) selects
    # area < 30000, so exactly 30000 must NOT fire (at-limit legal guard for LBE.b2). dfpad exactly
    # 50 um to the right and passiv exactly 50 um below -> both LBE.e checks at the legal limit
    # (sep fires only for space < 50).
    _box(clean, lbe, 0.0, 0.0, 150.0, 200.0)
    _box(clean, dfpad, 200.0, 0.0, 300.0, 100.0)      # gap 50 to the right of x=150
    _box(clean, passiv, 0.0, -150.0, 100.0, -50.0)    # gap 50 below
    _text(clean, tx, 0.0, 210.0, "LBE clean (area 30000 at LBE.b2 limit; dfpad/passiv gap 50)")

    # Second LBE box (200 x 200) exactly 100 um above the first -> LBE.c at the legal limit
    # (space fires only for space < 100). Far (>50 um) from any dfpad/passiv.
    _box(clean, lbe, 0.0, 300.0, 200.0, 500.0)
    _text(clean, tx, 0.0, 510.0, "LBE clean (LBE.c gap 100)")

    # LBE.a, .b, .b1, .c and .h. Structures are at least 300 um apart.
    es = layout.layer(*L_EDGESEAL)
    for name, off in (("lbe_basic_viol", STEP), ("lbe_basic_limit", 0.0)):
        cell = layout.create_cell(name)
        _box(cell, lbe, 0.0, 0.0, LBE_A - off, 400.0)
        _text(cell, tx, 0.0, -20.0, f"LBE.a: width {LBE_A - off:.3f}")
        _box(cell, lbe, 500.0, 0.0, 500.0 + LBE_B + off, 150.0)
        _text(cell, tx, 500.0, -20.0, f"LBE.b: length {LBE_B + off:.3f}")
        _box(cell, lbe, 2500.0, 0.0, 2500.0 + LBE_B1 / 500.0 + off, 500.0)
        _text(cell, tx, 2500.0, -20.0, f"LBE.b1: area {LBE_B1 + off * 500.0:.1f}")
        gap = LBE_C - off
        _box(cell, lbe, 0.0, 1000.0, 200.0, 1200.0)
        _box(cell, lbe, 200.0 + gap, 1000.0, 400.0 + gap, 1200.0)
        _text(cell, tx, 0.0, 980.0, f"LBE.c: space {gap:.3f}")
        _box(cell, lbe, 1000.0, 1000.0, 1200.0 + gap, 1100.0)      # the base of the U
        _box(cell, lbe, 1000.0, 1000.0, 1100.0, 1300.0)
        _box(cell, lbe, 1100.0 + gap, 1000.0, 1200.0 + gap, 1300.0)
        _text(cell, tx, 1000.0, 980.0, f"LBE.c: notch {gap:.3f}")
        if off:      # a closed ring has no form at a limit
            _ring(cell, lbe, 2600.0, 1100.0, 2800.0, 1300.0, 100.0)
            _text(cell, tx, 2500.0, 980.0, "LBE.h: closed ring")

    # LBE.d: an EdgeSeal ring with a 600 x 600 hole, the LBE nearest its right side.
    # In cells of their own, for an LBE outside the ring violates LBE.d as well.
    for name, off in (("lbe_seal_viol", STEP), ("lbe_seal_limit", 0.0)):
        cell = layout.create_cell(name)
        _ring(cell, es, 0.0, 2000.0, 600.0, 2600.0, 20.0)
        right = 600.0 - LBE_D + off
        _box(cell, lbe, right - 200.0, 2200.0, right, 2400.0)
        _text(cell, tx, 0.0, 1960.0, f"LBE.d: {LBE_D - off:.3f} to EdgeSeal")

    # LBE.d on EdgeSeal itself: a ring 20 um wide with a 1000 x 1000 hole.
    for name, boxes in (
            ("lbe_on_seal_viol", ((-10.0, 100.0, "overlaps it from inside"),
                                  (900.0, 100.0, "crosses it"),
                                  (1010.0, 600.0, "overlaps it from outside"))),
            ("lbe_seal_touch", ((0.0, 400.0, "touches it from inside"),))):
        cell = layout.create_cell(name)
        _ring(cell, es, 0.0, 0.0, 1000.0, 1000.0, 20.0)
        for x, y, label in boxes:
            _box(cell, lbe, x, y, x + 200.0, y + 200.0)
            _text(cell, tx, x, y - 20.0, f"LBE.d: {label}")

    # LBE.d outside the ring; an EdgeSeal that does not close has no inside to be out of.
    cell = layout.create_cell("lbe_outside_seal_viol")
    _ring(cell, es, 0.0, 0.0, 1000.0, 1000.0, 20.0)
    for x, label in ((1020.0, "touches it from outside"), (1370.0, "350 um outside"),
                     (3000.0, "far outside")):
        _box(cell, lbe, x, 400.0, x + 200.0, 600.0)
        _text(cell, tx, x, 380.0, f"LBE.d: {label}")
    cell = layout.create_cell("lbe_inner_seal_viol")
    _ring(cell, es, 0.0, 0.0, 3000.0, 3000.0, 20.0)
    _box(cell, es, 500.0, 1000.0, 520.0, 2000.0)
    _ring(cell, es, 1500.0, 1000.0, 2500.0, 2000.0, 20.0)
    for x, label in ((400.0, "over a strip in the ring"), (1400.0, "over a ring in the ring")):
        _box(cell, lbe, x, 1400.0, x + 200.0, 1600.0)
        _text(cell, tx, x, 1380.0, f"LBE.d: {label}")
    cell = layout.create_cell("lbe_open_seal_clean")
    _box(cell, es, 0.0, 0.0, 20.0, 1000.0)
    _box(cell, lbe, 30.0, 400.0, 230.0, 600.0)
    _text(cell, tx, 30.0, 380.0, "LBE.d PASS (the EdgeSeal does not close)")

    # LBE.e on the pad itself, one structure more on Passiv so that the two differ in number.
    cell = layout.create_cell("lbe_on_pad_viol")
    for row, (layer, name, offsets) in enumerate((
            (dfpad, "dfPad", ((50.0, "inside the LBE"), (150.0, "across its edge"))),
            (passiv, "Passiv", ((50.0, "inside the LBE"), (150.0, "across its edge"),
                                (200.0, "touches it"))))):
        for k, (dx, label) in enumerate(offsets):
            x, y = 500.0 * k, 500.0 * row
            _box(cell, lbe, x, y, x + 200.0, y + 200.0)
            _box(cell, layer, x + dx, y + 50.0, x + dx + 100.0, y + 150.0)
            _text(cell, tx, x, y - 20.0, f"LBE.e.{name} FAIL ({label})")

    return layout


def main():
    out = Path(__file__).resolve().parent / "lbe.gds"
    layout = build()
    layout.write(str(out))
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
