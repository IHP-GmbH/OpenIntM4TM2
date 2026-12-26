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
"""The size checks of the inductor2 and inductor3 PCells, without KLayout.

inductor_limits is loaded here by its file path, as a tool outside KLayout
loads it. test_inductor_pcell.py holds the cells to the same function and runs
the DRC on sizes at the limits.
"""

import importlib.util
import json
import re
from pathlib import Path

import pytest

IHP = Path(__file__).resolve().parents[1] / "python" / "intm4tm2_pycell_lib" / "ihp"
MODULE = IHP / "inductor_limits.py"
RULES = Path(__file__).resolve().parents[1] / "tech" / "drc" / "rule_decks" / "interposer_tech_default.json"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


limits = _load(MODULE, "inductor_limits_by_path")


def _step(cell, name, value):
    return (f"{cell}: {name}={value} um is not a multiple of 0.01 um. Nothing is drawn. The cell draws"
            f" half of {name} on each side of its axis, so use a multiple of 0.01 um.")


NARROW = ("inductor2: w=1.5 um is below the minimum track width, 2 um (TM2.a). Nothing is drawn."
          " Use a w of at least 2 um.")
WIDE = ("inductor2: w=30 um is too wide. Nothing is drawn. Metal 30 um wide or more needs slits (Slt.c),"
        " and this cell draws none. Use a w of at most 29.99 um.")
CLOSE = ("inductor2: s=2 um is below the minimum track space of this cell, 2.1 um. Nothing is drawn."
         " Use an s of at least 2.1 um.")
ODD = ("inductor3: nr_r=3 is not an even number of turns. Nothing is drawn. The centre tap needs an even"
       " number: use 2, 4 or more.")
SMALL = ("inductor2: d=50 um is below the minimum inner diameter for w=2 um, s=3 um and nr_r=3, 53.84 um."
         " Nothing is drawn. Use a d of at least 53.84 um, or a smaller w, s or nr_r.")

REFUSED = [
    # Only the first failing check is reported, one line per parameter that fails it.
    ("steps", "inductor2", 2.005, 2.105, 50, 0,
     _step("inductor2", "w", 2.005) + "\n" + _step("inductor2", "s", 2.105)),
    ("d_step", "inductor3", 2, 2.1, 50.005, 2, _step("inductor3", "d", 50.005)),
    ("long_d_step", "inductor2", 2, 2.1, 1000.005, 1, _step("inductor2", "d", 1000.005)),
    ("no_turns", "inductor2", 1.5, 2.1, 50, 0,
     "inductor2: nr_r=0 is not a whole number of turns, 1 or more. Nothing is drawn."),
    ("half_turn", "inductor2", 2, 2.1, 50, 1.5,
     "inductor2: nr_r=1.5 is not a whole number of turns, 1 or more. Nothing is drawn."),
    ("odd_turns", "inductor3", 2, 2.1, 50, 3, ODD),
    ("narrow_and_close", "inductor2", 1.5, 2, 50, 1, NARROW + "\n" + CLOSE),
    ("wide", "inductor2", 30, 5, 200, 1, WIDE),
    ("small", "inductor2", 2, 3, 50, 3, SMALL),
]


@pytest.mark.parametrize("name, cell, w, s, d, turns, message", REFUSED, ids=[case[0] for case in REFUSED])
def test_a_size_outside_the_limits_is_refused(name, cell, w, s, d, turns, message):
    assert limits.inductor_refusal(cell, w, s, d, turns) == message


@pytest.mark.parametrize("cell, w, s, turns, smallest", [
    ("inductor2", 2, 2.1, 1, 14.76),
    ("inductor3", 2, 2.1, 2, 25.84),   # the default of inductor3
    ("inductor2", 2, 3, 3, 53.84),
    ("inductor2", 2, 10, 1, 33.83),
    ("inductor3", 2, 21.93, 2, 116.35),  # the leads set it, not the crossing
    ("inductor2", 2, 21.93, 2, 113.38),  # the same size without a centre tap
])
def test_the_smallest_diameter_is_the_first_one_drawn(cell, w, s, turns, smallest):
    assert limits.minimum_diameter(cell, w, s, turns) == pytest.approx(smallest, abs=1e-9)
    assert limits.inductor_refusal(cell, w, s, smallest, turns) is None
    assert "below the minimum inner diameter" in limits.inductor_refusal(cell, w, s, smallest - 0.01, turns)


