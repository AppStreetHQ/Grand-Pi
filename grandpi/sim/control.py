"""Race control: marshal sectors, yellow flags, the Virtual Safety Car and the Safety Car.

The lap is split into marshal sectors: one per corner (from just before the braking point to
past the apex) and one per straight between them. An incident shows a yellow in its sector and
the one before it (the warning post), for as long as the car or the debris is there. Race control
weighs the incidents of the last few seconds and may neutralise the race:

  yellow   local: no overtaking in that sector, drivers lift a little
  VSC      everyone drives to the same reduced delta: gaps are frozen, no overtaking anywhere
  SC       the Safety Car picks up the leader; the field queues behind it, closing up the gaps.
           After a lap, lapped cars are waved past to unlap themselves and rejoin the back of the
           queue; the Safety Car comes in the lap after they've all caught up: it leaves the
           road at the pit entry, the leader brings the field round, and the race restarts as
           the leader's nose reaches the line

Who gets past a stricken car is still decided on track: passing a car that has gone off, spun or
stopped is allowed. Race control decisions use their own random stream so the cars' streams
stay independent.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .footprint import CAR_HALF

if TYPE_CHECKING:
    from .race import CarState, Race

GREEN, VSC, VSC_ENDING, SC, SC_IN = "GREEN", "VSC", "VSC ENDING", "SC", "SC IN"

CORNER_EXIT_M = 70         # a corner's marshal sector runs this far past the apex
MIN_STRAIGHT_M = 120       # shorter gaps between corners are folded into the corner
MIN_SECTOR_M = 250         # corners in quick succession share one marshal sector (one flag post)
YELLOW_LIFT = 0.96         # speed factor through a yellow sector
VSC_SPEED = 0.62           # VSC delta as a fraction of the car's normal speed
SC_SPEED = 0.55            # leader behind the Safety Car
SC_CATCH = 0.75            # the rest closing up to the queue
UNLAP_SPEED = 0.90         # lapped cars waved past the queue
SC_CHASE = 0.95            # cars adrift of the queue hurry to join its tail
SC_CHASE_WET = 0.85        # ...on a soaked track, about what wets can do there flat out
ADRIFT = 2.0               # a hole in the queue: this many queue spacings to the car ahead on the road
SC_AHEAD_M = 45.0          # the Safety Car runs at least this far ahead of the first car behind it
QUEUE_M = 18.0             # least spacing in the Safety Car queue (m)
QUEUE_PX = 14.0            # ...but at least this much on the map (world px), so cars don't overlap
UNLAP_GAP_M = 20.0         # an unlapping car is done when it is this close behind the queue
WINDOW_S = 8.0             # incidents this close together are judged together
VSC_AT, SC_AT = 0.7, 1.0   # severity thresholds
SC_MAX_WAIT_LAPS = 1       # extra laps the Safety Car waits for stragglers, at most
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


def marshal_sectors(n: int, zones, corners=()) -> tuple[list[Sector], list[int]]:
    """Marshal sectors, one flag post each, following the numbered turns: a post stands just
    before each turn's braking point and its sector runs to the next post (the turn, its exit
    and the straight after). Turns closer together than MIN_SECTOR_M share one post."""
    from .zones import LEAD_IN_M
    entries = []                                  # (entry index, turn name), in lap order
    for name, a, b, apex in corners:
        brakes = [z.brake_i for z in zones if z.name == name]
        # the braking point, if the turn has one; a flat-out turn: a little before it starts
        e = min(brakes, key=lambda bi: (apex - bi) % n) if brakes else a - 60
        entries.append(((e - LEAD_IN_M) % n, name))
    if not entries:                               # no turns at all: braking zones, or one sector
        entries = [((z.brake_i - LEAD_IN_M) % n, z.name) for z in zones] or [(0, "LAP")]
    entries.sort()
    groups: list[list] = []                       # [start, [names]]
    for e, name in entries:
        if groups and (e - groups[-1][0]) % n < MIN_SECTOR_M:
            groups[-1][1].append(name)
        else:
            groups.append([e, [name]])
    if len(groups) > 1 and (groups[0][0] - groups[-1][0]) % n < MIN_SECTOR_M:
        last = groups.pop()                       # the last turn runs into the first
        groups[0] = [last[0], last[1] + groups[0][1]]
    out: list[Sector] = []
    for k, (start, names) in enumerate(groups):
        end = groups[(k + 1) % len(groups)][0]
        name = names[0] if len(names) == 1 else f"{names[0]}/{names[-1][1:]}"
        out.append(Sector(name, "corner", start, end, (start + ((end - start) % n or n) // 2) % n))
    smap = [0] * n
    for k, sec in enumerate(out):
        i = sec.start
        while True:
            smap[i] = k
            i = (i + 1) % n
            if i == sec.end:
                break
    return out, smap


class RaceControl:
    def __init__(self, race: "Race"):
        self.race = race
        tr = race.track
        self.sectors, self._smap = marshal_sectors(tr.n, race.zones, tr.corners())
        self.yellow_until = [0.0] * len(self.sectors)
        self.mode = GREEN
        self.mode_until = 0.0
        self.sc_laps_left = 0
        self.sc_leader: int | None = None
        self.unlapping: set[int] = set()
        self._chasing: set[int] = set()
        self._unlap_called = False
        self._waits = 0
        self._late_call = False
        ppm = (tr.render or {}).get("px_per_m")
        self.queue_m = max(QUEUE_M, QUEUE_PX / ppm) if ppm else QUEUE_M
        self.nose_m = CAR_HALF[0] / ppm if ppm else 0.0     # from a drawn car's middle (its s) to its nose
        self.restart_s = 0.0       # the line the race restarts at, once the Safety Car is coming in
        self.sc_in = False         # it has: off the road at the pit entry, the leader sets the pace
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

    def sc_s(self, lead_s: float | None = None) -> float | None:
        """Where the Safety Car is on the road, or None: not out, or already in the pits. lead_s is
        where the first car behind it is, if not where the sim has it (a frame between two steps)."""
        if self.sc_leader is None or self.sc_in:
            return None
        return (self.race.car(self.sc_leader).s if lead_s is None else lead_s) + max(SC_AHEAD_M, self.queue_m)

    def _adrift(self, lead: "CarState") -> set[int]:
        """The cars that have yet to join the queue: everyone from the first hole in it back. It's
        judged on the road, from the car behind the Safety Car, so a lapped car counts where it is."""
        L = self.race.track.length
        road = sorted(((lead.s - c.s) % L, c.number) for c in self.race.cars
                      if c.status == "RUN" and not c.in_pit and c.number not in self.unlapping)
        for k in range(1, len(road)):
            if road[k][0] - road[k - 1][0] > ADRIFT * self.queue_m:
                return {n for _, n in road[k:]}
        return set()

    def can_overtake(self, c: "CarState", a: "CarState") -> bool:
        if self.neutralised:
            return False
        L = self.race.track.length
        return not (self.yellow(self.sector_at(c.s % L)) or self.yellow(self.sector_at(a.s % L)))

    def speed_factor(self, c: "CarState", i: int) -> float:
        if self.mode in (VSC, VSC_ENDING):
            return VSC_SPEED
        if self.mode in (SC, SC_IN):
            if c.number == self.sc_leader:
                return SC_SPEED
            if c.number in self._chasing:
                return SC_CHASE + (SC_CHASE_WET - SC_CHASE) * self.race.wet
            return UNLAP_SPEED if c.number in self.unlapping else SC_CATCH
        return YELLOW_LIFT if self.race.t < self.yellow_until[self._smap[i]] else 1.0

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
        # laps behind it (the lap it comes out on does not count): short in a sprint-length race
        # (2 = "in this lap" called at the next line: one more lap behind it, then green)
        self.sc_laps_left = 2 if self.race.laps <= 30 else self.rng.randint(2, 3) + 1
        self._unlap_called = False
        self._waits = 0
        self._late_call = False
        self.sc_in = False
        self._cancel_moves()
        self.race.emit("sc", "SAFETY CAR DEPLOYED")

    def _in_this_lap(self) -> None:
        """The Safety Car comes in at the end of the lap the leader is on (or just starting)."""
        L = self.race.track.length
        self.restart_s = (int(self.race.order()[0].s // L) + 1) * L
        self._set(SC_IN, 0.0)
        self.race.emit("sc", "SAFETY CAR IN THIS LAP")

    def _restart(self) -> None:
        self._set(GREEN, 0.0)
        self.race.emit("green", "GREEN FLAG: RESTART!")

    def _set(self, mode: str, until: float) -> None:
        self.mode, self.mode_until = mode, until
        self.history.append((self.race.t, mode))

    def _cancel_moves(self) -> None:
        """Moves in progress are off. A car caught alongside the one it was passing tucks back in
        behind it, so the order stays frozen (two cars level would swap back and forth)."""
        for c in self.race.cars:
            if c.manoeuvre and c.status == "RUN":
                a = self.race.car(c.manoeuvre[0])
                if a.status == "RUN" and abs(c.s - a.s) < 8.0:
                    c.s = min(c.s, a.s - 1.0)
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
                self._chasing = self._adrift(lead)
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
            # waiting at the line for the queue to form up: if it does before the leader is
            # through sector 2, the Safety Car can still come in at the end of this lap
            if self.mode == SC and self._late_call and lead:
                if (lead.s % race.track.length) >= race.track.sector_starts[2]:
                    self._late_call = False
                elif not (self.unlapping or self._chasing):
                    self._late_call = False
                    self.sc_laps_left -= 1
                    if self.sc_laps_left <= 1:
                        self._in_this_lap()
            if self.mode == SC_IN:
                sc = self.sc_s()
                if sc is not None and sc >= self.restart_s - race._lane_m:
                    self.sc_in = True           # into the pit lane, and not seen again
                if race.order()[0].s + self.nose_m >= self.restart_s:
                    self._restart()
        else:
            self.sc_leader = None
            self.unlapping.clear()
            self._chasing.clear()

    def leader_line(self) -> None:
        """The race leader has crossed the line."""
        race = self.race
        self._late_call = False
        if self.mode == SC:
            if self._unlap_called and (self.unlapping or self._chasing) and self._waits < SC_MAX_WAIT_LAPS:
                self._waits += 1
                self._late_call = True      # ...but it can still decide to come in up to the end of S2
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
                self._in_this_lap()
        elif self.mode == SC_IN:
            self._restart()                     # (normally called by update, at its nose)
