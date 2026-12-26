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
"""Every PCell of the library draws with its default parameters, and the default
DRC decks find nothing in what it draws.

The cells are asked from the library, so a new one is covered without a change
here. The devices of the technology package are drawn at the defaults of their
rows as well, which need not be those of the cell. All are placed apart inside
the default seal ring, as on a carrier.
"""

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import klayout.db as kdb
import pytest

from test_kicad_rules import ROOT

PYTHON_DIR = Path(__file__).resolve().parents[1] / "python"
DRC_DIR = Path(__file__).resolve().parents[1] / "tech" / "drc"
ROWS = json.loads((ROOT / "libs.tech/adk/technology.json").read_text(encoding="utf-8"))["carrier_devices"]
RING = "sealring"
PITCH_UM, COLUMNS = 200, 4

SCRIPT = textwrap.dedent("""\
    import json
    import sys

    python_dir, out_dir, rows = sys.argv[1:4]
    sys.path.insert(0, python_dir)
    import pya
    import bump_mirror

    bump_mirror._ensure_pcell_lib()
    library = pya.Library.library_by_name("IntM4TM2", "intm4tm2")
    cases = {name: (name, {}) for name in library.layout().pcell_names()}
    cases.update({f"row_{name}": tuple(case) for name, case in json.loads(rows).items()})
    boxes = {}
    for key, (name, args) in cases.items():
        layout = pya.Layout()
        layout.dbu = 0.001
        layout.technology_name = "intm4tm2"
        cell = layout.create_cell(name, "IntM4TM2", args)
        top = layout.create_cell("TOP")
        top.insert(pya.DCellInstArray(cell.cell_index(), pya.DTrans()))
        options = pya.SaveLayoutOptions()
        options.write_context_info = False
        layout.write(f"{out_dir}/{key}.gds", options)
        shapes = pya.Region()
        for index in layout.layer_indexes():
            shapes += pya.Region(top.begin_shapes_rec(index))
        box = shapes.bbox()
        boxes[key] = None if box.empty() else [box.left, box.bottom, box.right, box.top]
    print("BOXES " + json.dumps(boxes))
""")


def _row_case(row):
    """The PCell and the arguments a tool draws a row's defaults with."""
    args = dict(row["pcell"].get("fixed", {}))
    for name, param in row["params"].items():
        args[name] = f"{param['default']}u" if param["unit"] == "um" else param["default"]
    return row["pcell"]["cell"], args


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    """The folder with one GDS per case, and the box of each in nm."""
    out_dir = tmp_path_factory.mktemp("defaults")
    env = dict(os.environ, KLAYOUT_HOME=str(tmp_path_factory.mktemp("klayout_home")))
    env.pop("KLAYOUT_PATH", None)
    env.pop("KLAYOUT_LYP_FILE", None)
    rows = {name: _row_case(row) for name, row in ROWS.items()}
    result = subprocess.run([sys.executable, "-c", SCRIPT, str(PYTHON_DIR), str(out_dir), json.dumps(rows)],
                            capture_output=True, text=True, env=env, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    line = [part for part in result.stdout.splitlines() if part.startswith("BOXES ")]
    assert len(line) == 1, result.stdout + result.stderr
    return out_dir, json.loads(line[0][len("BOXES "):]), result.stdout + result.stderr


def test_every_cell_draws_with_its_defaults(drawn):
    _, boxes, output = drawn
    assert {"cmim", "inductor2", "inductor3", "tfr", RING} <= set(boxes)
    assert [key for key, box in boxes.items() if box is None] == [], output


@pytest.mark.live_tool
@pytest.mark.parametrize("left_out", ["CuPillarPad", "SolderBumpPad"])
def test_the_defaults_are_drc_clean(drawn, tmp_path, monkeypatch, left_out):
    """Pad.m forbids the two bump pads in one layout, so each has its own."""
    out_dir, boxes, _ = drawn
    layout = kdb.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("TOP")

    def place(key, dx, dy):
        part = kdb.Layout()
        part.read(str(out_dir / f"{key}.gds"))
        cell = layout.create_cell(key)
        cell.copy_tree(part.top_cell())
        top.insert(kdb.DCellInstArray(cell.cell_index(), kdb.DTrans(kdb.DVector(dx, dy))))

    ring = boxes[RING]
    place(RING, -ring[0] / 1000, -ring[1] / 1000)
    width, height = ring[2] - ring[0], ring[3] - ring[1]
    top.shapes(layout.layer(235, 0)).insert(kdb.Box(0, 0, width, height))
    others = sorted(set(boxes) - {RING, left_out})
    assert (COLUMNS + 1) * PITCH_UM * 1000 <= width
    assert ((len(others) - 1) // COLUMNS + 2) * PITCH_UM * 1000 <= height, "no room in the ring for one more cell"
    for index, key in enumerate(others):
        left, bottom, right, top_edge = boxes[key]
        # Whole um, so the cells stay on the grid.
        place(key, (index % COLUMNS + 1) * PITCH_UM - (left + right) // 2000,
              (index // COLUMNS + 1) * PITCH_UM - (bottom + top_edge) // 2000)
    gds = tmp_path / "defaults.gds"
    layout.write(str(gds))

    monkeypatch.setenv("KLAYOUT_HOME", str(tmp_path))
    monkeypatch.delenv("KLAYOUT_PATH", raising=False)
    monkeypatch.syspath_prepend(str(DRC_DIR))
    from run_drc import get_rules_with_violations, run_deck
    report = run_deck(str(DRC_DIR / "intm4tm2.drc"), "all", str(gds), "TOP", tmp_path,
                      threads=1, run_mode="flat")
    ran = Path(report).read_text(encoding="utf-8")
    # The run is only a witness if rules that bound the cells ran.
    for rule in ("TM2.a", "TV2.c", "TFR.d1", "MIM.c", "Padc.c", "Padb.c", "Pas.c", "Pad.m", "Slt.c_TM2"):
        assert f"<name>{rule}</name>" in ran, f"{rule} did not run"
    assert get_rules_with_violations(report) == set()
