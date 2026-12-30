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
"""The technology manifest, libs.tech/adk/technology.json, against the tree it describes.

The manifest is how the design flow finds this PDK's files and facts. These tests
hold what the tree itself can prove: every member path names a file here, the
routing descriptors are the bytes the manifest binds, the revision is the PDK
version, the grid and database unit are the technology's, the named layers,
libraries and cells exist, the attach methods are the interconnect PDK's for this
carrier, the defaults a new system file takes (method, adapters, wire-bond
profile) are the interconnect PDK's and this tree's, and the occupied GDS pairs
are recomputed from the layer sheet, the rule decks and the descriptors rather
than copied. A profile's bytes are held by the version, as every file of
libs.tech is (test_version_content.py). Paths and digests are checked here
too, although the technology package validator checks them again: a release of
this repository must not depend on a tool outside it to notice a renamed file.
Whether the manifest carries every fact a design flow needs is the validator's
to judge, in the design flow's own tests.
"""

import hashlib
import importlib.util
import json
import re
from pathlib import Path

import pytest

from test_bump_mirror import require_sibling
from test_cmim_symbol import _global_attrs, _quoted_attr
from test_device_cells import CELLS
from test_kicad_rules import ROOT, _declared_version
from test_layer_parity import _lyp_entries

MANIFEST = ROOT / "libs.tech/adk/technology.json"
TECH = ROOT / "libs.tech/klayout/tech"
PYCELLS = ROOT / "libs.tech/klayout/python/intm4tm2_pycell_lib/__init__.py"
OFFGRID_DECK = TECH / "drc/rule_decks/3_1_offgrid.drc"

# A deck reads a layer as input(N, D), or through one of the typed readers.
DECK_READ = re.compile(r"\b(?:input|polygons|labels|edges|texts)\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)")

# Every key of the manifest that holds a path of this tree. A new path key is
# added here, or test_every_path_key_is_listed fails.
PATH_KEYS = [
    ("layer_properties", "lyp"),
    ("layer_properties", "lyt"),
    ("stack", "path"),
    ("em_limits", "path"),
    ("drc", "main_deck"),
    ("drc", "deck_folder"),
    ("drc", "runner"),
    ("drc", "density_deck"),
    ("fill", "halo_tool"),
    ("kicad_template", "board"),
    ("kicad_template", "project"),
    ("kicad_template", "rules"),
]


def _manifest():
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def _member_paths(manifest):
    """Each listed path key, each routing variant, the files a carrier device
    names and the file of the test that measures the occupied pairs
    (``file::test``)."""
    paths = {".".join(keys): manifest[keys[0]][keys[1]] for keys in PATH_KEYS}
    for name, variant in manifest["routing"]["variants"].items():
        paths[f"routing.variants.{name}.path"] = variant["path"]
    # A path inside a descriptor resolves against this root as well.
    for name, descriptor in _descriptors(manifest).items():
        paths[f"routing.variants.{name}: fab.layer_set"] = descriptor["fab"]["layer_set"]
    paths["occupied_pairs.measured_by"] = manifest["occupied_pairs"]["measured_by"].split("::", 1)[0]
    for name, path in _profiles(manifest).items():
        paths[f"external.wire_bond.profiles.{name}"] = path
    for name, row in manifest["carrier_devices"].items():
        # The schema makes these three members optional.
        if "refusal" in row:
            paths[f"carrier_devices.{name}.refusal.file"] = row["refusal"]["file"]
        for value, spec in row.get("derived", {}).items():
            paths[f"carrier_devices.{name}.derived.{value}.file"] = spec["file"]
        if "xschem" in row:
            paths[f"carrier_devices.{name}.xschem.symbol"] = row["xschem"]["symbol"]
    return paths


def _profiles(manifest):
    """The wire-bond profiles, by id."""
    return manifest["external"]["wire_bond"]["profiles"]


def _interconnect_registry():
    root = require_sibling("interconnect_pdk")
    return json.loads((root / "manifest/interconnect_methods.json").read_text(encoding="utf-8"))


def _strings(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, str):
        yield value


def _layer_names():
    return {name.split(".", 1)[0] for name, _, _ in _lyp_entries()}


def _sheet_pairs():
    return {(layer, datatype) for _, layer, datatype in _lyp_entries()}


