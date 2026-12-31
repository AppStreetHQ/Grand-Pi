"""Where the listener sits, and the cars as the sound process needs them (no pygame here).

The seat is in the grandstand at the start/finish line (Nige wants it there), on the side the
venue draws its main grandstand; GP_SOUND_SEAT=exit (opt-in) puts it beside a slow corner's exit (the map's widths are exaggerated, so the distance from
the track is set in real metres, not taken from the map). Each car goes to the sound process as
its position and velocity in the seat's own frame: x to the listener's right, y straight ahead
(towards the track).
"""
from __future__ import annotations

import math
import os

from ..sim.track import Track

SEAT_BACK_M = 18.0           # from the track's edge back to the seat
SLOW_APEX = 40.0             # m/s: a corner slower than this counts as slow (about 145 km/h)
EXIT_AFTER_M = 70.0          # the exit seat is this far past the apex
PIT_BOX_M = 14.0             # the pit boxes: this far beyond the track's far edge from the stand...
PIT_BOX_EVERY_M = 16.0       # ...one per team along the pit lane, centred on the S/F line


def exit_seat(track: Track, profile: list[float]) -> tuple[float, float]:
    """(lap metres, side) of a seat beside the exit of the venue's best slow corner: the one with
    the longest flat-out run after it, so the cars are heard braking and blipping down into it, then
    blatting up through the gears past the seat. The seat is EXIT_AFTER_M past the apex, on the
    outside of the turn (where the cars run out to on the exit)."""
    n = len(profile)
    best, best_run = None, -1.0
    for i in range(n):
        v = profile[i]
        if v > SLOW_APEX or not (v <= profile[i - 1] and v <= profile[(i + 1) % n]):
            continue
        j, run = i, 0
        while run < n and profile[(j + 1) % n] >= profile[j % n] - 1e-6:
            j += 1
            run += 1
        if run > best_run:
            best, best_run = i, run
    if best is None:
        best = min(range(n), key=lambda i: profile[i])
    k = track.curvature[best]
    return (best * track.length / n + EXIT_AFTER_M) % track.length, (-1.0 if k > 0 else 1.0)


def seat_choice() -> str:
    """Where the seat is: GP_SOUND_SEAT = start (default: the S/F line grandstand), exit (after a
    slow corner, opt-in) or a lap distance in metres."""
    return os.environ.get("GP_SOUND_SEAT", "start").strip() or "start"


class Seat:
    def __init__(self, track: Track, profile: list[float] | None = None, at: str | None = None):
        self.track = track
        at = at or seat_choice()
        side = None
        if at == "exit" and profile:
            s0, side = exit_seat(track, profile)
        else:
            try:
                s0 = float(at) % track.length
            except ValueError:
                s0 = 0.0
        self.s = s0
        x0, y0, hd = track.position(s0)
        nx, ny = -math.sin(hd), math.cos(hd)            # the track's right-hand side, as the renderer has it
        if side is None:
            side = 1.0
            scn = (track.render or {}).get("scenery", {})
            gs = scn.get("grandstand_px")
            ppm = (track.render or {}).get("px_per_m")
            if gs and ppm and s0 == 0.0:
                ox, oy = (track.render or {}).get("origin_px", [0, 0])
                if len(gs) == 4:                             # vertical stand: [x, y0, y1, "v"]
                    gx, gy = gs[0], (gs[1] + gs[2]) / 2
                else:                                        # [x0, x1, y]
                    gx, gy = (gs[0] + gs[1]) / 2, gs[2]
                mx, my = (gx - ox) / ppm, (gy - oy) / ppm
                side = 1.0 if (mx - x0) * nx + (my - y0) * ny >= 0 else -1.0
        back = track.width_m / 2 + SEAT_BACK_M
        self.x, self.y = x0 + nx * side * back, y0 + ny * side * back
        # facing the track; the listener's right is the facing direction turned clockwise on screen
        self.fx, self.fy = -nx * side, -ny * side
        self.rx, self.ry = -self.fy, self.fx

    def pit_box(self, i: int, teams: int) -> tuple[float, float]:
        """Team i's pit box (of teams), in the seat's frame: across the track from the stand."""
        tr = self.track
        s = ((i - (teams - 1) / 2) * PIT_BOX_EVERY_M) % tr.length
        x, y, hd = tr.position(s)
        nx, ny = -math.sin(hd), math.cos(hd)
        side = 1.0 if nx * self.fx + ny * self.fy > 0 else -1.0     # the side of the track away from the seat
        out = tr.width_m / 2 + PIT_BOX_M
        return self.to_seat(x + nx * side * out, y + ny * side * out, 0.0, 0.0)[:2]

    def to_seat(self, x: float, y: float, vx: float, vy: float) -> tuple[float, float, float, float]:
        dx, dy = x - self.x, y - self.y
        return (dx * self.rx + dy * self.ry, dx * self.fx + dy * self.fy,
                vx * self.rx + vy * self.ry, vx * self.fx + vy * self.fy)


