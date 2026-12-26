"""Low-frequency inductance and DC resistance of the inductor2 and inductor3
spiral inductors between LA and LB, and the DC resistance of the three legs of
an inductor3, calculated from the drawn geometry.

The coil is one path of straight conductors along the middle of the drawn
tracks: the leads, the octagonal turns, the crossings and the via arrays. The
inductance is the sum of the partial inductances of all pairs, each conductor
with a uniform current over its width (Neumann's integral; for the self terms
the known expression for a rectangular bar). There is no factor taken from a
simulation. It holds at low frequency, with no metal on the backside or near
the coil; eddy currents and capacitance are not in it. The resistance takes the
sheet and via resistances of SG13G2, assumed, not confirmed for IntM4TM2.

This module uses the standard library only and imports nothing from its
package, so it can be loaded by its file path. Lengths are in um.
"""

import math

GRID_UM = 0.005
_EPSILON = 0.001
_STAGGER = 0.01  # each turn is drawn this much further out than w + s
# y of the lower edge of the outer turn, and of the end of the leads.
_OUTER_EDGE = 30
_LEAD_START = -1.0

# Middle and thickness of the two metals, from the EM stackups of this PDK.
Z_TM1, T_TM1 = 4.0103, 2.0
Z_TM2, T_TM2 = 9.3103, 3.0
# Ohm per square, and Ohm per 0.9 x 0.9 um TopVia2 cut.
SHEET = {'TM1': 0.018, 'TM2': 0.011}
VIA_CUT = 1.1

_MU0_4PI = 1e-13  # H/um

_GAUSS3 = ((-math.sqrt(0.6), 5 / 9), (0.0, 8 / 9), (math.sqrt(0.6), 5 / 9))
_GAUSS6 = tuple((sign * x, w) for x, w in ((0.2386191860831969, 0.46791393457269104),
                                           (0.6612093864662645, 0.3607615730481386),
                                           (0.932469514203152, 0.17132449237917036)) for sign in (-1, 1))


def _grid(um):
    return math.floor(um / GRID_UM + _EPSILON) * GRID_UM


def _half(w, s, d, turns, centre_tap):
    """A function of the side: the conductors from LA (-1) or from LB (+1) to
    the middle of the outer turn, as (layer, start, end)."""
    var = 1 + math.sqrt(2)
    x_cross = _grid(w / math.sqrt(2) + s / 2)
    x_via = x_cross + _grid(s * 0.4143) + 2 * _STAGGER
    pitch = w + s

    def ring(i):
        """Half width of the flat, half distance between flats, and the y of
        the bottom track, all at the middle of the track of turn i."""
        di = d + 2 * i * (pitch + _STAGGER)
        flat = (di + w) / (2 * var)
        bottom = _OUTER_EDGE + (turns - 1 - i) * pitch + w / 2
        return flat, (di + w) / 2, bottom

    if turns <= 2:
        x_lead = w + s if centre_tap else (w + s) / 2
    else:
        x_lead = x_via + s + w + w / 2
    lead_metal = 'TM2' if turns == 1 else 'TM1'

    def path(side):
        """side -1 starts at LA on the left, +1 at LB on the right."""
        parts = []
        at = [side * x_lead, _LEAD_START, lead_metal]

        def go(x, y):
            if (x, y) != (at[0], at[1]):
                parts.append((at[2], (at[0], at[1]), (x, y)))
            at[0], at[1] = x, y

        def change(metal):
            if at[2] != metal:
                parts.append(('via', (at[0], at[1], at[2]), (at[0], at[1], metal)))
                at[2] = metal

        here = side
        go(side * x_lead, ring(0)[2])
        change('TM2')
        for i in range(turns):
            flat, half, bottom = ring(i)
            top = bottom + 2 * half
            upward = i % 2 == 0
            first, last = (bottom, top) if upward else (top, bottom)
            turn = 1 if upward else -1
            go(here * flat, first)
            go(here * half, first + turn * (half - flat))
            go(here * half, last - turn * (half - flat))
            go(here * flat, last)
            if i == turns - 1:
                go(0.0, last)
                break
            # Over to the other side and one turn out. The strand that leaves
            # the left side stays on TopMetal2; its partner, from the right
            # side, dives to TopMetal1.
            y_next = ring(i + 1)[2] + (2 * ring(i + 1)[1] if upward else 0)
            dives = here == (1 if upward else -1)
            # The same at the bottom.
            if not upward:
                dives = here == 1
            reach = abs(y_next - last) / 2
            if dives:
                go(here * (x_via + w / 2), last)
                change('TM1')
            go(here * reach, last)
            go(-here * reach, y_next)
            if dives:
                go(-here * (x_via + w / 2), y_next)
                change('TM2')
            here = -here
        return parts

    return path


