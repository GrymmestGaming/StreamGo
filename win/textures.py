"""Soft background textures for StreamGo profile looks.

Plain Python, no extra libraries. Each texture is a few simple rules that
make smooth flowing fields, the way nature grows grain, ripples or clouds.
There are no fine random dots, so the result looks like light and shade on
a surface, not like static.

Values are centred on zero: 0 is the plain colour, and about -1 to +1 is
the soft dark and light of the pattern. Keys match profile.TEXTURE_KEYS.
"""

import math
import random

COARSE_STEP = 4      # big pictures: work on a coarse grid, then blend up
SMALL_STEP = 2       # small tiles and previews

# How strong each texture looks, in steps of one colour channel (0-255).
GAINS = {
    "marble": 8.0,
    "dunes": 8.5,
    "ripples": 8.0,
    "silk": 9.0,
    "ink": 9.0,
    "grain": 9.0,
}

# Typical spread (standard deviation) of the smooth noise fields, used to
# bring a field to about -1..+1 inside the texture rules.
_FBM_4 = 0.136
_FBM_3 = 0.136
_INK_LEVEL = 0.348
_DUNE_SHADE = 0.0030

_GRAD = {}
_FIELD = {}


def _grad(seed):
    """A small shuffled table of directions for one noise seed."""
    if seed not in _GRAD:
        rnd = random.Random(seed * 7919 + 13)
        perm = list(range(256))
        rnd.shuffle(perm)
        angles = [rnd.uniform(0.0, 2.0 * math.pi) for _ in range(256)]
        _GRAD[seed] = (perm,
                       [math.cos(angle) for angle in angles],
                       [math.sin(angle) for angle in angles])
    return _GRAD[seed]


def _perlin(x, y, seed):
    """Smooth noise: gentle hills and valleys, no sharp steps."""
    perm, gx, gy = _grad(seed)
    xi = math.floor(x)
    yi = math.floor(y)
    xf = x - xi
    yf = y - yi
    ix = xi & 255
    iy = yi & 255
    ix1 = (xi + 1) & 255
    iy1 = (yi + 1) & 255
    u = xf * xf * xf * (xf * (xf * 6 - 15) + 10)
    v = yf * yf * yf * (yf * (yf * 6 - 15) + 10)
    h = perm[(perm[ix] + iy) & 255]
    n00 = gx[h] * xf + gy[h] * yf
    h = perm[(perm[ix1] + iy) & 255]
    n10 = gx[h] * (xf - 1) + gy[h] * yf
    h = perm[(perm[ix] + iy1) & 255]
    n01 = gx[h] * xf + gy[h] * (yf - 1)
    h = perm[(perm[ix1] + iy1) & 255]
    n11 = gx[h] * (xf - 1) + gy[h] * (yf - 1)
    a = n00 + u * (n10 - n00)
    b = n01 + u * (n11 - n01)
    return a + v * (b - a)


def _fbm(x, y, seed, base, octaves=4, gain=0.5, lac=2.0):
    """Layers of smooth noise at growing sizes: the base of every texture."""
    total = 0.0
    amp = 1.0
    freq = base
    spread = 0.0
    for step in range(octaves):
        total += amp * _perlin(x * freq, y * freq, seed + step * 17)
        spread += amp
        amp *= gain
        freq *= lac
    return total / spread


def _clamp(value, low=0.0, high=1.0):
    if value < low:
        return low
    if value > high:
        return high
    return value


def _dune_height(x, y):
    return (_fbm(x, y, 505, 0.0042, 3)
            + 0.16 * _fbm(x, y, 545, 0.016, 2))


def _fold_light(x, y):
    w = _fbm(x, y, 404, 0.0045, 4)
    w2 = _fbm(x, y, 433, 0.011, 2)
    u = x * 0.0030 + y * 0.0052 + 1.55 * w + 0.22 * w2
    fold = math.sin(u * 2.0 * math.pi)
    crest = math.sin(2.0 * u * 2.0 * math.pi + 0.9) * 0.22
    return math.tanh((fold + crest) * 1.5)


def _marble(x, y):
    w1 = _fbm(x, y, 101, 0.0045, 4)
    w2 = _fbm(x, y, 131, 0.011, 3)
    cloud = math.tanh(w1 * 1.3 / _FBM_4)
    u = x * 0.0048 + y * 0.0036 + 3.8 * w1 + 0.9 * w2
    c = math.cos(u * 2.0 * math.pi)
    vein = math.exp(-(c * c) * 9.0) * (0.45 + 0.55 * math.tanh(w2 * 3.0))
    u2 = x * 0.0072 - y * 0.0050 + 4.5 * w2 - 1.2 * w1
    c2 = math.cos(u2 * 2.0 * math.pi)
    vein2 = math.exp(-(c2 * c2) * 22.0)
    return 0.85 * cloud + 1.15 * vein - 0.75 * vein2


def _dunes(x, y):
    span = 2.0
    gx = (_dune_height(x + span, y) - _dune_height(x - span, y)) / (2 * span)
    gy = (_dune_height(x, y + span) - _dune_height(x, y - span)) / (2 * span)
    shade = -(gx * 0.72 + gy * 0.69)
    return math.tanh(shade * 0.95 / _DUNE_SHADE)


