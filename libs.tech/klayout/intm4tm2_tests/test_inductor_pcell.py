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
"""The 'inductor2' and 'inductor3' PCells draw on the 5 nm grid, on the
interposer layers only, with their terminals, and label the diameter they draw.

The cells raise a d below the minimum for the chosen w, s and nr_r to that
minimum. The cases below include raised cells and an s off the 10 nm step,
the two ways the octagon's vertices could fall between grid points, since the
cell draws d/2 and s/2 on each side of its axis.

One headless klayout batch draws every case and writes one GDS each, plus the
minimum diameter the cell computes for each case, read from the library.
"""

import json
import os
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

import klayout.db as kdb

REPO_KLAYOUT = Path(__file__).resolve().parents[1]
PYTHON_DIR = REPO_KLAYOUT / "python"
KLAYOUT_BIN = shutil.which("klayout")
# Every case here starts the klayout binary.
pytestmark = pytest.mark.live_tool

GRID_DBU = 5  # 5 nm at a dbu of 1 nm

TM2, TM2_PIN = (134, 0), (134, 2)
TM1, TM1_PIN = (126, 0), (126, 2)
TV2 = (133, 0)
IND, IND_PIN, IND_TEXT = (27, 0), (27, 2), (27, 25)
NORCX, LBE = (148, 0), (157, 0)
TEXT = (63, 0)
NOFILL = {(50, 23), (67, 23), (126, 23), (134, 23)}
# What a cell with blockqrc set and subE unset draws; LBE joins with subE.
# A single turn has no crossing, so no TopMetal1 and no TopVia2.
ONE_TURN_LAYERS = {TM2, TM2_PIN, IND, IND_PIN, IND_TEXT, NORCX, TEXT} | NOFILL
DEFAULT_LAYERS = ONE_TURN_LAYERS | {TM1, TM1_PIN, TV2}

# (name, cell, params, raised): raised says d is below the minimum.
CASES = [
    ("ind2_default", "inductor2", {}, False),
    ("ind3_default", "inductor3", {}, False),
    ("ind2_raised", "inductor2", {"w": "2u", "s": "3u", "d": "50u", "nr_r": 3}, True),
    ("ind3_raised", "inductor3", {"w": "5u", "s": "3u", "d": "50u", "nr_r": 2}, True),
    ("ind2_s_off_step", "inductor2", {"w": "2u", "s": "2.105u", "d": "10u", "nr_r": 2}, True),
    ("ind2_subE", "inductor2", {"subE": True}, False),
]

BATCH = textwrap.dedent("""\
    import json
    import sys
    import pya

    if 'intm4tm2' in pya.Technology.technology_names():
        tech = pya.Technology.technology_by_name('intm4tm2')
    else:
        tech = pya.Technology.create_technology('intm4tm2')
    tech.load({lyt_path!r})

    sys.path.insert(0, {python_dir!r})
    sys.path.insert(0, {api_dir!r})

    import intm4tm2_pycell_lib  # registers the 'IntM4TM2' library
    from intm4tm2_pycell_lib.ihp.utility_functions import inductor_minD, GridFix, Numeric

    minimum = {{}}
    for name, cellname, params, _ in {cases!r}:
        layout = pya.Layout()
        layout.dbu = 0.001
        layout.technology_name = 'intm4tm2'
        cell = layout.create_cell(cellname, 'IntM4TM2', params)
        assert cell is not None, 'create_cell returned None for ' + name
        drawn = dict(cell.pcell_parameters_by_name())
        # w and s as the cell snaps them before it computes its minimum
        w = GridFix(Numeric(drawn['w']) * 5e5) * 2
        s = GridFix(Numeric(drawn['s']) * 5e5) * 2
        minimum[name] = inductor_minD(w, s, int(drawn['nr_r']), 0.01)
        top = layout.create_cell('TOP')
        top.insert(pya.DCellInstArray(cell.cell_index(), pya.DTrans()))
        opts = pya.SaveLayoutOptions()
        opts.write_context_info = False
        layout.write({out_dir!r} + '/' + name + '.gds', opts)

    with open({out_dir!r} + '/minimum.json', 'w') as f:
        json.dump(minimum, f)
""")


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    if KLAYOUT_BIN is None:
        pytest.skip("klayout binary not on PATH")
    out_dir = tmp_path_factory.mktemp("inductors")
    script = out_dir / "gen_inductors.py"
    script.write_text(BATCH.format(
        lyt_path=str(REPO_KLAYOUT / "tech" / "intm4tm2.lyt"),
        python_dir=str(PYTHON_DIR),
        api_dir=str(PYTHON_DIR / "pycell4klayout-api" / "source" / "python"),
        cases=CASES,
        out_dir=str(out_dir)))
    home = out_dir / "klayout_home"
    home.mkdir()
    env = dict(os.environ, KLAYOUT_HOME=str(home))
    # Keep other PDKs' layer tables and technologies out of the batch.
    env.pop("KLAYOUT_LYP_FILE", None)
    env.pop("KLAYOUT_PATH", None)
    result = subprocess.run([KLAYOUT_BIN, "-zz", "-rx", "-r", str(script)],
                            capture_output=True, text=True, env=env, timeout=300)
    assert result.returncode == 0, f"inductor batch failed:\n{result.stdout}\n{result.stderr}"
    minimum = json.loads((out_dir / "minimum.json").read_text())
    layouts = {}
    for name, *_ in CASES:
        layout = kdb.Layout()
        layout.read(str(out_dir / f"{name}.gds"))
        layouts[name] = layout
    return layouts, minimum


