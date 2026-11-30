########################################################################
#
# Copyright 2026 IHP PDK Authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#    https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
########################################################################
#
# Thin film resistor for the IntM4TM2 interposer.
#
# The body is a w by l rectangle on ThinFilmRes, which sits at the Metal4
# level.  Current runs along l: each end of the body carries rows of Via4 up
# to a Metal5 landing, and those two landings are the terminals PLUS (at
# y = 0) and MINUS (at y = l).  Metal5 is flush with the film across the
# width and reaches 0.2 um past each end of it, so a terminal can be routed
# to.  The cell draws no Metal4: Metal4 may neither touch the film nor run
# under it.
#
# The geometry is built to the rules of the tfr deck (tfr.drc), read from the
# same rule file the deck reads (interposer_tech_default.json):
#
#     TFR.a  / TFR.a1    min / max film width                Tfr_a  / Tfr_a1
#     TFR.b  / TFR.b1    min / max film length               Tfr_b  / Tfr_b1
#     TFR.d1 / TFR.d2    film enclosure of Via4, side / end  Tfr_d1 / Tfr_d2
#     TFR.f1 / TFR.f2    Metal5 enclosure of Via4, side/end  Tfr_f1 / Tfr_f2
#
# and to the Via4 and Metal5 rules the cuts and landings fall under (V4.a,
# V4.b, V4.b1, M5.b, M5.e, M5.f).  Three of the tfr rules belong to the design
# that places the device rather than to the cell: TFR.c (film to film), TFR.e
# (film to Metal4) and TFR.g (global film density).
#
# The label states the resistance of the body, lengths in um:
#
#     R = tfr_rspec * l / (w + tfr_lwd)
#
# with tfr_rspec (sheet resistance, Ohm/sq) and tfr_lwd (width bias) from
# intm4tm2_tech.json.  No simulation model ships with the cell yet.
#
# Geometry is computed in integer nm, so every edge lands on the 5 nm grid.
#
########################################################################
__version__ = '$Revision: #1 $'

import json
import os

from cni.dlo import *
from .utility_functions import *
from .geometry import *

RULES_FILE = os.path.normpath(os.path.join(
    os.path.dirname(os.path.realpath(__file__)), '..', '..', '..',
    'tech', 'drc', 'rule_decks', 'interposer_tech_default.json'))
RULE_KEYS = ('Tfr_a', 'Tfr_a1', 'Tfr_b', 'Tfr_b1', 'Tfr_d1', 'Tfr_d2', 'Tfr_f1', 'Tfr_f2',
             'Vn_a', 'Vn_b', 'Vn_b1', 'Mn_b', 'Mn_e', 'Mn_e_w', 'Mn_e_cr',
             'Mn_f', 'Mn_f_w', 'Mn_f_cr')
GRID_NM = 5

# How far each Metal5 landing reaches past its end of the film.  A routing
# choice, not a rule: TFR.f2 alone would stop the landing 0.10 um past the
# film, since the outer cut row sits TFR.d2 inside it.
M5_OVERHANG_NM = 200


def loadTfrRules():
    """Rule values the cell is drawn to, in integer nm.  A missing file or key,
    or a value off the 5 nm grid, raises."""
    with open(RULES_FILE, 'r') as rulesFile:
        rules = json.load(rulesFile)['rules']
    missing = [key for key in RULE_KEYS if key not in rules]
    if missing:
        raise ValueError(f"tfr: the technology file {RULES_FILE} lacks {', '.join(missing)}. Nothing is drawn.")
    values = {key: int(round(rules[key] * 1000)) for key in RULE_KEYS}
    for key, nm in values.items():
        if abs(rules[key] * 1000 - nm) > 1e-6 or nm % GRID_NM or nm <= 0:
            raise ValueError(f"tfr: {key}={rules[key]} is not a positive multiple of {GRID_NM} nm. Nothing is drawn.")
    return values


def tfrResistance(w, l, techparams):
    """Body resistance in Ohm of a film w by l um."""
    return float(techparams['tfr_rspec']) * l / (w + float(techparams['tfr_lwd']))


def toNm(value, name):
    """A length parameter such as '2.5u' in integer nm; off the grid raises."""
    um = Numeric(value) * 1e6
    nm = int(round(um * 1000))
    if abs(um * 1000 - nm) > 1e-3 or nm % GRID_NM:
        raise ValueError(f"tfr: {name}={um:g} um is not on the {GRID_NM} nm grid. Nothing is drawn.")
    return nm


def metal5Space(rules, height, run):
    """Minimum space between the two landings, each `height` nm tall, facing
    each other over a run of `run` nm: M5.b, or the wide-metal space M5.e or
    M5.f once the landings are wide and long enough for those to apply.  The
    thresholds are taken inclusively, so the cell never sits on the edge of
    a rule's condition."""
    if height >= rules['Mn_f_w'] and run >= rules['Mn_f_cr']:
        return rules['Mn_f']
    if height >= rules['Mn_e_w'] and run >= rules['Mn_e_cr']:
        return rules['Mn_e']
    return rules['Mn_b']


