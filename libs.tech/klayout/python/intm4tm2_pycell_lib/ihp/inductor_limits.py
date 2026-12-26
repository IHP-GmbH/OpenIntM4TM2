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
"""Size limits of the inductor2 and inductor3 spiral inductors.

The PCells refuse a size the DRC would reject, or one they could only draw
after changing it, with the message inductor_refusal returns. A tool that
sizes an inductor without KLayout calls the same function, so both show one
text. This module uses the standard library only and imports nothing from its
package, so it can be loaded by its file path.

The width limits are read from the rule file the DRC reads,
interposer_tech_default.json: TM2.a (TM2_a, minimum width) and Slt.c (Slt_c,
the width from which metal needs slits; the cells draw none). The smallest
space is the cells' own, a little above TM2.b: at 2.00 um the 45 degree sides
of the crossings lose up to 10 nm to the grid and fail TM2.b. Lengths are in um.
"""

import json
import math
import os

GRID_UM = 0.005
STEP_NM = 10  # w, s and d: the cells draw half of each on either side of an axis
S_MIN_UM = 2.1
# From here on a float no longer holds every nm, so a size on the grid cannot be
# told from one off it. Both are refused as off the grid.
_FIRST_COARSE_NM = 2 ** 53

_EPSILON = 0.001  # epsilon1 of intm4tm2_tech.json: a value this close to a grid point is on it
_HERE = os.path.dirname(os.path.realpath(__file__))
RULES_FILE = os.path.normpath(os.path.join(
    _HERE, '..', '..', '..', 'tech', 'drc', 'rule_decks', 'interposer_tech_default.json'))


def _rules(path):
    with open(path, 'r') as rulesFile:
        rules = json.load(rulesFile)['rules']
    missing = [key for key in ('TM2_a', 'Slt_c') if key not in rules]
    if missing:
        raise ValueError(f"inductor: the technology file {path} lacks {', '.join(missing)}."
                         " Nothing is drawn.")
    return float(rules['TM2_a']), float(rules['Slt_c'])


def _grid(um):
    """um rounded down to the grid, as GridFix does for the cells."""
    return math.floor(um / GRID_UM + _EPSILON) * GRID_UM


def _on_step(um):
    return abs(um * 1000) < _FIRST_COARSE_NM and abs(um * 1000 / STEP_NM - round(um * 1000 / STEP_NM)) < 1e-4


def _check_cell(cell):
    if cell not in ('inductor2', 'inductor3'):
        raise ValueError(f"inductor_limits: no inductor cell is called {cell!r}")


def _um(value):
    """A length as the messages print it, with every digit that matters."""
    return f"{value:.10g}"


def minimum_diameter(cell, w_um, s_um, nr_r):
    """The smallest inner diameter, flat to flat, `cell` can draw with nr_r
    turns of width w_um and space s_um: a multiple of 0.01 um."""
    _check_cell(cell)
    w, s, nr_r = float(w_um), float(s_um), int(nr_r)
    sqrt2 = math.sqrt(2)
    if nr_r == 1:
        dmin = _grid((s + 2 * w) * (1 + sqrt2) / 2 + 0.02) * 2
    elif nr_r == 2:
        dmin = _grid((_grid(w / sqrt2 + s / 2) + _grid(s * 0.4143) + 0.02 + w) * 2 * (1 + sqrt2) + 0.01)
        if cell == 'inductor3':
            # Each lead spans s + w / 2 to s + 3 w / 2 from the axis and must end
            # on the flat, whose outer side reaches d / (2 + 2 sqrt2) + 0.4143 w.
            # With a wide s that, not the crossing, sets the diameter.
            reach = s + 1.5 * w - _grid(w * 0.4143) - 0.01
            dmin = max(dmin, math.ceil(reach / GRID_UM - _EPSILON) * GRID_UM * 2 * (1 + sqrt2))
    else:
        dmin = _grid(((_grid(w / sqrt2 + s / 2) + _grid(s * 0.4143)) * 2 + 2 * s + 4 * w) * (1 + sqrt2))
    # The cells draw d / 2 on each side of their axis, so d is a whole number
    # of steps or the octagon's vertices fall between grid points. Round up.
    return math.ceil(dmin * 1000 / STEP_NM - _EPSILON) * STEP_NM / 1000


