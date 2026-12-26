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
"""The LVS on inductor2, inductor3 and tfr as their PCells draw them.

A device with a wire and a net label on every terminal is compared with a
netlist through tech/lvs/run_lvs.py. It passes at four angles with the sizes
asked. Then one thing is wrong at a time, in the netlist or in the metal, and
the LVS has to report it.

A coil's metal joins its terminals, so the deck takes it out of the nets and
checks it by its shape. The faults drawn into the metal are what holds that
check: nothing else in the LVS or the DRC sees a cut turn.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import klayout.db as kdb

from test_filler_slit import _merge, _run_slit
from test_fill_stack import fc
from test_inductor_limits import IHP, _load, limits

REPO_KLAYOUT = Path(__file__).resolve().parents[1]
PYTHON_DIR = REPO_KLAYOUT / "python"
RUN_LVS = REPO_KLAYOUT / "tech" / "lvs" / "run_lvs.py"
ROWS = json.loads((REPO_KLAYOUT.parent / "adk" / "technology.json").read_text())["carrier_devices"]
values = _load(IHP / "inductor_values.py", "inductor_values_by_path")
KLAYOUT_BIN = shutil.which("klayout")
TOPCELL = "PASSIVE_TB"

pytestmark = [
    pytest.mark.live_tool,
    pytest.mark.skipif(KLAYOUT_BIN is None, reason="klayout binary not on PATH"),
]

# Draws each layout: its devices STEP_UM apart in x, a wire outwards from every
# terminal. Boxes are in um in the frame of the cell, so a fault turns with the
# device.
STEP_UM = 1000
GEN_SCRIPT = """\
import json, sys
import pya

job = json.load(open({job!r}))
names = pya.Technology.technology_names()
tech = (pya.Technology.technology_by_name if "intm4tm2" in names
        else pya.Technology.create_technology)("intm4tm2")
tech.load(job["lyt"])
sys.path[:0] = job["path"]
import intm4tm2_pycell_lib

