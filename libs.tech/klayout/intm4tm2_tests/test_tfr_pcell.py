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

Three things are checked:

1. The PCell draws only the layers of the device (ThinFilmRes, Via4, Metal5
   with its pins, and TEXT), never Metal4, and draws the film, the cuts and the landings
   where the rule file puts them, for sizes that span the whole width and
   length window, including row counts capped by the Metal5 space and by the
   wide-metal spaces M5.e and M5.f at exactly their limit.
2. A cell drawn by the PCell is clean under every deck of the default set.
   This is the check that the PCell and the decks agree, and it fails if
   either one moves.
3. A width or length outside the window, or off the 5 nm grid, or no
   contact row, draws nothing and says why; so does a rule file that leaves
   no room for a cut or a row.

The PCell reads its rule values from the file the DRC reads, so there is one
copy of them; the expected geometry below is computed from that file too.
The PCell side runs inside a headless klayout batch process, as for cmim.
"""

import json
import os
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

import klayout.db as kdb
import klayout.rdb as rdb

# Every case here starts the klayout binary.
pytestmark = pytest.mark.live_tool

REPO_KLAYOUT = Path(__file__).resolve().parents[1]
PYTHON_DIR = REPO_KLAYOUT / "python"
DRC_DIR = REPO_KLAYOUT / "tech" / "drc"
PCELL_TECH = PYTHON_DIR / "intm4tm2_pycell_lib" / "intm4tm2_tech.json"
DRC_RULES = DRC_DIR / "rule_decks" / "interposer_tech_default.json"

KLAYOUT_BIN = shutil.which("klayout")

THINFILMRES = (146, 0)
VIA4 = (66, 0)
METAL5 = (67, 0)
METAL5_PIN = (67, 2)
TEXT = (63, 0)

# (case name, PCell parameters, w_um, l_um, contact rows drawn). The row
# counts are worked out by hand from the rule values, not by the PCell's code.
CASES = [
    ("default", {}, 2.5, 3.5, 1),
    ("wide_short", {"w": "20u", "l": "3.5u"}, 20.0, 3.5, 1),
    ("narrow_long", {"w": "2.5u", "l": "100u"}, 2.5, 100.0, 1),
    ("rows4", {"w": "10u", "l": "20u", "contactRows": "4"}, 10.0, 20.0, 4),
    ("odd_size", {"w": "3.37u", "l": "7.13u", "contactRows": "2"}, 3.37, 7.13, 2),
    # Four rows would leave the landings 0.21 um apart: M5.b, but below the
    # wide-metal space M5.e (0.24), which applies here. Three are drawn.
    ("cap_m5e_below", {"w": "5u", "l": "4.07u", "contactRows": "4"}, 5.0, 4.07, 3),
    # Four rows leave exactly 0.24 um.
    ("cap_m5e_at", {"w": "5u", "l": "4.1u", "contactRows": "9"}, 5.0, 4.1, 4),
    # 21 rows would leave 0.52 um between landings over 10 um tall on a 20 um
    # film: above M5.e, below M5.f (0.60), which applies. 20 are drawn.
    ("cap_m5f_below", {"w": "20u", "l": "20.7u", "contactRows": "30"}, 20.0, 20.7, 20),
    # 21 rows make landings over 10 um tall on a 20 um film, so M5.f (0.60)
    # applies; at this length they leave exactly 0.60 um.
    ("cap_m5f_at", {"w": "20u", "l": "20.78u", "contactRows": "30"}, 20.0, 20.78, 21),
    # 200 asked for on the longest body: capped by M5.f.
    ("max_rows", {"w": "20u", "l": "100u", "contactRows": "200"}, 20.0, 100.0, 103),
]

REJECTED = [
    ("narrow", {"w": "2.4u", "l": "5u"}, "w=2.4 um is outside the allowed range, 2.5 to 20 um. Nothing is drawn."),
    ("long", {"w": "5u", "l": "101u"}, "l=101 um is outside the allowed range, 3.5 to 100 um. Nothing is drawn."),
    ("off_grid", {"w": "3.372u", "l": "5u"}, "w=3.372 um is not on the 5 nm grid. Nothing is drawn."),
    ("part_row", {"w": "5u", "l": "5u", "contactRows": "1.5"},
     "contactRows=1.5 is not a whole number. Nothing is drawn."),
    ("no_rows", {"w": "5u", "l": "5u", "contactRows": "0"}, "contactRows=0 is below 1. Nothing is drawn."),
]

# Rule files the shipped values never produce, given to plan() directly: the
# guards for a film with no room for a cut or for a row at each end.
PLAN_REFUSALS = [
    ("no_cut", {"Tfr_d1": 1300}, 2500, 3500, "w=2.5 um leaves no room for a Via4 cut. Nothing is drawn."),
    ("no_row", {"Tfr_d2": 1600}, 2500, 3500,
     "l=3.5 um leaves no room for a contact row at each end. Nothing is drawn."),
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

    code = sys.modules['intm4tm2_pycell_lib.ihp.tfr_code']
    for name, edits, w, l, _ in {refusals!r}:
        rules = dict(code.loadTfrRules(), **edits)
        try:
            code.plan(rules, w, l, 1)
            print('PLAN', name, 'drew')
        except ValueError as error:
            print('PLAN', name, error)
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
        refusals=PLAN_REFUSALS,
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


def _rules_nm():
    rules = json.loads(DRC_RULES.read_text())["rules"]
    return {key: round(value * 1000) for key, value in rules.items()
            if isinstance(value, (int, float))}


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


@pytest.mark.parametrize("name, params, w, l, rows", CASES,
                         ids=[case[0] for case in CASES])
def test_tfr_geometry(drawn, name, params, w, l, rows):
    out_dir, _ = drawn
    r = _rules_nm()
    w_nm, l_nm = _dbu(w), _dbu(l)
    layout = kdb.Layout()
    layout.read(str(out_dir / f"{name}.gds"))
    top = layout.top_cell()

    assert _drawn_layers(layout, top) == {THINFILMRES, VIA4, METAL5, METAL5_PIN, TEXT}, name
    assert _boxes(layout, top, THINFILMRES) == [(0, 0, w_nm, l_nm)]

    cuts = _boxes(layout, top, VIA4)
    assert all(rt - x == r["Vn_a"] and t - y == r["Vn_a"] for x, y, rt, t in cuts)
    cols = (w_nm - 2 * r["Tfr_d1"] + r["Vn_b"]) // (r["Vn_a"] + r["Vn_b"])
    assert len(cuts) == 2 * rows * cols, (name, len(cuts), rows, cols)

    # Side enclosure by the film: the cut row is centred, so both sides keep
    # at least TFR.d1. End enclosure: the outer row sits exactly TFR.d2 in.
    left = min(c[0] for c in cuts)
    right = w_nm - max(c[2] for c in cuts)
    assert min(left, right) >= r["Tfr_d1"]
    assert abs(left - right) <= 5
    assert min(c[1] for c in cuts) == r["Tfr_d2"]
    assert l_nm - max(c[3] for c in cuts) == r["Tfr_d2"]

    # Two Metal5 landings, each covering its own cuts with TFR.f2 at the inner
    # end, and kept apart by the space their size calls for.
    plus, minus = _boxes(layout, top, METAL5)
    assert _boxes(layout, top, METAL5_PIN) == [plus, minus]
    for land in (plus, minus):
        inside = [c for c in cuts if c[1] >= land[1] and c[3] <= land[3]]
        assert len(inside) == rows * cols
    assert plus[3] - max(c[3] for c in cuts if c[3] <= plus[3]) == r["Tfr_f2"]
    assert min(c[1] for c in cuts if c[1] >= minus[1]) - minus[1] == r["Tfr_f2"]

    tech = json.loads(PCELL_TECH.read_text())["techParams"]
    texts = sorted(t.string for t in kdb.Texts(
        top.begin_shapes_rec(layout.layer(*TEXT))))
    expected_r = tech["tfr_rspec"] * l / (w + tech["tfr_lwd"])
    value = [text for text in texts if text.startswith("r=")]
    assert len(value) == 1 and texts == sorted(value + ["tfr", "PLUS", "MINUS"]), texts
    assert abs(float(value[0][2:]) - expected_r) <= 0.005 * expected_r, (
        value[0], expected_r)


@pytest.mark.parametrize("name, params, message", REJECTED,
                         ids=[case[0] for case in REJECTED])
def test_tfr_outside_window_draws_nothing(drawn, name, params, message):
    out_dir, output = drawn
    layout = kdb.Layout()
    layout.read(str(out_dir / f"{name}.gds"))
    top = layout.top_cell()
    assert not _drawn_layers(layout, top), name
    assert message in output, output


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
                 "TFR.e", "V4.b1", "V4.c1", "M5.b", "M5.e", "M5.f"):
        assert rule in found, f"{rule} did not run: {sorted(found)}"
    fired = {rule: count for rule, count in found.items() if count}
    assert not fired, f"PCell cells fire DRC rules: {fired}"


@pytest.mark.parametrize("name, edits, w, l, message", PLAN_REFUSALS,
                         ids=[case[0] for case in PLAN_REFUSALS])
def test_tfr_plan_refuses_a_rule_file_without_room(drawn, name, edits, w, l, message):
    _, output = drawn
    assert f"PLAN {name} tfr: {message}" in output, output


def test_tfr_defaults_are_the_smallest_film():
    """The PCell's literal defaults are the rule file's minimum width and length."""
    r = _rules_nm()
    assert (r["Tfr_a"], r["Tfr_b"]) == (2500, 3500)
