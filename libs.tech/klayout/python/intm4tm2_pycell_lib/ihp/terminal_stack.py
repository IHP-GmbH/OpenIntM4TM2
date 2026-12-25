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
# A way up from Metal5 to TopMetal1 for a terminal of a device cell.
#
# The plate of the cmim and the two ends of the tfr are on Metal5, which a
# router that works on the top metals does not reach. The stack is a bar of
# TopMetal1 over Metal5 with one line of TopVia1 cuts along it. The cell draws
# Metal5 under the whole bar.
#
# The bar is as wide as TM1.a asks, or as its cut and the enclosures ask if
# that is more, and carries as many cuts as its length holds (TV1.a, TV1.b,
# TV1.c, TV1.d). Everything is in integer nm.
#
########################################################################

from collections import namedtuple

from cni.dlo import *
from .rule_values import GRID_NM, RULES_FILE, loadRulesNm

STACK_KEYS = ('TV1_a', 'TV1_b', 'TV1_c', 'TV1_d', 'TM1_a', 'TM1_b')

# Text and not a boolean: a cell with a parameter callback gets its values back
# from Tcl, where the vendored API turns the text "False" into True.
FLAGS = ('nil', 't')

# The bar and its cuts as boxes (left, bottom, right, top) in nm.
Stack = namedtuple('Stack', 'bar cuts')


def stackRulesAsked(owner, flag, length):
    """None when the cell is to draw no stack ('nil'), otherwise ('t') the rule
    values it is drawn to, in integer nm, from the rule file the DRC reads.
    owner names the cell in the messages; length is that of the bar in nm."""
    if flag not in FLAGS:
        raise ValueError(f"{owner}: topMetalTerminals must be 'nil' or 't', got {flag!r}. Nothing is drawn.")
    if flag == 'nil':
        return None
    rules = loadRulesNm(RULES_FILE, STACK_KEYS, owner)
    if cutCount(rules, length) < 1:
        raise ValueError(f"{owner}: a side of {length / 1000:g} um leaves no room for a TopVia1 cut."
                         " Nothing is drawn.")
    return rules


def enclosure(rules):
    return max(rules['TV1_c'], rules['TV1_d'])


def cutCount(rules, length):
    pitch = rules['TV1_a'] + rules['TV1_b']
    return (length - 2 * enclosure(rules) + rules['TV1_b']) // pitch


def stackWidth(rules):
    """The width of the bar."""
    return max(rules['TM1_a'], rules['TV1_a'] + 2 * enclosure(rules))


def stackPlan(rules, left, bottom, length, upright):
    """The stack with its lower left corner at (left, bottom), along y when
    upright and along x otherwise. The cuts are centred on the bar."""
    size, pitch = rules['TV1_a'], rules['TV1_a'] + rules['TV1_b']
    width, count = stackWidth(rules), cutCount(rules, length)
    first = (length - (count - 1) * pitch - size) // (2 * GRID_NM) * GRID_NM
    inset = (width - size) // (2 * GRID_NM) * GRID_NM

    def box(along, across, longSide, shortSide):
        x, y, dx, dy = (across, along, shortSide, longSide) if upright else (along, across, longSide, shortSide)
        return (left + x, bottom + y, left + x + dx, bottom + y + dy)

    return Stack(box(0, 0, length, width),
                 [box(first + i * pitch, inset, size, size) for i in range(count)])


def drawStack(stack):
    """Draws the bar and its cuts. Returns the bar."""
    def rect(layer, box):
        return Rect(Layer(layer), Box(*(value / 1000.0 for value in box)))

    for cut in stack.cuts:
        rect('TopVia1', cut)
    return rect('TopMetal1', stack.bar)
