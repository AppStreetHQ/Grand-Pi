"""Where the listener sits, and the cars as the sound process needs them (no pygame here).

The seat is in the grandstand at the start/finish line: beside the track at the S/F line, on the
side the venue draws its main grandstand (the map's widths are exaggerated, so the distance from
the track is set in real metres, not taken from the map). Each car goes to the sound process as
its position and velocity in the seat's own frame: x to the listener's right, y straight ahead
(towards the track).
"""
from __future__ import annotations

import math

from ..sim.track import Track

SEAT_BACK_M = 18.0           # from the track's edge back to the seat


class Seat:
    def __init__(self, track: Track):
        self.track = track
        x0, y0, hd = track.position(0.0)
        nx, ny = -math.sin(hd), math.cos(hd)            # the track's right-hand side, as the renderer has it
        side = 1.0
        scn = (track.render or {}).get("scenery", {})
        gs = scn.get("grandstand_px")
        ppm = (track.render or {}).get("px_per_m")
        if gs and ppm:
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
