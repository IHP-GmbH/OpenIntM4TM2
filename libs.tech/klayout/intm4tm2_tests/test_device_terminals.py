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
"""cap_cmim and tfr as the device rows of the technology package place them,
with every terminal on TopMetal1.

The names of the nets are on TopMetal1 only, so a pass also shows that the way
up from Metal5 connects. Then one thing is wrong at a time in the layout and
the netlist stays right: the LVS has to report it. The plates of a capacitor
are not equal for it, so exchanged plates fail.

One exchange it cannot report: two capacitors of one size with their nets
exchanged are the same circuit. A tool that needs to know which of the two is
where has to compare the places.
"""

import subprocess
import sys

import pytest

from test_passive_lvs import (KLAYOUT_BIN, REPO_KLAYOUT, ROWS, TOPCELL, _draw, _env, _lvs, film)

RUN_DRC = REPO_KLAYOUT / "tech" / "drc" / "run_drc.py"
TV1, TM1 = (125, 0), (126, 0)

pytestmark = [
    pytest.mark.live_tool,
    pytest.mark.skipif(KLAYOUT_BIN is None, reason="klayout binary not on PATH"),
]


def cap(w=10.0, l=5.0, plus="A", minus="B", angle=0, cut=(), add=()):  # noqa: E741
    """A capacitor with a wire down from PLUS and one up from MINUS."""
    return dict(cell="cmim", angle=angle, mirror=False, step=40, cut=list(cut), add=list(add), label=None,
                metal={"PLUS": 126, "MINUS": 126}, wire=1.64, nets={"PLUS": plus, "MINUS": minus},
                args=dict(w=f"{w}u", l=f"{l}u") | ROWS["cap_cmim"]["pcell"]["fixed"], sizes=dict(w=w, l=l))


def resistor(**changed):
    return film(**changed) | dict(nets={"PLUS": "A", "MINUS": "B"})


def reference(*devices):
    """devices: (PLUS, MINUS, w, l) of each capacitor."""
    ports = sorted({net for device in devices for net in device[:2]})
    lines = [f"C{i} {plus} {minus} cap_cmim w={w}u l={l}u m=1" for i, (plus, minus, w, l) in enumerate(devices)]
    return "\n".join([f".SUBCKT {TOPCELL} {' '.join(ports)}", *lines, ".ENDS", ""])


ONE = reference(("A", "B", 10, 5))
RAILS = reference(("VDD", "VSS", 10, 5), ("VDD", "VSS", 12, 8))
PAIR = reference(("A", "B", 10, 5), ("C", "D", 12, 8))
TWINS = reference(("A", "B", 10, 5), ("C", "D", 10, 5))
FILM = f".SUBCKT {TOPCELL} A B\nR0 A B tfr w=5u l=20u\n.ENDS\n"
# VDD below the two capacitors, VSS above them.
RAIL = [(TM1, (0, -16, 60, -14)), (TM1, (0, 16, 60, 18))]

# name: the devices of the layout, the netlist
RIGHT = {
    "one": ([cap()], ONE),
    "smallest": ([cap(1.14, 1.145)], reference(("A", "B", 1.14, 1.145))),
    "largest": ([cap(75.0, 75.0)], reference(("A", "B", 75, 75))),
    "between_two_rails": ([cap(plus="VDD", minus="VSS", add=RAIL), cap(12.0, 8.0, "VDD", "VSS")], RAILS),
    "two_sizes": ([cap(), cap(12.0, 8.0, "C", "D")], PAIR),
    "film": ([resistor()], FILM),
}
WRONG = {
    "plates_exchanged": ([cap(plus="B", minus="A")], ONE),
    # The second one is turned round, so its PLUS is on VSS.
    "plates_of_one_exchanged_between_two_rails": (
        [cap(plus="VDD", minus="VSS", add=RAIL), cap(12.0, 8.0, "VSS", "VDD", angle=180)], RAILS),
    "nets_of_two_sizes_exchanged": ([cap(plus="C", minus="D"), cap(12.0, 8.0, "A", "B")], PAIR),
    "both_plates_on_one_net": ([cap(add=[(TM1, (9, 1, 12, 3))])], ONE),
    "no_way_up_from_the_plate": ([cap(cut=[(TV1, (11, -1, 14, 6))])], ONE),
    "no_way_up_from_the_film": ([resistor(cut=[(TV1, (-1, -2, 6, 0))])], FILM),
}
NOT_SEEN = {"nets_of_two_equal_ones_exchanged": ([cap(plus="C", minus="D"), cap()], TWINS)}
CASES = RIGHT | WRONG | NOT_SEEN

# The smallest and the largest of each, and the long sides.
DRC_SIZES = {"cap_cmim": [(1.14, 1.145), (1.14, 100), (100, 1.14), (75, 75), (93.755, 58)],
             "tfr": [(2.5, 3.5), (20, 3.5), (2.5, 100), (20, 100)]}


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    out = tmp_path_factory.mktemp("device_terminals")
    _draw(out, {name: devices for name, (devices, _) in CASES.items()})
    return {name: _lvs(out, name, name, netlist) for name, (_, netlist) in CASES.items()}


@pytest.mark.parametrize("name", RIGHT)
def test_the_right_layout_passes(runs, name):
    assert runs[name]["code"] == 0, runs[name]["out"]


@pytest.mark.parametrize("name", WRONG)
def test_a_wrong_layout_fails(runs, name):
    assert runs[name]["code"] == 1, runs[name]["out"]
    assert "LVS netlists do NOT match" in runs[name]["out"]


@pytest.mark.parametrize("name", NOT_SEEN)
def test_what_the_lvs_cannot_see(runs, name):
    assert runs[name]["code"] == 0, runs[name]["out"]


def test_every_size_is_drc_clean(tmp_path):
    cases = [dict(cell=ROWS[device]["pcell"]["cell"], angle=0, mirror=False, step=200, cut=[], add=[], label=None,
                  metal={}, nets={}, sizes={}, args=dict(w=f"{w}u", l=f"{l}u") | ROWS[device]["pcell"]["fixed"])
             for device, sizes in DRC_SIZES.items() for w, l in sizes]
    # The control: a bar of TopMetal1 nearer to the plate than its rule.
    near = cases[0] | dict(add=[(TM1, (3.025, -0.6, 4, 1.745))])
    _draw(tmp_path, {"clean": cases, "near": [near]})
    codes = {}
    for name in ("clean", "near"):
        done = subprocess.run(
            [sys.executable, str(RUN_DRC), f"--path={tmp_path / name}.gds", f"--topcell={TOPCELL}",
             f"--run_dir={tmp_path / name}", "--run_mode=flat", "--mp=1", "--threads=1"],
            capture_output=True, text=True, env=_env(tmp_path), timeout=600)
        codes[name] = done.returncode, done.stdout + done.stderr
    assert codes["clean"][0] == 0, codes["clean"][1]
    assert codes["near"][0] == 1 and "['TM1.b']" in codes["near"][1], codes["near"][1]
