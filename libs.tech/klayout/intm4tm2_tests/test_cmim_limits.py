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
"""The cmim size limits and capacitance, as a tool without KLayout reads them.

cmim_limits is loaded here by its file path, as such a tool loads it, so a
package import added to it fails this module. The messages are written out
in full: a change to a text is a change to this file.
"""

import ast
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

PYCELL_LIB = Path(__file__).resolve().parents[1] / "python" / "intm4tm2_pycell_lib"
MODULE = PYCELL_LIB / "ihp" / "cmim_limits.py"
RULES = Path(__file__).resolve().parents[1] / "tech" / "drc" / "rule_decks" / "interposer_tech_default.json"
TECH = PYCELL_LIB / "intm4tm2_tech.json"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


limits = _load(MODULE, "cmim_limits_by_path")

GRID_W = "cmim: w=1.003 um is not on the 5 nm grid. Nothing is drawn. Use a multiple of 0.005 um."
GRID_L = "cmim: l=2.0002 um is not on the 5 nm grid. Nothing is drawn. Use a multiple of 0.005 um."
NARROW_W = ("cmim: w=1 um is below the minimum plate width, 1.14 um (MIM.a). Nothing is drawn."
            " Use a w of at least 1.14 um.")
NARROW_L = ("cmim: l=1.1 um is below the minimum plate length, 1.14 um (MIM.a). Nothing is drawn."
            " Use an l of at least 1.14 um.")
SMALL = ("cmim: the plate is 1.14 x 1.14 um, 1.2996 um2, below the minimum area, 1.30 um2 (MIM.f)."
         " Nothing is drawn. Make w x l at least 1.30 um2, for example w=1.14 um and l=1.15 um.")
LARGE = ("cmim: the plate is 80 x 80 um, 6400 um2, above the maximum area, 5625 um2"
         " (MIM.g, about 8.4 pF). Nothing is drawn. Make w x l at most 5625 um2; for a larger"
         " capacitance, place several cmim cells in parallel.")

REFUSED = [
    # Only the first failing check is reported, one line per parameter that fails it.
    ("both_off_grid_and_narrow", 1.003, 2.0002, GRID_W + "\n" + GRID_L),
    ("one_off_grid", 1.0, 2.0002, GRID_L),
    ("both_narrow", 1.0, 1.1, NARROW_W + "\n" + NARROW_L),
    ("narrow_and_small", 1.0, 1.2, NARROW_W),
    ("small", 1.14, 1.14, SMALL),
    ("large", 80.0, 80.0, LARGE),
]


@pytest.mark.parametrize("name, w, l, message", REFUSED, ids=[case[0] for case in REFUSED])
def test_a_plate_outside_the_rules_is_refused(name, w, l, message):
    assert limits.cmim_refusal(w, l) == message


@pytest.mark.parametrize("w, l", [(6.99, 6.99), (1.14, 1.145), (75.0, 75.0), (10.0, 5.0)])
def test_a_plate_inside_the_rules_is_drawn(w, l):
    assert limits.cmim_refusal(w, l) is None


def test_the_texts_above_name_the_rule_files_limits():
    rules = json.loads(RULES.read_text())["rules"]
    assert (rules["Mim_a"], rules["Mim_f"], rules["Mim_g"]) == (1.14, 1.3, 5625.0), (
        "the rule file moved: the messages written out above name the old limits")


def test_the_pf_in_the_maximum_follows_the_area_capacitance(tmp_path):
    tech = json.loads(TECH.read_text())
    assert tech["techParams"]["cmim_caspec"] == "1.5m"  # F/m2: 1.5 fF/um2 x 5625 um2 is 8.4 pF
    tech["techParams"]["cmim_caspec"] = "3m"
    doubled = tmp_path / "tech.json"
    doubled.write_text(json.dumps(tech))
    assert "(MIM.g, about 16.9 pF)" in limits.cmim_refusal(80.0, 80.0, tech_path=str(doubled))


def test_the_area_example_is_drawn():
    w, l = re.search(r"for example w=([0-9.]+) um and l=([0-9.]+) um", SMALL).groups()
    assert limits.cmim_refusal(float(w), float(l)) is None


def test_values_that_are_not_finite_numbers_are_refused():
    assert limits.cmim_refusal(float("nan"), 2.0).startswith("cmim: w=nan um is not on the 5 nm grid.")
    assert limits.cmim_refusal(2.0, float("inf")).startswith("cmim: l=inf um is not on the 5 nm grid.")
    assert limits.cmim_refusal("1.14", "1.145") is None


def test_the_grid_and_rule_file_are_rule_values():
    """cmim_limits repeats two names of rule_values.py, which it may not import."""
    rule_values = _load(PYCELL_LIB / "ihp" / "rule_values.py", "rule_values_by_path")
    assert (limits.GRID_NM, limits.RULES_FILE) == (rule_values.GRID_NM, rule_values.RULES_FILE)
    assert Path(limits.RULES_FILE) == RULES.resolve()


def test_the_module_imports_the_standard_library_only():
    tree = ast.parse(MODULE.read_text())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "cmim_limits imports from its package"
            imported.add(node.module.split(".")[0])
    assert imported <= sys.stdlib_module_names, imported - sys.stdlib_module_names


def test_a_rule_file_without_the_mim_rules_is_named(tmp_path):
    broken = tmp_path / "rules.json"
    broken.write_text(json.dumps({"rules": {"Mim_a": 1.14}}))
    with pytest.raises(ValueError, match="lacks Mim_f, Mim_g"):
        limits.cmim_refusal(6.99, 6.99, rules_path=str(broken))


@pytest.mark.parametrize("w, l, femtofarad", [
    # caspec w l + 2 cpspec (w + l), the ngspice model's formula on the drawn
    # size; test_cmim_model.py holds the model to the same numbers.
    (6.99, 6.99, 74.40855),
    (10.0, 5.0, 76.2),
])
def test_the_capacitance_is_the_models(w, l, femtofarad):
    assert limits.cmim_capacitance(w, l) == pytest.approx(femtofarad * 1e-15, rel=1e-9, abs=0)


def test_the_capacitance_takes_a_size_given_as_text():
    """A tool reads w and l from a file as text; cmim_refusal takes them so, and
    the capacitance of the same size must not need another conversion."""
    assert limits.cmim_capacitance("6.99", "6.99") == limits.cmim_capacitance(6.99, 6.99)
