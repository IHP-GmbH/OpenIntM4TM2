#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""
Generate the thin film resistor DRC unit testcase (`tfr.gds`) for the interposer,
following the IHP-SG13G2 `testing/testcases/unit/` convention: one table GDS with
intentional PASS / FAIL structures labeled by text on layer 63/0.

The layout has two top cells, each checked as a whole by run_regression.py:
  - tfr_viol : one violating structure per rule
               -> expects {TFR.a, TFR.a1, TFR.b, TFR.b1, TFR.c,
                           TFR.d1, TFR.d2, TFR.e, TFR.f1, TFR.f2}
  - tfr_clean: the corresponding legal structures -> expects {}

Rules exercised (deck tfr.drc):
  - TFR.a  : min. ThinFilmRes width is 2.50 um
  - TFR.a1 : max. ThinFilmRes width is 20.00 um
  - TFR.b  : min. ThinFilmRes length is 3.50 um
  - TFR.b1 : max. ThinFilmRes length is 100.00 um
  - TFR.c  : min. ThinFilmRes space is 0.60 um
  - TFR.d1 : min. ThinFilmRes enclosure of Via4 is 0.07 um
  - TFR.d2 : min. ThinFilmRes endcap enclosure of Via4 is 0.10 um
  - TFR.e  : min. ThinFilmRes space to Metal4 is 0.60 um, no touch and no overlap
  - TFR.f1 : min. Metal5 over ThinFilmRes enclosure of Via4 is 0.07 um
  - TFR.f2 : min. Metal5 over ThinFilmRes endcap enclosure of Via4 is 0.20 um

Isolation between the directional pairs is what most of the structures are built
for. d1/d2 and f1/f2 share their geometry, so a deficiency is placed either on one
side alone (the endcap relaxation absorbs it, only the flat rule fires) or on two
adjacent sides (the relaxation does not apply, only the endcap rule fires because
the deficient value still clears the flat one).

tfr_clean carries a complete device drawn at the exact rule limits, 0.07 side and
0.10 end for the film, 0.07 side and 0.20 end for the Metal5 landing, so that any
drift of a threshold by one database unit turns the cell red. It also carries a
plain Via4 between Metal4 and Metal5 with no film anywhere near it, which guards
the deliberate absence of a no-landing branch in TFR.d1/d2.

TFR.g (max. global ThinFilmRes density) lives in the density deck and is covered by
the density testcase, not here.

Structures are spaced 40 um apart so they never interact.
All coordinates are on the 5 nm grid; dbu = 0.001.

