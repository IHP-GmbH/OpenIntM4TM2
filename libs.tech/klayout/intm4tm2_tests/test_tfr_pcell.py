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
"""Regression for the tfr thin film resistor PCell (intm4tm2_pycell_lib).

Four things are checked:

1. The PCell draws only the layers of the device (ThinFilmRes, Via4, Metal5
   and TEXT), never Metal4, and draws the film, the cuts and
   the landings where the rule values put them, for a set of sizes that spans
   the whole width and length window.
2. A cell drawn by the PCell is clean under every deck of the default set,
   at the corners of the window and with the contact row count capped. This
   is the check that the PCell and the tfr deck agree, and it fails if either
   one moves.
3. A width or length outside the window draws nothing and says why.
4. The values the PCell reads and the values the DRC checks are the same
   numbers: both files carry them, so they are compared here.

The PCell side runs inside a headless klayout batch process, as for cmim.
"""

import json
import os
import shutil
import subprocess
import tempfile
import textwrap
from pathlib import Path

import pytest

import klayout.db as kdb
import klayout.rdb as rdb

REPO_KLAYOUT = Path(__file__).resolve().parents[1]
PYTHON_DIR = REPO_KLAYOUT / "python"
DRC_DIR = REPO_KLAYOUT / "tech" / "drc"
PCELL_TECH = PYTHON_DIR / "intm4tm2_pycell_lib" / "intm4tm2_tech.json"
DRC_RULES = DRC_DIR / "rule_decks" / "interposer_tech_default.json"

KLAYOUT_BIN = shutil.which("klayout")

THINFILMRES = (146, 0)
VIA4 = (66, 0)
METAL5 = (67, 0)
TEXT = (63, 0)
METAL4 = (50, 0)

# (case name, PCell parameters, w_um, l_um, contact rows drawn)
CASES = [
    ("default", {}, 2.5, 3.5, 1),
    ("wide_short", {"w": "20u", "l": "3.5u"}, 20.0, 3.5, 1),
    ("narrow_long", {"w": "2.5u", "l": "100u"}, 2.5, 100.0, 1),
    # 200 rows asked for on the longest body: capped at what keeps the two
    # Metal5 landings M5.b apart.
    ("max_rows", {"w": "20u", "l": "100u", "contactRows": "200"}, 20.0, 100.0, 103),
    ("rows4", {"w": "10u", "l": "20u", "contactRows": "4"}, 10.0, 20.0, 4),
    ("off_grid", {"w": "3.37u", "l": "7.13u", "contactRows": "2"}, 3.37, 7.13, 2),
]

REJECTED = [
    ("narrow", {"w": "2.4u", "l": "5u"}, "w=2.4 um is outside the 2.5 to 20 um range"),
    ("long", {"w": "5u", "l": "101u"}, "l=101 um is outside the 3.5 to 100 um range"),
]

BATCH_SCRIPT = textwrap.dedent("""\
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

    import intm4tm2_pycell_lib  # registers the PCell library
    print('library file:', inspect.getfile(intm4tm2_pycell_lib))

    for name, params in {cases!r}:
        layout = pya.Layout()
        layout.dbu = 0.001
        layout.technology_name = 'intm4tm2'
        cell = layout.create_cell('tfr', 'IntM4TM2', params)
        assert cell is not None, 'create_cell returned None for ' + name
        top = layout.create_cell('TOP')
        top.insert(pya.DCellInstArray(cell.cell_index(), pya.DTrans()))
        opts = pya.SaveLayoutOptions()
        opts.write_context_info = False
        layout.write({out_dir!r} + '/' + name + '.gds', opts)
""")


def _batch_env(out_dir):
    home = out_dir / "klayout_home"
    home.mkdir(exist_ok=True)
    env = dict(os.environ, KLAYOUT_HOME=str(home))
    env.pop("KLAYOUT_LYP_FILE", None)
    env.pop("KLAYOUT_PATH", None)
    return env