def _read_pairs(text):
    return {(int(n), int(d)) for n, d in DECK_READ.findall(text.split("#", 1)[0])}


def _deck_pairs():
    pairs = set()
    decks = sorted((TECH / "drc").rglob("*.drc")) + sorted((TECH / "lvs").rglob("*.lvs"))
    for deck in decks:
        for line in deck.read_text(encoding="utf-8").splitlines():
            pairs |= _read_pairs(line)
    return pairs


def _descriptors(manifest):
    return {name: json.loads((ROOT / variant["path"]).read_text(encoding="utf-8"))
            for name, variant in manifest["routing"]["variants"].items()}


def _pair(text):
    layer, datatype = text.split("/")
    return int(layer), int(datatype)


def _descriptor_pairs():
    """Every pair a descriptor writes: its layer map, its routing layers and
    vias, and the pad openings it attaches through."""
    pairs = set()
    for descriptor in _descriptors(_manifest()).values():
        for purposes in descriptor["gds_layermap"].values():
            pairs |= {_pair(pair) for pair in purposes.values()}
        for shape in descriptor["routing_layers"] + descriptor["vias"]:
            pairs.add((shape["gds_layer"], shape["gds_datatype"]))
        pairs |= {_pair(pair) for pair in descriptor["attachment"]["ubm_opening_layers"]}
    return pairs


def test_every_member_path_names_a_file_of_the_tree():
    missing = {key: path for key, path in _member_paths(_manifest()).items()
               if not (ROOT / path).exists()}
    assert missing == {}


def test_every_path_key_is_listed():
    manifest = _manifest()
    listed = set(_member_paths(manifest).values())
    unlisted = [s for s in _strings(manifest) if s.startswith("libs.tech/")
                and s.split("::", 1)[0] not in listed]
    assert unlisted == []


def test_the_routing_variants_are_the_bytes_the_manifest_binds():
    for name, variant in _manifest()["routing"]["variants"].items():
        actual = hashlib.sha256((ROOT / variant["path"]).read_bytes()).hexdigest()
        assert actual == variant["sha256"], name


@pytest.mark.parametrize("line, pairs", [
    ("m4 = input(50, 0)", {(50, 0)}),
    ("pads = polygons( 9 ,35 ).merged", {(9, 35)}),
    ("names = labels(50, 1); pins = texts(134, 25)", {(50, 1), (134, 25)}),
    ("e = edges(39,0)", {(39, 0)}),
    ("# input(50, 0) in a comment", set()),
    ("m4 = input(50, 0)  # and input(51, 0) after one", {(50, 0)}),
    ("my_input(50, 0)", set()),
    ("input(\"Metal4\")", set()),
], ids=["input", "polygons", "two", "edges", "comment", "trailing", "suffix", "by-name"])
def test_a_deck_read_is_recognised(line, pairs):
    assert _read_pairs(line) == pairs


def test_the_scans_find_the_layers_they_must():
    # An empty or broken scan would pass the subset checks below.
    assert {(134, 0), (9, 0), (9, 35), (39, 0)} <= _deck_pairs()
    assert (50, 0) in _descriptor_pairs()
    assert len(_sheet_pairs()) == 158


def test_occupied_pairs_are_the_measured_ones():
    """The pairs the carrier and its decks read: the layer sheet, every pair a
    DRC or LVS deck reads, and every pair a routing descriptor writes. A deck or
    descriptor pair the sheet does not define is a defect of its own."""
    sheet, decks, descriptors = _sheet_pairs(), _deck_pairs(), _descriptor_pairs()
    assert decks - sheet == set()
    assert descriptors - sheet == set()
    pairs = _manifest()["occupied_pairs"]
    this_test = f"{Path(__file__).resolve().relative_to(ROOT)}::{test_occupied_pairs_are_the_measured_ones.__name__}"
    assert pairs["measured_by"] == this_test
    assert [tuple(p) for p in pairs["pairs"]] == sorted(sheet | decks | descriptors)


def test_the_revision_is_the_pdk_version():
    assert _manifest()["revision"] == _declared_version()


def test_the_newest_changelog_row_is_this_version():
    rows = re.findall(r"^\| (\d+\.\d+\.\d+) \|", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)
    assert rows[0] == _declared_version()


def test_the_database_unit_is_the_technology_files():
    lyt = (TECH / "intm4tm2.lyt").read_text(encoding="utf-8")
    assert float(re.search(r"<dbu>([^<]+)</dbu>", lyt).group(1)) == _manifest()["dbu_um"]


