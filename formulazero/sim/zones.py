"""Overtaking zones: the braking zones of a track, rated for how good a place they are to pass.

A zone runs from the braking point to the apex of a corner. Its rating (0..1) grows with how much
speed is scrubbed off (a big stop gives the attacker room to out-brake) and with how long the run-up
at near-top speed is (time for the tow to build a speed advantage). A flat-out kink rates ~0.1, a
hairpin at the end of a long straight rates 1.0.

Zones are found on a reference speed profile (the field average) so every car shares the same map,
and numbered T1, T2... in lap order from the start/finish line.
"""
from __future__ import annotations

from dataclasses import dataclass

MIN_DROP = 0.08        # a corner must scrub at least this fraction of speed to count as a braking zone
FULL_DROP = 0.45       # speed drop that earns the full 'stop' part of the rating
FULL_RUN_M = 900.0     # run-up at near-top speed that earns the full 'straight' part
RUN_SPEED = 0.93       # 'near-top speed' threshold, relative to the speed at the braking point
LEAD_IN_M = 40         # attempts are judged from this far before the braking point


@dataclass
class Zone:
    name: str
    brake_i: int       # index of the braking point (local speed maximum)
    apex_i: int        # index of the slowest point
    v_entry: float     # m/s at the braking point
    v_apex: float
    run_m: float       # run-up at near-top speed before the braking point
    rating: float

    @property
    def drop(self) -> float:
        return 1.0 - self.v_apex / self.v_entry


def find_zones(profile: list[float]) -> tuple[list[Zone], list[int]]:
    """Return the zones and a per-sample map (zone index, or -1) covering lead-in to apex."""
    n = len(profile)
    v = profile
    # apexes: local minima; braking points: the local maximum before each
    start = max(range(n), key=lambda i: v[i])   # walk from the fastest point so no zone wraps oddly
    raw: list[tuple[int, int]] = []
    i = 0
    peak = start
    while i < n:
        j = (start + i) % n
        k = (j + 1) % n
        if v[k] > v[j]:
            i += 1
            continue
        # descending from j: find the apex
        a = j
        steps = 0
        while v[(a + 1) % n] <= v[a] and steps < n:
            a = (a + 1) % n
            steps += 1
        peak = j
        raw.append((peak, a))
        i += steps + 1
    # merge shallow dips into the next stop, keep real braking zones
    zones: list[Zone] = []
    for b, a in raw:
        if 1.0 - v[a] / v[b] < MIN_DROP:
            continue
        run = 0
        p = (b - 1) % n
        while v[p] >= RUN_SPEED * v[b] and run < n:
            run += 1
            p = (p - 1) % n
        drop = 1.0 - v[a] / v[b]
        stop = min(1.0, drop / FULL_DROP)
        straight = min(1.0, 0.25 + 0.75 * run / FULL_RUN_M)
        zones.append(Zone("", b, a, v[b], v[a], float(run), round(stop * straight, 3)))
    zones.sort(key=lambda z: z.apex_i)
    for k, z in enumerate(zones):
        z.name = f"T{k + 1}"
    zmap = [-1] * n
    for k, z in enumerate(zones):
        i = (z.brake_i - LEAD_IN_M) % n
        while True:
            zmap[i] = k
            if i == z.apex_i:
                break
            i = (i + 1) % n
    return zones, zmap


def reference_profile(profiles: list[list[float]]) -> list[float]:
    m = len(profiles)
    return [sum(p[i] for p in profiles) / m for i in range(len(profiles[0]))]