COOL_TAU_S = 5.0             # a car that has taken the flag eases off: speed decays with this time constant
COOL_HEARD_S = 10.0          # ...and is heard for this long, rolling away from the line


def cars_heard(race, seat: Seat, show_finished_s: float = COOL_HEARD_S) -> list[tuple]:
    """(key, kind, team, lx, ly, vx, vy) for every car on track (and the Safety Car). The sim
    stops a car dead on the line when it finishes; here it rolls on, lifting off, so the stand
    hears it ease away instead of a stationary car at full revs (Nige). Also
    (key, "guns", team, lx, ly, elapsed, clean, total) for every car stopped in its pit box."""
    from ..sim.race import RUNNING
    try:
        from .engine import VARY
        lateral = VARY["lateral"]
    except ImportError:              # (no numpy: no sound anyway)
        lateral = 1.0
    tr = race.track
    kind = {"buggy": "buggy", "sleigh": "sleigh"}.get((tr.render or {}).get("cars"), "car")   # (sleigh: hooves + bells, bells.py)
    out = []
    for c in race.cars:
        if c.in_pit:
            continue
        if c.status != RUNNING and not (c.status == "FIN" and race.t - (c.finish_time or 0) < show_finished_s):
            continue
        s, v = c.s, c.v
        if c.status == "FIN":
            after = max(0.0, race.t - (c.finish_time or race.t))
            ease = math.exp(-after / COOL_TAU_S)
            s, v = s + v * COOL_TAU_S * (1.0 - ease), v * ease
        x, y, hd = tr.position(s)
        off = c.lateral * tr.width_m / 2 * lateral                 # where across the track: near or far side of the stand
        x, y = x - math.sin(hd) * off, y + math.cos(hd) * off
        out.append((str(c.number), kind, c.entry.team.id) + seat.to_seat(x, y, v * math.cos(hd), v * math.sin(hd)))
    teams = list(dict.fromkeys(c.entry.team.id for c in race.cars))
    for c in race.cars:                                            # pit stops: the wheel guns
        st = getattr(c, "pit_stop", None)
        if not st or not c.in_pit:
            continue
        t0, t1, clean = st
        el = race.t - t0
        if -0.3 < el < t1 - t0 + 0.4:
            lx, ly = seat.pit_box(teams.index(c.entry.team.id), len(teams))
            what = "munch" if tr.carrots else ("gunsn" if c.pit_for == "nose" else "guns") + ("6" if kind == "buggy" else "")
            out.append((f"p{c.number}-{c.pits}", what, c.entry.team.id,
                        lx, ly, el, clean, t1 - t0))
    ctl = race.control
    if ctl.sc_leader is not None:
        s = race.car(ctl.sc_leader).s + max(45.0, ctl.queue_m)
        x, y, hd = tr.position(s)
        v = race.car(ctl.sc_leader).v
        out.append(("sc", kind if kind in ("buggy", "sleigh") else "sc", "safety-car") +
                   seat.to_seat(x, y, v * math.cos(hd), v * math.sin(hd)))
    if kind == "buggy":
        out.append(("dome", "dome", "dome", 0.0, -30.0, 0.0, 0.0))     # the spectator dome's air plant, behind the seat
    return out


def encode(phase: str, speed: float, cars: list[tuple]) -> bytes:
    """One update for the sound process, as a line (cars, and pit stops: see pitlane.py)."""
    parts = [f"{c[0]},{c[1]},{c[2]},{c[3]:.1f},{c[4]:.1f},{c[5]:.3f},{c[6]:.2f},{c[7]:.2f}" if len(c) == 8 else
             f"{c[0]},{c[1]},{c[2]},{c[3]:.1f},{c[4]:.1f},{c[5]:.1f},{c[6]:.1f}" for c in cars]
    return f"U {phase} {speed:g} {' '.join(parts)}\n".encode()


def decode(line: str):
    w = line.split()
    if len(w) < 3 or w[0] != "U":
        return None
    cars = []
    for p in w[3:]:
        f = p.split(",")
        if len(f) == 7 or (len(f) == 8 and (f[1].startswith("guns") or f[1] == "munch")):
            cars.append((f[0], f[1], f[2]) + tuple(float(x) for x in f[3:]))
    return w[1], float(w[2]), cars
