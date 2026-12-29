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
"""The PCells, the routing descriptors and the DRC decks state the same rule values.

The PCells read intm4tm2_tech.json and the decks read
interposer_tech_default.json. The rules both files state are listed here by
name, so a key that is renamed or dropped in one file, or newly shared by both,
fails this module instead of leaving the comparison.

The routing descriptors named by technology.json state the values of the via
cuts and the metals once more, for the router, and two values of a wire bond pad.
"""

import json
import re
from pathlib import Path

import pytest

KLAYOUT = Path(__file__).resolve().parents[1]
PDK_ROOT = KLAYOUT.parents[1]
PCELL_FILE = KLAYOUT / "python" / "intm4tm2_pycell_lib" / "intm4tm2_tech.json"
DECK_FILE = KLAYOUT / "tech" / "drc" / "rule_decks" / "interposer_tech_default.json"

SHARED = {
    "Vn_a", "Vn_b",
    "TV1_a", "TV1_b", "TV1_d",
    "TV2_a", "TV2_b", "TV2_d",
    "TM1_a",
    "Mim_c", "Mim_d",
    "Pas_c", "Pad_gR",
}

PCELL = json.loads(PCELL_FILE.read_text(encoding="utf-8"))["techParams"]
DECK = json.loads(DECK_FILE.read_text(encoding="utf-8"))["rules"]


def test_the_shared_rules_are_the_listed_ones():
    assert set(PCELL) & set(DECK) == SHARED


@pytest.mark.parametrize("key", sorted(SHARED))
def test_both_files_state_the_same_value(key):
    assert PCELL[key] == DECK[key], (
        f"{key} is {PCELL[key]} um in {PCELL_FILE.name} and {DECK[key]} um in {DECK_FILE.name}")


def test_the_smallest_cmim_plate_is_the_deck_rule():
    """The PCell file has this rule under another name and with a unit."""
    assert PCELL["cmim_minLW"] == f"{DECK['Mim_a']}u"


VARIANTS = json.loads((PDK_ROOT / "libs.tech" / "adk" / "technology.json").read_text(
    encoding="utf-8"))["routing"]["variants"]

# Descriptor field -> the deck's rule, for each layer. The router draws a square
# landing, so the Via4 enclosures are the endcap value (V4.c1, M5.c1): the side
# value Vn_c is enough on two opposite sides only.
VIA_RULES = {
    "Via4": {"min_cut_width_um": "Vn_a", "min_cut_spacing_um": "Vn_b",
             "enclosure_bottom_um": "Vn_c1", "enclosure_top_um": "Vn_c1"},
    "TopVia1": {"min_cut_width_um": "TV1_a", "min_cut_spacing_um": "TV1_b",
                "enclosure_bottom_um": "TV1_c", "enclosure_top_um": "TV1_d"},
    "TopVia2": {"min_cut_width_um": "TV2_a", "min_cut_spacing_um": "TV2_b",
                "enclosure_bottom_um": "TV2_c", "enclosure_top_um": "TV2_d"},
}
METAL_RULES = {
    "Metal4": {"min_width_um": "Mn_a", "min_spacing_um": "Mn_b", "max_width_um": "Slt_c"},
    "Metal5": {"min_width_um": "Mn_a", "min_spacing_um": "Mn_b", "max_width_um": "Slt_c"},
    "TopMetal1": {"min_width_um": "TM1_a", "min_spacing_um": "TM1_b", "max_width_um": "Slt_c"},
    "TopMetal2": {"min_width_um": "TM2_a", "min_spacing_um": "TM2_b", "max_width_um": "Slt_c"},
}
PAD_RULES = {"pad_exit_um": "Pad_fR", "pad_opening_enclosure_um": "Pas_c"}
LAYER_RULES = {"vias": VIA_RULES, "routing_layers": METAL_RULES}


def _layers(variant, block):
    path = PDK_ROOT / VARIANTS[variant]["path"]
    entries = json.loads(path.read_text(encoding="utf-8"))[block]
    return {entry["emitter_name"]: entry for entry in entries}


def test_the_package_names_the_three_descriptors():
    assert set(VARIANTS) == {"base", "rdl2", "rdl2_sbump"}


@pytest.mark.parametrize("block", sorted(LAYER_RULES))
@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_a_descriptor_has_the_listed_layers(variant, block):
    assert set(_layers(variant, block)) == set(LAYER_RULES[block])


@pytest.mark.parametrize("block, layer, field, key", [
    (block, layer, field, key) for block, layers in LAYER_RULES.items()
    for layer, fields in layers.items() for field, key in fields.items()])
@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_a_descriptor_states_the_deck_value(variant, block, layer, field, key):
    value = _layers(variant, block)[layer][field]
    assert value == DECK[key], (
        f"{variant}: {layer} {field} is {value} um, {key} in {DECK_FILE.name} is {DECK[key]} um")


@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_a_descriptor_states_the_wide_topmetal2_space(variant):
    (row,) = _layers(variant, "routing_layers")["TopMetal2"]["width_spacing"]
    assert (row["wider_than_um"], row["spacing_um"], row["parallel_run_over_um"]) == (
        DECK["TM2_bR_w"], DECK["TM2_bR"], DECK["TM2_bR_cr"])


@pytest.mark.parametrize("field, key", sorted(PAD_RULES.items()))
@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_a_descriptor_states_the_pad_rules(variant, field, key):
    path = PDK_ROOT / VARIANTS[variant]["path"]
    assert json.loads(path.read_text(encoding="utf-8"))["routability"][field] == DECK[key]


@pytest.mark.parametrize("layer", ["Metal4", "Metal5"])
@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_a_via4_landing_keeps_the_space_to_a_wire_on_the_next_track(variant, layer):
    metal, via = _layers(variant, "routing_layers")[layer], _layers(variant, "vias")["Via4"]
    side = {"Metal4": "enclosure_bottom_um", "Metal5": "enclosure_top_um"}[layer]
    landing = via["min_cut_width_um"] + 2 * via[side]
    least = landing / 2 + metal["min_spacing_um"] + metal["min_width_um"] / 2
    assert metal["pitch_um"] >= round(least, 6)


def test_the_tfr_model_states_the_pcell_values():
    """ngspice does not read the JSON, so the model file repeats the values."""
    text = (PDK_ROOT / "libs.tech" / "ngspice" / "models" / "resistors_mod.lib").read_text(encoding="utf-8")
    sheet, width = re.search(r"r=\{([\d.]+)\*l/\(w\+([\d.]+)u\)\}", text).groups()
    assert (float(sheet), float(width)) == (PCELL["tfr_rspec"], PCELL["tfr_lwd"])
    row = json.loads((PDK_ROOT / "libs.tech" / "adk" / "technology.json").read_text(
        encoding="utf-8"))["carrier_devices"]["tfr"]
    assert {name: float(um) for name, um in re.findall(r"^\.param (\w)=([\d.]+)u$", text, re.M)} \
        == {name: param["default"] for name, param in row["params"].items()}