def test_the_grid_is_the_offgrid_decks():
    grid_nm = re.search(r"^\s*GRID\s*=\s*(\d+)\.nm\b", OFFGRID_DECK.read_text(encoding="utf-8"), re.M)
    assert int(grid_nm.group(1)) / 1000 == _manifest()["manufacturing_grid_um"]


def test_the_wire_bond_layers_are_on_the_sheet():
    wire_bond = _manifest()["external"]["wire_bond"]
    assert {wire_bond["pad_layer"], wire_bond["opening_layer"]} <= _layer_names()


def test_the_seal_ring_and_pad_cells_are_the_pcell_librarys():
    """The library registers under the name in its register() call and one
    cell per module in its moduleNames, named after the module."""
    source = PYCELLS.read_text(encoding="utf-8")
    library = re.search(r'self\.register\("([^"]+)"\)', source).group(1)
    modules = re.search(r"moduleNames\s*=\s*\[([^\]]*)\]", source).group(1)
    cells = {name[:-len("_code")] for name in re.findall(r"'([^']+_code)'", modules)}
    manifest = _manifest()
    assert manifest["seal_ring"]["library"] == manifest["pcells"]["library"] == library
    assert {manifest["seal_ring"]["cell"], manifest["pcells"]["bondpad"]} <= cells


@pytest.mark.needs_sibling_sources("interconnect_pdk")
def test_the_attach_methods_are_the_interconnect_pdks_for_this_carrier():
    """The methods whose fab anchor names this carrier's attachment adapter,
    in the interconnect PDK's method registry."""
    registry = _interconnect_registry()
    ours = {name for name, anchor in registry["fab_anchors"].items()
            if anchor.get("adk_attachment_adapter") == _manifest()["id"]}
    methods = sorted(name for name, method in registry["methods"].items() if method.get("fab_anchor") in ours)
    assert methods
    assert _manifest()["attach"]["methods"] == methods



def test_the_package_is_at_the_schema_its_members_need():
    """What a calculated value says of itself, `assumed` and `backside`, arrived
    in technology package schema 1.5, and a reader reads the declared version
    before the members."""
    assert _manifest()["schema_version"] == "1.5"


@pytest.mark.needs_sibling_sources("interconnect_pdk")
def test_the_default_method_is_the_interconnect_pdks_default():
    """The interconnect PDK states its own default method; the package names
    the same one, and it is one of this carrier's methods."""
    attach = _manifest()["attach"]
    assert attach["default_method"] == _interconnect_registry()["default_method"]
    assert attach["default_method"] in attach["methods"]


@pytest.mark.needs_sibling_sources("interconnect_pdk")
def test_the_adapters_are_the_default_methods_adapters():
    """The interposer adapter is the one the default method's fab anchor names,
    and the interconnect adapter is the one the method names."""
    manifest = _manifest()
    registry = _interconnect_registry()
    method = registry["methods"][manifest["attach"]["default_method"]]
    anchor = registry["fab_anchors"][method["fab_anchor"]]
    assert manifest["adapters"] == {"interposer": anchor["adk_attachment_adapter"],
                                    "interconnect": method["adapter"]}


def test_the_default_profile_is_one_of_the_profiles():
    external = _manifest()["external"]
    assert external["default_profile"] in _profiles(_manifest())


def test_each_profile_states_the_id_it_is_listed_under():
    stated = {name: json.loads((ROOT / path).read_text(encoding="utf-8"))["id"]
              for name, path in _profiles(_manifest()).items()}
    assert stated == {name: name for name in stated}


def test_the_rules_a_profile_reads_are_in_the_files_it_names():
    """A profile names the rule file and the layer sheet of this tree it was
    written against, and the rule keys it reads as its pad floors are in
    that rule file. Its die keep-out comes from the assembly rules, not from
    here."""
    for name, path in _profiles(_manifest()).items():
        profile = json.loads((ROOT / path).read_text(encoding="utf-8"))
        assert profile["pdk_layers"] == _manifest()["layer_properties"]["lyp"], name
        rules = json.loads((ROOT / profile["pdk_rules"]).read_text(encoding="utf-8"))["rules"]
        assert sorted(set(profile["pdk"].values()) - set(rules)) == [], name


