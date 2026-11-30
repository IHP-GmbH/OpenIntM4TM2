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
# Rule values for the cells that are drawn to the DRC rule file.
#
# A cell that must stay clean under the DRC decks reads its values from the
# file the decks read, interposer_tech_default.json, rather than from a copy.
# Values are returned in integer nm so the geometry can be computed exactly.
#
# Call these from setupParams or genLayout, never from defineParamSpecs: an
# exception there stops the whole library from loading, while one raised
# while a cell is drawn only leaves that cell empty.
#
########################################################################

import json
import os

GRID_NM = 5

RULES_FILE = os.path.normpath(os.path.join(
    os.path.dirname(os.path.realpath(__file__)), '..', '..', '..',
    'tech', 'drc', 'rule_decks', 'interposer_tech_default.json'))


def loadRulesNm(path, keys, owner, gridKeys=None):
    """The values of `keys` from the rule file at `path`, in integer nm.

    Every value must be positive. Those in `gridKeys` (all of `keys` when it
    is None) are lengths the cell draws and must also be a multiple of the
    grid; the others, such as width thresholds a rule only compares against,
    may be any positive length. `owner` names the cell in the messages.
    """
    with open(path, 'r') as rulesFile:
        rules = json.load(rulesFile)['rules']
    missing = [key for key in keys if key not in rules]
    if missing:
        raise ValueError(f"{owner}: the technology file {path} lacks {', '.join(missing)}."
                         " Nothing is drawn.")
    onGrid = set(keys if gridKeys is None else gridKeys)
    values = {}
    for key in keys:
        um = float(rules[key])
        nm = int(round(um * 1000))
        if um <= 0 or abs(um * 1000 - nm) > 1e-6:
            raise ValueError(f"{owner}: {key}={rules[key]} is not a positive whole number of nm."
                             " Nothing is drawn.")
        if key in onGrid and nm % GRID_NM:
            raise ValueError(f"{owner}: {key}={rules[key]} is not a positive multiple of {GRID_NM} nm."
                             " Nothing is drawn.")
        values[key] = nm
    return values
