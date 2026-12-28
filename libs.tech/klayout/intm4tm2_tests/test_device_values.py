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
LEGS = ("resistance_la", "resistance_lb", "resistance_lc")
VALUES = {
    "cap_cmim": {"capacitance": ("F", {"assumed": True})},
    "inductor2": {"inductance": ("H", COIL), "resistance": ("ohm", COIL)},
    "inductor3": {"inductance": ("H", COIL), "resistance": ("ohm", COIL), **{leg: ("ohm", COIL) for leg in LEGS}},
    "tfr": {"resistance": ("ohm", {"assumed": True}), "resistance_with_contacts": ("ohm", {"assumed": True})},
}
# Solved with a 3D field solver between LA and LB, no metal on the backside, at
# 0.03 GHz: w, s, d in um, turns, inductance in H, resistance in Ohm.
SOLVED = [("inductor2", (6, 3, 90, 2), 733.64e-12, 2.0869), ("inductor3", (8, 3, 160, 4), 5066.86e-12, 4.5641)]
FILMS = [(2.5, 3.5, 34.72), (5, 20, 99.60), (2.5, 100, 992.06)]
# Solved as two sheets, the film and Metal5, joined by the cuts the cell draws,
# from one bar of TopMetal1 to the other, with SG13G2's largest values of the
# cuts and of Metal5: w, l in um, resistance in Ohm.
FILMS_WITH_CONTACTS = [(2.5, 3.5, 41.239), (2.78, 3.5, 38.482), (2.93, 3.5, 35.845), (5, 20, 102.454),
                       (20, 3.5, 5.033)]
# w, s, d in um and turns of an inductor3, inside the range of the ngspice model.
COILS = [(10, 2.1, 200, 2), (6, 3, 90, 2), (20, 5, 400, 2), (20, 2.1, 174.22, 2)]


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


@pytest.mark.parametrize("size", [*COILS, (10, 3, 200, 4)])
def test_the_legs_from_la_and_lb_add_up_to_the_resistance(size):
    la, lb, _ = (_value("inductor3", leg, *size) for leg in LEGS)
    assert la + lb == pytest.approx(_value("inductor3", "resistance", *size), rel=1e-12, abs=0)


@pytest.mark.parametrize("turns", [2, 4])
def test_the_legs_of_a_coil_worked_out_by_hand(turns):
    la, lb, lc = (_value("inductor3", leg, 10, 2.1, 200, turns) for leg in LEGS)
    # The tap lead: 36 um of TopMetal2, 10 um wide.
    assert lc == pytest.approx(0.011 * 36 / 10, rel=1e-9, abs=0)
    # At a crossing one strand goes down to TopMetal1, over about 30 um, through
    # two arrays of 5 x 5 cuts. With two turns it is the one from LB; with four,
    # the one from LB twice and the one from LA once.
    assert lb - la == pytest.approx(2 * 1.1 / 25 + (0.018 - 0.011) * 30 / 10, abs=0.003)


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


@pytest.mark.parametrize("w, l, ohm", FILMS_WITH_CONTACTS)
def test_the_resistance_with_contacts_is_never_too_low(w, l, ohm):
    assert ohm <= _value("tfr", "resistance_with_contacts", w, l) <= 1.012 * ohm


def test_the_contacts_count_with_the_largest_values_of_the_routing_file():
    module = _device_function(_manifest()["carrier_devices"]["tfr"]["derived"]["resistance_with_contacts"]).__globals__
    routing = json.loads((ROOT / _manifest()["routing"]["variants"]["base"]["path"]).read_text(encoding="utf-8"))
    sheet = {layer["emitter_name"]: layer["largest_resistance_ohm_per_sq"] for layer in routing["routing_layers"]}
    cut = {via["emitter_name"]: via["largest_resistance_ohm_per_cut"] for via in routing["vias"]}
    assert module["VIA4_CUT_MAX"] == cut["Via4"]
    assert module["TOPVIA1_CUT_MAX"] == cut["TopVia1"]
    assert module["METAL5_SHEET_MAX"] == sheet["Metal5"]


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


@pytest.mark.live_tool
@pytest.mark.skipif(NGSPICE is None, reason="ngspice not on PATH")
@pytest.mark.parametrize("size", COILS)
def test_the_ngspice_model_gives_nearly_the_same_legs(tmp_path, size):
    """A current through two terminals, the third open: the voltage from the
    open one to a driven one is that of a single leg. The model claims the
    resistance between LA and LB only, so a leg may differ by more than that one."""
    w, s, d, turns = size
    deck = tmp_path / "coil.sp"
    coil = f"inductor3 w={w}u s={s}u d={d}u nr_r={turns}"
    deck.write_text(f"""* resistance of the legs of an inductor3
.include {ROOT}/libs.tech/ngspice/models/inductors_mod.lib
I1 0 a1 1
X1 a1 b1 0 {coil}
R1 b1 0 1e12
I2 0 b2 1
X2 a2 b2 0 {coil}
R2 a2 0 1e12
.control
op
let la = v(a1) - v(b1)
let lb = v(b2) - v(a2)
let lc = v(b1)
print la
print lb
print lc
quit 0
.endcontrol
.end
""")
    run = subprocess.run([NGSPICE, "-n", "-b", str(deck)], capture_output=True, text=True, timeout=60, cwd=tmp_path)
    la, lb, lc = (float(re.search(rf"^{name} = (\S+)", run.stdout, re.M).group(1)) for name in ("la", "lb", "lc"))
    assert la == pytest.approx(_value("inductor3", "resistance_la", *size), rel=0.04, abs=0)
    assert lb == pytest.approx(_value("inductor3", "resistance_lb", *size), rel=0.04, abs=0)
    # The model ends the tap lead at the edge of the turn, the value at its middle: half a square of TopMetal2.
    assert lc + 0.011 / 2 == pytest.approx(_value("inductor3", "resistance_lc", *size), rel=1e-3, abs=0)
