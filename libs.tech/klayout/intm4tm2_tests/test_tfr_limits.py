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
"""The size checks of the tfr PCell, without KLayout.

tfr_limits is loaded here by its file path, as a tool outside KLayout loads
it. test_tfr_pcell.py holds the cell to the same texts and runs the DRC.
"""

import importlib.util
import json
from pathlib import Path

import pytest

IHP = Path(__file__).resolve().parents[1] / "python" / "intm4tm2_pycell_lib" / "ihp"
MODULE = IHP / "tfr_limits.py"
RULES = Path(__file__).resolve().parents[1] / "tech" / "drc" / "rule_decks" / "interposer_tech_default.json"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


limits = _load(MODULE, "tfr_limits_by_path")

REFUSED = [
    # Only the first failing check is reported.
    ("off_grid", 2.503, 1, 0, "tfr: w=2.503 um is not on the 5 nm grid. Nothing is drawn."),
    ("narrow", 1, 5, 1, "tfr: w=1 um is outside the allowed range, 2.5 to 20 um. Nothing is drawn."),
    ("wide", 20.005, 5, 1, "tfr: w=20.005 um is outside the allowed range, 2.5 to 20 um. Nothing is drawn."),
    ("short", 5, 3.495, 1, "tfr: l=3.495 um is outside the allowed range, 3.5 to 100 um. Nothing is drawn."),
    ("long", 5, 101, 1, "tfr: l=101 um is outside the allowed range, 3.5 to 100 um. Nothing is drawn."),
    ("no_rows", 5, 5, 0, "tfr: contactRows=0 is below 1. Nothing is drawn."),
    ("part_row", 5, 5, 1.5, "tfr: contactRows=1.5 is not a whole number. Nothing is drawn."),
    ("not_a_number", float("nan"), 5, 1, "tfr: w=nan um is not on the 5 nm grid. Nothing is drawn."),
    ("too_large_for_the_grid", 1e13, 5, 1, "tfr: w=1e+13 um is not on the 5 nm grid. Nothing is drawn."),
    ("too_large_for_a_float", 1e308, 5, 1, "tfr: w=1e+308 um is not on the 5 nm grid. Nothing is drawn."),
    ("too_large_and_negative", 5, -1e308, 1, "tfr: l=-1e+308 um is not on the 5 nm grid. Nothing is drawn."),
]


@pytest.mark.parametrize("name, w, l, rows, message", REFUSED, ids=[case[0] for case in REFUSED])
def test_a_film_outside_the_limits_is_refused(name, w, l, rows, message):
    assert limits.tfr_refusal(w, l, rows) == message


@pytest.mark.parametrize("w, l, rows", [(2.5, 3.5, 1), (20, 100, 200), ("3.37", "7.13", "2")])
def test_a_film_inside_the_limits_is_drawn(w, l, rows):
    assert limits.tfr_refusal(w, l, rows) is None


def test_the_limits_come_from_the_rule_file(tmp_path):
    rules = json.loads(RULES.read_text())
    rules["rules"]["Tfr_a1"] = 25.0
    moved = tmp_path / "rules.json"
    moved.write_text(json.dumps(rules))
    assert limits.tfr_refusal(22, 5, rules_path=str(moved)) is None
    assert "2.5 to 25 um" in limits.tfr_refusal(26, 5, rules_path=str(moved))
    moved.write_text(json.dumps({"rules": {"Tfr_a": 2.5}}))
    with pytest.raises(ValueError, match="lacks Tfr_a1, Tfr_b, Tfr_b1"):
        limits.tfr_refusal(5, 5, rules_path=str(moved))


def test_the_grid_is_the_cells():
    assert limits.GRID_NM == _load(IHP / "rule_values.py", "rule_values_by_path").GRID_NM


def test_the_rule_file_is_the_one_the_drc_reads():
    assert Path(limits.RULES_FILE) == RULES.resolve()
