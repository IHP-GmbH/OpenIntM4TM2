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
"""The routing descriptors state the resistances of the ITF, and say so.

The ITF is the one source of the sheet and via resistances. Each descriptor
that technology.json names copies them for the router's supply check, with a
block naming the file, its digest and whether the values are confirmed.
"""

import hashlib
import json
import re
from pathlib import Path

import pytest

PDK_ROOT = Path(__file__).resolve().parents[3]
ITF_PATH = "libs.tech/parasitics/itf/intm4tm2_typ.itf"
ITF = (PDK_ROOT / ITF_PATH).read_text(encoding="utf-8")
VARIANTS = json.loads((PDK_ROOT / "libs.tech" / "adk" / "technology.json").read_text(
    encoding="utf-8"))["routing"]["variants"]


def _itf(kind, key):
    """One value of every CONDUCTOR or VIA entry of the ITF, by name."""
    entries = re.findall(rf"^{kind}\s+(\w+)\s*\{{([^}}]*)\}}", ITF, re.M)
    return {name: float(dict(re.findall(r"(\w+)=(\S+)", body))[key]) for name, body in entries}


@pytest.fixture(params=sorted(VARIANTS))
def descriptor(request):
    path = PDK_ROOT / VARIANTS[request.param]["path"]
    return json.loads(path.read_text(encoding="utf-8"))


def test_the_sheet_resistances_are_those_of_the_itf(descriptor):
    assert {layer["emitter_name"]: layer["resistance_ohm_per_sq"]
            for layer in descriptor["routing_layers"]} == _itf("CONDUCTOR", "RPSQ")


def test_the_cut_resistances_are_those_of_the_itf(descriptor):
    assert {via["emitter_name"]: via["resistance_ohm_per_cut"]
            for via in descriptor["vias"]} == _itf("VIA", "RPV")


def test_the_cut_resistances_are_for_the_cut_the_router_draws(descriptor):
    """The ITF gives a resistance for one cut of a stated area."""
    assert {via["emitter_name"]: pytest.approx(via["min_cut_width_um"] ** 2)
            for via in descriptor["vias"]} == _itf("VIA", "AREA")


def test_the_source_block_names_the_itf_and_calls_the_values_assumed(descriptor):
    assert descriptor["resistance_source"] == {
        "applicability": "assumed",
        "applicability_note": "taken from the SG13G2 ITF; IHP has not confirmed them for IntM4TM2",
        "corner": "typical", "temperature_c": None,
        "file": ITF_PATH, "sha256": hashlib.sha256((PDK_ROOT / ITF_PATH).read_bytes()).hexdigest()}