def test_the_value_a_message_offers_is_accepted():
    """Pasted back into the parameter it names, each value clears that check;
    the diameter offered is then drawn."""
    for cell, all_turns in (("inductor2", (1, 2, 3, 6)), ("inductor3", (2, 4, 6))):
        for turns in all_turns:
            for w in (1.5, 2, 2.01, 3.88, 7.77, 12.34, 29.99, 30, 45):
                for s in (1, 2, 2.1, 2.11, 5.55, 21.93):
                    size = {"w": w, "s": s, "d": 0.01}
                    for _ in range(2):  # width and space, then the diameter
                        message = limits.inductor_refusal(cell, size["w"], size["s"], size["d"], turns)
                        if message is None:
                            break
                        for name, value in re.findall(r"Use an? ([wsd]) of at (?:least|most) ([0-9.]+) um", message):
                            size[name] = value
                    assert limits.inductor_refusal(cell, size["w"], size["s"], size["d"], turns) is None, (
                        cell, turns, w, s, size)


def test_values_given_as_text_are_checked_as_numbers():
    assert limits.inductor_refusal("inductor2", "29.99", "2.1", "150", "1") is None
    assert limits.inductor_refusal("inductor2", "nan", "2.1", "150", "1").startswith("inductor2: w=nan um is not")


@pytest.mark.parametrize("size", [1e14, 1e305, 1e308, -1e308])
@pytest.mark.parametrize("name", ["w", "s", "d"])
def test_a_size_too_large_for_the_grid_is_refused(name, size):
    sizes = dict(w=6.0, s=3.0, d=90.0) | {name: size}
    said = limits.inductor_refusal("inductor2", sizes["w"], sizes["s"], sizes["d"], 2)
    assert said.startswith(f"inductor2: {name}={size:.10g} um is not a multiple of 0.01 um.")


def test_the_smallest_diameter_takes_text_as_well():
    assert limits.minimum_diameter("inductor2", "2", "2.1", "1") == limits.minimum_diameter("inductor2", 2, 2.1, 1)


def test_the_limits_come_from_the_rule_file(tmp_path):
    rules = json.loads(RULES.read_text())
    rules["rules"].update(TM2_a=3.0, Slt_c=20.0)
    moved = tmp_path / "rules.json"
    moved.write_text(json.dumps(rules))
    assert "minimum track width, 3 um" in limits.inductor_refusal("inductor2", 2, 2.1, 50, 1, rules_path=str(moved))
    assert "at most 19.99 um" in limits.inductor_refusal("inductor2", 20, 2.1, 200, 1, rules_path=str(moved))


def test_the_grid_and_rounding_are_the_cells():
    tech = json.loads((IHP.parent / "intm4tm2_tech.json").read_text())["techParams"]
    assert (limits.GRID_UM, limits._EPSILON) == (tech["grid"], tech["epsilon1"])


def test_a_cell_that_does_not_exist_is_an_error():
    with pytest.raises(ValueError, match="no inductor cell is called 'inductor4'"):
        limits.inductor_refusal("inductor4", 2, 2.1, 50, 1)


def test_the_texts_above_name_the_rule_files_limits():
    rules = json.loads(RULES.read_text())["rules"]
    assert (rules["TM2_a"], rules["Slt_c"]) == (2.0, 30.0), (
        "the rule file moved: the messages written out above name the old limits")
    assert limits.S_MIN_UM > rules["TM2_b"]


def test_a_rule_file_without_the_limits_is_named(tmp_path):
    broken = tmp_path / "rules.json"
    broken.write_text(json.dumps({"rules": {"TM2_a": 2.0}}))
    with pytest.raises(ValueError, match="lacks Slt_c"):
        limits.inductor_refusal("inductor2", 2, 2.1, 50, 1, rules_path=str(broken))


def test_the_rule_file_is_the_one_the_drc_reads():
    assert Path(limits.RULES_FILE) == RULES.resolve()
