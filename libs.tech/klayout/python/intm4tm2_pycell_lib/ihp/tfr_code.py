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
# V4.b, V4.b1, and the Metal5 space between the landings: M5.e, which every
# landing is wide and long enough for, or M5.f once both pass 10 um).  Three of the tfr rules belong to the design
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

from collections import namedtuple

from cni.dlo import *
from .utility_functions import *
from .geometry import *
from .rule_values import GRID_NM, RULES_FILE, loadRulesNm

RULE_KEYS = ('Tfr_a', 'Tfr_a1', 'Tfr_b', 'Tfr_b1', 'Tfr_d1', 'Tfr_d2', 'Tfr_f1', 'Tfr_f2',
             'Vn_a', 'Vn_b', 'Vn_b1', 'Mn_b', 'Mn_e', 'Mn_e_w', 'Mn_e_cr',
             'Mn_f', 'Mn_f_w', 'Mn_f_cr')
# The wide-metal thresholds are only compared against, never drawn.
DRAWN_KEYS = tuple(key for key in RULE_KEYS if not key.endswith(('_w', '_cr')))

# How far each Metal5 landing reaches past its end of the film.  A routing
# choice, not a rule: TFR.f2 alone would stop the landing 0.10 um past the
# film, since the outer cut row sits TFR.d2 inside it.
M5_OVERHANG_NM = 200

# Where the cuts and the two landings go, all in nm: cuts is a list of
# (left, bottom, right, top) boxes, plus and minus the two Metal5 landings.
Plan = namedtuple('Plan', 'rows cuts plus minus')


def refuse(message):
    """The error a cell raises when it will not draw: setupParams and genLayout
    leave the cell empty and print it."""
    return ValueError(f"tfr: {message}. Nothing is drawn.")


def loadTfrRules():
    """Rule values the cell is drawn to, in integer nm, from the rule file the
    DRC reads."""
    return loadRulesNm(RULES_FILE, RULE_KEYS, 'tfr', DRAWN_KEYS)


def toNm(value, name):
    """A length parameter such as '2.5u' in integer nm; off the grid raises."""
    um = Numeric(value) * 1e6
    nm = int(round(um * 1000))
    if abs(um * 1000 - nm) > 1e-3 or nm % GRID_NM:
        raise refuse(f"{name}={um:g} um is not on the {GRID_NM} nm grid")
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
    """The cuts and landings for a film w by l nm with up to rowsAsked rows of
    cuts at each end."""
    viaSize, viaSpace, rowSpace = rules['Vn_a'], rules['Vn_b'], rules['Vn_b1']
    d1, d2, f2 = rules['Tfr_d1'], rules['Tfr_d2'], rules['Tfr_f2']

    # Cuts across the width, as many as TFR.d1 leaves room for, centred so the
    # two side enclosures differ by one grid step at most.
    colPitch = viaSize + viaSpace
    avail = w - 2 * d1
    cols = (avail + viaSpace) // colPitch
    if cols < 1:
        raise refuse('w=%g um leaves no room for a Via4 cut' % (w / 1000.0))
    usedX = cols * viaSize + (cols - 1) * viaSpace
    x0 = d1 + (avail - usedX) // (2 * GRID_NM) * GRID_NM

    # Rows along the length.  Between rows the space is V4.b1, the array
    # space, so a terminal stays legal however many cuts it holds.  The row
    # count starts at what the length holds with the smallest Metal5 space
    # and is cut back until the two landings keep the space their size calls
    # for, which grows with the landings (M5.e, M5.f).
    rowPitch = viaSize + rowSpace
    fits = (l - rules['Mn_b'] - 2 * (d2 + f2) + 2 * rowSpace) // (2 * rowPitch)
    for rows in range(min(rowsAsked, fits), 0, -1):
        rowStack = rows * viaSize + (rows - 1) * rowSpace
        landing = M5_OVERHANG_NM + d2 + rowStack + f2
        gap = l - 2 * (d2 + rowStack + f2)
        if gap >= metal5Space(rules, landing, w):
            break
    else:
        raise refuse('l=%g um leaves no room for a contact row at each end' % (l / 1000.0))

    cuts = []
    for base in (d2, l - d2 - rowStack):
        for row in range(rows):
            y = base + row * rowPitch
            for col in range(cols):
                x = x0 + col * colPitch
                cuts.append((x, y, x + viaSize, y + viaSize))
    # Metal5 landings, flush with the film across the width, which already
    # meets TFR.f1 while it is no larger than TFR.d1 (both 0.07 um); if a rule
    # file made it larger, the landings widen past the film to keep it.
    left = min(0, x0 - rules['Tfr_f1'])
    right = max(w, x0 + usedX + rules['Tfr_f1'])
    plus = (left, -M5_OVERHANG_NM, right, d2 + rowStack + f2)
    minus = (left, l - d2 - rowStack - f2, right, l + M5_OVERHANG_NM)
    return Plan(rows, cuts, plus, minus)