DEVICES = sorted(json.loads((ROOT / "libs.tech/adk/technology.json").read_text(encoding="utf-8"))["carrier_devices"])


def _device_function(spec):
    """The function a device row names, loaded from its file as a tool does."""
    module_spec = importlib.util.spec_from_file_location("device_function", ROOT / spec["file"])
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    return getattr(module, spec["function"])


def _layer_numbers():
    return {name.split(".", 1)[0]: layer for name, layer, _ in _lyp_entries()}


@pytest.mark.parametrize("device", DEVICES)
def test_a_device_row_places_the_cell_the_tests_draw(device):
    """The row's cell and its fixed arguments are those test_device_cells.py
    draws at the size asked, and each terminal is on the metal of its pin."""
    row = _manifest()["carrier_devices"][device]
    drawn = CELLS[row["pcell"]["cell"]]
    assert row["pcell"]["library"] == _manifest()["pcells"]["library"]
    assert row["pcell"]["cell"] == drawn["pcell"]
    assert set(row["params"]) <= set(drawn["args"])
    assert {name: value for name, value in drawn["args"].items() if name not in row["params"]} \
        == row["pcell"].get("fixed", {})
    numbers = _layer_numbers()
    assert {name: numbers[t["layer"]] for name, t in row["terminals"].items()} \
        == {name: pin[0] for name, (pin, _) in drawn["terminals"].items()}


def _ranges_beside_a_refusal(devices):
    return [f"{device}.{name}.{key}" for device, row in devices.items() if "refusal" in row
            for name, param in row["params"].items() for key in ("min", "max") if key in param]


def test_a_row_with_a_refusal_states_no_range():
    """A tool checks a row's range before it calls the refusal, so a range
    beside one hides the PDK's own message."""
    devices = _manifest()["carrier_devices"]
    assert _ranges_beside_a_refusal(devices) == []
    devices["cap_cmim"]["params"]["w"]["min"] = 1.14
    devices["cap_cmim"]["params"]["l"]["max"] = 75
    assert _ranges_beside_a_refusal(devices) == ["cap_cmim.w.min", "cap_cmim.l.max"]


def test_the_cmim_row_states_the_pdks_default():
    params = _manifest()["carrier_devices"]["cap_cmim"]["params"]
    tech = json.loads((PYCELLS.parent / "intm4tm2_tech.json").read_text(encoding="utf-8"))["techParams"]
    assert set(params) == {"w", "l"}
    for name, param in params.items():
        assert f"{param['default']}u" == tech["cmim_defLW"], name


def test_the_cmim_rows_functions_answer_in_the_rows_units():
    """Both take w and l in um. 10 x 5 um is 50 um2 at 1.5 fF/um2 and 30 um
    of edge at 0.04 fF/um."""
    row = _manifest()["carrier_devices"]["cap_cmim"]
    refusal, capacitance = _device_function(row["refusal"]), row["derived"]["capacitance"]
    assert row["refusal"]["args"] == capacitance["args"] == ["w", "l"]
    assert refusal(row["params"]["w"]["default"], row["params"]["l"]["default"]) is None
    assert "w=1 um" in refusal(1, 5) and "l=1 um" in refusal(5, 1)
    assert "MIM.g" in refusal(100, 100)
    assert capacitance["unit"] == "F"
    assert _device_function(capacitance)(10, 5) == pytest.approx(76.2e-15, rel=1e-6, abs=0)


def test_the_cmim_rows_symbol_has_its_pins_and_attributes():
    """The top plate is c0 and the bottom plate c1, the order
    test_cmim_symbol.py holds; w and l are attributes of the template."""
    xschem = _manifest()["carrier_devices"]["cap_cmim"]["xschem"]
    text = (ROOT / xschem["symbol"]).read_text(encoding="utf-8")
    assert xschem["pins"] == {"c0": "PLUS", "c1": "MINUS"}
    assert set(re.findall(r"^B 5 .*\{name=(\w+) ", text, re.M)) == set(xschem["pins"])
    template = _quoted_attr(_global_attrs(text), "template")
    assert xschem["params"] == {"w": "w", "l": "l"}
    assert set(xschem["params"]) <= {item.split("=")[0] for item in template.split()}