def _generate(out_dir, cases):
    script = out_dir / "gen.py"
    script.write_text(BATCH_SCRIPT.format(
        lyt_path=str(REPO_KLAYOUT / "tech" / "intm4tm2.lyt"),
        python_dir=str(PYTHON_DIR),
        api_dir=str(PYTHON_DIR / "pycell4klayout-api" / "source" / "python"),
        cases=cases,
        out_dir=str(out_dir)))
    result = subprocess.run(
        [KLAYOUT_BIN, "-zz", "-rx", "-r", str(script)],
        capture_output=True, text=True, env=_batch_env(out_dir), timeout=300)
    assert result.returncode == 0, (
        f"klayout batch failed:\n{result.stdout}\n{result.stderr}")
    # The library that drew the cells must be this tree's, not one that a
    # user-level search path brought in first.
    expected = str(PYTHON_DIR / "intm4tm2_pycell_lib" / "__init__.py")
    assert f"library file: {expected}" in result.stdout, result.stdout
    return result.stdout + result.stderr


def _tech():
    return json.loads(PCELL_TECH.read_text())["techParams"]


def _boxes(layout, cell, layer):
    region = kdb.Region(cell.begin_shapes_rec(layout.layer(*layer)))
    return sorted((p.bbox().left, p.bbox().bottom, p.bbox().right,
                   p.bbox().top) for p in region.each())


def _drawn_layers(layout, cell):
    drawn = set()
    for idx in layout.layer_indexes():
        if not cell.bbox_per_layer(idx).empty():
            info = layout.get_info(idx)
            drawn.add((info.layer, info.datatype))
    return drawn


def _dbu(value):
    return int(round(value * 1000.0))


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    if KLAYOUT_BIN is None:
        pytest.skip("klayout binary not on PATH")
    out_dir = tmp_path_factory.mktemp("tfr")
    output = _generate(out_dir, [(name, params) for name, params, *_ in CASES]
                       + [(name, params) for name, params, _ in REJECTED])
    return out_dir, output


@pytest.mark.live_tool
@pytest.mark.parametrize("name, params, w, l, rows", CASES,
                         ids=[case[0] for case in CASES])
def test_tfr_geometry(drawn, name, params, w, l, rows):
    out_dir, _ = drawn
    tp = _tech()
    layout = kdb.Layout()
    layout.read(str(out_dir / f"{name}.gds"))
    top = layout.top_cell()

    assert _drawn_layers(layout, top) == {
        THINFILMRES, VIA4, METAL5, TEXT}, name
    assert METAL4 not in _drawn_layers(layout, top)

    assert _boxes(layout, top, THINFILMRES) == [(0, 0, _dbu(w), _dbu(l))]

    cuts = _boxes(layout, top, VIA4)
    size = _dbu(tp["Vn_a"])
    assert all(r - x == size and t - y == size for x, y, r, t in cuts)
    cols = int((w - 2 * tp["Tfr_d1"] + tp["Vn_b"]) / (tp["Vn_a"] + tp["Vn_b"])
               + tp["epsilon1"])
    assert len(cuts) == 2 * rows * cols, (name, len(cuts), rows, cols)

    # Side enclosure by the film: the cut row is centred, so both sides keep
    # at least TFR.d1. End enclosure: the outer row sits exactly TFR.d2 in.
    left = min(c[0] for c in cuts)
    right = _dbu(w) - max(c[2] for c in cuts)
    assert min(left, right) >= _dbu(tp["Tfr_d1"])
    assert abs(left - right) <= _dbu(tp["grid"])
    assert min(c[1] for c in cuts) == _dbu(tp["Tfr_d2"])
    assert _dbu(l) - max(c[3] for c in cuts) == _dbu(tp["Tfr_d2"])

    # Two Metal5 landings, M5.b apart, each covering its own cuts and none
    # of the other terminal's.
    plus, minus = _boxes(layout, top, METAL5)
    assert minus[1] - plus[3] >= _dbu(tp["Mn_b"])
    for land in (plus, minus):
        inside = [c for c in cuts if c[1] >= land[1] and c[3] <= land[3]]
        assert len(inside) == rows * cols

    texts = sorted(t.string for t in kdb.Texts(
        top.begin_shapes_rec(layout.layer(*TEXT))))
    expected_r = tp["tfr_rspec"] * l / (w + tp["tfr_lwd"])
    assert texts[1] == "tfr" and texts[0].startswith("r="), texts
    assert abs(float(texts[0][2:]) - expected_r) <= 0.005 * expected_r, (
        texts[0], expected_r)


