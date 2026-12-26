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
"""Size limits and capacitance of the cmim MIM capacitor.

The cmim PCell refuses a plate the DRC would reject, with the message
cmim_refusal returns. A tool that sizes a cmim without KLayout calls the
same function, so both show one text. This module uses the standard
library only and imports nothing from its package, so it can be loaded
by its file path.

The limits are read from the rule file the DRC reads,
interposer_tech_default.json: MIM.a (Mim_a, minimum width and length),
MIM.f (Mim_f, minimum area) and MIM.g (Mim_g, maximum area). Lengths are
in um, areas in um2.
"""

import json
import math
import os

GRID_NM = 5
# From here on a float no longer holds every nm, so a size on the grid cannot be
# told from one off it. Both are refused as off the grid.
_FIRST_COARSE_NM = 2 ** 53
_EXAMPLE_STEP_NM = 10  # the MIM.f message's example length is a whole 0.01 um

_HERE = os.path.dirname(os.path.realpath(__file__))
RULES_FILE = os.path.normpath(os.path.join(
    _HERE, '..', '..', '..', 'tech', 'drc', 'rule_decks', 'interposer_tech_default.json'))
TECH_FILE = os.path.normpath(os.path.join(_HERE, '..', 'intm4tm2_tech.json'))

_SI = {'f': 1e-15, 'p': 1e-12, 'n': 1e-9, 'u': 1e-6, 'm': 1e-3}


def _si(text):
    """A tech parameter such as '1.5m' or '40p' as a float."""
    text = str(text).strip()
    if text and text[-1] in _SI:
        return float(text[:-1]) * _SI[text[-1]]
    return float(text)


def _rules(path):
    with open(path, 'r') as rulesFile:
        rules = json.load(rulesFile)['rules']
    missing = [key for key in ('Mim_a', 'Mim_f', 'Mim_g') if key not in rules]
    if missing:
        raise ValueError(f"cmim: the technology file {path} lacks {', '.join(missing)}."
                         " Nothing is drawn.")
    return {key: float(rules[key]) for key in ('Mim_a', 'Mim_f', 'Mim_g')}


def _um2(value):
    """An area limit as the messages print it: two decimals, unless it has more."""
    return f"{value:.2f}" if round(value, 2) == value else f"{value:g}"


def _tech(path):
    with open(path, 'r') as techFile:
        params = json.load(techFile)['techParams']
    return _si(params['cmim_caspec']), _si(params['cmim_cpspec'])


def _nm(um):
    """um in integer nm, or None when it is not on the grid."""
    if not abs(um * 1000) < _FIRST_COARSE_NM:  # nor is nan
        return None
    nm = int(round(um * 1000))
    if abs(um * 1000 - nm) > 1e-3 or nm % GRID_NM:
        return None
    return nm


def cmim_refusal(w_um, l_um, rules_path=RULES_FILE, tech_path=TECH_FILE):
    """None when a w_um x l_um plate may be drawn, otherwise the message.

    The checks run in this order: grid, MIM.a, MIM.f, MIM.g. Only the first
    that fails is reported, with one line for each parameter that fails it.
    w_um and l_um are taken through float(), so a number given as text, as
    a tool reads it from a file, is checked as that number; a value that is
    not finite is refused as off the grid.
    """
    w_um, l_um = float(w_um), float(l_um)
    grid = []
    for name, um in (('w', w_um), ('l', l_um)):
        if _nm(um) is None:
            grid.append(f"cmim: {name}={um:g} um is not on the {GRID_NM} nm grid. Nothing is drawn."
                        f" Use a multiple of {GRID_NM / 1000:g} um.")
    if grid:
        return '\n'.join(grid)

    rules = _rules(rules_path)
    w, l = _nm(w_um), _nm(l_um)
    minimum = int(round(rules['Mim_a'] * 1000))
    narrow = []
    for name, side, nm in (('w', 'width', w), ('l', 'length', l)):
        if nm < minimum:
            article = 'an' if name == 'l' else 'a'
            narrow.append(f"cmim: {name}={nm / 1000:g} um is below the minimum plate {side},"
                          f" {rules['Mim_a']:g} um (MIM.a). Nothing is drawn."
                          f" Use {article} {name} of at least {rules['Mim_a']:g} um.")
    if narrow:
        return '\n'.join(narrow)

    area_nm2 = w * l
    plate = f"cmim: the plate is {w / 1000:g} x {l / 1000:g} um, {area_nm2 / 1e6:g} um2,"
    if area_nm2 < int(round(rules['Mim_f'] * 1e6)):
        # The example keeps w at MIM.a and takes l up to the next 0.01 um that
        # reaches the minimum area, which reads more plainly than the 5 nm step.
        example_l = math.ceil(rules['Mim_f'] * 1e6 / minimum / _EXAMPLE_STEP_NM) * _EXAMPLE_STEP_NM
        return (f"{plate} below the minimum area, {_um2(rules['Mim_f'])} um2 (MIM.f)."
                f" Nothing is drawn. Make w x l at least {_um2(rules['Mim_f'])} um2, for example"
                f" w={minimum / 1000:g} um and l={example_l / 1000:g} um.")
    if area_nm2 > int(round(rules['Mim_g'] * 1e6)):
        caspec, _ = _tech(tech_path)
        pf = caspec * rules['Mim_g']  # F/m2 x um2 is 1e-12 F, so this is in pF
        return (f"{plate} above the maximum area, {rules['Mim_g']:g} um2"
                f" (MIM.g, about {pf:.1f} pF). Nothing is drawn."
                f" Make w x l at most {rules['Mim_g']:g} um2; for a larger capacitance,"
                " place several cmim cells in parallel.")
    return None


def cmim_capacitance(w_um, l_um, tech_path=TECH_FILE):
    """Capacitance in F of a w_um x l_um plate, as the ngspice model gives it
    in the typical corner: cmim_caspec per area plus cmim_cpspec per length of
    the perimeter, on the drawn w and l. The PCell's dialog estimate also adds
    cmim_lwd to w and to l; this function does not, as the model does not.

    w_um and l_um are taken through float(), as cmim_refusal takes them. The
    function does not check the size: a tool asks cmim_refusal first."""
    caspec, cpspec = _tech(tech_path)
    w, l = float(w_um) * 1e-6, float(l_um) * 1e-6
    return caspec * w * l + 2 * cpspec * (w + l)
