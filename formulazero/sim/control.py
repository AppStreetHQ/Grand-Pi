"""Race control: marshal sectors, yellow flags, the Virtual Safety Car and the Safety Car.

The lap is split into marshal sectors: one per corner (from just before the braking point to
past the apex) and one per straight between them. An incident shows a yellow in its sector and
the one before it (the warning post), for as long as the car or the debris is there. Race control
weighs the incidents of the last few seconds and may neutralise the race:

  yellow   local: no overtaking in that sector, drivers lift a little
  VSC      everyone drives to the same reduced delta: gaps are frozen, no overtaking anywhere
  SC       the Safety Car picks up the leader; the field queues behind it, closing up the gaps.
           After a lap, lapped cars are waved past to unlap themselves and rejoin the back of the
           queue; the Safety Car comes in the lap after they've all caught up, and the race
           restarts at the line

Who gets past a stricken car is still decided on track: passing a car that has gone off, spun or
stopped is allowed. Race control decisions use their own random stream so the cars' streams
stay independent.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .race import CarState, Race

GREEN, VSC, VSC_ENDING, SC, SC_IN = "GREEN", "VSC", "VSC ENDING", "SC", "SC IN"

CORNER_EXIT_M = 70         # a corner's marshal sector runs this far past the apex
MIN_STRAIGHT_M = 120       # shorter gaps between corners are folded into the corner
LONG_STRAIGHT_M = 1400     # straights longer than this get a second post halfway down
MIN_SECTOR_M = 300         # corners in quick succession share one marshal sector (one flag post)
YELLOW_LIFT = 0.96         # speed factor through a yellow sector
VSC_SPEED = 0.62           # VSC delta as a fraction of the car's normal speed
SC_SPEED = 0.55            # leader behind the Safety Car
SC_CATCH = 0.75            # the rest closing up to the queue
UNLAP_SPEED = 0.90         # lapped cars waved past the queue
SC_CHASE = 0.90            # cars well adrift of the queue hurry to catch it
QUEUE_M = 18.0             # least spacing in the Safety Car queue (m)
QUEUE_PX = 14.0            # ...but at least this much on the map (world px), so cars don't overlap
UNLAP_GAP_M = 20.0         # an unlapping car is done when it is this close behind the queue
WINDOW_S = 8.0             # incidents this close together are judged together
VSC_AT, SC_AT = 0.7, 1.0   # severity thresholds
NO_SC_LAPS = 2             # no Safety Car this close to the end (VSC/yellows instead)

# incident kind: (local yellow seconds, severity)
INCIDENTS = {
    "off": ((3.0, 5.0), 0.0),
    "spin": ((6.0, 10.0), 0.2),
    "contact": ((8.0, 14.0), 0.35),
    "stopped": ((20.0, 35.0), 0.55),     # mechanical failure: car pulls off
    "damage_out": ((25.0, 40.0), 0.8),   # retired on the spot with accident damage
    "crash": ((30.0, 45.0), 1.0),        # in the barrier
}


@dataclass
class Sector:
    name: str
    kind: str          # "corner" | "straight"
    start: int         # sample index (inclusive)
    end: int           # sample index (exclusive, may wrap)
    mid: int


def marshal_sectors(n: int, zones) -> tuple[list[Sector], list[int]]:
    """Corner sectors from the braking zones, straights in between."""
    from .zones import LEAD_IN_M
    corners = []
    for z in zones:
        a = (z.brake_i - LEAD_IN_M) % n
        b = (z.apex_i + CORNER_EXIT_M) % n
        corners.append([a, b, z.name])
    # fold short straights into the corner before them
    secs: list[Sector] = []
    for k, (a, b, name) in enumerate(corners):
        na = corners[(k + 1) % len(corners)][0]
        gap = (na - b) % n
        if gap < MIN_STRAIGHT_M:
            b = na
        secs.append(Sector(name, "corner", a, b, (a + ((b - a) % n) // 2) % n))
        if gap >= MIN_STRAIGHT_M:
            nxt = corners[(k + 1) % len(corners)][2]
            secs.append(Sector(f"{name}-{nxt}", "straight", b, na, (b + gap // 2) % n))
    # short sections run together: one sector, one post at its start
    merged: list[Sector] = []
    names: list[list[str]] = []
    for sec in secs:
        prev = merged[-1] if merged else None
        short = lambda x: (x.end - x.start) % n < MIN_SECTOR_M
        if prev and short(prev) and (sec.kind == "corner" or short(sec)):
            prev.end = sec.end
            prev.mid = (prev.start + ((prev.end - prev.start) % n) // 2) % n
            if sec.kind == "corner":
                prev.kind = "corner"
                names[-1].append(sec.name)
        else:
            merged.append(sec)
            names.append([sec.name] if sec.kind == "corner" else [])
    for sec, nm in zip(merged, names):
        if nm:
            sec.name = nm[0] if len(nm) == 1 else f"{nm[0]}/{nm[-1][1:]}"
    # long straights get a post halfway down as well
    secs = []
    for sec in merged:
        ln = (sec.end - sec.start) % n
        if sec.kind == "straight" and ln > LONG_STRAIGHT_M:
            half = (sec.start + ln // 2) % n
            secs.append(Sector(sec.name, "straight", sec.start, half, (sec.start + ln // 4) % n))
            secs.append(Sector(sec.name, "straight", half, sec.end, (half + ln // 4) % n))
        else:
            secs.append(sec)
    merged = secs
    secs = merged
    smap = [0] * n
    for k, sec in enumerate(secs):
        i = sec.start
        while i != sec.end:
            smap[i] = k
            i = (i + 1) % n
    return secs, smap


class RaceControl:
    def __init__(self, race: "Race"):
        self.race = race
        tr = race.track
        self.sectors, self._smap = marshal_sectors(tr.n, race.zones)
        self.yellow_until = [0.0] * len(self.sectors)
        self.mode = GREEN
        self.mode_until = 0.0
        self.sc_laps_left = 0
        self.sc_leader: int | None = None
        self.unlapping: set[int] = set()
        self._chasing: set[int] = set()
        self._unlap_called = False
        ppm = (tr.render or {}).get("px_per_m")
        self.queue_m = max(QUEUE_M, QUEUE_PX / ppm) if ppm else QUEUE_M
        self.rng = random.Random(race.seed * 7 + 12345)
        self._recent: list[tuple[float, float]] = []    # (time, severity)
        self.history: list[tuple[float, str]] = []      # (time, mode) changes, for stats

    # ---------------------------------------------------------------- queries
    def sector_at(self, lap_s: float) -> int:
        return self._smap[self.race.track.idx(lap_s)]

    def yellow(self, k: int) -> bool:
        return self.race.t < self.yellow_until[k]

    @property
    def neutralised(self) -> bool:
        return self.mode != GREEN

    def flags(self) -> list[str]:
        """Per marshal sector: 'G' or 'Y' (all yellow under VSC/SC)."""
        if self.neutralised:
            return ["Y"] * len(self.sectors)
        return ["Y" if self.yellow(k) else "G" for k in range(len(self.sectors))]

    def can_overtake(self, c: "CarState", a: "CarState") -> bool:
        if self.neutralised:
            return False
        L = self.race.track.length
        return not (self.yellow(self.sector_at(c.s % L)) or self.yellow(self.sector_at(a.s % L)))

    def speed_factor(self, c: "CarState", i: int) -> float:
        if self.mode in (VSC, VSC_ENDING):
            return VSC_SPEED
        if self.mode in (SC, SC_IN):
            if c.number in self.unlapping:
                return UNLAP_SPEED
            if c.number == self.sc_leader:
                return SC_SPEED
            return SC_CHASE if c.number in self._chasing else SC_CATCH
        return YELLOW_LIFT if self.race.t < self.yellow_until[self._smap[i]] else 1.0

    def pit_factor(self) -> float:
        """Pit stops are cheaper when the field is going slowly."""
        return 0.6 if self.neutralised else 1.0

    # ---------------------------------------------------------------- events
    def incident(self, c: "CarState", kind: str) -> None:
        race = self.race
        (lo, hi), sev = INCIDENTS[kind]
        k = self.sector_at(c.s % race.track.length)
        until = race.t + self.rng.uniform(lo, hi)
        was = self.yellow(k)
        for j in (k, (k - 1) % len(self.sectors)):
            self.yellow_until[j] = max(self.yellow_until[j], until)
        if not was and not self.neutralised and kind != "off":
            race.emit("yellow", f"YELLOW FLAG AT {self.sectors[k].name}", (c.number,))
        if kind in ("crash", "damage_out") and race.zones:
            # a stop at a quick corner is more dangerous to recover
            z = race.zones[min(range(len(race.zones)), key=lambda j: abs(race.zones[j].apex_i - race.track.idx(c.s % race.track.length)))]
            sev += 0.4 * max(0.0, (z.v_apex - 45.0) / 30.0)
        self._recent = [(t, s) for t, s in self._recent if race.t - t < WINDOW_S] + [(race.t, sev)]
        self._judge()

    def _judge(self) -> None:
        race = self.race
        total = sum(s for _, s in self._recent)
        laps_left = race.laps - race.order()[0].laps
        if self.mode in (SC, SC_IN):
            return
        r = self.rng.random()
        if total >= SC_AT and laps_left > NO_SC_LAPS and r < 0.55:
            self._deploy_sc()
        elif total >= VSC_AT and self.mode == GREEN and r < 0.85:
            self._deploy_vsc()

    def _deploy_vsc(self) -> None:
        self._set(VSC, self.race.t + self.rng.uniform(25.0, 50.0))
        self._cancel_moves()
        self.race.emit("vsc", "VIRTUAL SAFETY CAR DEPLOYED")

    def _deploy_sc(self) -> None:
        self._set(SC, 0.0)
        self.sc_laps_left = self.rng.randint(2, 4) + 1   # the lap it comes out on does not count
        self._unlap_called = False
        self._cancel_moves()
        self.race.emit("sc", "SAFETY CAR DEPLOYED")

    def _set(self, mode: str, until: float) -> None:
        self.mode, self.mode_until = mode, until
        self.history.append((self.race.t, mode))

    def _cancel_moves(self) -> None:
        for c in self.race.cars:
            c.manoeuvre = None
            c.pass_extra = 0.0

    def update(self) -> None:
        race = self.race
        t = race.t
        if self.mode == VSC and t >= self.mode_until:
            self._set(VSC_ENDING, t + 5.0)
            race.emit("vsc", "VSC ENDING")
        elif self.mode == VSC_ENDING and t >= self.mode_until:
            self._set(GREEN, 0.0)
            race.emit("green", "GREEN FLAG: RACING RESUMES")
        if self.mode in (SC, SC_IN):
            lead = next((c for c in race.order() if c.status == "RUN" and not c.in_pit), None)
            self.sc_leader = lead.number if lead else None
            if lead:
                q = [c for c in race.order() if c.status == "RUN" and not c.in_pit]
                L = race.track.length
                self._chasing = {c.number for k, c in enumerate(q)
                                 if lead.s - c.s - k * self.queue_m > 150.0
                                 and (lead.s - c.s < L or c.number in self.unlapping)}
            if self.unlapping and lead:
                L = race.track.length
                lead_lap = [c.s for c in race.cars if c.status == "RUN" and not c.in_pit and c.s > lead.s - L
                            and c.number not in self.unlapping]
                tail = min(lead_lap) if lead_lap else lead.s
                for n in list(self.unlapping):
                    c = race.car(n)
                    if c.status != "RUN" or c.in_pit or c.s >= tail - UNLAP_GAP_M:
                        self.unlapping.discard(n)
                if not self.unlapping:
                    race.emit("sc", "LAPPED CARS HAVE CAUGHT UP")
        else:
            self.sc_leader = None
            self.unlapping.clear()
            self._chasing.clear()

    def leader_line(self) -> None:
        """The race leader has crossed the line."""
        race = self.race
        if self.mode == SC:
            if self._unlap_called and (self.unlapping or len(self._chasing) > 1):
                return                      # wait for the field to form up behind the Safety Car
            self.sc_laps_left -= 1
            if not self._unlap_called:
                self._unlap_called = True
                L = race.track.length
                lead = race.order()[0]
                self.unlapping = {c.number for c in race.cars if c.status == "RUN" and not c.in_pit
                                  and c.s <= lead.s - L}
                if self.unlapping:
                    self.sc_laps_left = max(self.sc_laps_left, 2)
                    race.emit("sc", "LAPPED CARS MAY NOW OVERTAKE")
                    return
            if self.sc_laps_left <= 1:
                self._set(SC_IN, 0.0)
                race.emit("sc", "SAFETY CAR IN THIS LAP")
        elif self.mode == SC_IN:
            self._set(GREEN, 0.0)
            race.emit("green", "GREEN FLAG: RESTART!")