Regenerate with:  python gen_tfr_testcase.py   (writes tfr.gds next to this file)
"""

from pathlib import Path

import klayout.db as db

# GDS layer/datatype (must match layers_def.drc); 63/0 = annotation text (inert for the deck)
L_TFR = (146, 0)
L_VIA4 = (66, 0)
L_METAL4 = (50, 0)
L_METAL4_FILL = (50, 22)
L_METAL5 = (67, 0)
L_TEXT = (63, 0)

TFR_A = 2.50      # Tfr_a  : min ThinFilmRes width (um)
TFR_A1 = 20.00    # Tfr_a1 : max ThinFilmRes width (um)
TFR_B = 3.50      # Tfr_b  : min ThinFilmRes length (um)
TFR_B1 = 100.00   # Tfr_b1 : max ThinFilmRes length (um)
TFR_C = 0.60      # Tfr_c  : min ThinFilmRes space (um)
TFR_D1 = 0.07     # Tfr_d1 : min film side enclosure of Via4 (um)
TFR_D2 = 0.10     # Tfr_d2 : min film end enclosure of Via4 (um)
TFR_E = 0.60      # Tfr_e  : min film space to Metal4 (um)
TFR_F1 = 0.07     # Tfr_f1 : min Metal5 side enclosure of Via4 (um)
TFR_F2 = 0.20     # Tfr_f2 : min Metal5 end enclosure of Via4 (um)

VIA = 0.19        # Vn_a : Via4 cut size (um)
LOOSE = 0.30      # enclosure well clear of every limit, for the sides under test
STRIDE = 40.0     # spacing between independent structures (>> any spacing rule)


def _box(cell, idx, x0, y0, x1, y1):
    cell.shapes(idx).insert(db.DBox(x0, y0, x1, y1))


def _text(cell, idx, x, y, s):
    cell.shapes(idx).insert(db.DText(s, db.DTrans(db.DVector(x, y))))


def _via(cell, idx, llx, lly):
    _box(cell, idx, llx, lly, llx + VIA, lly + VIA)


def _landing(cell, idx, llx, lly, left, bottom, right=LOOSE, top=LOOSE):
    """Metal5 (or film) box around a cut at (llx, lly), with per-side enclosure."""
    _box(cell, idx, llx - left, lly - bottom, llx + VIA + right, lly + VIA + top)


def build():
    layout = db.Layout()
    layout.dbu = 0.001
    tf = layout.layer(*L_TFR)
    v4 = layout.layer(*L_VIA4)
    m4 = layout.layer(*L_METAL4)
    m4f = layout.layer(*L_METAL4_FILL)
    m5 = layout.layer(*L_METAL5)
    tx = layout.layer(*L_TEXT)

    # ---- violating structures -------------------------------------------- #
    viol = layout.create_cell("tfr_viol")
    _text(viol, tx, 0.0, -2.0, "TFR - FAIL")

    # TFR.a FAIL: 2.00 wide, under the 2.50 minimum. Long enough (10.00) that
    # neither length rule joins in.
    _box(viol, tf, 0.0, 0.0, 2.0, 10.0)
    _text(viol, tx, 0.0, 10.5, "TFR.a FAIL (w 2.00)")

    # TFR.a1 FAIL: 25.00 on both axes, so whichever one carries the current the
    # width is over the 20.00 maximum. Still under the length maximum.
    ox = STRIDE
    _box(viol, tf, ox, 0.0, ox + 25.0, 25.0)
    _text(viol, tx, ox, 25.5, "TFR.a1 FAIL (25 x 25)")

    # TFR.b FAIL: 3.00 on both axes, so no axis can serve as a 3.50 length.
    # Both axes clear the 2.50 width minimum, so TFR.a stays quiet.
    ox = 2 * STRIDE
    _box(viol, tf, ox, 0.0, ox + 3.0, 3.0)
    _text(viol, tx, ox, 3.5, "TFR.b FAIL (3 x 3)")

    # TFR.b1 FAIL: 120.00 long, over the 100.00 maximum.
    ox = 3 * STRIDE
    _box(viol, tf, ox, 0.0, ox + 5.0, 120.0)
    _text(viol, tx, ox, 120.5, "TFR.b1 FAIL (l 120)")

    # TFR.c FAIL: two legal films 0.40 apart, under the 0.60 minimum space.
    ox = 4 * STRIDE
    _box(viol, tf, ox, 0.0, ox + 5.0, 5.0)
    _box(viol, tf, ox, 5.4, ox + 5.0, 10.4)
    _text(viol, tx, ox, 10.9, "TFR.c FAIL (space 0.40)")

    # TFR.d1 FAIL: film enclosure of 0.03 on the left side only. One deficient side
    # is absorbed by the endcap relaxation, so TFR.d2 does not fire and this
    # isolates the flat rule. Metal5 is well clear on every side.
    ox = 5 * STRIDE
    _box(viol, tf, ox, 0.0, ox + 5.0, 5.0)
    _via(viol, v4, ox + 0.03, 2.4)
    _landing(viol, m5, ox + 0.03, 2.4, LOOSE, LOOSE)
    _text(viol, tx, ox, 5.5, "TFR.d1 FAIL (side 0.03)")

    # TFR.d2 FAIL: 0.08 on the left and bottom. Two adjacent sides fall outside the
    # relaxation, so the endcap rule fires, while 0.08 clears the 0.07 flat rule.
    ox = 6 * STRIDE
    _box(viol, tf, ox, 0.0, ox + 5.0, 5.0)
    _via(viol, v4, ox + 0.08, 0.08)
    _landing(viol, m5, ox + 0.08, 0.08, LOOSE, LOOSE)
    _text(viol, tx, ox, 5.5, "TFR.d2 FAIL (endcap 0.08 x2)")

    # TFR.e FAIL, separation term: Metal4 0.30 from the film.
    ox = 7 * STRIDE
    _box(viol, tf, ox, 0.0, ox + 5.0, 5.0)
    _box(viol, m4, ox + 5.3, 0.0, ox + 6.3, 5.0)
    _text(viol, tx, ox, 5.5, "TFR.e FAIL (space 0.30)")

    # TFR.e FAIL, overlap term: Metal4 running under the film, which no separation
    # check can see.
    ox = 8 * STRIDE
    _box(viol, tf, ox, 0.0, ox + 5.0, 5.0)
    _box(viol, m4, ox + 3.0, 1.0, ox + 7.0, 3.0)
    _text(viol, tx, ox, 5.5, "TFR.e FAIL (Metal4 under film)")

    # TFR.f1 FAIL: Metal5 enclosure of 0.03 on the left side only. The film keeps a
    # generous enclosure, so neither TFR.d rule joins in, and one deficient side is
    # absorbed by the endcap relaxation, so TFR.f2 stays quiet.
    ox = 9 * STRIDE
    _box(viol, tf, ox, 0.0, ox + 5.0, 5.0)
    _via(viol, v4, ox + 0.5, 2.4)
    _landing(viol, m5, ox + 0.5, 2.4, 0.03, LOOSE)
    _text(viol, tx, ox, 5.5, "TFR.f1 FAIL (side 0.03)")

    # TFR.f2 FAIL: 0.10 on the left and bottom of the Metal5 landing. Two adjacent
    # sides under 0.20 fire the endcap rule; 0.10 clears the 0.07 flat rule.
    ox = 10 * STRIDE
    _box(viol, tf, ox, 0.0, ox + 5.0, 5.0)
    _via(viol, v4, ox + 0.5, 0.5)
    _landing(viol, m5, ox + 0.5, 0.5, 0.10, 0.10)
    _text(viol, tx, ox, 5.5, "TFR.f2 FAIL (endcap 0.10 x2)")

    # TFR.e FAIL, touching: Metal4 abutting the film edge, neither apart nor under.
    ox = 11 * STRIDE
    _box(viol, tf, ox, 0.0, ox + 5.0, 5.0)
    _box(viol, m4, ox + 5.0, 0.0, ox + 6.0, 5.0)
    _text(viol, tx, ox, 5.5, "TFR.e FAIL (Metal4 touching)")

    # TFR.e FAIL, fill: Metal4 filler 0.30 from the film. Fill is fabricated
    # Metal4 like any other, so the rule holds it off the film too.
    ox = 12 * STRIDE
    _box(viol, tf, ox, 0.0, ox + 5.0, 5.0)
    _box(viol, m4f, ox + 5.3, 0.0, ox + 6.3, 1.0)
    _text(viol, tx, ox, 5.5, "TFR.e FAIL (Metal4 fill 0.30)")

    # ---- clean structures ------------------------------------------------ #
    clean = layout.create_cell("tfr_clean")
    _text(clean, tx, 0.0, -2.0, "TFR - PASS")

    # Complete device at the exact limits: 5.00 by 10.00 film, one cut per end at
    # 0.07 from the side and 0.10 from the end, Metal5 landings flush with the film
    # across the width (0.07 side enclosure) and 0.20 past the film end, 0.30
    # past the outer cut where TFR.f2 asks 0.20. The film enclosures are the
    # rule values themselves, so a deck that asks one dbu more turns this red.
    fw, fl = 5.0, 10.0
    _box(clean, tf, 0.0, 0.0, fw, fl)
    _via(clean, v4, TFR_D1, TFR_D2)
    _box(clean, m5, 0.0, -0.20, fw, TFR_D2 + VIA + TFR_F2)
    _via(clean, v4, TFR_D1, fl - TFR_D2 - VIA)
    _box(clean, m5, 0.0, fl - TFR_D2 - VIA - TFR_F2, fw, fl + 0.20)
    _text(clean, tx, 0.0, fl + 0.7, "TFR.d1/d2/f1/f2 PASS (exact limits)")

    # TFR.c PASS: two films exactly 0.60 apart.
    ox = STRIDE
    _box(clean, tf, ox, 0.0, ox + 5.0, 5.0)
    _box(clean, tf, ox, 5.0 + TFR_C, ox + 5.0, 10.0 + TFR_C)
    _text(clean, tx, ox, 11.3, "TFR.c PASS (space 0.60)")

    # TFR.e PASS: Metal4 exactly 0.60 from the film.
    ox = 2 * STRIDE
    _box(clean, tf, ox, 0.0, ox + 5.0, 5.0)
    _box(clean, m4, ox + 5.0 + TFR_E, 0.0, ox + 7.0, 5.0)
    _text(clean, tx, ox, 5.5, "TFR.e PASS (space 0.60)")

    # TFR.a / TFR.b PASS: the smallest legal device, 2.50 by 3.50.
    ox = 3 * STRIDE
    _box(clean, tf, ox, 0.0, ox + TFR_A, TFR_B)
    _text(clean, tx, ox, 4.0, "TFR.a/b PASS (2.50 x 3.50)")

    # TFR.a1 / TFR.b1 PASS: the largest legal device, 20.00 by 100.00.
    ox = 4 * STRIDE
    _box(clean, tf, ox, 0.0, ox + TFR_A1, TFR_B1)
    _text(clean, tx, ox, 100.5, "TFR.a1/b1 PASS (20 x 100)")

    # Plain Via4 between Metal4 and Metal5, no film anywhere near. TFR.d1/d2 carry
    # no no-landing branch on purpose; if one were ever added, every ordinary via in
    # the design would start reporting and this structure would go red first.
    ox = 5 * STRIDE
    _via(clean, v4, ox, 0.0)
    _landing(clean, m4, ox, 0.0, 0.10, 0.10, 0.10, 0.10)
    _landing(clean, m5, ox, 0.0, 0.10, 0.10, 0.10, 0.10)
    _text(clean, tx, ox, 1.0, "plain Via4 PASS (no film)")

    return layout


def main():
    out = Path(__file__).resolve().parent / "tfr.gds"
    layout = build()
    layout.write(str(out))
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
