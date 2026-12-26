# ngspice models

Simulation models for the interposer device library, ported from the
IHP-Open-PDK (SG13G2 open PDK) and trimmed to the devices the interposer
carries. Each file keeps its upstream Apache-2.0 header. `resistors_mod.lib` and
`inductors_mod.lib` are written for this PDK.

## Contents

| File | Purpose |
|---|---|
| `models/capacitors_mod.lib` | `cap_cmim` MIM capacitor subckt (`PLUS MINUS`, params `w`, `l` in meters, `mm_ok`, `ic`) with the `cmim_core` capacitor model (area 1.5 fF/um^2 via `cap_carea`, perimeter 40 aF/um) and 55 mOhm series resistance |
| `models/capacitors_mod_mismatch.lib` | Mismatch variant (`agauss` on the area capacitance, enabled per instance with `mm_ok=1`) |
| `models/capacitors_stat.lib` | Statistical (Monte Carlo) parameter set |
| `models/resistors_mod.lib` | `tfr` thin film resistor subckt (`PLUS MINUS`, params `w`, `l` in meters): 25 Ohm per square on a width of `w` + 0.02 um. One nominal value, assumed, not confirmed; no corners, no temperature, no mismatch, and the contacts are not in it |
| `models/inductors_mod.lib` | `inductor2` (`la lb`, 3 turns) and `inductor3` (`la lb lc`, 2 turns, centre tap) subckts, params `w`, `s`, `d` in meters, `nr_r`, `back`, `cpl` in farad. Fitted to EM simulations of the drawn cells inside a ground frame; one nominal value, no corners, no mismatch. See Inductors below |
| `models/inductors_mod.json` | What the inductor models were checked for, by size and backside case |
| `inductor_line.py` | Writes the ngspice line of an inductor and says how near the model is for that size |
| `models/cornerCAP.lib` | Corner wrapper: sections `cap_typ`, `cap_bcs` (0.9x), `cap_wcs` (1.1x) plus `_mismatch`/`_stat` variants |

The RF variant (`cap_rfcmim`) is not part of the interposer device set and was
removed from the ports; everything else in them is byte-identical to upstream.

## Inductors

```bash
python3 inductor_line.py inductor2 --w 20 --s 2.1 --d 300
```

prints the line for the netlist and the accuracy for that size. The script takes um
and fF; the line has meters and farad. Without the script, write the line yourself:

```spice
.include /path/to/libs.tech/ngspice/models/inductors_mod.lib

X1 n_a n_b inductor2 w=20u s=2.1u d=300u nr_r=3 back=0
X2 n_a n_b n_tap inductor3 w=10u s=3.5u d=240u nr_r=2 back=2 cpl=99f
```

**Sizes.** `w` 6 to 20 um, `s` 2.1 to 5 um, `d` from the smallest the cell draws (for
`inductor3` at least 80 um) to 400 um, 3 turns for `inductor2` and 2 turns for
`inductor3`. The default size of the PCells and symbols (`w` 2 um) is outside. Always
give the three sizes: the subcircuit has defaults of its own. In the expression of another
parameter, as in `d={m*100u}`, do not use a testbench parameter called `w`, `s`, `d`, `nr_r`,
`back`, `cpl`, `m`, `rs1`, `rs2`, `rcut`, `dw`, `sig` or `rsb`: ngspice takes the value of the
coil instead, without a message.

**When ngspice stops.** It names what is wrong:

| Name in the message | Meaning |
|---|---|
| `coil_size_outside_the_checked_range` | `w`, `s`, `d` or `nr_r` is outside the sizes above; the script says which |
| `coil_back_is_0_1_or_2_and_2_needs_cpl` | `back` has another value, or `cpl` is missing or too large |
| `coil_takes_no_m_write_one_line_per_coil` | `m` is not 1. For coils in parallel, write one line for each |

A loop with `alterparam` and `reset` goes on with the last accepted size and prints its
values again. Put `set strict_errorhandling` at the start of the `.control` block, and
ngspice stops there too.

**Backside metal.** `back` is 0 without metal, 1 with the metal on ground, 2 with the
metal not connected.

- For 1, the accuracy holds for metal connected to the ground of the ports by two posts
  through the silicon, at the ends of the lower bar of the ground frame. The PDK has no
  device for such posts. With another connection the inductance can be up to about 2 %
  higher; this was calculated, not simulated.
- For 2, also give `cpl` in farad: the capacitance between the backside metal and the
  ground around the coil, without the capacitance between the coil and that metal, which
  is already in the model. The accuracy holds from 84.2 to 137.1 fF for `inductor2` and
  from 89 to 103.4 fF for `inductor3`, and only for a part of the sizes; the script says
  whether a coil is one of them.

**Accuracy.** Against EM simulations of coils that were not used to make the model, up to
1.42 GHz: resistance at 10 MHz within 2 % or 20 mOhm, inductance within 3 % or 15 pH,
whichever is larger, and Q within 5 %, but Q of `inductor2` is not claimed with the metal on
ground. L is Im(Z)/(2 pi f) and Q is Im(Z)/Re(Z), with Z
between `LA` and `LB`. Resistance above 10 MHz has no limit of its own.
Q of one half of `inductor3` is not claimed; it came out up to 9 %
too high. Not every quantity is claimed at every size and in every backside case: the head
of `inductors_mod.lib` has the full list, and the script prints it for one coil.

**What the simulations assume.** A ground frame around the coil, which the cell does not
draw: 100 um from the winding at three sides and 36 um from it at the side of the pins. The
inductance includes the return path through it. The metals, vias, oxide and passivation have
the SG13G2 values; the silicon has 0.025 S/m and is 287.29 um thick, where the stackups under
`../palace` and `../openems` have 250 um. IHP has not confirmed these values for the
interposer, and the models have not been compared with silicon.

## Usage

```spice
.lib /path/to/libs.tech/ngspice/models/cornerCAP.lib cap_typ

X1 n_plus n_minus cap_cmim w=6.99u l=6.99u m=1

.include /path/to/libs.tech/ngspice/models/resistors_mod.lib

X2 n_plus n_minus tfr w=5u l=20u
```

The devices are subcircuits: instantiate them with an `X` prefix, never as a plain
`C` or `R` element. Default plate size 6.99 um x 6.99 um gives about 74.4 fF at the
typical corner.

`intm4tm2_tests/test_cmim_model.py` (under `../klayout/`) measures the model
with ngspice against the analytic capacitance for every corner section, and
`test_device_values.py` the `tfr`. `test_inductor_model.py` compares the inductor
models with 30 EM simulations (`inductor_solves.json`).