def _path_halves(cell, w, s, d, turns):
    """The path from LA to the middle of the outer turn and from there to LB,
    each as a list of (layer, (x, y, z), (x, y, z))."""
    path = _half(w, s, d, turns, cell == 'inductor3')
    z = {'TM1': Z_TM1, 'TM2': Z_TM2}

    def solid(part, backwards):
        layer, a, b = part
        if layer == 'via':
            a, b = (a[0], a[1], z[a[2]]), (b[0], b[1], z[b[2]])
        else:
            a, b = (a[0], a[1], z[layer]), (b[0], b[1], z[layer])
        return (layer, b, a) if backwards else (layer, a, b)

    there = [solid(part, False) for part in path(-1)]
    back = [solid(part, True) for part in reversed(path(1))]
    return there, back


def conductors(cell, w, s, d, turns):
    """The path from LA to LB as (layer, (x, y, z), (x, y, z))."""
    there, back = _path_halves(cell, w, s, d, turns)
    return there + back


def _cuts(w):
    """TopVia2 cuts in one row of an array."""
    return int((w + 0.02) / 1.96 + _EPSILON)


def _bar(length, a, b):
    """Partial self inductance of a bar of cross section a x b, times 1/(mu0/4pi)."""
    r = (a + b) / length
    return 2 * length * (math.log(2 / r) + 0.5 + 0.2235 * r)


def _unit(a, b):
    length = math.dist(a, b)
    return length, tuple((q - p) / length for p, q in zip(a, b))


def _potential(p, a, u, length):
    """Integral of 1/r from the point p along the line from a."""
    v = [p[i] - a[i] for i in range(3)]
    along = sum(v[i] * u[i] for i in range(3))
    off2 = max(sum(x * x for x in v) - along * along, 0.0)
    if off2 < 1e-12:
        # On the line, outside the conductor.
        near, far = sorted((abs(along), abs(length - along)))
        return math.log(far / near) if near > 0 else 0.0
    off = math.sqrt(off2)
    return math.asinh((length - along) / off) + math.asinh(along / off)


def _parallel(lo1, hi1, lo2, hi2, off):
    """Neumann's integral of two parallel lines `off` apart, by their ends
    along the common direction."""
    def f(x):
        if off < 1e-9:
            return abs(x) * math.log(abs(x)) - abs(x) if abs(x) > 1e-12 else 0.0
        return x * math.asinh(x / off) - math.hypot(x, off)
    return f(hi2 - lo1) - f(hi2 - hi1) - f(lo2 - lo1) + f(lo2 - hi1)


def _mutual(one, two, w):
    layer1, a1, b1, l1, u1 = one
    layer2, a2, b2, l2, u2 = two
    cos = sum(p * q for p, q in zip(u1, u2))
    if abs(cos) < 1e-9:
        return 0.0
    if abs(cos) > 1 - 1e-9:
        lo2 = sum((a2[i] - a1[i]) * u1[i] for i in range(3))
        hi2 = sum((b2[i] - a1[i]) * u1[i] for i in range(3))
        sign = 1 if hi2 > lo2 else -1
        lo2, hi2 = min(lo2, hi2), max(lo2, hi2)
        rest = [a2[i] - a1[i] - u1[i] * sum((a2[k] - a1[k]) * u1[k] for k in range(3)) for i in range(3)]
        if layer1 == 'via':
            return sign * _parallel(0.0, l1, lo2, hi2, math.hypot(*rest))
        # Uniform current over both widths: the distance between two points of
        # the two tracks has a triangular distribution of half width w.
        side = math.hypot(rest[0], rest[1])
        total = 0.0
        for x, weight in _GAUSS3:
            u = (x + 1) / 2 * w
            for off in (side + u, side - u):
                total += weight / 2 * (1 - u / w) * _parallel(0.0, l1, lo2, hi2, math.hypot(off, rest[2]))
        return sign * total
    total = 0.0
    for x, weight in _GAUSS6:
        t = (x + 1) / 2 * l1
        total += weight / 2 * _potential([a1[i] + t * u1[i] for i in range(3)], a2, u2, l2)
    return cos * l1 * total


