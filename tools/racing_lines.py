#!/usr/bin/env python3
"""Work out each circuit's racing line: the quickest way round the road as it's drawn on the map.

    pip install casadi
    python tools/racing_lines.py [track id ...]      # all of them by default

Run it on a computer, not the Pi, after changing a circuit's shape. It writes tracks/<id>/line.json,
which sim/line.py reads; a circuit without one (or whose shape has changed since) falls back to the
simpler line sim/line.py works out for itself.

It finds the whole lap at once: where to put the car, how fast to go and when to brake, for the
least lap time within the car's grip, engine and brakes. So each corner is taken with the next
ones in mind: it gives up one apex for a better run at the next, and takes a late apex before a
long straight. Turning the steering quickly costs a little too, which keeps the line flowing.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import casadi as ca
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from formulazero.sim.line import geometry_key, half_width_m, simple_line  # noqa: E402
from formulazero.sim.track import list_tracks, load_track  # noqa: E402

STEP_M = 6.0          # the line is worked out this often round the lap
MU = 1.25             # grip, with no downforce: the map's road is far wider than a real one, so its
                      # corners open out, and with full grip the whole lap would be nearly flat out
POWER = 740e3 / 850   # W per kg
V_TOP = 88.0          # m/s
BRAKE, PULL = 25.0, 12.0    # hardest braking and acceleration (m/s^2)
WIDTH = 0.93          # of the road's half-width it may use
FOLD = 0.07           # inside a very tight bend: at least this share of the centreline's length
STEER = 0.006         # what turning the wheel quickly costs
EASE = 0.001          # ...and going suddenly from power to brakes
# Lap metres where the line stays as it was before Dec 31 2026: Fulmine T1-T3 (Nige loves it)
KEEP = {"park": [(900, 2480)]}


def solve(track) -> tuple[list[float], float]:
    """The line (half-widths, + = right) every STEP_M or so, and the lap time it's good for."""
    n, hw = track.n, half_width_m(track)
    m = round(track.length / STEP_M)
    h = track.length / m
    at, grid = np.arange(m) * n / m, np.arange(n + 1)
    turn = [(track.heading[(i + 1) % n] - track.heading[i] + math.pi) % (2 * math.pi) - math.pi for i in range(n)]
    heading = np.concatenate([[0.0], np.cumsum(turn)])
    hd = np.interp(at, grid, heading)
    bend = (np.append(hd[1:], heading[-1]) - hd) / h             # the road's curvature, per interval
    simple = simple_line(track)
    start = np.interp(at, grid, np.append(simple, simple[0]))

    o = ca.Opti()
    q, yaw, v_, k_, a_ = (o.variable(m) for _ in range(5))       # each scaled to be about 1
    side, v, k, a = q * hw, v_ * 30, k_ / 100, a_ * 10

    def nxt(z):
        return ca.vertcat(z[1:], z[0])

    def mid(z):
        return (z + nxt(z)) / 2
    along = 1 - mid(side) * bend                       # length of this lane, as a share of the centreline
    dist = h * along / ca.cos(mid(yaw))
    dt = dist / mid(v)
    o.subject_to(nxt(side) - side == h * along * ca.tan(mid(yaw)))
    o.subject_to(nxt(yaw) - yaw == dist * mid(k) - h * bend)
    o.subject_to((nxt(v) ** 2 - v ** 2) / 200 == a * dist / 100)
    o.subject_to(o.bounded(-1.3, yaw, 1.3))
    o.subject_to(o.bounded(-WIDTH, q, WIDTH))
    if (WIDTH * hw * np.abs(bend)).max() > 1 - FOLD:
        o.subject_to(along >= FOLD)
    o.subject_to(o.bounded(5 / 30, v_, V_TOP / 30))
    grip = 9.81 * track.gravity * MU * track.grip
    o.subject_to((mid(v) ** 2 * mid(k) / grip) ** 2 + (a / grip) ** 2 <= 1)
    o.subject_to(a * mid(v) / POWER <= 1 - (mid(v) / V_TOP) ** 3)
    o.subject_to(o.bounded(-BRAKE / 10, a_, PULL / 10))
    cost = (ca.sum1(dt) + STEER * ca.sum1(((nxt(k_) - k_) / dt) ** 2 * dt)
            + EASE * ca.sum1(((nxt(a_) - a_) / dt) ** 2 * dt) + 1e-3 * ca.sumsqr(q) / m)
    for s0, s1 in KEEP.get(track.id, ()):
        for j in range(m):
            if s0 <= j * h <= s1:
                cost += 0.5 * (q[j] - start[j]) ** 2
    o.minimize(cost)
    o.set_initial(q, start * 0.9)
    o.set_initial(k_, np.convolve(np.tile(bend, 3), np.ones(9) / 9, "same")[m:2 * m] * 100)
    o.set_initial(v_, 1.0)
    o.solver("ipopt", {"print_time": 0, "ipopt.print_level": 0, "ipopt.sb": "yes", "ipopt.max_iter": 1500, "ipopt.tol": 1e-5})
    s = o.solve()                                      # (raises if it can't find one)
    return [round(float(x), 4) for x in s.value(q)], float(ca.sum1(s.value(dt)))


if __name__ == "__main__":
    for tid in sys.argv[1:] or list_tracks():
        t = load_track(tid)
        line, lap = solve(t)
        (ROOT / "tracks" / tid / "line.json").write_text(json.dumps({"shape": geometry_key(t), "line": line}) + "\n")
        print(f"{t.name}: {len(line)} points, {lap:.1f} s a lap at the map's scale")