@pytest.mark.parametrize("device", DEVICES)
def test_a_device_rows_symbol_carries_the_row(device):
    """Each terminal has one pin, and each parameter an attribute that is in
    the template and in the netlist line."""
    row = _manifest()["carrier_devices"][device]
    text = (ROOT / row["xschem"]["symbol"]).read_text(encoding="utf-8")
    assert set(re.findall(r"^B 5 .*\{name=(\w+) ", text, re.M)) == set(row["xschem"]["pins"])
    assert sorted(row["xschem"]["pins"].values()) == sorted(row["terminals"])
    assert set(row["xschem"]["params"]) == set(row["params"])
    attrs = _global_attrs(text)
    template = {item.split("=")[0] for item in _quoted_attr(attrs, "template").split()}
    for attribute in row["xschem"]["params"].values():
        assert attribute in template and f"{attribute}=@{attribute}" in _quoted_attr(attrs, "format"), attribute


# The cap_cmim symbol keeps the 7.0 um of SG13G2; the PCell and the row say 6.99 um.
@pytest.mark.parametrize("device", [name for name in DEVICES if name != "cap_cmim"])
def test_the_symbols_defaults_are_the_rows(device):
    row = _manifest()["carrier_devices"][device]
    text = (ROOT / row["xschem"]["symbol"]).read_text(encoding="utf-8")
    template = dict(item.split("=", 1) for item in _quoted_attr(_global_attrs(text), "template").split())
    scale = {"um": 1e6, "count": 1}
    for name, attribute in row["xschem"]["params"].items():
        param = row["params"][name]
        assert float(template[attribute]) * scale[param["unit"]] == pytest.approx(param["default"], rel=1e-9), name


def _refusal_of(device, **changed):
    """What the row's refusal function answers to its defaults with some changed."""
    row = _manifest()["carrier_devices"][device]
    values = {name: param["default"] for name, param in row["params"].items()}
    assert set(row["refusal"]["args"]) == set(values)
    values.update(changed)
    return _device_function(row["refusal"])(*(values[name] for name in row["refusal"]["args"]))


# device, what is changed from the row's defaults, what the message has to say.
ROW_REFUSALS = [
    ("inductor2", {"nr_r": 2.5}, "inductor2: nr_r=2.5 is not a whole number"),
    ("inductor2", {"w": 1.9}, "inductor2: w=1.9 um is below"),
    ("inductor2", {"s": 2}, "inductor2: s=2 um is below"),
    ("inductor2", {"d": 20}, "inductor2: d=20 um is below the minimum inner diameter"),
    ("inductor3", {"nr_r": 1}, "inductor3: nr_r=1 is not an even number"),
    ("inductor3", {"nr_r": 3}, "inductor3: nr_r=3 is not an even number"),
    ("inductor3", {"w": 30}, "inductor3: w=30 um is too wide"),
    ("inductor3", {"s": 2}, "inductor3: s=2 um is below"),
    ("inductor3", {"d": 20}, "inductor3: d=20 um is below the minimum inner diameter"),
    ("tfr", {"w": 21}, "tfr: w=21 um is outside"),
    ("tfr", {"l": 101}, "tfr: l=101 um is outside"),
]


@pytest.mark.parametrize("device", DEVICES)
def test_a_rows_defaults_are_not_refused(device):
    assert _refusal_of(device) is None


@pytest.mark.parametrize("device, changed, start", ROW_REFUSALS)
def test_a_row_passes_its_values_to_the_refusal_in_order(device, changed, start):
    assert _refusal_of(device, **changed).startswith(start)


@pytest.mark.parametrize("turns", [1, 1.0, "1"])
def test_the_inductor2_row_refuses_one_turn(turns):
    """The cell draws one turn, with its terminals on another metal than the
    row names (inductor2_one_turn in test_device_cells.py)."""
    named = {t["layer"] for t in _manifest()["carrier_devices"]["inductor2"]["terminals"].values()}
    assert named == {"TopMetal1"}
    assert {pin[0] for pin, _ in CELLS["inductor2_one_turn"]["terminals"].values()} \
        == {_layer_numbers()["TopMetal2"]}
    assert _refusal_of("inductor2", nr_r=turns) == (
        "inductor2: nr_r=1 cannot be placed on the carrier, so nothing is drawn. Use an nr_r of 2 or more. With one"
        " turn the cell puts its terminals on TopMetal2, and this version of the PDK supports them only on TopMetal1.")