@pytest.mark.live_tool
@pytest.mark.parametrize("name, params, message", REJECTED,
                         ids=[case[0] for case in REJECTED])
def test_tfr_outside_window_draws_nothing(drawn, name, params, message):
    out_dir, output = drawn
    layout = kdb.Layout()
    layout.read(str(out_dir / f"{name}.gds"))
    top = layout.top_cell()
    assert not _drawn_layers(layout, top), name
    assert message in output, output


@pytest.mark.live_tool
def test_tfr_cells_are_drc_clean(drawn, tmp_path):
    """Every case, placed apart in one layout, under the default deck set."""
    out_dir, _ = drawn
    layout = kdb.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("TOP")
    x = 0
    for name, *_ in CASES:
        part = kdb.Layout()
        part.read(str(out_dir / f"{name}.gds"))
        cell = layout.create_cell(name)
        cell.copy_tree(part.top_cell())
        top.insert(kdb.DCellInstArray(cell.cell_index(),
                                      kdb.DTrans(kdb.DVector(x, 0))))
        x += 40
    gds = tmp_path / "tfr_cases.gds"
    opts = kdb.SaveLayoutOptions()
    opts.write_context_info = False
    layout.write(str(gds), opts)

    report = tmp_path / "tfr_cases.lyrdb"
    result = subprocess.run(
        [KLAYOUT_BIN, "-b", "-r", str(DRC_DIR / "intm4tm2.drc"),
         "-rd", f"input={gds}", "-rd", "topcell=TOP",
         "-rd", f"report={report}", "-rd", "run_mode=flat",
         "-rd", "threads=1"],
        capture_output=True, text=True, env=_batch_env(tmp_path), timeout=600)
    assert result.returncode == 0, (
        f"DRC run failed:\n{result.stdout}\n{result.stderr}")
    db = rdb.ReportDatabase("")
    db.load(str(report))
    found = {cat.name(): cat.num_items() for cat in db.each_category()}
    # The run is only a witness if the rules that bound the device ran.
    for rule in ("TFR.a", "TFR.b1", "TFR.d1", "TFR.d2", "TFR.f1", "TFR.f2",
                 "TFR.e", "V4.b1", "V4.c1", "M5.b"):
        assert rule in found, f"{rule} did not run: {sorted(found)}"
    fired = {rule: count for rule, count in found.items() if count}
    assert not fired, f"PCell cells fire DRC rules: {fired}"


def test_pcell_and_drc_read_the_same_values():
    pcell = _tech()
    drc = json.loads(DRC_RULES.read_text())["rules"]
    pairs = {
        "tfr_minW": "Tfr_a", "tfr_maxW": "Tfr_a1",
        "tfr_minL": "Tfr_b", "tfr_maxL": "Tfr_b1",
        "Tfr_d1": "Tfr_d1", "Tfr_d2": "Tfr_d2",
        "Tfr_f1": "Tfr_f1", "Tfr_f2": "Tfr_f2",
        "Vn_a": "Vn_a", "Vn_b": "Vn_b", "Vn_b1": "Vn_b1", "Mn_b": "Mn_b",
    }
    differ = {key: (pcell[key], drc[rule]) for key, rule in pairs.items()
              if float(pcell[key]) != float(drc[rule])}
    assert not differ, (
        f"intm4tm2_tech.json and interposer_tech_default.json disagree: "
        f"{differ}")
