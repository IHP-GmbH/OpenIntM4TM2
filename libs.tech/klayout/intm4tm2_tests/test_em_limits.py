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
"""The package's file of current limits covers what the router draws.

libs.tech/adk/em_limits.json, which technology.json names, states the largest
current of each metal and via: the values of the IHP SG13G2 process
specification, rev. 1.2, section 2.15, with the conditions of its Attachment A.
"""

import json
from pathlib import Path

import pytest

PDK_ROOT = Path(__file__).resolve().parents[3]


def _read(path):
    return json.loads((PDK_ROOT / path).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def package():
    return _read("libs.tech/adk/technology.json")


@pytest.fixture(scope="module")
def limits(package):
    return _read(package["em_limits"]["path"])


def test_every_routing_layer_and_via_has_a_limit_and_nothing_else_does(package, limits):
    for variant in package["routing"]["variants"].values():
        descriptor = _read(variant["path"])
        assert set(limits["metal"]) == {layer["emitter_name"] for layer in descriptor["routing_layers"]}
        assert set(limits["cut"]) == {via["emitter_name"] for via in descriptor["vias"]}


def test_the_limits_are_the_published_ones_and_marked_as_assumed(limits):
    assert limits["applicability"] == "assumed"
    assert limits["conditions"] == {"temperature_c": 105, "lifetime_years": 11,
                                    "failure_fraction_percent": 0.01, "current": "average"}
    narrow = {"min_width_um": 0.2, "max_width_um": 0.3, "dc_avg_ma": 0.6}
    assert limits["metal"] == {
        "Metal4": {"dc_avg_ma_per_um": 2, "narrow": narrow},
        "Metal5": {"dc_avg_ma_per_um": 2, "narrow": narrow},
        "TopMetal1": {"dc_avg_ma_per_um": 15},
        "TopMetal2": {"dc_avg_ma_per_um": 16}}
    assert limits["cut"] == {"Via4": {"dc_avg_ma_per_cut": 0.4},
                             "TopVia1": {"dc_avg_ma_per_cut": 1.4},
                             "TopVia2": {"dc_avg_ma_per_cut": 10}}
