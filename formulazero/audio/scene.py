"""Where the listener sits, and the cars as the sound process needs them (no pygame here).

The seat is by default beside the exit of a slow corner (Nige: the cars blatting up through the
gears sound best), or (FZ_SOUND_SEAT=start) in the grandstand at the start/finish line, on the
side the venue draws its main grandstand (the map's widths are exaggerated, so the distance from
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
    """Where the seat is: FZ_SOUND_SEAT = exit (default: after a slow corner), start (the S/F line
    grandstand) or a lap distance in metres."""
    return os.environ.get("FZ_SOUND_SEAT", "exit").strip() or "exit"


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

    def to_seat(self, x: float, y: float, vx: float, vy: float) -> tuple[float, float, float, float]:
        dx, dy = x - self.x, y - self.y
        return (dx * self.rx + dy * self.ry, dx * self.fx + dy * self.fy,
                vx * self.rx + vy * self.ry, vx * self.fx + vy * self.fy)


def cars_heard(race, seat: Seat, show_finished_s: float = 4.0) -> list[tuple]:
    """(key, kind, team, lx, ly, vx, vy) for every car on track (and the Safety Car)."""
    from ..sim.race import RUNNING
    try:
        from .engine import VARY
        lateral = VARY["lateral"]
    except ImportError:              # (no numpy: no sound anyway)
        lateral = 1.0
    tr = race.track
    kind = "buggy" if (tr.render or {}).get("cars") == "buggy" else "f1"
    out = []
    for c in race.cars:
        if c.in_pit:
            continue
        if c.status != RUNNING and not (c.status == "FIN" and race.t - (c.finish_time or 0) < show_finished_s):
            continue
        x, y, hd = tr.position(c.s)
        off = c.lateral * tr.width_m / 2 * lateral                 # where across the track: near or far side of the stand
        x, y = x - math.sin(hd) * off, y + math.cos(hd) * off
        out.append((str(c.number), kind, c.entry.team.id) + seat.to_seat(x, y, c.v * math.cos(hd), c.v * math.sin(hd)))
    ctl = race.control
    if ctl.sc_leader is not None:
        s = race.car(ctl.sc_leader).s + max(45.0, ctl.queue_m)
        x, y, hd = tr.position(s)
        v = race.car(ctl.sc_leader).v
        out.append(("sc", "buggy" if kind == "buggy" else "sc", "safety-car") +
                   seat.to_seat(x, y, v * math.cos(hd), v * math.sin(hd)))
    return out


def encode(phase: str, speed: float, cars: list[tuple]) -> bytes:
    """One update for the sound process, as a line."""
    parts = [f"{k},{kind},{team},{lx:.1f},{ly:.1f},{vx:.1f},{vy:.1f}" for k, kind, team, lx, ly, vx, vy in cars]
    return f"U {phase} {speed:g} {' '.join(parts)}\n".encode()


def decode(line: str):
    w = line.split()
    if len(w) < 3 or w[0] != "U":
        return None
    cars = []
    for p in w[3:]:
        f = p.split(",")
        if len(f) == 7:
            cars.append((f[0], f[1], f[2]) + tuple(float(x) for x in f[3:]))
    return w[1], float(w[2]), cars
