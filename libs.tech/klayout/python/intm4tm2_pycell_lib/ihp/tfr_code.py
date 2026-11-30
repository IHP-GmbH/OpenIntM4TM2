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
# width and overhangs it at the ends, so a terminal can be routed to.  The
# cell draws no Metal4: Metal4 may neither touch the film nor run under it.
#
# The geometry is built to the rules of the tfr deck (tfr.drc), whose values
# this cell reads from intm4tm2_tech.json:
#
#     TFR.a  / TFR.a1    min / max film width                tfr_minW / tfr_maxW
#     TFR.b  / TFR.b1    min / max film length               tfr_minL / tfr_maxL
#     TFR.d1 / TFR.d2    film enclosure of Via4, side / end  Tfr_d1 / Tfr_d2
#     TFR.f1 / TFR.f2    Metal5 enclosure of Via4, side/end  Tfr_f1 / Tfr_f2
#
# Three of the rules belong to the design that places the device rather than
# to the cell: TFR.c (film to film), TFR.e (film to Metal4) and TFR.g (global
# film density).
#
# Resistance of the body, lengths in um:
#
#     R = tfr_rspec * l / (w + tfr_lwd)
#
# which is the expression of the tfr model card (libs.tech/ngspice/models).
# The contact rows are sized by geometry, not by a resistance target.
#
########################################################################
__version__ = '$Revision: #1 $'

from cni.dlo import *
from .utility_functions import *
from .geometry import *

# How far Metal5 reaches past the end of the film.  The rules only set a lower
# bound on it, through TFR.f2 on the outer edge of the via row; this is that
# bound, so the landing ends where the endcap enclosure allows it to.
M5_OVERHANG = 0.20


def CbTfrCalc(calc, r, l, w, techparams):
    """Body resistance of the film, lengths in um and resistance in Ohm.

    'R' returns the resistance of a given w and l; 'l' and 'w' return the
    dimension that produces the requested r.
    """
    rspec = float(techparams['tfr_rspec'])
    lwd = float(techparams['tfr_lwd'])

    if calc == 'R':
        return rspec * l / (w + lwd)
    if calc == 'l':
        return r * (w + lwd) / rspec
    if calc == 'w':
        return rspec * l / r - lwd

    raise ValueError('CbTfrCalc: calc must be R, l or w, got %r' % (calc,))


