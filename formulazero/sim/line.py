"""The racing line: where a car on its own sits across the track (out-in-out through corners).

Found once per track as a minimum-curvature path between the track edges: sample the centreline
every STEP metres, let each point slide along its normal, and repeatedly pull it towards the point
its neighbours would make it for a smooth curve, clamped inside the edges. The result is stored
as a lateral offset in track half-widths (+ = right, as the renderer uses) for every metre.

Only the drawn position uses it: the sim's lap-distance model already assumes cars take a good
line. Cars leave it to overtake, defend or avoid trouble, and drift back onto it after.
"""
from __future__ import annotations

import math

from .track import Track

STEPS = (120, 60, 30, 15)   # metres between line points, coarse to fine
ITERS = 300
APEX_EASE_M = 90.0  # a turn is laid out from at least this far before its apex (turn-in) to as far after
LIMIT = 0.72       # stay this far across (in half-widths) so the car body stays off the kerbs



def half_width_m(track: Track) -> float:
    """Half-width the line is laid out in: the drawn track's, which is wider than the real one."""
    r = track.render or {}
    if "px_per_m" in r:
        return r.get("track_width_px", 14) / 2 / r["px_per_m"]
    return track.geometry.get("width_m", 14) / 2 if hasattr(track, "geometry") else 7.0


def racing_line(track: Track) -> list[float]:
    from ..cache import cached
    return cached("line", (track.id, track.digest, track.n), lambda: _solve(track),
                  (__name__, "formulazero.sim.track"))


def _solve(track: Track) -> list[float]:
    """Coarse to fine: a coarse grid settles the overall shape fast, finer ones add the detail."""
    n = track.n
    hw = half_width_m(track)
    lim = LIMIT * hw
    prev: list[float] | None = None
    for step in STEPS:
        m = max(8, n // step)
        idx = [int(j * n / m) for j in range(m)]
        cx = [track.xs[i] for i in idx]
        cy = [track.ys[i] for i in idx]
        nx = [-math.sin(track.heading[i]) for i in idx]
        ny = [math.cos(track.heading[i]) for i in idx]
        w = [0.0] * m if prev is None else [_sample(prev, j / m) for j in range(m)]
        for _ in range(ITERS):
            for j in range(m):
                a, b, c, d = (j - 2) % m, (j - 1) % m, (j + 1) % m, (j + 2) % m
                # where P_j sits for no change in curvature: (4(Pb + Pc) - (Pa + Pd)) / 6
                tx = (4 * (cx[b] + nx[b] * w[b] + cx[c] + nx[c] * w[c])
                      - (cx[a] + nx[a] * w[a] + cx[d] + nx[d] * w[d])) / 6
                ty = (4 * (cy[b] + ny[b] * w[b] + cy[c] + ny[c] * w[c])
                      - (cy[a] + ny[a] * w[a] + cy[d] + ny[d] * w[d])) / 6
                target = (tx - cx[j]) * nx[j] + (ty - cy[j]) * ny[j]
                w[j] = max(-lim, min(lim, w[j] + 0.6 * (target - w[j])))
        prev = w
    line = _clip_apexes(track, [_sample(prev, i / n) / hw for i in range(n)])
    for _ in range(2):          # round off the corners of the piecewise-linear fit: the drawn
        line = _smooth(line, 8)  # heading follows the line's slope, so it must change smoothly
    return line


def _clip_apexes(track: Track, line: list[float]) -> list[float]:
    """Min-curvature alone keeps to the middle through a run of short alternating street
    corners (90-degree blocks), which reads as cars driving round the corner. Lay each turn out
    as a driver would: wide on the approach, a long smooth arc to the inside at the apex, and
    unwind to the outside on exit. Turns close together share the road and blend (a chicane
    ends up nearer the middle); away from turns the min-curvature line stands."""
    n = track.n
    step = track.length / n
    num, den = [0.0] * n, [0.0] * n
    for _name, a, b, apex in track.corners():
        turn = sum((track.heading[(i + 1) % n] - track.heading[i % n] + math.pi) % (2 * math.pi) - math.pi
                   for i in range(a, b))
        side = 1.0 if turn > 0 else -1.0            # + heading turns right: inside is + lateral
        half = max(APEX_EASE_M, (b - a) * step) / step       # apex to turn-in point
        reach = int(half * 2)
        for d in range(-reach, reach + 1):
            i = (apex + d) % n
            u = abs(d) / half
            want = side * LIMIT * math.cos(math.pi * min(u, 1.0))   # inside at the apex, outside at turn-in/exit
            w = 1.0 if u <= 1.0 else 0.5 * (1 + math.cos(math.pi * (u - 1.0)))
            num[i] += w * want
            den[i] += w
    out = []
    for i in range(n):
        w0 = max(0.0, 1.0 - den[i])                 # the min-curvature line fills in between turns
        out.append((num[i] + w0 * line[i]) / (den[i] + w0) if den[i] + w0 > 0 else line[i])
    return [max(-LIMIT, min(LIMIT, v)) for v in out]


def _smooth(v: list[float], w: int) -> list[float]:
    """Moving average over +-w samples round a closed loop."""
    n = len(v)
    acc = sum(v[i % n] for i in range(-w, w + 1))
    out = []
    for i in range(n):
        out.append(acc / (2 * w + 1))
        acc += v[(i + w + 1) % n] - v[(i - w) % n]
    return out


def _sample(w: list[float], f: float) -> float:
    """Linear interpolation round a closed loop; f is the fraction of a lap."""
    m = len(w)
    x = f * m
    j = int(x) % m
    t = x - int(x)
    return w[j] * (1 - t) + w[(j + 1) % m] * t