def inductor_refusal(cell, w_um, s_um, d_um, nr_r, rules_path=RULES_FILE):
    """None when `cell` ('inductor2' or 'inductor3') may be drawn with this
    size, otherwise the message.

    The checks run in this order: step, turns, width and space, diameter. Only
    the first that fails is reported, with one line for each parameter that
    fails it. The values are taken through float(), so a number given as text,
    as a tool reads it from a file, is checked as that number. The turns have no
    upper limit, and d has none but the one all lengths have, 2**53 nm.
    """
    _check_cell(cell)
    w, s, d, turns = float(w_um), float(s_um), float(d_um), float(nr_r)
    step = STEP_NM / 1000

    off = [f"{cell}: {name}={_um(um)} um is not a multiple of {step:g} um. Nothing is drawn."
           f" The cell draws half of {name} on each side of its axis, so use a multiple of {step:g} um."
           for name, um in (('w', w), ('s', s), ('d', d)) if not _on_step(um)]
    if off:
        return '\n'.join(off)

    if not math.isfinite(turns) or turns != int(turns) or turns < 1:
        return f"{cell}: nr_r={turns:g} is not a whole number of turns, 1 or more. Nothing is drawn."
    turns = int(turns)
    if cell == 'inductor3' and turns % 2:
        return (f"{cell}: nr_r={turns} is not an even number of turns. Nothing is drawn."
                " The centre tap needs an even number: use 2, 4 or more.")

    narrowest, slit = _rules(rules_path)
    wrong = []
    if w < narrowest - 1e-6:
        wrong.append(f"{cell}: w={_um(w)} um is below the minimum track width, {narrowest:g} um (TM2.a)."
                     f" Nothing is drawn. Use a w of at least {narrowest:g} um.")
    elif w > slit - step / 2:
        wrong.append(f"{cell}: w={_um(w)} um is too wide. Nothing is drawn. Metal {slit:g} um wide or more"
                     f" needs slits (Slt.c), and this cell draws none. Use a w of at most {slit - step:g} um.")
    if s < S_MIN_UM - 1e-6:
        wrong.append(f"{cell}: s={_um(s)} um is below the minimum track space of this cell, {S_MIN_UM:g} um."
                     f" Nothing is drawn. Use an s of at least {S_MIN_UM:g} um.")
    if wrong:
        return '\n'.join(wrong)

    smallest = minimum_diameter(cell, w, s, turns)
    if d < smallest - 1e-6:
        return (f"{cell}: d={_um(d)} um is below the minimum inner diameter for w={_um(w)} um, s={_um(s)} um and"
                f" nr_r={turns}, {_um(smallest)} um. Nothing is drawn."
                f" Use a d of at least {_um(smallest)} um, or a smaller w, s or nr_r.")
    return None


def inductor2_device_refusal(w_um, s_um, d_um, nr_r):
    """inductor_refusal for an inductor2 placed as a device on the carrier: the
    row of the technology package names one metal for each terminal, TopMetal1.
    With one turn the cell has its terminals on TopMetal2, so that is refused."""
    if float(nr_r) == 1:
        return ("inductor2: nr_r=1 cannot be placed on the carrier, so nothing is drawn. Use an nr_r of 2 or more."
                " With one turn the cell puts its terminals on TopMetal2, and this version of the PDK supports them"
                " only on TopMetal1.")
    return inductor_refusal('inductor2', w_um, s_um, d_um, nr_r)


def inductor3_device_refusal(w_um, s_um, d_um, nr_r):
    """inductor_refusal for an inductor3 placed as a device on the carrier."""
    return inductor_refusal('inductor3', w_um, s_um, d_um, nr_r)


# The sizes the simulation models of ../../../../ngspice/models/inductors_mod.lib
# were made and checked for. ngspice stops outside them, but does not say
# which size it is. The claims file inductors_mod.json states the same numbers.
MODEL_TURNS = {'inductor2': 3, 'inductor3': 2}
MODEL_W_UM = (6.0, 20.0)
MODEL_S_UM = (2.1, 5.0)
MODEL_D_UM = {'inductor2': (0.0, 400.0), 'inductor3': (80.0, 400.0)}  # and at least minimum_diameter


def inductor_model_refusal(cell, w_um, s_um, d_um, nr_r):
    """None when the simulation model of `cell` holds for this size, otherwise
    the message. A size the cell itself refuses gives the message of the cell."""
    drawn = inductor_refusal(cell, w_um, s_um, d_um, nr_r)
    if drawn:
        return drawn
    w, s, d, turns = float(w_um), float(s_um), float(d_um), int(float(nr_r))
    if turns != MODEL_TURNS[cell]:
        return (f"{cell}: there is no simulation model for nr_r={turns}. The cell can be drawn, but not simulated."
                f" The model holds for nr_r={MODEL_TURNS[cell]} only.")
    outside = [f"{cell}: {name}={_um(um)} um is outside the simulation model. The cell can be drawn, but not simulated."
               f" The model holds for {name} from {low:g} to {high:g} um."
               for name, um, (low, high) in (('w', w, MODEL_W_UM), ('s', s, MODEL_S_UM))
               if not low - 1e-6 <= um <= high + 1e-6]
    if outside:
        return '\n'.join(outside)
    low = max(MODEL_D_UM[cell][0], minimum_diameter(cell, w, s, turns))
    high = MODEL_D_UM[cell][1]
    if not low - 1e-6 <= d <= high + 1e-6:
        return (f"{cell}: d={_um(d)} um is outside the simulation model. The cell can be drawn, but not simulated."
                f" For w={_um(w)} um and s={_um(s)} um the model holds for d from {_um(low)} to {high:g} um.")
    return None


# A technology package calls a check with the parameters of the device only, so
# each cell has its own.
def inductor2_model_refusal(w_um, s_um, d_um, nr_r):
    return inductor_model_refusal('inductor2', w_um, s_um, d_um, nr_r)


def inductor3_model_refusal(w_um, s_um, d_um, nr_r):
    return inductor_model_refusal('inductor3', w_um, s_um, d_um, nr_r)