class tfr(DloGen):

    @classmethod
    def defineParamSpecs(self, specs):
        # Literal defaults, the smallest film: reading the rule file here would
        # stop the whole library from loading if the file were broken.
        specs('w', '2.5u', 'Width')
        specs('l', '3.5u', 'Length')
        specs('contactRows', '1', 'Contact rows per terminal')

    def setupParams(self, params):
        # process parameter values entered by user
        self.rules = rules = loadTfrRules()

        self.w = toNm(params['w'], 'w')
        self.l = toNm(params['l'], 'l')
        self.contactRows = int(Numeric(params['contactRows']))

        # TFR.a/a1 and TFR.b/b1.  Out of that window the device is no longer
        # the one the rules describe, so this is an error rather than a silent
        # clamp: clamping would label a resistance the layout does not have.
        if not rules['Tfr_a'] <= self.w <= rules['Tfr_a1']:
            raise refuse('w=%g um is outside the allowed range, %g to %g um'
                         % (self.w / 1000.0, rules['Tfr_a'] / 1000.0, rules['Tfr_a1'] / 1000.0))
        if not rules['Tfr_b'] <= self.l <= rules['Tfr_b1']:
            raise refuse('l=%g um is outside the allowed range, %g to %g um'
                         % (self.l / 1000.0, rules['Tfr_b'] / 1000.0, rules['Tfr_b1'] / 1000.0))
        if self.contactRows < 1:
            raise refuse('contactRows=%d is below 1' % self.contactRows)

        techparams = self.tech.getTechParams()
        rspec, lwd = float(techparams['tfr_rspec']), float(techparams['tfr_lwd'])
        self.R = eng_string(rspec * (self.l / 1000.0) / (self.w / 1000.0 + lwd))

    def genLayout(self):
        layout = plan(self.rules, self.w, self.l, self.contactRows)

        def rect(layer, box):
            left, bottom, right, top = box
            return Rect(layer, Box(left / 1000.0, bottom / 1000.0, right / 1000.0, top / 1000.0))

        rect(Layer('ThinFilmRes'), (0, 0, self.w, self.l))
        for cut in layout.cuts:
            rect(Layer('Via4'), cut)
        plus = rect(Layer('Metal5'), layout.plus)
        minus = rect(Layer('Metal5'), layout.minus)

        self.addPin('PLUS', 'PLUS', plus.getBBox(), Layer('Metal5', 'pin'))
        self.addPin('MINUS', 'MINUS', minus.getBBox(), Layer('Metal5', 'pin'))

        labell = min(self.l, self.w) / 10000.0
        labelpos = Point(self.w / 2000.0, self.l / 2000.0)
        dbCreateLabel(self, Layer('TEXT'), labelpos, 'r=' + self.R, 'lowerCenter', 'R90', Font.EURO_STYLE, labell)
        dbCreateLabel(self, Layer('TEXT'), labelpos, 'tfr', 'upperCenter', 'R90', Font.EURO_STYLE, labell)