def plan(rules, w, l, rowsAsked):
    """Where the cuts go, for a film w by l nm.

    Returns (cols, rows, x0, colPitch, rowPitch, plusY, minusY, rowStack):
    cut columns across the width from x0, rows per terminal, the y of the
    lowest row of each terminal, and the height of one terminal's rows.
    """
    viaSize, viaSpace, rowSpace = rules['Vn_a'], rules['Vn_b'], rules['Vn_b1']
    d1, d2, f2 = rules['Tfr_d1'], rules['Tfr_d2'], rules['Tfr_f2']

    # Cuts across the width, as many as TFR.d1 leaves room for, centred so the
    # two side enclosures differ by one grid step at most.
    colPitch = viaSize + viaSpace
    avail = w - 2 * d1
    cols = (avail + viaSpace) // colPitch
    if cols < 1:
        raise ValueError('tfr: w=%g um leaves no room for a Via4 cut. Nothing is drawn.' % (w / 1000.0))
    usedX = cols * viaSize + (cols - 1) * viaSpace
    x0 = d1 + (avail - usedX) // 2 // GRID_NM * GRID_NM

    # Rows along the length.  Between rows the space is V4.b1, the array
    # space, so a terminal stays legal however many cuts it holds.  The row
    # count is cut back until the two landings keep their Metal5 space, which
    # grows with the landings (M5.e, M5.f).
    rowPitch = viaSize + rowSpace
    rows = max(1, rowsAsked)
    while rows >= 1:
        rowStack = rows * viaSize + (rows - 1) * rowSpace
        landing = M5_OVERHANG_NM + d2 + rowStack + f2
        gap = l - 2 * (d2 + rowStack + f2)
        if gap >= metal5Space(rules, landing, w):
            break
        rows -= 1
    if rows < 1:
        raise ValueError('tfr: l=%g um leaves no room for a contact row at each end. Nothing is drawn.' % (l / 1000.0))

    return cols, rows, x0, colPitch, rowPitch, d2, l - d2 - rowStack, rowStack


class tfr(DloGen):

    @classmethod
    def defineParamSpecs(self, specs):
        rules = loadTfrRules()

        specs('w', eng_string(rules['Tfr_a'] * 1e-9), 'Width')
        specs('l', eng_string(rules['Tfr_b'] * 1e-9), 'Length')
        specs('contactRows', '1', 'Contact rows per terminal')

    def setupParams(self, params):
        # process parameter values entered by user
        self.rules = loadTfrRules()
        rules = self.rules

        self.w = toNm(params['w'], 'w')
        self.l = toNm(params['l'], 'l')
        self.contactRows = int(Numeric(params['contactRows']))

        # TFR.a/a1 and TFR.b/b1.  Out of that window the device is no longer
        # the one the rules describe, so this is an error rather than a silent
        # clamp: clamping would label a resistance the layout does not have.
        if not rules['Tfr_a'] <= self.w <= rules['Tfr_a1']:
            raise ValueError('tfr: w=%g um is outside the allowed range, %g to %g um. Nothing is drawn.'
                             % (self.w / 1000.0, rules['Tfr_a'] / 1000.0, rules['Tfr_a1'] / 1000.0))
        if not rules['Tfr_b'] <= self.l <= rules['Tfr_b1']:
            raise ValueError('tfr: l=%g um is outside the allowed range, %g to %g um. Nothing is drawn.'
                             % (self.l / 1000.0, rules['Tfr_b'] / 1000.0, rules['Tfr_b1'] / 1000.0))

        self.R = eng_string(tfrResistance(self.w / 1000.0, self.l / 1000.0, self.tech.getTechParams()))

    def genLayout(self):
        rules = self.rules
        um = lambda nm: nm / 1000.0
        cols, rows, x0, colPitch, rowPitch, plusY, minusY, rowStack = plan(
            rules, self.w, self.l, self.contactRows)
        viaSize = rules['Vn_a']
        f2 = rules['Tfr_f2']

        Rect(Layer('ThinFilmRes'), Box(0, 0, um(self.w), um(self.l)))

        for base in (plusY, minusY):
            for row in range(rows):
                y = base + row * rowPitch
                for col in range(cols):
                    x = x0 + col * colPitch
                    Rect(Layer('Via4'), Box(um(x), um(y), um(x + viaSize), um(y + viaSize)))

        # Metal5 landings, flush with the film across the width: the cuts sit
        # at least TFR.d1 inside the film edge and TFR.f1 is the same value,
        # so a flush landing already meets the side enclosure.
        plus = Rect(Layer('Metal5'), Box(0, um(-M5_OVERHANG_NM), um(self.w), um(plusY + rowStack + f2)))
        minus = Rect(Layer('Metal5'), Box(0, um(minusY - f2), um(self.w), um(self.l + M5_OVERHANG_NM)))

        self.addPin('PLUS', 'PLUS', plus.getBBox(), Layer('Metal5', 'pin'))
        self.addPin('MINUS', 'MINUS', minus.getBBox(), Layer('Metal5', 'pin'))

        labell = um(min(self.l, self.w)) / 10.0
        labelpos = Point(um(self.w) / 2, um(self.l) / 2)
        dbCreateLabel(self, Layer('TEXT'), labelpos, 'r=' + self.R, 'lowerCenter', 'R90', Font.EURO_STYLE, labell)
        dbCreateLabel(self, Layer('TEXT'), labelpos, 'tfr', 'upperCenter', 'R90', Font.EURO_STYLE, labell)
