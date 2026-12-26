# xschem symbols

Schematic symbols for the interposer device library. `cap_cmim` is ported from
the IHP-Open-PDK (SG13G2 open PDK) and keeps its upstream Apache-2.0 header; the
others are drawn for this PDK. The upstream `drc` attribute of `cap_cmim` is left out: it calls a Tcl
procedure this PDK does not have. The size is checked by `cmim_refusal`
(`../klayout/python/intm4tm2_pycell_lib/ihp/cmim_limits.py`) and by the DRC.

## Contents

| Symbol | Device |
|---|---|
| `intm4tm2_pr/cap_cmim.sym` | MIM capacitor. Netlists as an `X`-prefixed subckt instance: `X<name> <plus> <minus> cap_cmim w=<w> l=<l> m=<m>` (LVS form uses a `C` prefix). Template defaults `w=l=7.0e-6`, `m=1`. Displays the computed capacitance `m*(w*l*1.5e-3 + 2*(w+l)*40e-12)`, which is assumed, not confirmed, and says so. |
| `intm4tm2_pr/inductor2.sym` | Spiral inductor, pins `LA`, `LB`. Netlists as `X<name> <LA> <LB> inductor2 w=<w> s=<s> d=<d> nr_r=<nr_r>`. Template defaults `w=2.0e-6`, `s=2.1e-6`, `d=25.84e-6`, `nr_r=2`. |
| `intm4tm2_pr/inductor3.sym` | Spiral inductor with a centre tap, pins `LA`, `LB`, `LC`. Netlists like `inductor2`, with the tap as third net; the same defaults. |
| `intm4tm2_pr/tfr.sym` | Thin film resistor, pins `PLUS`, `MINUS`. Netlists as `X<name> <PLUS> <MINUS> tfr w=<w> l=<l>`. Template defaults `w=2.5e-6`, `l=3.5e-6`. |

Lengths are in metres and `nr_r` is a count. The model of `tfr` is
`../ngspice/models/resistors_mod.lib`. This PDK has no simulation model for
`inductor2` and `inductor3` yet, so ngspice stops at their lines unless the
testbench brings a subcircuit of that name. The inductor symbols have no
substrate pin: the interposer has no substrate terminal.

## Usage

Add the library to `XSCHEM_LIBRARY_PATH` (or reference the symbol by path)
and include the simulation model in the testbench:

```spice
.lib /path/to/libs.tech/ngspice/models/cornerCAP.lib cap_typ
```

Pin order is part of the contract: `c0` = PLUS (top plate, TopMetal1 side)
first, `c1` = MINUS (bottom plate, Metal5) second. The KiCad counterpart is
specified in `../kicad/symbols/README.md`.

`intm4tm2_tests/test_cmim_symbol.py` (under `../klayout/`) pins the symbol
attributes of `cap_cmim` statically and, when xschem is installed, netlists a
minimal schematic headlessly and checks the emitted instance line.
`test_device_symbols.py` does the same for the other three.
