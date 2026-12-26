#!/usr/bin/env python3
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
"""Write the ngspice line of an inductor2 or inductor3 and say how far the
model was checked for that size.

    inductor_line.py inductor2 --w 20 --s 2.1 --d 300
    inductor_line.py inductor3 --w 10 --s 3.5 --d 240 --back not_connected --cpl 99

w, s and d are in um, cpl in fF; the netlist line has them in metres and farad.
Returns 0 with a line, 2 when the size or the backside case is refused. Needs
the standard library only.
"""

import argparse
import importlib.util
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLAIMS = HERE / 'models/inductors_mod.json'
LIMITS = HERE.parent / 'klayout/python/intm4tm2_pycell_lib/ihp/inductor_limits.py'
BACK = {'none': 0, 'grounded': 1, 'not_connected': 2}  # the parameter back of the model


def _limits():
    spec = importlib.util.spec_from_file_location('inductor_limits', LIMITS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def refusal(claims, cell, w, s, d, turns, back, cpl):
    """None when the model takes this coil, otherwise the message."""
    if not all(map(math.isfinite, (w, s, d, cpl))):
        return f'{cell}: w, s, d and cpl must be plain numbers.'
    if max(w, s, d) > 1e6 or max(w, s, d) < 0.01:
        return f'{cell}: give w, s and d in um, for example --w 20 for a track of 20 um.'
    message = _limits().inductor_model_refusal(cell, w, s, d, turns)
    if message:
        return message
    if back == 'not_connected' and not cpl > 0:
        low, high = claims['not_connected'][cell]['cpl_fF']
        return (f'{cell}: with the backside metal not connected the model needs --cpl, the capacitance between that'
                f' metal and the ground around the coil, in fF. The model was checked from {low:g} to {high:g} fF.')
    if back == 'not_connected' and cpl > 9999:
        return f'{cell}: cpl={cpl:g} fF is too large for the model, which takes up to 9999 fF. Give --cpl in fF.'
    if back != 'not_connected' and cpl:
        return f'{cell}: --cpl is only for backside metal that is not connected. Leave it out, or use --back not_connected.'
    return None


def line(cell, w, s, d, turns, back, cpl):
    nets = 'LA LB LC' if cell == 'inductor3' else 'LA LB'
    text = f'X1 {nets} {cell} w={w:.10g}u s={s:.10g}u d={d:.10g}u nr_r={turns} back={BACK[back]}'
    return text + (f' cpl={cpl:.10g}f' if cpl else '')


def checked(claims, cell, w, s, d, back, cpl):
    """What the check of the model says for this size: the names of the
    quantities with a limit, of those without one, and the parameters outside
    the sizes solved with the metal not connected."""
    size = {'w': w, 's': s, 'd': d, 'cpl_fF': cpl}
    outside = []
    if back == 'not_connected':
        outside = [name for name, (low, high) in claims['not_connected'][cell].items() if not low <= size[name] <= high]

    def holds(quantity):
        cut = quantity['cut']
        if outside or not quantity['claimed'] or not cut:
            return quantity['claimed'] and not outside
        value = size[cut['variable']]
        return value >= cut['um'] if cut['side'] == 'at least' else value <= cut['um']

    quantities = claims['claims'][cell][back]
    claimed = [name for name in quantities if holds(quantities[name])]
    return claimed, [name for name in quantities if name not in claimed], outside


def report(claims, cell, w, s, d, back, cpl):
    """The result of checked() in words, as --json prints it."""
    claimed, not_claimed, outside = checked(claims, cell, w, s, d, back, cpl)
    quantities = claims['claims'][cell][back]
    notes = [claims['connection'][back]] if back in claims['connection'] else []
    for name in outside:
        low, high = claims['not_connected'][cell][name]
        label, unit = ('cpl', 'fF') if name == 'cpl_fF' else (name, 'um')
        notes.insert(0, f'{label} is outside the coils solved with the metal not connected: {low:g} to {high:g} {unit}.')
    for name, value in (('w', w), ('d', d)):
        low, high = claims['coils_not_in_the_fit'][cell][name]
        if not outside and not low <= value <= high:
            notes.append(f'The coils solved to check the model, and not used to make it, have {name} from {low:g} to'
                         f' {high:g} um. This one is outside: its size was checked on coils of the fit only.')
    return {
        'claimed': [f"{claims['names'][name]} {quantities[name]['limit']}" for name in claimed],
        'not_claimed': list(dict.fromkeys(claims['not_claimed'][name] for name in not_claimed)),
        'checked_up_to_ghz': claims['checked_up_to_ghz'],
        'notes': notes,
        'reference': claims['reference'],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('cell', choices=['inductor2', 'inductor3'])
    parser.add_argument('--w', type=float, required=True, help='track width, um')
    parser.add_argument('--s', type=float, required=True, help='track space, um')
    parser.add_argument('--d', type=float, required=True, help='inner diameter, um')
    parser.add_argument('--turns', type=int, help='nr_r; without it, the turns the model holds for')
    parser.add_argument('--back', choices=list(BACK), default='none', help='the metal on the backside')
    parser.add_argument('--cpl', type=float, default=0.0, help='capacitance between that metal and the ground around the coil, fF')
    parser.add_argument('--json', action='store_true', help='one JSON object instead of text')
    args = parser.parse_args(argv)
    claims = json.loads(CLAIMS.read_text(encoding='utf-8'))
    turns = claims['sizes'][args.cell]['nr_r'] if args.turns is None else args.turns

    message = refusal(claims, args.cell, args.w, args.s, args.d, turns, args.back, args.cpl)
    if message:
        if args.json:
            print(json.dumps({'refused': message}))
        else:
            print(message, file=sys.stderr)
        return 2

    text = line(args.cell, args.w, args.s, args.d, turns, args.back, args.cpl)
    said = report(claims, args.cell, args.w, args.s, args.d, args.back, args.cpl)
    if args.json:
        print(json.dumps({'line': text, **said}))
        return 0
    print(text)
    print(f"\nChecked up to {said['checked_up_to_ghz']:g} GHz, {claims['cases'][args.back]}."
          ' The model differs from the EM solves by no more than:')
    print('\n'.join('  ' + entry for entry in said['claimed'] or ['nothing is claimed for this size']))
    if said['not_claimed']:
        print(f"Not claimed: {', '.join(said['not_claimed'])}.")
    print('\n'.join([*said['notes'], said['reference']]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
