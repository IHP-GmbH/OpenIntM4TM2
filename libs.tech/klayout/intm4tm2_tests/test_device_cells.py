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
"""What a tool that places the device cells by script can rely on.

- The size drawn is the size asked. The cmim needs its argument Calculate set
  to 'C' for that: at its default the PDK callback, which runs only where
  tkinter is there, sizes the plate again from the capacitance.
  test_pcells_without_tkinter.py holds that the cells are the same without it.
- The box around all shapes of the cell, texts left out, and its centre. A
  tool places a device by that centre, so a change here moves every device
  already placed: it is a change of the PDK that the changelog has to name.
- Every terminal is a shape on the pin purpose of its metal, on metal
  the cell draws, with a text of the terminal's name inside.
"""

import importlib.util
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

PYTHON_DIR = Path(__file__).resolve().parents[1] / "python"

MIM, METAL5_PIN = (36, 0), (67, 2)
TFR = (146, 0)
VIA4, TOPVIA1, VMIM = (66, 0), (125, 0), (129, 0)
TOPMETAL1, TOPMETAL1_PIN = (126, 0), (126, 2)
TOPMETAL2_PIN = (134, 2)
# The text layers the LVS takes net names from.
NET_NAME_LAYERS = [(50, 25), (67, 25), (126, 25), (134, 25)]

# key: PCell, arguments, (layer, box) the size asked must give, extent and
# the terminals, each a pin layer and a box. Boxes in nm, as left, bottom, right, top.
# The centre a tool places by is the extent's, rounded down to the 5 nm grid.
CELLS = {
    # As the device rows of the technology package place them: every terminal on
    # TopMetal1.
    "cmim": dict(
        pcell="cmim", args={"Calculate": "C", "topMetalTerminals": "t", "w": "10u", "l": "5u"},
        body=(MIM, (0, 0, 10000, 5000)),
        extent=(-600, -600, 13320, 5600),
        terminals={"PLUS": (TOPMETAL1_PIN, (-40, -20, 10040, 5020)),
                   "MINUS": (TOPMETAL1_PIN, (11680, -600, 13320, 5600))}),
    "cmim_smallest_on_topmetal1": dict(
        pcell="cmim", args={"Calculate": "C", "topMetalTerminals": "t", "w": "1.14u", "l": "1.145u"},
        body=(MIM, (0, 0, 1140, 1145)),
        extent=(-600, -600, 4670, 1745),
        terminals={"PLUS": (TOPMETAL1_PIN, (-250, -250, 1390, 1390)),
                   "MINUS": (TOPMETAL1_PIN, (3030, -600, 4670, 1745))}),
    "tfr": dict(
        pcell="tfr", args={"w": "5u", "l": "10u", "contactRows": "1", "topMetalTerminals": "t"},
        body=(TFR, (0, 0, 5000, 10000)),
        extent=(0, -1640, 5000, 11640),
        terminals={"PLUS": (TOPMETAL1_PIN, (0, -1640, 5000, 0)),
                   "MINUS": (TOPMETAL1_PIN, (0, 10000, 5000, 11640))}),
    # As the cells draw them unless asked: the terminals where the device is.
    "cmim_on_metal5": dict(
        pcell="cmim", args={"Calculate": "C", "w": "10u", "l": "5u"},
        body=(MIM, (0, 0, 10000, 5000)),
        extent=(-600, -600, 10600, 5600),
        terminals={"PLUS": (TOPMETAL1_PIN, (-40, -20, 10040, 5020)),
                   "MINUS": (METAL5_PIN, (-600, -600, 10600, 5600))}),
    # The smallest plate, where TopMetal1 is wider than the MIM.
    "cmim_smallest": dict(
        pcell="cmim", args={"Calculate": "C", "w": "1.14u", "l": "1.145u"},
        body=(MIM, (0, 0, 1140, 1145)),
        extent=(-600, -600, 1740, 1745),
        terminals={"PLUS": (TOPMETAL1_PIN, (-250, -250, 1390, 1390)),
                   "MINUS": (METAL5_PIN, (-600, -600, 1740, 1745))}),
    # The largest plate, above the 8 pF at which the callback prints that it
    # restores the last value: with Calculate at 'C' the size stays.
    "cmim_largest": dict(
        pcell="cmim", args={"Calculate": "C", "w": "75u", "l": "75u"},
        body=(MIM, (0, 0, 75000, 75000)),
        extent=(-600, -600, 75600, 75600),
        terminals={"PLUS": (TOPMETAL1_PIN, (330, 330, 74670, 74670)),
                   "MINUS": (METAL5_PIN, (-600, -600, 75600, 75600))}),
    # Above 8 pF with a side the callback writes in mm: it was rounded to 94 um.
    "cmim_long_side": dict(
        pcell="cmim", args={"Calculate": "C", "w": "93.755u", "l": "58u"},
        body=(MIM, (0, 0, 93755, 58000)),
        extent=(-600, -600, 94355, 58600),
        terminals={"PLUS": (TOPMETAL1_PIN, (255, 20, 93495, 57980)),
                   "MINUS": (METAL5_PIN, (-600, -600, 94355, 58600))}),
    "tfr_on_metal5": dict(
        pcell="tfr", args={"w": "5u", "l": "10u", "contactRows": "1"},
        body=(TFR, (0, 0, 5000, 10000)),
        extent=(0, -200, 5000, 10200),
        terminals={"PLUS": (METAL5_PIN, (0, -200, 5000, 490)),
                   "MINUS": (METAL5_PIN, (0, 9510, 5000, 10200))}),
    "inductor2": dict(
        pcell="inductor2", args={"w": "20u", "s": "2.1u", "d": "280.82u", "nr_r": 3,
                                 "blockqrc": True, "subE": False},
        body=None, extent=(-234640, -1000, 234640, 469280),
        terminals={"LA": (TOPMETAL1_PIN, (-58180, -1000, -38180, 1000)),
                   "LB": (TOPMETAL1_PIN, (38180, -1000, 58180, 1000))}),
    # One turn has no crossing, so its ends stay on TopMetal2.
    "inductor2_one_turn": dict(
        pcell="inductor2", args={"w": "20u", "s": "2.1u", "d": "200u", "nr_r": 1},
        body=None, extent=(-150010, -1000, 150010, 300020),
        terminals={"LA": (TOPMETAL2_PIN, (-21050, -1000, -1050, 1000)),
                   "LB": (TOPMETAL2_PIN, (1050, -1000, 21050, 1000))}),
    "inductor3": dict(
        pcell="inductor3", args={"w": "20u", "s": "3u", "d": "200u", "nr_r": 2,
                                 "blockqrc": True, "subE": False},
        body=None, extent=(-173020, -1000, 173020, 346040),
        terminals={"LA": (TOPMETAL1_PIN, (-33000, -1000, -13000, 1000)),
                   "LB": (TOPMETAL1_PIN, (13000, -1000, 33000, 1000)),
                   "LC": (TOPMETAL2_PIN, (-10000, -1000, 10000, 1000))}),
}

