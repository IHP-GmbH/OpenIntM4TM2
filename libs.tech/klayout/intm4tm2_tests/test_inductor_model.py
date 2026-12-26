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
"""The simulation models of inductor2 and inductor3: the sizes they hold for,
the line inductor_line.py writes, and the values against EM solves."""

import importlib.util
import json
import math
import re
import shutil
import subprocess
import sys

import pytest

from test_technology_manifest import ROOT, _device_function, _manifest

NGSPICE = shutil.which("ngspice")
MODELS = ROOT / "libs.tech/ngspice/models"
HELPER = ROOT / "libs.tech/ngspice/inductor_line.py"
CLAIMS = json.loads((MODELS / "inductors_mod.json").read_text(encoding="utf-8"))
SOLVES = json.loads((ROOT / "libs.tech/klayout/intm4tm2_tests/inductor_solves.json").read_text(encoding="utf-8"))
PINS = {"inductor2": ("la", "lb"), "inductor3": ("la", "lb", "lc")}
STEP = 0.01  # um, the grid of w, s and d

# What the models are claimed for. A change here is a change of what the PDK
# promises, so the claims file is held to it and not the other way round.
LIMITS = {"R_10mhz": "2 % or 20 mOhm, whichever is larger", "L_max": "3 % or 15 pH, whichever is larger", "half_L": "5 %",
          "Q": "5 %, up to 1.42 GHz", "f_res": "3 %, where it is below 12.5 GHz"}
CLAIMED = {
    ("inductor2", "none"): {"R_10mhz", "L_max", "Q"},
    ("inductor2", "grounded"): {"R_10mhz", "L_max", "f_res"},
    ("inductor2", "not_connected"): {"R_10mhz", "L_max", "Q"},
    ("inductor3", "none"): {"R_10mhz", "L_max", "half_L", "Q"},
    ("inductor3", "grounded"): {"R_10mhz", "L_max", "half_L", "Q"},
    ("inductor3", "not_connected"): {"R_10mhz", "L_max", "half_L", "Q"},
}


