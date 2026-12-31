"""The racing line: where a car on its own sits across the track (out-in-out through corners).

Found once per track as a minimum-curvature path between the track edges: sample the centreline
every STEP metres, let each point slide along its normal, and repeatedly pull it towards the point
its neighbours would make it for a smooth curve, clamped inside the edges. The result is stored
as a lateral offset in track half-widths (+ = right, as the renderer uses) for every metre.

Only the drawn position uses it: the sim's lap-distance model already assumes cars take a good
line. Cars leave it to overtake, defend or avoid trouble, and drift back onto it after.

Each circuit ships with its line, tracks/<id>/line.json: the quickest way round, worked out by
tools/racing_lines.py. The minimum-curvature line here is where that starts from, and stands in for a
circuit that hasn't one yet.
"""
from __future__ import annotations

import hashlib
import math

from .track import Track

STEPS = (120, 60, 30, 15, 8)   # metres between line points, coarse to fine
ITERS = 300
SWEEP_JOIN_M = 350.0   # same-way turns with apexes closer than this share one apex between them...
SWEEP_STRAIGHT_M = 60.0   # ...unless a real straight lies between them: then each apex is clipped and
                          # the line arcs out between them (Nige: Moneyco T3-T4 drifted to the kerb)
PIN_FROM_M = 30     # apexes are pinned from this grid step down (coarser grids can't place them)
PIN_MIN_DEG = 30.0   # a bend turning less than this is a fast kink: no apex pin, the line just flows through it
FLOW = 0.36       # the finished path is smoothed over about this much either way along it (half-widths)
FLOW_TIMES = 3     # ...this many times: trimming the result to LIMIT leaves a smaller kink each time
LIMIT = 0.95      # how far across (in half-widths) the line may go: to the kerb at an apex



def half_width_m(track: Track) -> float:
    """Half-width the line is laid out in: the drawn track's, which is wider than the real one."""
    r = track.render or {}
    if "px_per_m" in r:
        return r.get("track_width_px", 14) / 2 / r["px_per_m"]
    return track.geometry.get("width_m", 14) / 2 if hasattr(track, "geometry") else 7.0


def racing_line(track: Track) -> list[float]:
    from ..cache import cached
    return cached("line", (track.id, track.digest, track.n, track.line), lambda: _quickest(track) or simple_line(track),
                  (__name__, "formulazero.sim.track"))


def geometry_key(track: Track) -> str:
    """Changes when the road's shape does: a line worked out for another shape isn't used."""
    road = [round(v, 2) for v in (track.length, half_width_m(track), *(c for p in track.control_points for c in p))]
    return hashlib.sha1(repr(road).encode()).hexdigest()[:12]


def _quickest(track: Track) -> list[float] | None:
    """The line shipped with the circuit, for every metre; None if there isn't one for this shape."""
    if not track.line or track.line.get("shape") != geometry_key(track):
        return None
    nodes, n, hw = track.line["line"], track.n, half_width_m(track)
    return _finish(track, [_sample(nodes, i / n) * hw for i in range(n)])


def simple_line(track: Track) -> list[float]:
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
    line = [_sample(prev, i / n) for i in range(n)]
    for _ in range(2):          # round off the corners of the piecewise-linear fit
        line = _smooth(line, 8)
    return _finish(track, line)


def _finish(track: Track, line: list[float]) -> list[float]:
    """A line in metres across, made to flow on the map, in half-widths."""
    hw = half_width_m(track)
    lim = LIMIT * hw
    for _ in range(FLOW_TIMES):
        line = _flow(track, line, lim, max(2, round(FLOW * hw)))
    return [v / hw for v in line]


def _flow(track: Track, line: list[float], lim: float, w: int) -> list[float]:
    """Take the kinks out of the line as it's seen from above. Beside the inside kerb of a tight
    bend a metre of centreline is only centimetres of line, so an offset that changes smoothly along
    the lap can still be a path that jinks left and right at the apex (Nige: cars wobble around in the
    tighter corners). So the path itself is smoothed, by its own length, and turned back into
    offsets. Arcs and apexes stay where they were: only bends shorter than about a car go."""
    n = track.n
    nx = [-math.sin(h) for h in track.heading]
    ny = [math.cos(h) for h in track.heading]
    px = [track.xs[i] + nx[i] * line[i] for i in range(n)]
    py = [track.ys[i] + ny[i] * line[i] for i in range(n)]
    # points evenly spaced along the path
    cum = [0.0]
    for i in range(n):
        j = (i + 1) % n
        cum.append(cum[-1] + math.hypot(px[j] - px[i], py[j] - py[i]))
    m = round(cum[-1])
    qx, qy, i = [], [], 0
    for k in range(m):
        d = k / m * cum[-1]
        while cum[i + 1] < d:
            i += 1
        f = (d - cum[i]) / ((cum[i + 1] - cum[i]) or 1.0)
        j = (i + 1) % n
        qx.append(px[i] + (px[j] - px[i]) * f)
        qy.append(py[i] + (py[j] - py[i]) * f)
    qx, qy = _even(qx, w), _even(qy, w)
    # back to an offset per lap sample: where the path crosses the road there
    out, k = [], -4 * w
    for i in range(n):
        tx, ty = ny[i], -nx[i]                   # the way the road points
        x0, y0 = track.xs[i], track.ys[i]

        def past(k):
            return (qx[k % m] - x0) * tx + (qy[k % m] - y0) * ty
        while past(k + 1) < 0.0:
            k += 1
        while past(k) > 0.0:
            k -= 1
        a, b = past(k), past(k + 1)
        f = a / (a - b) if b > a else 0.0
        x = qx[k % m] + (qx[(k + 1) % m] - qx[k % m]) * f
        y = qy[k % m] + (qy[(k + 1) % m] - qy[k % m]) * f
        out.append(max(-lim, min(lim, (x - x0) * nx[i] + (y - y0) * ny[i])))
    return out


def _even(v: list[float], w: int) -> list[float]:
    """Smooth a closed path's coordinate over about w points. What the averaging takes off is put
    back twice over, so long curves keep their place and only the short wiggles go."""
    def soft(u):
        for _ in range(3):
            u = _smooth(u, w)
        return u
    out, left = [0.0] * len(v), v
    for _ in range(3):
        s = soft(left)
        out = [a + b for a, b in zip(out, s)]
        left = [a - b for a, b in zip(left, s)]
    return out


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
