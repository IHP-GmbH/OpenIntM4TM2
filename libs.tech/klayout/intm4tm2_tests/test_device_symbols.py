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
"""The Xschem symbols of inductor2, inductor3 and tfr.

A symbol is read here as a tool reads it: its pins in file order, which is the
order of the nets in the netlist, and its attributes. With xschem on PATH one
sheet with all three is netlisted.
"""

import os
import re
import subprocess

import pytest

from test_cmim_symbol import LIBS_TECH, NETLABEL_SYM, XSCHEM_BIN, _global_attrs, _quoted_attr

SYMBOLS = LIBS_TECH / "xschem" / "intm4tm2_pr"

# device: instance name, pins with their place on the sheet, size attributes.
COIL = {"w": "2.0e-6", "s": "2.1e-6", "d": "25.84e-6", "nr_r": "2"}
DEVICES = {
    "inductor2": ("L1", {"LA": (0, -30), "LB": (0, 30)}, COIL),
    "inductor3": ("L1", {"LA": (0, -30), "LB": (0, 30), "LC": (-20, 0)}, COIL),
    "tfr": ("R1", {"PLUS": (0, -30), "MINUS": (0, 30)}, {"w": "2.5e-6", "l": "3.5e-6"}),
}


def _text(device):
    return (SYMBOLS / f"{device}.sym").read_text(encoding="utf-8")


@pytest.mark.parametrize("device", DEVICES)
def test_pins(device):
    pins = re.findall(r"^B 5 (\S+) (\S+) (\S+) (\S+) \{name=(\w+) dir=inout\}", _text(device), re.M)
    assert {name: ((float(x1) + float(x2)) / 2, (float(y1) + float(y2)) / 2) for x1, y1, x2, y2, name in pins} \
        == DEVICES[device][1]
    assert [pin[4] for pin in pins] == list(DEVICES[device][1])


@pytest.mark.parametrize("device", DEVICES)
def test_attributes(device):
    name, _, sizes = DEVICES[device]
    attrs = _global_attrs(_text(device))
    template = dict(item.split("=", 1) for item in _quoted_attr(attrs, "template").split())
    assert template == {"name": name, "model": device, "spiceprefix": "X", **sizes}
    line = "@name @pinlist @model " + " ".join(f"{size}=@{size}" for size in sizes)
    assert _quoted_attr(attrs, "format") == "@spiceprefix" + line
    # The letter the LVS knows the device by, whatever the instance is called.
    assert _quoted_attr(attrs, "lvs_format") == name[0] + line
    # A tool that reads the symbol refuses an escaped quote, and this PDK ships
    # no Tcl procedure a symbol could call.
    assert "\\" not in attrs and "drc=" not in attrs and "tcleval" not in _text(device)


@pytest.mark.live_tool
@pytest.mark.skipif(XSCHEM_BIN is None, reason="xschem binary not on PATH")
@pytest.mark.parametrize("lvs", [False, True])
def test_netlist(tmp_path, lvs):
    (tmp_path / "netlabel.sym").write_text(NETLABEL_SYM)
    sheet, expected, labels = ["v {xschem version=3.4.8RC file_version=1.3}", "G {}", "K {}", "V {}", "S {}", "E {}"], [], 0
    for index, (device, (_, pins, sizes)) in enumerate(DEVICES.items()):
        x0, values = 300 * index, " ".join(f"{size}={value}" for size, value in sizes.items())
        sheet.append(f"C {{{SYMBOLS / device}.sym}} {x0} 0 0 0 {{name=D{index} model={device} {values} spiceprefix=X}}")
        for pin, (x, y) in pins.items():
            labels += 1
            sheet.append(f"C {{netlabel.sym}} {x0 + x} {y} 0 0 {{name=l{labels} lab={device}_{pin}}}")
        nets = " ".join(f"{device}_{pin}" for pin in pins)
        letter = DEVICES[device][0][0] if lvs else "X"
        expected.append(f"{letter}D{index} {nets} {device} {values}")
    (tmp_path / "devices.sch").write_text("\n".join(sheet) + "\n")
    result = subprocess.run(
        [XSCHEM_BIN, *(["--preinit", "set lvs_netlist 1"] if lvs else []), "--netlist", "--quit", "--no_x", "--spice", "-o", str(tmp_path), "-N", "devices.spice",
         str(tmp_path / "devices.sch")],
        capture_output=True, text=True, cwd=tmp_path, env=dict(os.environ, HOME=str(tmp_path)), timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    lines = (tmp_path / "devices.spice").read_text().splitlines()
    assert [line for line in lines if re.match(r"[XLR]D\d", line)] == expected
