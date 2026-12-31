"""Qualifying, run headless before the race: each car on its own on a clear track does an out
lap and one flying lap, driven by the same mechanics as the race, a little nearer the limit and
with the driver's day (form) and nerves (choke) playing a part (car performance, the driver's
lap-to-lap consistency, corner-by-corner entry-speed wobble, lapses, running wide, spinning,
crashing). The flying lap times set the grid. A car with no time (it crashed) starts at the back.
"""
from __future__ import annotations

from .entities import Entry
from .track import Track

QUALI_PUSH = 0.35         # drivers aim closer to the limit than in the race: quicker, riskier
FORM_SIGMA = 0.004        # the driver's day, x (1.5 - consistency): some days it just clicks
QUALI_HZ = 10            # a coarser step than the race: it's never drawn, and it's 22 laps' work


def qualify(track: Track, entries: list[Entry], seed: int, hz: int = QUALI_HZ):
    """Returns (grid order as car numbers, {number: flying lap time or None})."""
    from .race import RUNNING, Race
    times: dict[int, float | None] = {}
    for e in entries:
        # a stream of its own, so qualifying doesn't echo the race's own dice
        r = Race(track, [e], laps=3, seed=seed * 31 + 17, grid=[e.number], hz=hz, push=QUALI_PUSH, weather=False)
        c = r.cars[0]
        c.form = 1.0 + c.rng.gauss(0.0, FORM_SIGMA * (1.5 - e.driver.consistency / 100.0))
        while c.status == RUNNING and c.laps < 2 and r.t < 600.0:
            r.step()
        times[e.number] = c.last_lap if c.laps >= 2 and c.status == RUNNING else None
    timed = sorted((n for n in times if times[n] is not None), key=times.get)
    return timed + [e.number for e in entries if times[e.number] is None], times