def _layers(layout):
    top = layout.top_cell()
    return {(layout.get_info(i).layer, layout.get_info(i).datatype)
            for i in layout.layer_indexes() if not top.bbox_per_layer(i).empty()}


def _texts(layout, layer):
    top = layout.top_cell()
    idx = layout.find_layer(*layer)
    if idx is None:
        return []
    return [it.shape().text.string for it in top.begin_shapes_rec(idx).each()
            if it.shape().is_text()]


@pytest.mark.parametrize("name", [c[0] for c in CASES])
def test_every_vertex_on_the_grid(drawn, name):
    layout = drawn[0][name]
    top = layout.top_cell()
    off = set()
    for idx in layout.layer_indexes():
        for it in top.begin_shapes_rec(idx).each():
            shape = it.shape()
            if shape.is_text():
                continue
            for pt in shape.polygon.transformed(it.trans()).each_point_hull():
                if pt.x % GRID_DBU or pt.y % GRID_DBU:
                    info = layout.get_info(idx)
                    off.add((info.layer, info.datatype))
    assert not off, f"{name}: vertices off the 5 nm grid on {sorted(off)}"


@pytest.mark.parametrize("name", [c[0] for c in CASES])
def test_interposer_layers_only(drawn, name):
    allowed = DEFAULT_LAYERS | {LBE}
    leaked = _layers(drawn[0][name]) - allowed
    assert not leaked, f"{name}: layers outside the interposer cell set: {sorted(leaked)}"


def test_default_cells_draw_the_default_layer_sets(drawn):
    assert _layers(drawn[0]["ind2_default"]) == ONE_TURN_LAYERS
    assert _layers(drawn[0]["ind3_default"]) == DEFAULT_LAYERS


def test_crossings_on_TopMetal1_through_TopVia2(drawn):
    assert {TM1, TM1_PIN, TV2} <= _layers(drawn[0]["ind2_raised"])


def test_subE_adds_LBE(drawn):
    assert _layers(drawn[0]["ind2_subE"]) == ONE_TURN_LAYERS | {LBE}


@pytest.mark.parametrize("name,cell", [(c[0], c[1]) for c in CASES])
def test_terminals(drawn, name, cell):
    expected = {"LA", "LB", "LC"} if cell == "inductor3" else {"LA", "LB"}
    assert set(_texts(drawn[0][name], IND_TEXT)) == expected


@pytest.mark.parametrize("name,params,raised", [(c[0], c[2], c[3]) for c in CASES])
def test_label_states_the_drawn_diameter(drawn, name, params, raised):
    layouts, minimum = drawn
    labels = [t for t in _texts(layouts[name], TEXT) if "diameter=" in t]
    assert len(labels) == 1, f"{name}: {labels}"
    stated = float(labels[0].split("diameter=")[1].split()[0])
    if raised:
        assert float(params["d"].rstrip("u")) < minimum[name]
        assert stated == pytest.approx(minimum[name], abs=1e-9)
    else:
        assert stated >= minimum[name]