class tfr(DloGen):

    @classmethod
    def defineParamSpecs(self, specs):
        # define parameters and default values
        techparams = specs.tech.getTechParams()

        CDFVersion = techparams['CDFVersion']

        defW = float(techparams['tfr_minW'])
        defL = float(techparams['tfr_minL'])

        specs('cdf_version', CDFVersion, 'CDF Version')
        specs('Display', 'Selected', 'Display', ChoiceConstraint(['All', 'Selected']))
        specs('model', techparams['tfr_model'], 'Model name')

        R = CbTfrCalc('R', 0, defL, defW, techparams)
        specs('R', eng_string(R), 'R (from w and l)')

        specs('w', eng_string(defW * 1e-6), 'Width')
        specs('l', eng_string(defL * 1e-6), 'Length')
        specs('contactRows', '1', 'Contact rows per terminal')

        specs('Rspec', techparams['tfr_rspec'], 'Rspec [Ohm/sq]')
        specs('Wmin', techparams['tfr_minW'], 'Wmin [um]')
        specs('Wmax', techparams['tfr_maxW'], 'Wmax [um]')
        specs('Lmin', techparams['tfr_minL'], 'Lmin [um]')
        specs('Lmax', techparams['tfr_maxL'], 'Lmax [um]')
        specs('tc1', techparams['tfr_tc1'], 'tc1 [1/K]')

        specs('m', '1', 'Multiplier')
        specs('trise', '', 'Temp rise from ambient')

    def setupParams(self, params):
        # process parameter values entered by user
        techparams = self.tech.getTechParams()
        self.minW = float(techparams['tfr_minW'])
        self.maxW = float(techparams['tfr_maxW'])
        self.minL = float(techparams['tfr_minL'])
        self.maxL = float(techparams['tfr_maxL'])
        eps = float(techparams['epsilon1'])

        self.w = Numeric(params['w']) * 1e6
        self.l = Numeric(params['l']) * 1e6
        self.contactRows = max(1, int(Numeric(params['contactRows'])))

        # TFR.a/a1 and TFR.b/b1.  Out of that window the device is no longer
        # the one the model describes, so this is an error rather than a
        # silent clamp: clamping would report an R the layout does not have.
        if self.w < self.minW - eps or self.w > self.maxW + eps:
            raise ValueError('tfr: w=%g um is outside the %g to %g um range'
                             % (self.w, self.minW, self.maxW))
        if self.l < self.minL - eps or self.l > self.maxL + eps:
            raise ValueError('tfr: l=%g um is outside the %g to %g um range'
                             % (self.l, self.minL, self.maxL))

        self.R = eng_string(CbTfrCalc('R', 0, self.l, self.w, techparams))

    def genLayout(self):
        # getGridResolution() returns 0.0 here, exactly as in the
        # IHP-Open-PDK reference implementation; GridFix() therefore works
        # on the 'grid' tech parameter fallback.  Kept for parity with cmim.
        self.grid = self.tech.getGridResolution()
        self.techparams = self.tech.getTechParams()
        self.epsilon = self.techparams['epsilon1']

        Rect(Layer('ThinFilmRes'), Box(0, 0, self.w, self.l))

        self.generateVias()
        self.createPins()

        # now draw the label
        labeltext = 'r=' + self.R
        labell = min(self.l, self.w) / 10.0
        labelpos = Point(self.w / 2, self.l / 2)
        dbCreateLabel(self, Layer('TEXT'), labelpos, labeltext, 'lowerCenter', 'R90', Font.EURO_STYLE, labell)
        dbCreateLabel(self, Layer('TEXT'), labelpos, 'tfr', 'upperCenter', 'R90', Font.EURO_STYLE, labell)

    def createPins(self):
        self.addPin('PLUS', 'PLUS', self.plusMetal.getBBox(), Layer('Metal5', 'pin'))
        self.addPin('MINUS', 'MINUS', self.minusMetal.getBBox(), Layer('Metal5', 'pin'))

    def generateVias(self):
        tp = self.techparams
        viaSize = tp['Vn_a']
        viaSpace = tp['Vn_b']
        # Min Via4 space inside arrays larger than 3x3 (V4.b1).  Used between
        # contact rows, so that a terminal stays legal however many cuts the
        # width takes.
        rowSpace = tp['Vn_b1']
        # Min Metal5 space (M5.b): what the two landings keep from each other,
        # and therefore what limits the number of contact rows on a short body.
        m5Space = tp['Mn_b']
        d1, d2 = tp['Tfr_d1'], tp['Tfr_d2']
        f1, f2 = tp['Tfr_f1'], tp['Tfr_f2']

        # Cuts across the width, as many as TFR.d1 leaves room for, centred so
        # both side enclosures come out the same.  GridFix rounds down, which
        # can only move the row further inside the film.
        colPitch = viaSize + viaSpace
        avail = self.w - 2 * d1
        cols = fix((avail + viaSpace) / colPitch + self.epsilon)
        if cols < 1:
            raise ValueError('tfr: w=%g um takes no Via4 row' % self.w)

        usedX = cols * viaSize + (cols - 1) * viaSpace
        x0 = GridFix(d1 + (avail - usedX) / 2.0)

        # Rows along the length.  The two landings have to keep M5.b from each
        # other, which is what caps the row count on a short body.
        rowPitch = viaSize + rowSpace
        maxStack = (self.l - m5Space) / 2.0 - d2 - f2
        maxRows = fix((maxStack + rowSpace) / rowPitch + self.epsilon)
        if maxRows < 1:
            raise ValueError('tfr: l=%g um takes no contact row' % self.l)
        if self.contactRows > maxRows:
            self.contactRows = maxRows

        usedY = self.contactRows * viaSize + (self.contactRows - 1) * rowSpace

        plusBase = GridFix(d2)
        minusBase = GridFix(self.l - d2 - usedY)

        for base in (plusBase, minusBase):
            for row in range(self.contactRows):
                y = GridFix(base + row * rowPitch)
                for col in range(cols):
                    x = GridFix(x0 + col * colPitch)
                    Rect(Layer('Via4'), Box(x, y, x + viaSize, y + viaSize))

        # Metal5 landings, derived from where the cuts actually landed rather
        # than from where they were asked to go.  Flush with the film across
        # the width: the cuts sit TFR.d1 inside the film edge and TFR.f1 is
        # the same value, so a flush landing already meets the side enclosure.
        m5Left = min(0.0, x0 - f1)
        m5Right = max(self.w, x0 + usedX + f1)

        self.plusMetal = Rect(Layer('Metal5'),
                              Box(m5Left, min(-M5_OVERHANG, plusBase - f2),
                                  m5Right, plusBase + usedY + f2))
        self.minusMetal = Rect(Layer('Metal5'),
                               Box(m5Left, minusBase - f2,
                                   m5Right, max(self.l + M5_OVERHANG, minusBase + usedY + f2)))
