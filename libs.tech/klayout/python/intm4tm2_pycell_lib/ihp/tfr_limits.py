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
they are assumed, not confirmed. The resistance with the contacts also reads the
rules the cuts are drawn to, and takes the largest values of SG13G2 for them.
Lengths are in um.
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
_CONTACT_KEYS = ('Tfr_d1', 'Tfr_d2', 'Vn_a', 'Vn_b', 'TV1_a', 'TV1_b', 'TV1_c', 'TV1_d', 'TM1_a')

# The largest values of libs.tech/parasitics/itf/intm4tm2_max.itf, which are those
# SG13G2 states and are assumed to hold here: Ohm per cut and Ohm per square. For
# a Via4 cut that lands on the film nobody states a value; that of a cut between
# Metal4 and Metal5 is taken.
VIA4_CUT_MAX = 20.0
TOPVIA1_CUT_MAX = 4.0
METAL5_SHEET_MAX = 0.103


def _rules(path, keys=_KEYS):
    with open(path, 'r') as rulesFile:
        rules = json.load(rulesFile)['rules']
    missing = [key for key in keys if key not in rules]
    if missing:
        raise ValueError(f"tfr: the technology file {path} lacks {', '.join(missing)}."
                         " Nothing is drawn.")
    return {key: float(rules[key]) for key in keys}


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


def cuts_in_row(length, enclosure, size, space):
    """How many cuts a row of this length holds, all in integer nm."""
    return (length - 2 * enclosure + space) // (size + space)


def contact_geometry(w_um, rules_path=RULES_FILE):
    """What the current passes at each end of a film w_um wide, for one row of
    contacts and terminals on TopMetal1: the number of Via4 and of TopVia1 cuts,
    and in um how far the middle of the contacts lies inside the end of the film
    and how wide the bar of TopMetal1 is that begins at that end."""
    r = {key: round(um * 1000) for key, um in _rules(rules_path, _CONTACT_KEYS).items()}
    w = round(float(w_um) * 1000)
    enclosure = max(r['TV1_c'], r['TV1_d'])
    return (cuts_in_row(w, r['Tfr_d1'], r['Vn_a'], r['Vn_b']),
            cuts_in_row(w, enclosure, r['TV1_a'], r['TV1_b']),
            (r['Tfr_d2'] + r['Vn_a'] / 2) / 1000,
            max(r['TM1_a'], r['TV1_a'] + 2 * enclosure) / 1000)


def tfr_resistance_with_contacts(w_um, l_um, tech_path=TECH_FILE, rules_path=RULES_FILE):
    """Resistance in Ohm from terminal to terminal of the cell the technology
    package places: one row of contacts, terminals on TopMetal1. For a check
    where a value that is too low would be unsafe, such as a voltage drop.

    The film counts with its nominal value, from the middle of one row of
    contacts to that of the other. The cuts and the Metal5 between them count
    with the largest values, see above. The spread of the film is not in it: no
    value is stated for it. Like tfr_resistance it does not check the size."""
    w, l = float(w_um), float(l_um)
    via4, topvia1, inside, bar = contact_geometry(w, rules_path)
    end = VIA4_CUT_MAX / via4 + METAL5_SHEET_MAX * (inside + bar / 2) / w + TOPVIA1_CUT_MAX / topvia1
    return tfr_resistance(w, l - 2 * inside, tech_path) + 2 * end