# Widths in um: the smallest, just below and at a step in the number of Via4 and
# of TopVia1 cuts, one in between and the largest.
TFR_WIDTHS = [2.5, 2.785, 2.79, 2.935, 2.94, 8.17, 20]

SCRIPT = textwrap.dedent("""\
    import json
    import sys

    python_dir, request = sys.argv[1:3]
    sys.path.insert(0, python_dir)
    import pya
    import bump_mirror

    bump_mirror._ensure_pcell_lib()
    drawn = {}
    for key, (name, args) in json.loads(request).items():
        layout = pya.Layout()
        layout.dbu = 0.001
        layout.technology_name = "intm4tm2"
        cell = layout.create_cell(name, "IntM4TM2", args)
        shapes, texts = [], []
        for index in layout.layer_indexes():
            info = layout.get_info(index)
            layer = [info.layer, info.datatype]
            region = pya.Region(cell.begin_shapes_rec(index)).merged()
            for polygon in region.each():
                b = polygon.bbox()
                shapes.append([layer, [b.left, b.bottom, b.right, b.top]])
            for text in pya.Texts(cell.begin_shapes_rec(index)).each():
                texts.append([layer, text.string, [text.trans.disp.x, text.trans.disp.y]])
        drawn[key] = {"shapes": sorted(shapes), "texts": sorted(texts)}
    print("DRAWN " + json.dumps(drawn))
""")


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    env = dict(os.environ, KLAYOUT_HOME=str(tmp_path_factory.mktemp("klayout_home")))
    env.pop("KLAYOUT_PATH", None)
    env.pop("KLAYOUT_LYP_FILE", None)
    request = {key: (cell["pcell"], cell["args"]) for key, cell in CELLS.items()}
    request |= {f"{cell}_wrong_switch": (cell, {"topMetalTerminals": "true"}) for cell in ("cmim", "tfr")}
    request |= {f"tfr_{w}_wide": ("tfr", {**CELLS["tfr"]["args"], "w": f"{w}u"}) for w in TFR_WIDTHS}
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT, str(PYTHON_DIR), json.dumps(request)],
        capture_output=True, text=True, env=env, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    line = [part for part in result.stdout.splitlines() if part.startswith("DRAWN ")]
    assert len(line) == 1, result.stdout + result.stderr
    return json.loads(line[0][len("DRAWN "):])