for name, cases in job["layouts"].items():
    ly = pya.Layout()
    ly.dbu = 0.001
    ly.technology_name = "intm4tm2"
    top = ly.create_cell({top!r})
    for i, case in enumerate(cases):
        pcell = ly.create_cell(case["cell"], "IntM4TM2", case["args"])
        assert pcell is not None, (name, i)
        cell = ly.create_cell("DEVICE_%d" % i)
        cell.insert(pya.CellInstArray(pcell.cell_index(), pya.Trans()))
        cell.flatten(True)
        at = {{}}
        for shapes in (cell.shapes(ly.layer(27, 25)), cell.shapes(ly.layer(63, 0))):
            at.update((s.text_string, s.text_pos.to_dtype(ly.dbu)) for s in shapes.each() if s.is_text())
        assert set(case["nets"]) <= set(at), (name, i, at)
        for layer, box in case["cut"]:
            shapes = cell.shapes(ly.layer(*layer))
            left = pya.Region(shapes) - pya.Region(pya.DBox(*box).to_itype(ly.dbu))
            shapes.clear()
            shapes.insert(left)
        for layer, box in case["add"]:
            cell.shapes(ly.layer(*layer)).insert(pya.DBox(*box).to_itype(ly.dbu))
        if case["label"]:
            metal, x, y = case["label"]
            cell.shapes(ly.layer(metal, 25)).insert(pya.DText("OTHER", x, y).to_itype(ly.dbu))
        for terminal, net in case["nets"].items():
            metal, p, half = case["metal"][terminal], at[terminal], case["wire"] / 2
            out = 20 if terminal == "MINUS" else -20
            cell.shapes(ly.layer(metal, 0)).insert(
                pya.DBox(p.x - half, p.y, p.x + half, p.y + out).to_itype(ly.dbu))
            cell.shapes(ly.layer(metal, 25)).insert(
                pya.DText(net, p.x, p.y + out / 2).to_itype(ly.dbu))
        top.insert(pya.CellInstArray(cell.cell_index(), pya.Trans(
            case["angle"] // 90, case["mirror"], i * case["step"] * 1000, -5000)))
    if name != "in_cells":
        top.flatten(True)
    opts = pya.SaveLayoutOptions()
    opts.write_context_info = False
    ly.write(job["out"] + "/" + name + ".gds", opts)
"""

VIA4, M5, TV1, TM1, TV2, TM2 = (66, 0), (67, 0), (125, 0), (126, 0), (133, 0), (134, 0)
THINFILM = (146, 0)
IND_PIN, TM1_PIN = (27, 2), (126, 2)


def coil(cell="inductor2", w=6.0, s=3.0, d=90.0, nr_r=2, angle=0, cut=(), add=(), label=None,
         mirror=False, step=STEP_UM):
    ends = 126 if nr_r > 1 else 134
    metal = {"LA": ends, "LB": ends} | ({"LC": 134} if cell == "inductor3" else {})
    return dict(
        cell=cell, angle=angle, mirror=mirror, step=step, cut=list(cut), add=list(add), label=label, metal=metal,
        args=dict(w=f"{w}u", s=f"{s}u", d=f"{d}u", nr_r=nr_r) | ROWS[cell]["pcell"]["fixed"],
        wire=w, sizes=dict(w=w, s=s, d=d, nr_r=nr_r))


def film(w=5.0, l=20.0, angle=0, cut=(), add=(), **changed):  # noqa: E741
    args = dict(w=f"{w}u", l=f"{l}u") | ROWS["tfr"]["pcell"]["fixed"] | changed
    return dict(
        cell="tfr", angle=angle, mirror=False, step=STEP_UM, cut=list(cut), add=list(add), label=None,
        metal=dict.fromkeys(("PLUS", "MINUS"), 126 if args["topMetalTerminals"] == "t" else 67),
        args=args, wire=w, sizes=dict(w=w, l=l))


def default(device):
    return {name: param["default"] for name, param in ROWS[device]["params"].items()}


def layout(cases):
    """The cases with a net name of its own for every terminal."""
    return [case | dict(nets={t: f"{t}_{i}" for t in case["metal"]}) for i, case in enumerate(cases)]


def netlist(cases, order=None, **changed):
    """The netlist of a layout. order and changed are the fault, in every device."""
    lines, ports = [], []
    for i, case in enumerate(layout(cases)):
        given = " ".join(f"{k}={v}" if k in ("nr_r", "m", "mf", "mult") else f"{k}={v}u"
                         for k, v in (case["sizes"] | changed).items() if v is not None)
        nets = [case["nets"][t] for t in order or case["metal"]]
        lines.append(f"{'R' if case['cell'] == 'tfr' else 'L'}{i} {' '.join(nets)} {case['cell']} {given}")
        ports += case["nets"].values()
    return "\n".join([f".SUBCKT {TOPCELL} {' '.join(ports)}", *lines, ".ENDS", ""])


CLEAN = {f"{name}_{angle}": make(angle=angle) for angle in (0, 90, 180, 270) for name, make in {
    "inductor2": lambda angle: coil(angle=angle),
    "inductor3": lambda angle: coil("inductor3", angle=angle),
    "tfr": lambda angle: film(angle=angle),
    "inductor2_default": lambda angle: coil(angle=angle, **default("inductor2")),
    "inductor3_default": lambda angle: coil("inductor3", angle=angle, **default("inductor3")),
    "tfr_default": lambda angle: film(angle=angle, **default("tfr")),
}.items()}
CLEAN |= {
    "one_turn": coil(nr_r=1),
    "five_turns": coil(nr_r=5, d=150.0),
    "four_turns_tap": coil("inductor3", nr_r=4, d=160.0),
    "wide_track": coil(w=29.99, s=5.0, d=270.0),
    # The smallest width with two cuts in a row.
    "two_cuts_in_a_row": coil(w=3.9),
    "long_film": film(w=2.5, l=100.0),
    "wide_film": film(w=20.0, l=3.5),
    # The width that leaves the contacts the most room at the sides, 0.275 um.
    "film_with_room_beside_the_contacts": film(w=19.595),
    "film_on_metal5": film(topMetalTerminals="nil"),
    # A net of its own that crosses inside the coil and touches nothing.
    "foreign_wire": coil(add=[(TM2, (-10, 80, 10, 90))]),
    # One that runs beside a lead, a little into the marker.
    "wire_beside_a_lead": coil(add=[(TM1, (10, -20, 13, 4))]),
    # The same at the smallest space of each metal.
    "wire_close_to_a_lead": coil(add=[(TM1, (9.14, -20, 12, 4))]),
    "wire_close_to_the_tap": coil("inductor3", add=[(TM2, (5, -20, 8, 4))]),
}
# A wire that ends on a pin and is wider than the lead, or beside its axis.
CLEAN |= {
    "wide_wire_on_a_lead": coil(add=[(TM1, (0.7, -20, 8.3, 3.8))]),
    "widest_wire_on_a_lead": coil(add=[(TM1, (1.5, -20, 31.4, 15))]),
    "wire_beside_the_axis": coil(add=[(TM1, (2, -20, 8, 4))]),
    "wide_wire_on_the_tap": coil("inductor3", angle=90, add=[(TM2, (-4, -20, 4, 5))]),
}
CLEAN |= {f"{cell}_mirrored_{angle}": coil(cell, angle=angle, mirror=True)
          for cell in ("inductor2", "inductor3") for angle in (0, 90, 180, 270)}

CUT = "its metal does not connect all its terminals. A track is cut or a via is missing."
JOINED = "two of its turns are joined by metal."
WIRE = "a wire or a via is connected to it at a place that is not a terminal."
UNEVEN = "its turns do not have one width and one space."
LABEL = "the net label \"OTHER\" is on its metal. Put the label on the wire at the terminal."
PINS = ("its pins are not those of an inductor2 (two pins on one metal) or an inductor3 "
        "(two on TopMetal1, one on TopMetal2).")
SHAPE = ("its metal is not what the PCell draws for the sizes measured here (w=6 um, s=3 um, d=90 um, nr_r=2). "
         "Place the PCell again with the sizes you want, and do not change its metal.")
ROWS_DEEP = ("its contacts reach too far into the film, so the resistor is shorter than its l. "
             "Use one row of contacts (contactRows=1).")
FILM = "its film is not one rectangle with a Metal5 contact at each end."

# From the outer turn down to TopMetal1
VIA_22 = (TV2, (22.5, 32.5, 23.4, 33.4))

# A 3 x 3 array, as the PCell draws it for w 6
VIAS_AT = [(TV2, (x, y, x + 0.9, y + 0.9)) for x in (-6.91, -4.95, -2.99) for y in (30.59, 32.55, 34.51)]
LEADS_JOINED = (TM1, (-12, 10, 12, 13))

# A row of contacts across a film 5 um wide
ROW_X = [0.15 + 0.41 * i for i in range(12)]

# The metal is wrong, the netlist is right: what the log says, and the device.
LAYOUT_FAULTS = {
    "coil_turn_cut": (CUT, coil(cut=[(TM2, (52, 85, 62, 95))])),
    "coil_inner_turn_cut": (CUT, coil(cut=[(TM2, (44, 85, 52, 95))])),
    "coil_tap_cut": (CUT, coil("inductor3", cut=[(TM2, (-4, 10, 4, 12))])),
    "coil_lead_cut": (CUT, coil(cut=[(TM1, (-8, 20, -1, 22))])),
    "coil_vias_missing": (CUT, coil(cut=[(TV2, (-8, 39, -1, 46))])),
    "coil_turns_joined": (JOINED, coil(add=[(TM2, (50, 85, 55, 88))])),
    "coil_crossing_shorted": (JOINED, coil(add=[(TM2, (-20, 131, 20, 148))])),
    "coil_wire_on_turn": (WIRE, coil(add=[(TM2, (60, 85, 100, 95))])),
    "coil_wire_below_turn": (WIRE, coil(add=[(TM1, (54, 85, 100, 95)), (TV2, (56, 89, 56.9, 89.9))])),
    "coil_via_below": (WIRE, coil(add=[(TV1, (-5, 20, -4.58, 20.42))])),
    # A second way from a turn to a terminal, tied to the lead at the line where
    # the terminal is found: just outside it, on it and just inside it.
    "coil_turn_to_lead_outside": (WIRE, coil(add=[(TM1, (20, 0, 26, 36)), VIA_22, (TM1, (1.5, 0, 26, 1.9))])),
    "coil_turn_to_lead_on_line": (WIRE, coil(add=[(TM1, (20, 0, 26, 36)), VIA_22, (TM1, (1.5, 0, 26, 2))])),
    "coil_turn_to_lead_inside": (JOINED, coil(add=[(TM1, (20, 0, 26, 36)), VIA_22, (TM1, (1.5, 0, 26, 2.1))])),
    "coil_turn_to_tap": (WIRE, coil("inductor3", add=[(TM2, (-30, -0.5, -24, 36)), (TM2, (-30, -0.5, 0, 1.9))])),
    # The lead ends before the line and the turn is tied out elsewhere instead.
    "coil_lead_moved": (CUT, coil(cut=[(TM1, (1, 1, 8, 2.5)), (TM1_PIN, (1, 1, 8, 2.5))],
                                   add=[(TM1, (20, 0, 26, 36)), VIA_22])),
    "coil_lead_slit": (WIRE, coil(cut=[(TM1, (-5, 1, -4, 3))])),
    # The connections count up to those of a whole coil, but they are not its own.
    "coil_leads_joined_winding_open": (SHAPE, coil(cut=[(TV2, (6, 134, 14, 142))], add=[LEADS_JOINED])),
    "tap_coil_leads_joined_winding_open": (SHAPE, coil(
        "inductor3", cut=[(TV2, (6, 134, 14, 142))], add=[LEADS_JOINED])),
    "coil_vias_at_another_crossing": (SHAPE, coil(cut=[(TV2, (-8.2, 38, -0.8, 46))], add=VIAS_AT)),
    "tap_coil_vias_at_another_crossing": (SHAPE, coil(
        "inductor3", cut=[(TV2, (-13, 38, -5, 46))],
        add=[(metal, (a - 4.5, b, c - 4.5, e)) for metal, (a, b, c, e) in VIAS_AT])),
    "coil_wire_too_deep": (SHAPE, coil(add=[(TM1, (0.7, -20, 8.3, 18))])),
    "coil_track_dented": (SHAPE, coil(cut=[(TM2, (56, 60, 62, 62))])),
    "coil_one_cut_missing": (SHAPE, coil(cut=[(TV2, (-5.2, 41, -3.8, 42.5))])),
    "coil_label_inside": (LABEL, coil(label=(126, -4.5, 15))),
    "coil_turn_narrow": (UNEVEN, coil(cut=[(TM2, (59, 85, 62, 95))])),
    "coil_without_a_pin": (PINS, coil(cut=[(IND_PIN, (-8, -2, -1, 2)), (TM1_PIN, (-8, -2, -1, 2))])),
    "film_cut": (FILM, film(cut=[(THINFILM, (-1, 9, 6, 11))])),
    "film_notch": (FILM, film(cut=[(THINFILM, (-1, 9, 2, 11))])),
    "film_without_vias": (FILM, film(cut=[(VIA4, (0, 19, 5, 20))])),
    "film_on_metal5_without_vias": (FILM, film(cut=[(VIA4, (0, 19, 5, 20))], topMetalTerminals="nil")),
    # The current leaves the film before its end: a finger of the contact, and
    # contacts in the middle of the film.
    "film_finger": (FILM, film(add=[(M5, (1, 0, 2, 8.2)), (VIA4, (1.4, 7.9, 1.59, 8.09))])),
    "film_two_rows": (ROWS_DEEP, film(contactRows=2)),
    "film_most_rows": (ROWS_DEEP, film(contactRows=99)),
    "film_gap_in_the_contacts": (FILM, film(w=20.0, cut=[(VIA4, (0.5, -1, 19.5, 21))])),
    # One row, 0.305 um from the end instead of 0.1: the film is shorter than its l
    # by less than the depth of a second row.
    "film_contacts_off_the_end": (FILM, film(
        cut=[(VIA4, (-1, 0, 6, 0.3))],
        add=[(M5, (0, 0, 5, 0.8))] + [(VIA4, (x, 0.305, x + 0.19, 0.495)) for x in ROW_X])),
    "film_contacts_inside": (FILM, film(
        cut=[(VIA4, (-1, -1, 6, 21)), (M5, (-1, 0.5, 6, 19.5))],
        add=[(M5, (0, -0.2, 0.5, 9.3)), (M5, (0, 8.6, 5, 9.3)), (M5, (0, 10.7, 0.5, 20.2)), (M5, (0, 10.7, 5, 11.4))]
        + [(VIA4, (x, y, x + 0.19, y + 0.19)) for y in (8.9, 10.9) for x in (0.2, 1.3, 2.4, 3.5, 4.6)])),
}

# The layout is right, the netlist is wrong: the case and what is changed.
NETLIST_FAULTS = {
    "film_1_um_longer": ("tfr_0", dict(l=21.0)),
    "film_1_um_wider": ("tfr_0", dict(w=6.0)),
    "one_more_turn": ("inductor2_0", dict(nr_r=3)),
    "diameter_3_percent": ("inductor2_0", dict(d=92.7)),
    "diameter_just_out": ("inductor2_0", dict(d=90.05)),
    "space_just_out": ("inductor3_0", dict(s=3.05)),
    "track_just_out": ("inductor3_0", dict(w=6.05)),
    "tap_exchanged": ("inductor3_0", dict(order=["LC", "LB", "LA"])),
    "terminals_joined": ("inductor2_0", dict(order=["LA", "LA"])),
}
EXCHANGED = {
    "inductor2_90": ["LB", "LA"], "inductor3_90": ["LB", "LA", "LC"], "tfr_90": ["MINUS", "PLUS"]}
SINGLE = sorted({case for case, _ in NETLIST_FAULTS.values()} | set(EXCHANGED))


def _env(out):
    home = out / "klayout_home"
    home.mkdir(exist_ok=True)
    env = dict(os.environ, KLAYOUT_HOME=str(home))
    env.pop("KLAYOUT_LYP_FILE", None)
    env.pop("KLAYOUT_PATH", None)
    return env


def _lvs(out, name, gds, reference=None):
    args = [sys.executable, str(RUN_LVS), f"--layout={out / gds}.gds", f"--run_dir={out / name}"]
    if reference:
        path = out / f"{name}.cir"
        path.write_text(reference)
        args.append(f"--netlist={path}")
    done = subprocess.run(args, capture_output=True, text=True, env=_env(out), timeout=600)
    # KLayout's own messages go to the log of the run, too.
    return dict(code=done.returncode, out=done.stdout + done.stderr, lvsdb=out / name / f"{gds}.lvsdb",
                log=done.stdout + done.stderr + "".join(p.read_text() for p in (out / name).glob("*.log")))


def _draw(out, layouts):
    """All layouts from one KLayout session."""
    job = out / "job.json"
    job.write_text(json.dumps(dict(
        lyt=str(REPO_KLAYOUT / "tech" / "intm4tm2.lyt"), out=str(out),
        path=[str(PYTHON_DIR), str(PYTHON_DIR / "pycell4klayout-api" / "source" / "python")],
        layouts=layouts)))
    script = out / "gen.py"
    script.write_text(GEN_SCRIPT.format(job=str(job), top=TOPCELL))
    made = subprocess.run([KLAYOUT_BIN, "-zz", "-rx", "-r", str(script)],
                          capture_output=True, text=True, env=_env(out), timeout=600)
    assert made.returncode == 0, made.stdout + made.stderr


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    """All layouts from one KLayout session, then all LVS runs, two at a time.

    The devices of CLEAN share a layout, and so do those of LAYOUT_FAULTS."""
    out = tmp_path_factory.mktemp("passive_lvs")
    clean, faults = list(CLEAN.values()), [case for _, case in LAYOUT_FAULTS.values()]
    layouts = {"clean": clean, "faults": faults, "cut": [LAYOUT_FAULTS["coil_turn_cut"][1]]}
    layouts |= {name: [CLEAN[name]] for name in SINGLE}
    # Two coils beside each other with 1 um between their markers.
    beside = [coil(step=181.04), coil("inductor3", step=181.04)]
    layouts |= {"side_by_side": beside, "in_cells": beside}
    _draw(out, {name: layout(cases) for name, cases in layouts.items()})

    todo = {
        "clean": ("clean", netlist(clean)),
        "clean_no_netlist": ("clean", None),
        "side_by_side": ("side_by_side", netlist(beside)),
        "in_cells": ("in_cells", netlist(beside)),
        "faults": ("faults", netlist(faults)),
        "cut_no_netlist": ("cut", None),
        "metres": ("inductor2_0", re.sub(r"=([\d.]+)u", r"=\1e-6", netlist([CLEAN["inductor2_0"]]))),
        "no_size": ("inductor2_0", netlist([CLEAN["inductor2_0"]], d=None)),
        "film_times_2": ("tfr_0", netlist([CLEAN["tfr_0"]], m=2)),
        "film_mf_2": ("tfr_0", netlist([CLEAN["tfr_0"]], mf=2)),
        "film_mult_2": ("tfr_0", netlist([CLEAN["tfr_0"]], mult=2)),
        "coil_mf_2": ("inductor2_0", netlist([CLEAN["inductor2_0"]], mf=2)),
        "no_tap": ("inductor3_0", netlist([CLEAN["inductor3_0"]], ["LA", "LB"])),
    }
    todo |= {name: (case, netlist([CLEAN[case]], **args)) for name, (case, args) in NETLIST_FAULTS.items()}
    todo |= {f"{case}_exchanged": (case, netlist([CLEAN[case]], order)) for case, order in EXCHANGED.items()}
    with ThreadPoolExecutor(2) as pool:
        jobs = {name: pool.submit(_lvs, out, name, *what) for name, what in todo.items()}
        return {name: one.result() for name, one in jobs.items()}


@pytest.mark.parametrize("name", ["clean", "side_by_side", "in_cells"])
def test_the_right_layout_passes(runs, name):
    assert runs[name]["code"] == 0, runs[name]["out"]


def _devices(run):
    """The devices of a layout: (type, nets, sizes) by a net of theirs."""
    lvs = kdb.LayoutVsSchematic()
    lvs.read(str(run["lvsdb"]))
    found = {}
    for circuit in lvs.netlist().each_circuit():
        for device in circuit.each_device():
            cls = device.device_class()
            nets = [device.net_for_terminal(t.id()).expanded_name() for t in cls.terminal_definitions()]
            sizes = {p.name: device.parameter(p.name) for p in cls.parameter_definitions()}
            found[min(nets[:2])] = (cls.name, nets, sizes)
    return found


@pytest.fixture(scope="module")
def devices(runs):
    found = _devices(runs["clean"])
    assert len(found) == len(CLEAN)
    return found


@pytest.mark.parametrize("name", CLEAN)
def test_the_device_is_found_with_the_sizes_asked(devices, name):
    case = CLEAN[name]
    asked = [f"{t}_{list(CLEAN).index(name)}" for t in case["metal"]]
    cell, nets, sizes = devices[min(asked[:2])]
    assert cell == case["cell"]
    assert sorted(nets[:2]) == sorted(asked[:2]) and nets[2:] == asked[2:]
    for size, value in case["sizes"].items():
        assert sizes[size] == pytest.approx(value, abs=0 if size == "nr_r" else 0.02), size


@pytest.mark.parametrize("name", EXCHANGED)
def test_the_two_ends_may_be_exchanged(runs, name):
    run = runs[f"{name}_exchanged"]
    assert run["code"] == 0, run["out"]


@pytest.mark.parametrize("name", NETLIST_FAULTS)
def test_a_wrong_netlist_fails(runs, name):
    assert runs[name]["code"] == 1, runs[name]["out"]
    assert "LVS netlists do NOT match" in runs[name]["out"]


@pytest.mark.parametrize("name", LAYOUT_FAULTS)
def test_a_fault_in_the_metal_is_reported_where_it_is(runs, name):
    run, text = runs["faults"], LAYOUT_FAULTS[name][0]
    assert run["code"] == 1, run["out"]
    found = re.findall(r"Device ERROR: \w+ at \((-?[\d.]+), -?[\d.]+\) um: (.*)", run["out"])
    here = {said for x, said in found if round(float(x) / STEP_UM) == list(LAYOUT_FAULTS).index(name)}
    assert here == {text}, run["out"]


def test_a_cut_coil_fails_without_a_netlist(runs):
    """Nothing but the device error is there to fail it: the two ends are apart."""
    run = runs["cut_no_netlist"]
    assert run["code"] == 1 and CUT in run["out"], run["out"]
    assert "Connectivity OPEN" not in run["out"] and "Connectivity SHORT" not in run["out"]


def test_without_a_netlist_a_coil_joins_no_two_names(runs):
    run = runs["clean_no_netlist"]
    assert run["code"] == 0, run["out"]
    assert "Connectivity SHORT" not in run["out"]


def test_sizes_in_metres_as_the_symbols_write_them(runs):
    assert runs["metres"]["code"] == 0, runs["metres"]["out"]


@pytest.mark.parametrize("name, text", [
    ("no_size",
     "Netlist ERROR: L0 is an inductor2, but the netlist does not give its diameter d."),
    ("no_tap",
     "Netlist ERROR: L0 is an inductor3, which has 3 terminals (LA, LB, LC), but the netlist connects 2."),
    *((name, f"Netlist ERROR: {device} with {word}=2. The LVS compares each device on its own, so give each one its "
             f"own line, without {word}.")
      for name, device, word in (("film_times_2", "R0 is a tfr", "m"), ("film_mf_2", "R0 is a tfr", "mf"),
                                 ("film_mult_2", "R0 is a tfr", "mult"), ("coil_mf_2", "L0 is an inductor2", "mf"))),
])
def test_a_netlist_the_lvs_cannot_use_is_refused(runs, name, text):
    assert runs[name]["code"] == 2, runs[name]["out"]
    assert text in runs[name]["log"] and "LVS netlists match" not in runs[name]["log"]


# The deck holds its own drawing of a coil, so it is compared with the PCell over
# the sizes the PCell takes: the limits of w and s and values between them, the
# smallest d and larger ones, and each number of turns up to ten.
RANGE = [coil(cell, w=w, s=s, d=d, nr_r=nr_r, step=3500)
         for cell, turns in (("inductor2", range(1, 11)), ("inductor3", range(2, 11, 2)))
         for w, s in ((2.0, 2.1), (2.01, 2.11), (2.0, 20.0), (3.33, 2.57), (12.34, 7.51), (29.99, 2.1), (29.99, 20.0))
         for nr_r in turns
         for least in [limits.minimum_diameter(cell, w, s, nr_r)]
         for d in (round(least, 2), round(least * 1.5 + 0.01, 2))]


@pytest.fixture(scope="module")
def drawn_range(tmp_path_factory):
    out = tmp_path_factory.mktemp("range")
    _draw(out, {"range": layout(RANGE)})
    return out


def test_the_calculated_values_follow_the_drawn_coil(drawn_range):
    # The path the inductance and the resistance are calculated on, drawn w wide,
    # is the metal of the cell within 0.05 um, and its vias are the cell's.
    ly = kdb.Layout()
    ly.read(str(drawn_range / "range.gds"))
    layers = {name: ly.layer(layer, 0) for name, layer in (("TM1", 126), ("via", 133), ("TM2", 134))}
    for i, case in enumerate(RANGE):
        w, s, d, turns = (case["sizes"][p] for p in ("w", "s", "d", "nr_r"))
        path = values.conductors(case["cell"], w, s, d, turns)
        # From the end of the leads up: the wires of the layout lie below.
        area = kdb.Box(-1500000, -1000, 1500000, 3000000)
        place = kdb.Trans(i * case["step"] * 1000, -5000)
        cell = {name: (kdb.Region(ly.top_cell().begin_shapes_rec_touching(layer, place * area)).merged()
                       .transformed(place.inverted()) & kdb.Region(area)) for name, layer in layers.items()}
        lines = {"TM1": [], "TM2": []}
        landings = []
        before = None
        for name, a, b in path:
            if name == "via":
                landings.append(kdb.DBox(a[0] - w / 2, a[1] - w / 2, a[0] + w / 2, a[1] + w / 2).to_itype(ly.dbu))
            elif name == before:
                lines[name][-1].append(kdb.DPoint(*b[:2]))
            else:
                lines[name].append([kdb.DPoint(*a[:2]), kdb.DPoint(*b[:2])])
            before = name
        if case["cell"] == "inductor3":
            # LC is on no path from LA to LB. It meets the turns in their middle.
            middle = next(b for _, a, b in path if abs(b[0]) < 1e-9)
            lines["TM2"].append([kdb.DPoint(0, -1), kdb.DPoint(0, middle[1])])
        for name, points in lines.items():
            line = kdb.Region([kdb.DPath(p, w).polygon().to_itype(ly.dbu) for p in points]) + kdb.Region(landings)
            assert (cell[name] - line.merged().sized(50)).is_empty(), (case["args"], name)
            assert ((line.merged() & kdb.Region(area)).sized(-50) - cell[name]).is_empty(), (case["args"], name)
        cuts = values._cuts(w) ** 2
        assert cell["via"].count() == cuts * len(landings), case["args"]
        assert all(cell["via"].inside(kdb.Region(one)).count() == cuts for one in landings), case["args"]


def test_the_deck_draws_the_coils_as_the_pcell_does(drawn_range):
    run = _lvs(drawn_range, "range", "range", netlist(RANGE))
    assert run["code"] == 0 and "Device ERROR" not in run["log"], run["out"]
    found = _devices(run)
    assert len(found) == len(RANGE)
    for i, case in enumerate(RANGE):
        cell, _, sizes = found[f"LA_{i}"]
        assert cell == case["cell"] and sizes == pytest.approx(case["sizes"], abs=0.02), case["sizes"]


def test_fill_and_slits_change_nothing(tmp_path):
    # The plate at LA is wide enough for slits, the seal ring gives the fill its area.
    plate = (TM1, (-60, -75, -2, -15))
    cases = [coil(add=[plate], step=300), coil("inductor3", add=[plate], step=300)]
    _draw(tmp_path, {"drawn": layout(cases)})
    drawn = kdb.Layout()
    drawn.read(str(tmp_path / "drawn.gds"))
    inside = kdb.Region(drawn.top_cell().bbox().enlarged(50000, 50000))
    drawn.top_cell().shapes(drawn.layer(39, 0)).insert(inside.sized(3000) - inside)
    drawn.write(str(tmp_path / "drawn.gds"))

    fc.fill_stack(str(tmp_path / "drawn.gds"), str(tmp_path / "filled.gds"), topcell=TOPCELL, mode="single-pass")
    _run_slit(tmp_path / "filled.gds", tmp_path / "slits.gds", tmp_path)
    _merge(tmp_path / "filled.gds", tmp_path / "slits.gds", tmp_path / "done.gds")

    done = kdb.Layout()
    done.read(str(tmp_path / "done.gds"))
    for layer, datatype in ((126, 22), (134, 22), (126, 24)):
        found = done.find_layer(layer, datatype)
        assert found is not None and not done.top_cell().bbox(found).empty(), (layer, datatype)
    run = _lvs(tmp_path, "done", "done", netlist(cases))
    assert run["code"] == 0, run["out"]
