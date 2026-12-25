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
__version__ = '$Revision: #3 $'

from cni.dlo import *
from .utility_functions import *
from .geometry import *
from .cmim_limits import cmim_refusal
from .terminal_stack import FLAGS, drawStack, stackPlan, stackRulesAsked


def nm(um):
    return int(round(um * 1000))


class cmim(DloGen):

    @classmethod
    def defineParamSpecs(self, specs):
        # define parameters and default values
        techparams = specs.tech.getTechParams()

        CDFVersion = techparams['CDFVersion']
        minLW      = techparams['cmim_minLW']
        defLW      = techparams['cmim_defLW']
        caspec     = techparams['cmim_caspec']
        cmax       = techparams['cmim_maxC']
        model      = techparams['cmim_model']

        specs('cdf_version', CDFVersion, 'CDF Version')
        specs('Display', 'Selected', 'Display', ChoiceConstraint(['All', 'Selected']))
        specs('Calculate', 'w&l', 'Calculate', ChoiceConstraint(['C', 'w', 'l', 'w&l']))
        specs('model', model, 'Model name')

        C = CbCapCalc('C', 0, Numeric(defLW), Numeric(defLW), 'cmim')
        specs('C', eng_string(C), 'C')

        specs('w', defLW, 'Width')
        specs('l', defLW, 'Length')

        specs('Cspec', caspec, 'Cspec [F/sqm]')
        specs('Wmin', minLW, 'Wmin')
        specs('Lmin', minLW, 'Lmin')
        specs('Cmax', cmax, 'Cmax')

        specs('ic', '', 'Initial condition')
        specs('m', '1', 'Multiplier')
        specs('trise', '', 'Temp rise from ambient')
        specs('topMetalTerminals', 'nil', 'Both terminals on TopMetal1', ChoiceConstraint(list(FLAGS)))

    def setupParams(self, params):
        # process parameter values entered by user
        self.w = Numeric(params['w']) * 1e6
        self.l = Numeric(params['l']) * 1e6
        # A plate the DRC would reject is not drawn, and not clamped either:
        # a clamped plate would carry a capacitance nobody asked for.
        refusal = cmim_refusal(self.w, self.l)
        if refusal is not None:
            raise ValueError(refusal)
        self.C = eng_string(CbCapCalc('C', 0, params['l'], params['w'], 'cmim'))
        self.techparams = self.tech.getTechParams()
        self.stackRules = stackRulesAsked(
            'cmim', params['topMetalTerminals'], nm(self.l + 2 * self.techparams['Mim_c']))

    def genLayout(self):
        # getGridResolution() returns 0.0 here, exactly as in the
        # IHP-Open-PDK reference implementation; GridFix() therefore works
        # on the 'grid' tech parameter fallback. Kept for parity.
        self.grid = self.tech.getGridResolution()
        self.epsilon = self.techparams['epsilon1']

        self.generateVias()

        # generate rectangle layout
        x1 = self.techparams['Mim_d']-self.techparams['TV1_d']+self.xoffset
        x2 = self.xcont_cnt
        y1 = self.techparams['Mim_d']-self.techparams['TV1_d']+self.yoffset
        y2 = self.ycont_cnt

        # The via-array extent alone can leave TopMetal1 narrower than the
        # TM1.a minimum width: on an axis at 1.14 um it lands on 1.26 um, which
        # our own DRC deck (5_22_topmetal1.drc, TM1_a = 1.64) rejects. Grow
        # the box symmetrically to TM1_a in each direction independently, so
        # a rectangular cmim only widens on the axis that is short.
        tm1_min = self.techparams['TM1_a']

        tm1_min_x1 = GridFix((self.w - tm1_min) / 2)
        tm1_min_y1 = GridFix((self.l - tm1_min) / 2)
        tm1_min_x2 = tm1_min_x1 + tm1_min
        tm1_min_y2 = tm1_min_y1 + tm1_min

        caplayerBBox = Box(0, 0, self.w, self.l)
        topMetalBBox = Box(
            min(x1, tm1_min_x1),
            min(y1, tm1_min_y1),
            max(x2, tm1_min_x2),
            max(y2, tm1_min_y2),
        )
        bottomMetalBBox = Box(-self.techparams['Mim_c'], -self.techparams['Mim_c'], self.w + self.techparams['Mim_c'], self.l + self.techparams['Mim_c'])

        if self.stackRules:
            # The way up for MINUS: a bar of TopMetal1 along the right side,
            # TM1.b away from the top plate, with the bottom plate under it.
            low, high = nm(bottomMetalBBox.bottom), nm(bottomMetalBBox.top)
            stack = stackPlan(self.stackRules, nm(topMetalBBox.right) + self.stackRules['TM1_b'],
                              low, high - low, upright=True)
            self.stackBar = drawStack(stack)
            bottomMetalBBox = Box(bottomMetalBBox.left, bottomMetalBBox.bottom,
                                  stack.bar[2] / 1000.0, bottomMetalBBox.top)

        Rect(Layer('MIM'), caplayerBBox)
        self.bottomMetal = Rect(Layer('Metal5'), bottomMetalBBox)
        self.topMetal= Rect(Layer('TopMetal1'), topMetalBBox)

        labell = min(self.l, self.w)/10.0
        self.createPins(labell)

        # now draw the label
        labeltext = 'c='+self.C
        labelpos = Point(self.w/2, self.l/2)
        dbCreateLabel(self, Layer('TEXT'), labelpos, labeltext, 'lowerCenter', 'R90', Font.EURO_STYLE, labell)
        dbCreateLabel(self, Layer('TEXT'), labelpos, 'cmim', 'upperCenter', 'R90', Font.EURO_STYLE, labell)

    def createPins(self, height):
        # The rim around the TopMetal1 plate is bottom plate only, so MINUS is
        # named there, or on its bar of TopMetal1 when the cell draws one. PLUS
        # is named a quarter up the plate, clear of the text with the value.
        # Both texts are on TEXT: the LVS takes net names from the text purpose
        # of the metals.
        MkPin(self, 'PLUS', 0, self.topMetal.getBBox(), Layer('TopMetal1','pin'))
        if self.stackRules:
            minus, minusLayer = self.stackBar.getBBox(), 'TopMetal1'
            minusAt = Point(GridFix((minus.left + minus.right)/2), GridFix(self.l/2))
        else:
            minus, minusLayer = self.bottomMetal.getBBox(), 'Metal5'
            minusAt = Point(self.w/2, -self.techparams['Mim_c']/2)
        MkPin(self, 'MINUS', 1, minus, Layer(minusLayer,'pin'))
        for name, at in (('PLUS', Point(self.w/2, GridFix(self.l/4))), ('MINUS', minusAt)):
            dbCreateLabel(self, Layer('TEXT'), at, name, 'centerCenter', 'R0', Font.EURO_STYLE, height)

    def generateVias(self):
        cont_over = self.techparams['Mim_d']
        cont_dist = 0.84
        cont_size = self.techparams['TV1_a']

        # how many vias?
        xanz = fix((self.w-cont_over-cont_over+cont_dist)/(cont_size+cont_dist)+self.epsilon)
        # width for vias
        w1 = xanz*(cont_size+cont_dist)-cont_dist+cont_over+cont_over
        # offset to first via
        self.xoffset=GridFix((self.w-w1)/2)

        yanz = fix((self.l-cont_over-cont_over+cont_dist)/(cont_size+cont_dist)+self.epsilon)
        l1=yanz*(cont_size+cont_dist)-cont_dist+cont_over+cont_over
        self.yoffset=GridFix((self.l-l1)/2)

        ycont_cnt=cont_over+self.yoffset
        # draw vias
        while ycont_cnt+cont_size+cont_over <= self.l+self.epsilon:
            xcont_cnt=cont_over+self.xoffset
            while xcont_cnt+cont_size+cont_over <= self.w+self.epsilon:
                via = Box(xcont_cnt, ycont_cnt, xcont_cnt+cont_size, ycont_cnt+cont_size)
                Rect(Layer('Vmim'), via)
                xcont_cnt=xcont_cnt+cont_size+cont_dist

            ycont_cnt=ycont_cnt+cont_size+cont_dist

        # TopMetal1
        self.xcont_cnt=xcont_cnt+self.techparams['TV1_d']-cont_dist
        self.ycont_cnt=ycont_cnt+self.techparams['TV1_d']-cont_dist