def _bend(alpha=0.25, steps=2000):
    """What one bend of alpha * 180 degrees adds to the squares counted along
    the middle of the track: exact for a sheet (conformal map)."""
    k = 0.0
    for i in range(steps):
        # u = x^4 takes the root out of the integrand at 0.
        x = (i + 0.5) / steps
        u = x ** 4
        k += 2 * (1 - u ** alpha) / (1 - u * u) * 4 * x ** 3 / steps
    return 2 * (k / math.pi - math.tan(alpha * math.pi / 2) / 2)


def inductance(cell, w_um, s_um, d_um, nr_r):
    """Low-frequency inductance between LA and LB in H, no metal on the backside."""
    w, s, d, turns = float(w_um), float(s_um), float(d_um), int(float(nr_r))
    parts = []
    for layer, a, b in conductors(cell, w, s, d, turns):
        length, u = _unit(a, b)
        parts.append((layer, a, b, length, u))
    side = _cuts(w) * 1.96 - 1.06
    section = {'TM1': (w, T_TM1), 'TM2': (w, T_TM2), 'via': (side, side)}
    total = 0.0
    for i, one in enumerate(parts):
        total += _bar(one[3], *section[one[0]])
        for two in parts[i + 1:]:
            total += 2 * _mutual(one, two, w)
    return total * _MU0_4PI


def _path_resistance(path, w):
    """DC resistance in Ohm of a list of conductors, one after the other."""
    bend = _bend()
    total = 0.0
    for i, (layer, a, b) in enumerate(path):
        if layer == 'via':
            total += VIA_CUT / _cuts(w) ** 2
            continue
        total += SHEET[layer] * math.dist(a, b) / w
        if i and path[i - 1][0] == layer:
            u, v = _unit(path[i - 1][1], path[i - 1][2])[1], _unit(a, b)[1]
            cos = sum(p * q for p, q in zip(u, v))
            if abs(cos - math.sqrt(0.5)) < 0.05:
                total += SHEET[layer] * bend
    return total


def resistance(cell, w_um, s_um, d_um, nr_r):
    """DC resistance between LA and LB in Ohm."""
    w, s, d, turns = float(w_um), float(s_um), float(d_um), int(float(nr_r))
    return _path_resistance(conductors(cell, w, s, d, turns), w)


# A row of the technology package names a function that takes the row's
# parameters only, so each cell has its own.
def inductor2_inductance(w_um, s_um, d_um, nr_r):
    return inductance('inductor2', w_um, s_um, d_um, nr_r)


def inductor2_resistance(w_um, s_um, d_um, nr_r):
    return resistance('inductor2', w_um, s_um, d_um, nr_r)


def inductor3_inductance(w_um, s_um, d_um, nr_r):
    """Between LA and LB, with nothing connected to LC."""
    return inductance('inductor3', w_um, s_um, d_um, nr_r)


def inductor3_resistance(w_um, s_um, d_um, nr_r):
    """Between LA and LB, with nothing connected to LC."""
    return resistance('inductor3', w_um, s_um, d_um, nr_r)


# The three legs of inductor3, from each terminal to the point in the middle of
# the outer turn where the centre tap meets it: a current that enters at LC
# splits there, and no value between two terminals gives its voltage drop.
def _half_resistance(side, w_um, s_um, d_um, nr_r):
    w, s, d, turns = float(w_um), float(s_um), float(d_um), int(float(nr_r))
    return _path_resistance(_path_halves('inductor3', w, s, d, turns)[side], w)


def inductor3_resistance_la(w_um, s_um, d_um, nr_r):
    return _half_resistance(0, w_um, s_um, d_um, nr_r)


def inductor3_resistance_lb(w_um, s_um, d_um, nr_r):
    return _half_resistance(1, w_um, s_um, d_um, nr_r)


def inductor3_resistance_lc(w_um, s_um, d_um, nr_r):
    """The lead of the tap, on TopMetal2: straight, and the same for every s, d
    and nr_r."""
    w = float(w_um)
    return SHEET['TM2'] * (_OUTER_EDGE + w / 2 - _LEAD_START) / w
