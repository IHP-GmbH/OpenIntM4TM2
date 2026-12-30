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
"""The routing descriptors state the resistances of the two ITFs, and say so.

The ITFs are the one source of the sheet and via resistances: the typical ones
and the largest ones. Each descriptor that technology.json names copies them for
the router's supply check, with a block naming each file, its digest and whether
the values are confirmed. Its widths and spaces are those of the typical ITF.
"""

import hashlib
import json
import re
from pathlib import Path

import pytest

PDK_ROOT = Path(__file__).resolve().parents[3]
# How the descriptor's keys start, by corner of the ITF.
CORNERS = {"typ": "", "max": "largest_"}
VARIANTS = json.loads((PDK_ROOT / "libs.tech" / "adk" / "technology.json").read_text(
    encoding="utf-8"))["routing"]["variants"]


def _path(corner):
    return f"libs.tech/parasitics/itf/intm4tm2_{corner}.itf"


def _entries(corner):
    """{(kind, name): {key: value}} of the ITF, in its order."""
    text = (PDK_ROOT / _path(corner)).read_text(encoding="utf-8")
    found = re.findall(r"^([A-Z]+)\s+(\w+)\s*\{([^}]*)\}", text, re.M)
    entries = {(kind, name): dict(re.findall(r"(\w+)=(\S+)", body)) for kind, name, body in found}
    assert len(entries) == len(found), f"{_path(corner)} lists a layer or via twice"
    return entries


def _itf(corner, kind, key):
    """One value of every CONDUCTOR or VIA entry of the ITF, by name."""
    return {name: float(body[key]) for (k, name), body in _entries(corner).items() if k == kind}


def _digest(corner):
    return hashlib.sha256((PDK_ROOT / _path(corner)).read_bytes()).hexdigest()


@pytest.fixture(params=sorted(VARIANTS))
def descriptor(request):
    path = PDK_ROOT / VARIANTS[request.param]["path"]
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("corner, prefix", CORNERS.items())
def test_the_sheet_resistances_are_those_of_the_itf(descriptor, corner, prefix):
    assert {layer["emitter_name"]: layer[prefix + "resistance_ohm_per_sq"]
            for layer in descriptor["routing_layers"]} == _itf(corner, "CONDUCTOR", "RPSQ")


@pytest.mark.parametrize("corner, prefix", CORNERS.items())
def test_the_cut_resistances_are_those_of_the_itf(descriptor, corner, prefix):
    assert {via["emitter_name"]: via[prefix + "resistance_ohm_per_cut"]
            for via in descriptor["vias"]} == _itf(corner, "VIA", "RPV")


def test_the_cut_resistances_are_for_the_cut_the_router_draws(descriptor):
    """The ITF gives a resistance for one cut of a stated area."""
    assert {via["emitter_name"]: pytest.approx(via["min_cut_width_um"] ** 2)
            for via in descriptor["vias"]} == _itf("typ", "VIA", "AREA")


def test_the_itf_states_the_smallest_width_and_space_the_router_keeps(descriptor):
    layers = descriptor["routing_layers"]
    assert {layer["emitter_name"]: layer["min_width_um"] for layer in layers} == _itf("typ", "CONDUCTOR", "WMIN")
    assert {layer["emitter_name"]: layer["min_spacing_um"] for layer in layers} == _itf("typ", "CONDUCTOR", "SMIN")


def test_the_largest_corner_differs_only_by_larger_resistances_and_permittivities():
    """The other checks of the stack read the typical corner and hold for both by this."""
    typical, largest = _entries("typ"), _entries("max")
    assert list(largest) == list(typical)
    differs = {}
    for entry, values in typical.items():
        assert list(largest[entry]) == list(values), entry
        for key, value in values.items():
            if largest[entry][key] != value:
                differs.setdefault(key, set()).add(entry[1])
                assert float(largest[entry][key]) > float(value), (entry, key)
    assert differs == {"ER": {name for kind, name in typical if kind == "DIELECTRIC" and name != "air"},
                       "RPSQ": {name for kind, name in typical if kind == "CONDUCTOR"},
                       "RPV": {name for kind, name in typical if kind == "VIA"}}


def test_the_source_block_names_both_itfs_and_calls_the_values_assumed(descriptor):
    assert descriptor["resistance_source"] == {
        "applicability": "assumed",
        "applicability_note": "taken from the SG13G2 ITF; IHP has not confirmed them for IntM4TM2",
        "corner": "typical", "temperature_c": None,
        "file": _path("typ"), "sha256": _digest("typ"),
        "largest": {
            "applicability": "assumed",
            "applicability_note": "the largest values of the SG13G2 ITF; IHP has not confirmed them for IntM4TM2",
            "temperature_c": None,
            "file": _path("max"), "sha256": _digest("max")}}