def _ripples(x, y):
    dx = x - 40.0
    dy = y - 290.0
    r = math.sqrt(dx * dx + dy * dy * 1.25)
    w = _fbm(x, y, 202, 0.0045, 4)
    w2 = _fbm(x, y, 233, 0.012, 3)
    phase = r * 0.036 + 5.8 * w + 0.8 * w2
    env = _clamp(_fbm(x, y, 271, 0.0038, 2) * 4.0 + 0.2)
    env *= env
    rings = math.sin(phase * 2.0 * math.pi)
    calm = 0.35 * math.tanh(w * 1.2 / _FBM_4) * (1.0 - env)
    return math.tanh(rings * 1.6) * (0.25 + 0.75 * env) + calm


def _silk(x, y):
    span = 2.0
    lit = _fold_light(x, y)
    slope = (_fold_light(x, y + span) - _fold_light(x, y - span)) / (2 * span)
    return lit * 0.75 + 0.35 * slope


def _ink(x, y):
    big = _fbm(x, y, 601, 0.0055, 4)
    mid = _fbm(x, y, 643, 0.016, 3)
    level = big * 2.6 + mid * 0.55
    billow = math.tanh(level * 1.25 / _INK_LEVEL)
    fine = _fbm(x, y, 677, 0.05, 2)
    return billow + 0.10 * fine


def _grain(x, y):
    dx = x + 230.0
    dy = (y - 40.0) * 0.72
    r = math.sqrt(dx * dx + dy * dy)
    w = _fbm(x, y, 305, 0.0045, 4)
    w2 = _fbm(x, y, 341, 0.02, 2)
    d = r + 95.0 * w + 4.5 * w2
    rings = math.sin(d * 0.20 + 0.7 * math.sin(d * 0.045))
    strength = 0.62 + 0.38 * math.tanh(_fbm(x, y, 377, 0.004, 2) * 4.0)
    return math.tanh(rings * 1.8) * strength


_RULES = {
    "marble": _marble,
    "dunes": _dunes,
    "ripples": _ripples,
    "silk": _silk,
    "ink": _ink,
    "grain": _grain,
}


def field(key, width, height):
    """The texture on a coarse grid, centred on zero, spread about 1.

    The grid covers pixel positions 0..width-1 and 0..height-1 at a fixed
    step. `rows_for` blends between its points, so the picture is smooth
    and every size keeps the same scale.
    """
    cache_key = (key, width, height)
    found = _FIELD.get(cache_key)
    if found is not None:
        return found
    rule = _RULES[key]
    step = SMALL_STEP if max(width, height) <= 180 else COARSE_STEP
    gw = (width - 1) // step + 2
    gh = (height - 1) // step + 2
    grid = []
    total = 0.0
    for gy in range(gh):
        y = gy * step
        row = [rule(gx * step, y) for gx in range(gw)]
        grid.append(row)
        total += sum(row)
    count = gw * gh
    mean = total / count
    spread = 0.0
    for row in grid:
        for value in row:
            spread += (value - mean) ** 2
    std = math.sqrt(spread / count) or 1.0
    for row in grid:
        for i, value in enumerate(row):
            row[i] = (value - mean) / std
    if len(_FIELD) >= 24:
        _FIELD.pop(next(iter(_FIELD)))
    _FIELD[cache_key] = (step, gw, gh, grid)
    return _FIELD[cache_key]


def rows_for(key, colour, width, height, darken=0.0):
    """PhotoImage.put rows: the texture tinted onto colour (#rrggbb)."""
    step, gw, gh, grid = field(key, width, height)
    keep = 1.0 - darken
    gain = GAINS[key] * keep
    text = colour.lstrip("#")
    base_r = int(text[0:2], 16) * keep
    base_g = int(text[2:4], 16) * keep
    base_b = int(text[4:6], 16) * keep
    columns = []
    for x in range(width):
        spot = x / step
        i0 = int(spot)
        if i0 >= gw - 1:
            i0 = gw - 2
            part = 1.0
        else:
            part = spot - i0
        columns.append((i0, part))
    rows = []
    for y in range(height):
        spot = y / step
        j0 = int(spot)
        if j0 >= gh - 1:
            j0 = gh - 2
            down = 1.0
        else:
            down = spot - j0
        near = grid[j0]
        far = grid[j0 + 1]
        parts = []
        for i0, part in columns:
            a = near[i0]
            b = near[i0 + 1]
            c = far[i0]
            d = far[i0 + 1]
            left = a + (b - a) * part
            right = c + (d - c) * part
            value = (left + (right - left) * down) * gain
            r = int(base_r + value + 0.5)
            g = int(base_g + value + 0.5)
            bl = int(base_b + value + 0.5)
            if r < 0:
                r = 0
            elif r > 255:
                r = 255
            if g < 0:
                g = 0
            elif g > 255:
                g = 255
            if bl < 0:
                bl = 0
            elif bl > 255:
                bl = 255
            parts.append("#%02x%02x%02x" % (r, g, bl))
        rows.append("{" + " ".join(parts) + "}")
    return rows
