# Interposer LVS Testing

Unit tests for the interposer LVS deck, following the IHP-SG13G2 `lvs/testing/`
convention: small connectivity fixtures under `testcases/unit/` exercised through
the interposer LVS deck (`tech/lvs/intm4tm2.lvs`), so the deck is checked by the
same runner path as sign-off.

These fixtures cover the connectivity: labeled nets, opens and shorts, and the
optional netlist match. The regression checks the deck's textual verdict for each.
The devices are covered by `test_cmim_lvs.py` and `test_passive_lvs.py` in
`intm4tm2_tests/`.

## Layout

```text
testing/
├── run_regression.py                        # runner: runs each fixture, compares vs GOLDEN
└── testcases/
    └── unit/
        ├── lvs_clean.gds                     # VDD net + isolated FLOATPAD net (clean + match)
        ├── lvs_open.gds                      # VDD label split across disconnected nets (OPEN)
        ├── lvs_short.gds                     # VDD/SIG labels bridged on one net (SHORT)
        ├── lvs_pad_cell.gds                  # pads and label in a placed cell, joined by a wire (clean + match)
        ├── lvs_pad_cell_open.gds             # the same, the wire misses one pad (OPEN)
        ├── lvs_pad_cell_short.gds            # a wire labeled SIG on a pad cell labeled VDD (SHORT)
        ├── lvs_pad_cell_reference.cir        # reference netlist for the pad-cell fixture
        ├── lvs_clean_reference.cir           # reference netlist for the clean fixture
        └── gen_lvs_connectivity_testcase.py  # regenerates the .gds/.cir
```

Each fixture is a self-contained top cell built from TopMetal2 pads joined through
TopVia2 / TopMetal1, with net labels on `134/25`. The expected ("golden") verdict
per fixture (open / short / clean+match) is declared in `run_regression.py:GOLDEN`.
Each fixture runs with the deck variable `run_mode` at `flat` and at `deep`; the deck runs flat for both, so
the verdict has to be the same.

## Usage

```bash
# Run the regression (two klayout -b invocations per fixture):
python run_regression.py                 # all fixtures
python run_regression.py --case open     # a single fixture

# Regenerate the fixtures after changing their geometry:
python testcases/unit/gen_lvs_connectivity_testcase.py
```

The fixture `.gds` files are committed (a `.gitignore` exception re-includes
`testcases/**/*.gds` despite the global `*.gds` ignore). Regenerate and re-commit
them whenever you change `gen_lvs_connectivity_testcase.py`.

## Adding a fixture

1. Add a generator (or extend `gen_lvs_connectivity_testcase.py`) that writes a
   `<name>.gds` top cell exercising the connectivity case.
2. Generate the GDS and commit it.
3. Add a `GOLDEN['<name>']` entry (gds + expected open/short/match) in
   `run_regression.py`.
