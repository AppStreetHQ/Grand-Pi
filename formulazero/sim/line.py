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

STEPS = (120, 60, 30, 15, 8)   # metres between line points, coarse to fine
ITERS = 300
SWEEP_JOIN_M = 350.0   # same-way turns with apexes closer than this share one apex between them...
SWEEP_STRAIGHT_M = 60.0   # ...unless a real straight lies between them: then each apex is clipped and
                          # the line arcs out between them (Nige: Moneyco T3-T4 drifted to the kerb)
PIN_FROM_M = 30     # apexes are pinned from this grid step down (coarser grids can't place them)
PIN_MIN_DEG = 30.0   # a bend turning less than this is a fast kink: no apex pin, the line just flows through it
LIMIT = 0.95      # how far across (in half-widths) the line may go: to the kerb at an apex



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
    apexes = []
    for _name, a, b, apex in track.corners():
        turn = sum((track.heading[(i + 1) % n] - track.heading[i % n] + math.pi) % (2 * math.pi) - math.pi
                   for i in range(a, b))
        # how far the road turns through the whole bend: a shallow one (Fulmine T2) is taken
        # flat on a near-straight line, not swung down to the kerb like a tight corner
        whole = sum((track.heading[(i + 1) % n] - track.heading[i % n] + math.pi) % (2 * math.pi) - math.pi
                    for i in range(a - 60, b + 60))
        if abs(math.degrees(whole)) < PIN_MIN_DEG:
            continue
        apexes.append((apex, 1.0 if turn > 0 else -1.0))   # + heading turns right: inside is +
    # two turns the same way close together (Moneyco T1-T2, Blaze Bay T3-T4) are one sweeping
    # arc: it touches the inside once, between them, instead of hugging the kerb from apex to apex
    merged = []
    for apex, side in apexes:
        if (merged and merged[-1][1] == side and (apex - merged[-1][2]) % n * (track.length / n) < SWEEP_JOIN_M
                and _straight_between(track, merged[-1][2], apex) < SWEEP_STRAIGHT_M):
            first = merged[-1][2]
            merged[-1] = ((first + ((apex - first) % n) // 2) % n, side, first)
        else:
            merged.append((apex, side, apex))
    apexes = [(a, sd) for a, sd, _ in merged]
    prev: list[float] | None = None
    for step in STEPS:
        m = max(8, n // step)
        idx = [int(j * n / m) for j in range(m)]
        cx = [track.xs[i] for i in idx]
        cy = [track.ys[i] for i in idx]
        nx = [-math.sin(track.heading[i]) for i in idx]
        ny = [math.cos(track.heading[i]) for i in idx]
        w = [0.0] * m if prev is None else [_sample(prev, j / m) for j in range(m)]
        # each turn's apex is pinned to the inside kerb: minimum curvature alone sweeps wide
        # past the apexes of linked turns (Blaze Bay T1/T2); pinned, the sweep bows out between
        # them and touches each one, rather than hugging the kerb from one to the next
        pins = {round(apex * m / n) % m: side for apex, side in apexes} if step <= PIN_FROM_M else {}
        pins = list(pins.items())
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
            for j, side in pins:
                w[j] = side * lim
        prev = w
    line = [_sample(prev, i / n) / hw for i in range(n)]
    for _ in range(2):          # round off the corners of the piecewise-linear fit: the drawn
        line = _smooth(line, 8)  # heading follows the line's slope, so it must change smoothly
    return line


def _straight_between(track: Track, i0: int, i1: int) -> float:
    """Longest straight (metres, near-zero curvature) between two lap samples."""
    n, run, best = track.n, 0, 0
    for i in range(i0, i0 + (i1 - i0) % n):
        if abs(track.curvature[i % n]) < 1 / 1000:
            run += 1
            best = max(best, run)
        else:
            run = 0
    return best * track.length / n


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
