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

A size inductor_limits refuses draws nothing and prints the reason. The cases
that are drawn include the sizes where the drawing is tightest: the smallest d,
an s wide enough that the leads set it, and a w that only just holds a row of
TopVia2 cuts. All but the subE case are put through the default DRC decks.

One headless klayout batch draws every case and writes one GDS each.
"""

import importlib.util
import os
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

import klayout.db as kdb
import klayout.rdb as rdb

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

# (name, cell, params)
CASES = [
    ("ind2_default", "inductor2", {}),
    ("ind3_default", "inductor3", {}),
    ("ind2_three_turns", "inductor2", {"w": "2u", "s": "3u", "d": "53.84u", "nr_r": 3}),
    ("ind2_subE", "inductor2", {"subE": True}),
    # One turn, wide opening: an outline that ran past the flat left sharp tips.
    ("ind2_wide_opening", "inductor2", {"w": "2u", "s": "10u", "d": "33.83u"}),
    # 3.88 um is 0.02 more than two cuts in a row need: one is drawn.
    ("ind2_tight_cuts", "inductor2", {"w": "3.88u", "s": "2.1u", "d": "70.11u", "nr_r": 3}),
    ("ind3_wide_space", "inductor3", {"w": "2u", "s": "21.93u", "d": "116.35u"}),
    ("ind2_widest", "inductor2", {"w": "29.99u", "s": "5u", "d": "200u"}),
]

# (name, cell, w, s, d, nr_r): a sample of the checks of inductor_limits
REFUSED = [
    ("off_step", "inductor2", 2, 2.105, 50, 2),
    ("odd_turns", "inductor3", 2, 2.1, 100, 3),
    ("too_wide", "inductor2", 30, 5, 200, 1),
    ("small_d", "inductor3", 5, 3, 50, 2),
]


def _limits():
    spec = importlib.util.spec_from_file_location(
        "inductor_limits_by_path", PYTHON_DIR / "intm4tm2_pycell_lib" / "ihp" / "inductor_limits.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BATCH = textwrap.dedent("""\
    import inspect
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
    print('library file:', inspect.getfile(intm4tm2_pycell_lib))

    for name, cellname, params in {cases!r}:
        layout = pya.Layout()
        layout.dbu = 0.001
        layout.technology_name = 'intm4tm2'
        cell = layout.create_cell(cellname, 'IntM4TM2', params)
        assert cell is not None, 'create_cell returned None for ' + name
        top = layout.create_cell('TOP')
        top.insert(pya.DCellInstArray(cell.cell_index(), pya.DTrans()))
        opts = pya.SaveLayoutOptions()
        opts.write_context_info = False
        layout.write({out_dir!r} + '/' + name + '.gds', opts)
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
        cases=CASES + [
            (name, cell, {"w": f"{w}u", "s": f"{s}u", "d": f"{d}u", "nr_r": turns})
            for name, cell, w, s, d, turns in REFUSED],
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
    expected = str(PYTHON_DIR / "intm4tm2_pycell_lib" / "__init__.py")
    assert f"library file: {expected}" in result.stdout, result.stdout
    layouts = {}
    for name, *_ in CASES + REFUSED:
        layout = kdb.Layout()
        layout.read(str(out_dir / f"{name}.gds"))
        layouts[name] = layout
    return layouts, result.stdout + result.stderr, env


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
    assert {TM1, TM1_PIN, TV2} <= _layers(drawn[0]["ind2_three_turns"])


def test_subE_adds_LBE(drawn):
    assert _layers(drawn[0]["ind2_subE"]) == ONE_TURN_LAYERS | {LBE}


@pytest.mark.parametrize("name,cell", [(c[0], c[1]) for c in CASES])
def test_terminals(drawn, name, cell):
    expected = {"LA", "LB", "LC"} if cell == "inductor3" else {"LA", "LB"}
    assert set(_texts(drawn[0][name], IND_TEXT)) == expected


@pytest.mark.parametrize("name,params", [(c[0], c[2]) for c in CASES if "d" in c[2]])
def test_label_states_the_diameter(drawn, name, params):
    labels = [t for t in _texts(drawn[0][name], TEXT) if "diameter=" in t]
    assert len(labels) == 1, f"{name}: {labels}"
    assert float(labels[0].split("diameter=")[1].split()[0]) == float(params["d"].rstrip("u"))


@pytest.mark.parametrize("name,cell,w,s,d,turns", REFUSED, ids=[c[0] for c in REFUSED])
def test_a_refused_size_draws_nothing_and_says_why(drawn, name, cell, w, s, d, turns):
    layouts, output, _ = drawn
    assert not _layers(layouts[name])
    message = _limits().inductor_refusal(cell, w, s, d, turns)
    assert message and message in output, output


def test_drawn_cells_are_drc_clean(drawn, tmp_path):
    """Every drawn case, placed apart in one layout, under the default decks.
    The subE case is left out: its LBE is a known gap (see the README)."""
    layouts, _, env = drawn
    layout = kdb.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("TOP")
    x = 0
    for name, _, params in CASES:
        if params.get("subE"):
            continue
        cell = layout.create_cell(name)
        cell.copy_tree(layouts[name].top_cell())
        x += 500
        top.insert(kdb.DCellInstArray(cell.cell_index(), kdb.DTrans(kdb.DVector(x, 0))))
    gds, report = tmp_path / "inductors.gds", tmp_path / "inductors.lyrdb"
    layout.write(str(gds))
    result = subprocess.run(
        [KLAYOUT_BIN, "-b", "-r", str(REPO_KLAYOUT / "tech" / "drc" / "intm4tm2.drc"),
         "-rd", f"input={gds}", "-rd", "topcell=TOP", "-rd", f"report={report}",
         "-rd", "run_mode=flat", "-rd", "threads=1"],
        capture_output=True, text=True, env=env, timeout=600)
    assert result.returncode == 0, f"DRC run failed:\n{result.stdout}\n{result.stderr}"
    db = rdb.ReportDatabase("")
    db.load(str(report))
    found = {cat.name(): cat.num_items() for cat in db.each_category()}
    # The run is only a witness if the rules that bound the cells ran.
    for rule in ("TM2.a", "TM2.b", "TV2.c", "TV2.d", "Slt.c_TM2", "topmetal2_drw_Acute"):
        assert rule in found, f"{rule} did not run: {sorted(found)}"
    fired = {rule: count for rule, count in found.items() if count}
    assert not fired, f"PCell cells fire DRC rules: {fired}"
