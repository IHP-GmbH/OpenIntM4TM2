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
"""Size limits and resistance of the tfr thin film resistor.

The tfr PCell refuses a film the DRC would reject, with the message
tfr_refusal returns. A tool that sizes a tfr without KLayout calls the same
function, so both show one text. This module uses the standard library only
and imports nothing from its package, so it can be loaded by its file path.

The limits are read from the rule file the DRC reads,
interposer_tech_default.json: TFR.a and TFR.a1 (Tfr_a, Tfr_a1, the film's
width) and TFR.b and TFR.b1 (Tfr_b, Tfr_b1, its length). The sheet resistance
and the width correction are read from intm4tm2_tech.json (tfr_rspec, tfr_lwd);
they are assumed, not confirmed. Lengths are in um.
"""

import json
import math
import os

GRID_NM = 5
# From here on a float no longer holds every nm, so a size on the grid cannot be
# told from one off it. Both are refused as off the grid.
_FIRST_COARSE_NM = 2 ** 53

RULES_FILE = os.path.normpath(os.path.join(
    os.path.dirname(os.path.realpath(__file__)), '..', '..', '..',
    'tech', 'drc', 'rule_decks', 'interposer_tech_default.json'))

TECH_FILE = os.path.normpath(os.path.join(
    os.path.dirname(os.path.realpath(__file__)), '..', 'intm4tm2_tech.json'))

_KEYS = ('Tfr_a', 'Tfr_a1', 'Tfr_b', 'Tfr_b1')


def _rules(path):
    with open(path, 'r') as rulesFile:
        rules = json.load(rulesFile)['rules']
    missing = [key for key in _KEYS if key not in rules]
    if missing:
        raise ValueError(f"tfr: the technology file {path} lacks {', '.join(missing)}."
                         " Nothing is drawn.")
    return {key: float(rules[key]) for key in _KEYS}


def _on_grid(um):
    if not abs(um * 1000) < _FIRST_COARSE_NM:  # nor is nan
        return False
    nm = int(round(um * 1000))
    return abs(um * 1000 - nm) <= 1e-3 and nm % GRID_NM == 0


def tfr_refusal(w_um, l_um, contact_rows=1, rules_path=RULES_FILE):
    """None when a film w_um wide and l_um long may be drawn, otherwise the
    message. The first check that fails is reported.

    contact_rows is what is asked for: the cell draws fewer when the length
    does not hold them, so a large number is not refused. The values are taken
    through float(), so a number given as text, as a tool reads it from a file,
    is checked as that number.
    """
    w, l, rows = float(w_um), float(l_um), float(contact_rows)
    for name, um in (('w', w), ('l', l)):
        if not _on_grid(um):
            return f"tfr: {name}={um:g} um is not on the {GRID_NM} nm grid. Nothing is drawn."
    rules = _rules(rules_path)
    for name, um, low, high in (('w', w, rules['Tfr_a'], rules['Tfr_a1']),
                                ('l', l, rules['Tfr_b'], rules['Tfr_b1'])):
        if not low - 1e-6 <= um <= high + 1e-6:
            return (f"tfr: {name}={um:g} um is outside the allowed range, {low:g} to {high:g} um."
                    " Nothing is drawn.")
    if not math.isfinite(rows) or rows != int(rows):
        return f"tfr: contactRows={rows:g} is not a whole number. Nothing is drawn."
    if rows < 1:
        return f"tfr: contactRows={rows:g} is below 1. Nothing is drawn."
    return None


def tfr_resistance(w_um, l_um, tech_path=TECH_FILE):
    """Resistance in Ohm of a film w_um wide and l_um long, as the ngspice model
    gives it: the sheet resistance times l / (w + the width correction). The
    contacts, the landings and the way up to TopMetal1 are not in it.

    w_um and l_um are taken through float(), as tfr_refusal takes them. The
    function does not check the size: a tool asks tfr_refusal first."""
    with open(tech_path, 'r') as techFile:
        params = json.load(techFile)['techParams']
    return float(params['tfr_rspec']) * float(l_um) / (float(w_um) + float(params['tfr_lwd']))