def _load(path):
    spec = importlib.util.spec_from_file_location(path.stem + "_by_path", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helper = _load(HELPER)
limits = _load(helper.LIMITS)


def _solve_id(coil):
    return f"{coil['cell']}-w{coil['w']}-s{coil['s']}-d{coil['d']}-{coil['back']}"


def _checked(cell, w, s, d, back, cpl=0.0):
    """The names of the quantities claimed for this size."""
    return set(helper.checked(CLAIMS, cell, w, s, d, back, cpl)[0])


# --- sizes ---------------------------------------------------------------


def test_the_size_check_and_the_claims_file_state_the_same_sizes():
    for cell, sizes in CLAIMS["sizes"].items():
        assert limits.MODEL_TURNS[cell] == sizes["nr_r"]
        assert list(limits.MODEL_W_UM) == sizes["w"]
        assert list(limits.MODEL_S_UM) == sizes["s"]
        assert list(limits.MODEL_D_UM[cell]) == [sizes["d_floor"], sizes["d_max"]]


def _edges(cell, below=STEP):
    """(w, s, d, inside) at each limit of the model and just past it: one step,
    and `below` under the smallest d."""
    turns = limits.MODEL_TURNS[cell]
    for w in limits.MODEL_W_UM:
        for s in limits.MODEL_S_UM:
            low = max(limits.MODEL_D_UM[cell][0], limits.minimum_diameter(cell, w, s, turns))
            yield w, s, low, True
            yield w, s, 400, True
            yield w, s, round(low - below, 3), False
            yield w, s, 400 + STEP, False
    yield 6 - STEP, 3, 300, False
    yield 20 + STEP, 3, 300, False
    yield 10, 2.1 - STEP, 300, False
    yield 10, 5 + STEP, 300, False


EDGES = [(cell, *edge) for cell in PINS for edge in _edges(cell)]


@pytest.mark.parametrize("cell, w, s, d, inside", EDGES)
def test_the_size_check_holds_to_its_limits(cell, w, s, d, inside):
    turns = limits.MODEL_TURNS[cell]
    assert (limits.inductor_model_refusal(cell, w, s, d, turns) is None) == inside
    assert getattr(limits, f"{cell}_model_refusal")(w, s, d, turns) == limits.inductor_model_refusal(cell, w, s, d, turns)


@pytest.mark.parametrize("cell, size, message", [
    ("inductor2", (2, 2.1, 25.84, 2),
     "inductor2: there is no simulation model for nr_r=2. The cell can be drawn, but not simulated."
     " The model holds for nr_r=3 only."),
    ("inductor2", (25, 6, 390, 3),
     "inductor2: w=25 um is outside the simulation model. The cell can be drawn, but not simulated."
     " The model holds for w from 6 to 20 um.\n"
     "inductor2: s=6 um is outside the simulation model. The cell can be drawn, but not simulated."
     " The model holds for s from 2.1 to 5 um."),
    ("inductor3", (6, 2.1, 79, 2),
     "inductor3: d=79 um is outside the simulation model. The cell can be drawn, but not simulated."
     " For w=6 um and s=2.1 um the model holds for d from 80 to 400 um."),
])
def test_a_size_outside_the_model_is_named(cell, size, message):
    assert limits.inductor_refusal(cell, *size) is None
    assert limits.inductor_model_refusal(cell, *size) == message


def test_a_size_the_cell_refuses_gives_the_message_of_the_cell():
    size = ("inductor2", 20, 2.1, 50, 3)
    refused = limits.inductor_refusal(*size)
    assert refused and limits.inductor_model_refusal(*size) == refused


def test_a_limit_reached_by_a_sum_of_steps_is_inside():
    assert limits.inductor_model_refusal("inductor2", 20.000000000000004, 0.7 * 3, 400, 3) is None


# --- claims --------------------------------------------------------------


def test_the_claims_file_claims_these_quantities_and_no_other():
    claims = CLAIMS["claims"]
    assert {(cell, back): {name for name, quantity in quantities.items() if quantity["claimed"]}
            for cell, cases in claims.items() for back, quantities in cases.items()} == CLAIMED
    assert {(name, quantity["limit"]) for cases in claims.values() for quantities in cases.values()
            for name, quantity in quantities.items() if quantity["claimed"]} == set(LIMITS.items())
    assert all("half_Q" in quantities for quantities in claims["inductor3"].values())


CUTS = [(cell, back, name, quantity["cut"]) for cell, cases in CLAIMS["claims"].items()
        for back, quantities in cases.items() for name, quantity in quantities.items() if quantity["cut"]]


def test_the_claims_that_hold_for_a_part_of_the_sizes_only():
    assert {(cell, back, name, cut["variable"], cut["side"], cut["um"]) for cell, back, name, cut in CUTS} == {
        ("inductor2", "grounded", "L_max", "w", "at least", 6.73),
        ("inductor2", "grounded", "f_res", "d", "at most", 301.15),
        ("inductor3", "none", "half_L", "w", "at most", 18.9),
        ("inductor3", "grounded", "half_L", "w", "at most", 18.9),
    }


@pytest.mark.parametrize("cell, back, name, cut", CUTS)
def test_a_claim_ends_at_its_cut(cell, back, name, cut):
    at = {"w": 10, "s": 3, "d": 300, cut["variable"]: cut["um"]}
    past = dict(at)
    past[cut["variable"]] += -STEP if cut["side"] == "at least" else STEP
    assert name in _checked(cell, back=back, **at)
    assert name not in _checked(cell, back=back, **past)


@pytest.mark.parametrize("cell", PINS)
def test_metal_not_connected_is_claimed_between_the_sizes_solved_only(cell):
    box = CLAIMS["not_connected"][cell]
    middle = {name: (low + high) / 2 for name, (low, high) in box.items()}

    def claimed(size):
        return _checked(cell, size["w"], size["s"], size["d"], "not_connected", size["cpl_fF"])

    assert claimed(middle) == CLAIMED[cell, "not_connected"]
    for name, (low, high) in box.items():
        assert claimed({**middle, name: low}) and claimed({**middle, name: high})
        assert not claimed({**middle, name: low - STEP}) and not claimed({**middle, name: high + STEP})


def _header():
    """The comment at the head of the library, as one line."""
    return re.sub(r"\s*\n\*\s*", " ", (MODELS / "inductors_mod.lib").read_text(encoding="utf-8").split("\n.subckt")[0])


def test_the_header_of_the_library_states_the_sizes_of_metal_not_connected():
    stated = "; ".join(
        f"{cell}, " + ", ".join(f"{name} {box[name][0]:g} to {box[name][1]:g} um" for name in "wsd")
        + f", cpl {box['cpl_fF'][0]:g} to {box['cpl_fF'][1]:g} fF" for cell, box in CLAIMS["not_connected"].items())
    assert f"Metal not connected is claimed only between the sizes solved for it: {stated}." in _header()


@pytest.mark.parametrize("cell, back", CLAIMED)
def test_the_header_of_the_library_states_every_claim(cell, back):
    claimed, not_claimed = [], []
    for name, quantity in CLAIMS["claims"][cell][back].items():
        if not quantity["claimed"]:
            not_claimed.append(CLAIMS["not_claimed"][name])
            continue
        only = quantity["cut"]
        claimed.append(f"{CLAIMS['names'][name]} {quantity['limit']}"
                       + (f" (only {only['variable']} {only['side']} {only['um']:g} um)" if only else ""))
    assert (f"{cell}, {CLAIMS['cases'][back]}: {'; '.join(claimed)}."
            f" Not claimed: {', '.join(dict.fromkeys(not_claimed))}.") in _header()


# --- the netlist line ----------------------------------------------------


def _run(*words):
    done = subprocess.run([sys.executable, "-B", str(HELPER), *map(str, words)], capture_output=True, text=True, timeout=60)
    return done.returncode, done.stdout, done.stderr


def test_the_helper_writes_the_line_and_what_is_claimed():
    code, out, err = _run("inductor3", "--w", 10, "--s", 3, "--d", 200, "--back", "not_connected", "--cpl", 95)
    assert (code, err) == (0, "")
    assert out.splitlines()[0] == "X1 LA LB LC inductor3 w=10u s=3u d=200u nr_r=2 back=2 cpl=95f"
    assert f"  inductance {LIMITS['L_max']}\n" in out and "Q and resistance of one half" in out
    assert CLAIMS["connection"]["not_connected"] in out and "Not compared with silicon." in out


def test_the_helper_says_the_same_as_json():
    code, out, err = _run("inductor2", "--w", 6, "--s", 3, "--d", 200, "--back", "grounded", "--json")
    said = json.loads(out)
    assert (code, err) == (0, "")
    assert said["line"] == "X1 LA LB inductor2 w=6u s=3u d=200u nr_r=3 back=1"
    assert said["claimed"] == [f"resistance at 10 MHz {LIMITS['R_10mhz']}", f"resonance {LIMITS['f_res']}"]
    assert "inductance" in said["not_claimed"] and said["checked_up_to_ghz"] == 1.42
    assert CLAIMS["connection"]["grounded"] in said["notes"] and "silicon" in said["reference"]
    assert any("have w from 6.73 to" in note for note in said["notes"])


def test_the_helper_names_the_range_a_coil_is_outside_of():
    code, out, _ = _run("inductor2", "--w", 10, "--s", 3, "--d", 300, "--back", "not_connected", "--cpl", 80)
    assert code == 0 and "nothing is claimed for this size" in out
    assert "cpl is outside the coils solved with the metal not connected: 84.2 to 137.1 fF." in out
    code, out, _ = _run("inductor2", "--w", 6, "--s", 5, "--d", 400, "--back", "not_connected", "--cpl", 95)
    assert code == 0 and "w is outside the coils solved" in out and "coils of the fit only" not in out


@pytest.mark.parametrize("words, message", [
    (("--d", 200, "--turns", 4), "there is no simulation model for nr_r=4"),
    (("--d", 200, "--back", "not_connected"), "The model was checked from 89 to 103.4 fF."),
    (("--d", 200, "--back", "not_connected", "--cpl", "inf"), "must be plain numbers"),
    (("--d", 1e308), "give w, s and d in um"),
    (("--d", 200, "--back", "not_connected", "--cpl", 1e5), "is too large for the model"),
    (("--d", 200, "--cpl", 95), "--cpl is only for backside metal that is not connected."),
    (("--d", 401), "the model holds for d from 95.76 to 400 um."),
])
def test_the_helper_refuses_what_the_model_does_not_hold_for(words, message):
    code, out, err = _run("inductor3", "--w", 10, "--s", 3, *words)
    assert (code, out) == (2, "") and message in err
    code, out, err = _run("inductor3", "--w", 10, "--s", 3, *words, "--json")
    assert (code, err) == (2, "") and message in json.loads(out)["refused"]


def test_the_helper_asks_for_um():
    code, _, err = _run("inductor3", "--w", 10e-6, "--s", 3e-6, "--d", 200e-6)
    assert code == 2 and "give w, s and d in um" in err


# --- values --------------------------------------------------------------


def _ngspice(folder, body):
    deck = folder / "coil.sp"
    deck.write_text(f"* coil\n.include {MODELS}/inductors_mod.lib\n{body}\n.end\n")
    return subprocess.run([NGSPICE, "-n", "-b", str(deck)], capture_output=True, text=True, timeout=120, cwd=folder)


def _admittances(folder, coils, sweeps):
    """{(coil, sweep): [(GHz, matrix)]}. One copy of a coil per pin, that pin
    at 1 V and the others at ground, so each current is one entry of the
    matrix."""
    body, vectors = [], []
    for c, coil in enumerate(coils):
        pins = PINS[coil["cell"]]
        text = helper.line(coil["cell"], coil["w"], coil["s"], coil["d"], limits.MODEL_TURNS[coil["cell"]], coil["back"],
                           coil.get("cpl_fF", 0.0)).split(coil["cell"], 1)[1]
        for driven in pins:
            for pin in pins:
                body.append(f"v{c}{driven}{pin} n{c}{driven}{pin} 0 dc 0 ac {int(pin == driven)}")
                vectors.append((c, pins.index(pin), pins.index(driven), f"i(v{c}{driven}{pin})"))
            body.append(f"x{c}{driven} {' '.join(f'n{c}{driven}{pin}' for pin in pins)} {coil['cell']}{text}")
    body.append(".control\nset wr_singlescale\nset numdgt=12")
    for n, sweep in enumerate(sweeps):
        body.append(f"ac {sweep}\nwrdata out{n} {' '.join(name for *_, name in vectors)}")
    done = _ngspice(folder, "\n".join([*body, "quit 0", ".endc"]))
    assert done.returncode == 0, done.stdout + done.stderr
    found = {}
    for n in range(len(sweeps)):
        for row in (folder / f"out{n}").read_text().splitlines():
            frequency, *values = map(float, row.split())
            matrices = {}
            for (c, i, j, _), real, imaginary in zip(vectors, values[::2], values[1::2], strict=True):
                matrices.setdefault(c, {})[i, j] = -complex(real, imaginary)
            for c, matrix in matrices.items():
                found.setdefault((c, n), []).append((frequency / 1e9, matrix))
    return found


def _impedances(matrix):
    """The impedances of inductor_solves.json from the admittances at the pins."""
    y = dict(matrix)
    ohm = {}
    if (2, 2) in y:
        ohm["diff_tap"] = 4 / (y[0, 0] + y[1, 1] - y[0, 1] - y[1, 0])
        determinant = y[0, 0] * y[1, 1] - y[0, 1] * y[1, 0]
        ohm["half_a"], ohm["half_b"] = y[1, 1] / determinant, y[0, 0] / determinant
        y = {(i, j): y[i, j] - y[i, 2] * y[2, j] / y[2, 2] for i in (0, 1) for j in (0, 1)}
        ohm["diff_open"] = 4 / (y[0, 0] + y[1, 1] - y[0, 1] - y[1, 0])
    ohm["end_a"], ohm["end_b"] = 1 / y[0, 0], 1 / y[1, 1]
    return ohm


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    """{id of a solve: ([impedances at each point], resonance in GHz)} of the model."""
    folder = tmp_path_factory.mktemp("coils")
    points = [f"lin 1 {ghz}g {ghz}g" for ghz in SOLVES["ghz"]]
    found = _admittances(folder, SOLVES["coils"], [*points, "lin 1201 1g 13g"])
    values = {}
    for c, coil in enumerate(SOLVES["coils"]):
        at = [_impedances(found[c, n][0][1]) for n in range(len(points))]
        sweep = [(ghz, _impedances(matrix)) for ghz, matrix in found[c, len(points)]]
        ends = [next((ghz for ghz, ohm in sweep if ohm[name].imag < 0), math.inf) for name in at[0] if "half" not in name]
        values[_solve_id(coil)] = at, min(ends)
    return values


def test_the_solves_with_a_resonance():
    judged = [_solve_id(coil) for coil in SOLVES["coils"] if "resonance_ghz" in coil and "f_res" in _checked(
        coil["cell"], coil["w"], coil["s"], coil["d"], coil["back"], coil.get("cpl_fF", 0.0))]
    assert len(judged) >= 3, judged


def _within(found, solved, share, floor=0.0):
    return abs(found - solved) <= max(share * abs(solved), floor)


def with_ngspice(test):
    return pytest.mark.live_tool(pytest.mark.skipif(NGSPICE is None, reason="ngspice not on PATH")(test))


@with_ngspice
@pytest.mark.parametrize("coil", SOLVES["coils"], ids=_solve_id)
def test_the_model_is_as_near_the_em_solves_as_it_claims(model, coil):
    claimed = _checked(coil["cell"], coil["w"], coil["s"], coil["d"], coil["back"], coil.get("cpl_fF", 0.0))
    assert "R_10mhz" in claimed and "half_Q" not in claimed
    at, resonance = model[_solve_id(coil)]
    for n, ghz in enumerate(SOLVES["ghz"]):
        omega = 2e9 * math.pi * ghz
        for name, points in coil["ohm"].items():
            solved, found = complex(*points[n]), at[n][name]
            where = f"{name} at {ghz} GHz"
            half = name.startswith("half")
            if n == 0 and not half:
                assert _within(found.real, solved.real, 0.02, 0.02), where
            if half and "half_L" in claimed:
                assert _within(found.imag, solved.imag, 0.05), where
            if not half and "L_max" in claimed:
                assert _within(found.imag, solved.imag, 0.03, 15e-12 * omega), where
            if not half and "Q" in claimed:
                assert _within(found.imag / found.real, solved.imag / solved.real, 0.05), where
    # The solve of a coil that resonates above 12.5 GHz does not reach it.
    if "f_res" in claimed and "resonance_ghz" in coil:
        assert _within(resonance, coil["resonance_ghz"], 0.03)


@with_ngspice
@pytest.mark.parametrize("cell", PINS)
def test_the_model_agrees_with_the_calculated_values(model, cell):
    row = _manifest()["carrier_devices"][cell]["derived"]
    for coil in SOLVES["coils"]:
        if coil["cell"] != cell or coil["back"] != "none":
            continue
        size = coil["w"], coil["s"], coil["d"], limits.MODEL_TURNS[cell]
        ohm = model[_solve_id(coil)][0][0]["diff_open" if cell == "inductor3" else "end_a"]
        assert ohm.real == pytest.approx(_device_function(row["resistance"])(*size), rel=0.05, abs=0)
        assert ohm.imag / (2e7 * math.pi) == pytest.approx(_device_function(row["inductance"])(*size), rel=0.05, abs=0)


def _voltage(folder, line, pins="inductor2", before=""):
    """(what ngspice says, whether it gave a voltage) for one coil line that starts at the cell name."""
    grounds = "\n".join(f"R{pin} {pin} 0 1" for pin in PINS[pins][1:])
    done = _ngspice(folder, f"{before}\nI1 0 la 0 ac 1\n{grounds}\nX1 {' '.join(PINS[pins])} {line}\n"
                            ".control\nac lin 1 1g 1g\nprint v(la)\nquit 0\n.endc")
    said = done.stdout + done.stderr
    found = re.search(r"v\(la\) = (\S+)", said)
    return said, found and found[1]


# The library computes the smallest d without the grid of the cell and leaves
# room for it, so it takes a coil that is up to 0.3 um too small.
@with_ngspice
@pytest.mark.parametrize("cell, w, s, d, inside", [(cell, *edge) for cell in PINS for edge in _edges(cell, below=0.4)])
def test_ngspice_stops_at_the_sizes_the_check_refuses(tmp_path, cell, w, s, d, inside):
    line = helper.line(cell, w, s, d, limits.MODEL_TURNS[cell], "none", 0.0).split("LC " if cell == "inductor3" else "LB ")[1]
    said, voltage = _voltage(tmp_path, line, cell)
    assert bool(voltage) == inside, said
    assert ("coil_size_outside_the_checked_range" in said) != inside, said


@with_ngspice
@pytest.mark.parametrize("more, name", [
    ("nr_r=2.7", "coil_size_outside_the_checked_range"),
    ("nr_r=3 back=3", "coil_back_is_0_1_or_2_and_2_needs_cpl"),
    ("nr_r=3 back=2", "coil_back_is_0_1_or_2_and_2_needs_cpl"),
    ("nr_r=3 back=2 cpl=100", "coil_back_is_0_1_or_2_and_2_needs_cpl"),
    ("nr_r=3 m=2", "coil_takes_no_m_write_one_line_per_coil"),
])
def test_ngspice_names_what_is_wrong_on_the_line(tmp_path, more, name):
    said, voltage = _voltage(tmp_path, f"inductor2 w=20u s=2.1u d=300u {more}")
    assert voltage is None, said
    assert set(re.findall(r"rcoil_\w+", said.lower())) == {f"r{name}"}, said


@with_ngspice
def test_ngspice_refuses_m_on_the_circuit_around_a_coil(tmp_path):
    around = ".subckt around la lb\nX1 la lb inductor2 w=20u s=2.1u d=300u nr_r=3\n.ends"
    said, voltage = _voltage(tmp_path, "around m=2", before=around)
    assert voltage is None and "coil_takes_no_m_write_one_line_per_coil" in said, said


@with_ngspice
def test_a_parameter_of_the_testbench_keeps_its_value_on_the_line(tmp_path):
    """ngspice reads an expression on the line after the constants of the
    subcircuit, so a constant with the name of the parameter would win."""
    library = (MODELS / "inductors_mod.lib").read_text(encoding="utf-8")
    constants = [name for row in library.splitlines() if row.startswith(".param") for name in re.findall(r"(\w+)=", row)]
    assert constants and all(name.startswith("coil_") for name in constants)
    plain = _voltage(tmp_path, "inductor2 w=20u s=2.1u d=400u nr_r=3")
    named = _voltage(tmp_path, "inductor2 w=20u s={k0*1u} d={n*100u} nr_r=3", before=".param n=4 k0=2.1")
    assert plain[1] and named[1] == plain[1], named[0]