def _boxes(cell, layer):
    return [tuple(box) for at, box in cell["shapes"] if tuple(at) == layer]


def _extent(cell):
    boxes = [box for _, box in cell["shapes"]]
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def _inside(point, box):
    return box[0] < point[0] < box[2] and box[1] < point[1] < box[3]


def _pins(cell, layer, name):
    """The shapes on `layer` with a text of `name` inside, by their boxes: a
    pin is a rectangle."""
    points = [at for _, text, at in cell["texts"] if text == name]
    return [box for box in _boxes(cell, layer) if any(_inside(point, box) for point in points)]


@pytest.mark.parametrize("key", [key for key, cell in CELLS.items() if cell["body"]])
def test_size_drawn_is_size_asked(drawn, key):
    layer, box = CELLS[key]["body"]
    assert _boxes(drawn[key], layer) == [box]


@pytest.mark.parametrize("key", CELLS)
def test_extent(drawn, key):
    assert _extent(drawn[key]) == CELLS[key]["extent"]


@pytest.mark.parametrize("key", CELLS)
def test_terminals(drawn, key):
    cell = drawn[key]
    for name, (layer, box) in CELLS[key]["terminals"].items():
        assert _pins(cell, layer, name) == [box], name
        assert any(b[0] <= box[0] and b[1] <= box[1] and b[2] >= box[2] and b[3] >= box[3]
                   for b in _boxes(cell, (layer[0], 0))), f"{name}: no metal under the pin"


@pytest.mark.parametrize("key", CELLS)
def test_terminal_texts_do_not_name_nets(drawn, key):
    # The LVS reads net names from these layers: a text there would give
    # every device in a layout the same two nets.
    assert [text for text in drawn[key]["texts"] if tuple(text[0]) in NET_NAME_LAYERS] == []


@pytest.mark.parametrize("key", [key for key, cell in CELLS.items() if cell["pcell"] == "cmim"])
def test_minus_text_is_beside_the_top_plate(drawn, key):
    # The bottom plate lies under the top one. A text outside the top plate
    # says without doubt which one it names.
    points = [at for _, text, at in drawn[key]["texts"] if text == "MINUS"]
    assert len(points) == 1
    assert not _inside(points[0], CELLS[key]["terminals"]["PLUS"][1])


def test_the_switch_adds_only_what_leads_up(drawn):
    """The film or the plate and its contacts are the same with the terminals
    on TopMetal1, at the one row of contacts the device rows ask for."""
    for on, off in (("cmim", "cmim_on_metal5"), ("tfr", "tfr_on_metal5")):
        for layer in (MIM, TFR, VMIM, VIA4):
            assert _boxes(drawn[on], layer) == _boxes(drawn[off], layer), (on, layer)
        assert _boxes(drawn[off], TOPVIA1) == [] != _boxes(drawn[on], TOPVIA1), on


@pytest.mark.parametrize("cell", ["cmim", "tfr"])
def test_a_switch_that_is_neither_draws_nothing(drawn, cell):
    assert drawn[f"{cell}_wrong_switch"] == {"shapes": [], "texts": []}


@pytest.mark.parametrize("w", TFR_WIDTHS)
def test_the_contact_resistance_of_the_tfr_counts_what_is_drawn(drawn, w):
    # Loaded by its path, as a tool outside KLayout loads it.
    spec = importlib.util.spec_from_file_location("tfr_limits", PYTHON_DIR / "intm4tm2_pycell_lib/ihp/tfr_limits.py")
    limits = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(limits)
    cell = drawn[f"tfr_{w}_wide"]
    via4, topvia1, inside, bar = limits.contact_geometry(w)
    assert (len(_boxes(cell, VIA4)), len(_boxes(cell, TOPVIA1))) == (2 * via4, 2 * topvia1)
    _, bottom, _, top = min(_boxes(cell, VIA4), key=lambda box: box[1])
    assert (bottom + top) / 2 == pytest.approx(inside * 1000)
    assert _pins(cell, TOPMETAL1_PIN, "PLUS") == [(0, pytest.approx(-bar * 1000), w * 1000, 0)]
