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
"""The calculated values of the devices in the technology package: the numbers,
what each says of itself, and that they agree with the models and the stackups
this PDK ships."""

import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET

import pytest

from test_technology_manifest import ROOT, _device_function, _manifest

NGSPICE = shutil.which("ngspice")
COIL = {"assumed": True, "backside": "none"}
VALUES = {
    "cap_cmim": {"capacitance": ("F", {"assumed": True})},
    "inductor2": {"inductance": ("H", COIL), "resistance": ("ohm", COIL)},
    "inductor3": {"inductance": ("H", COIL), "resistance": ("ohm", COIL)},
    "tfr": {"resistance": ("ohm", {"assumed": True})},
}
# Solved with a 3D field solver between LA and LB, no metal on the backside, at
# 0.03 GHz: w, s, d in um, turns, inductance in H, resistance in Ohm.
SOLVED = [("inductor2", (6, 3, 90, 2), 733.64e-12, 2.0869), ("inductor3", (8, 3, 160, 4), 5066.86e-12, 4.5641)]
FILMS = [(2.5, 3.5, 34.72), (5, 20, 99.60), (2.5, 100, 992.06)]


def _value(device, name, *size):
    return _device_function(_manifest()["carrier_devices"][device]["derived"][name])(*size)


def test_every_value_says_what_it_rests_on():
    keys = {"file", "function", "args", "unit"}
    stated = {device: {name: (spec["unit"], {key: word for key, word in spec.items() if key not in keys})
                       for name, spec in row["derived"].items()}
              for device, row in _manifest()["carrier_devices"].items()}
    assert stated == VALUES


@pytest.mark.parametrize("device, size, henry, ohm", SOLVED)
def test_a_coils_values_agree_with_a_field_solve(device, size, henry, ohm):
    assert _value(device, "inductance", *size) == pytest.approx(henry, rel=0.03, abs=0)
    assert _value(device, "resistance", *size) == pytest.approx(ohm, rel=0.03, abs=0)


def test_the_two_coils_have_nearly_the_same_values_at_two_turns():
    # They differ only in where the leads lie. The size is the default of the inductor3 row.
    params = _manifest()["carrier_devices"]["inductor3"]["params"]
    size = [params[name]["default"] for name in ("w", "s", "d", "nr_r")]
    for name in ("inductance", "resistance"):
        assert _value("inductor3", name, *size) == pytest.approx(_value("inductor2", name, *size), rel=0.05, abs=0)


@pytest.mark.parametrize("device", ["inductor2", "inductor3"])
def test_a_coils_values_take_the_rows_parameters_in_order(device):
    row = _manifest()["carrier_devices"][device]
    for spec in row["derived"].values():
        assert spec["args"] == row["refusal"]["args"] == ["w", "s", "d", "nr_r"]


def test_a_device_joins_all_its_terminals_for_direct_current():
    # A capacitor joins none.
    rows = _manifest()["carrier_devices"]
    joined = {device: [sorted(group) for group in row["dc_groups"]] for device, row in rows.items()}
    assert joined == {device: [] if device == "cap_cmim" else [sorted(row["terminals"])]
                      for device, row in rows.items()}


def test_the_coil_values_use_the_stackup_and_the_resistances_of_this_pdk():
    module = _device_function(_manifest()["carrier_devices"]["inductor2"]["derived"]["inductance"]).__globals__
    stackup = ET.parse(ROOT / "libs.tech/palace/workflow/INTM4TM2.xml")
    spans = {layer.get("Name"): (float(layer.get("Zmin")), float(layer.get("Zmax"))) for layer in stackup.iter("Layer")}
    for metal, short in (("TopMetal1", "TM1"), ("TopMetal2", "TM2")):
        low, high = spans[metal]
        assert (module[f"Z_{short}"], module[f"T_{short}"]) == pytest.approx(((low + high) / 2, high - low), abs=1e-9)
    routing = json.loads((ROOT / _manifest()["routing"]["variants"]["base"]["path"]).read_text(encoding="utf-8"))
    sheet = {layer["emitter_name"]: layer["resistance_ohm_per_sq"] for layer in routing["routing_layers"]}
    cut = {via["emitter_name"]: via["resistance_ohm_per_cut"] for via in routing["vias"]}
    assert module["SHEET"] == {"TM1": sheet["TopMetal1"], "TM2": sheet["TopMetal2"]}
    assert module["VIA_CUT"] == cut["TopVia2"]


@pytest.mark.parametrize("w, l, ohm", FILMS)
def test_the_resistance_of_a_film(w, l, ohm):
    assert _value("tfr", "resistance", w, l) == pytest.approx(ohm, rel=1e-3, abs=0)


@pytest.mark.live_tool
@pytest.mark.skipif(NGSPICE is None, reason="ngspice not on PATH")
@pytest.mark.parametrize("w, l, ohm", FILMS)
def test_the_ngspice_model_gives_the_same_resistance(tmp_path, w, l, ohm):
    deck = tmp_path / "film.sp"
    deck.write_text(f"""* resistance of a tfr
.include {ROOT}/libs.tech/ngspice/models/resistors_mod.lib
I1 0 a dc 1m
X1 a 0 tfr w={w}e-6 l={l}e-6
.control
op
let ohm = v(a)/1m
print ohm
quit 0
.endcontrol
.end
""")
    run = subprocess.run([NGSPICE, "-n", "-b", str(deck)], capture_output=True, text=True, timeout=60, cwd=tmp_path)
    measured = float(re.search(r"ohm = (\S+)", run.stdout).group(1))
    assert measured == pytest.approx(ohm, rel=1e-3, abs=0)
    assert measured == pytest.approx(_value("tfr", "resistance", w, l), rel=1e-5, abs=0)
