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
MIN_SECTOR_M = 450         # corners in quick succession share one marshal sector (one flag post)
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
SC_MAX_WAIT_LAPS = 2       # extra laps the Safety Car waits for stragglers, at most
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
    """Corner sectors from the braking zones, straights in between. Overlapping or close corners
    become one sector, and short sections run together, so there are few posts (Nige: not too
    many flag markers) but each yellow still covers the stretch around its incident."""
    from .zones import LEAD_IN_M
    if not zones:
        return [Sector("LAP", "straight", 0, 0, n // 2)], [0] * n
    base = min((z.brake_i - LEAD_IN_M) % n for z in zones)
    # corners as [start, end, names] in lap metres from base, unwrapped so end may pass n
    spans = []
    for z in zones:
        a = ((z.brake_i - LEAD_IN_M) % n - base) % n
        b = a + (z.apex_i + CORNER_EXIT_M - (z.brake_i - LEAD_IN_M)) % n
        spans.append([a, b, [z.name]])
    spans.sort()
    corners: list[list] = []
    for a, b, nm in spans:                       # overlapping or near-touching corners: one sector
        if corners and a <= corners[-1][1] + MIN_STRAIGHT_M:
            c = corners[-1]
            c[1] = max(c[1], b)
            c[2] += [x for x in nm if x not in c[2]]
        else:
            corners.append([a, b, nm])
    if len(corners) > 1 and corners[-1][1] + MIN_STRAIGHT_M >= n + corners[0][0]:
        last = corners.pop()                     # wraps round into the first corner
        corners[0] = [last[0] - n, max(corners[0][1], last[1] - n), last[2] + [x for x in corners[0][2] if x not in last[2]]]
    # sections: corner, straight, corner, ... (lap metres from base)
    secs = []                                    # [start, end, kind, names]
    for k, (a, b, nm) in enumerate(corners):
        secs.append([a, b, "corner", nm])
        na = corners[(k + 1) % len(corners)][0] + (n if k == len(corners) - 1 else 0)
        if na > b:
            secs.append([b, na, "straight", []])
    # run the shortest section into its shorter neighbour until every section is a decent length:
    # fewer posts, and each sector still a sensible stretch either side of its incident
    merged = [list(x) for x in secs]
    while len(merged) > 3:
        k = min(range(len(merged)), key=lambda q: merged[q][1] - merged[q][0])
        if merged[k][1] - merged[k][0] >= MIN_SECTOR_M:
            break
        p, q = (k - 1) % len(merged), (k + 1) % len(merged)
        ln = lambda x: merged[x][1] - merged[x][0]
        j2 = p if ln(p) <= ln(q) else q
        a, b = (j2, k) if j2 == p else (k, j2)          # a comes just before b round the lap
        A, B = merged[a], merged[b]
        span_b = B[1] - B[0]
        joined = [A[0], A[0] + (A[1] - A[0]) + span_b, "corner" if "corner" in (A[2], B[2]) else "straight",
                  A[3] + [x for x in B[3] if x not in A[3]]]
        merged[a] = joined
        del merged[b]
    out: list[Sector] = []
    names = [nm for _, _, _, nm in merged]
    for k, (a, b, kind, nm) in enumerate(merged):
        if nm:
            name = nm[0] if len(nm) == 1 else f"{nm[0]}/{nm[-1][1:]}"
        else:                                    # a straight: named by the turns either side
            before = next((names[(k - d) % len(merged)] for d in range(1, len(merged)) if names[(k - d) % len(merged)]), ["T?"])
            after = next((names[(k + d) % len(merged)] for d in range(1, len(merged)) if names[(k + d) % len(merged)]), ["T?"])
            name = f"{before[-1]}-{after[0]}"
        start, end = (base + round(a)) % n, (base + round(b)) % n
        out.append(Sector(name, kind, start, end, (start + round((b - a) / 2)) % n))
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
        self.sectors, self._smap = marshal_sectors(tr.n, race.zones)
        self.yellow_until = [0.0] * len(self.sectors)
        self.mode = GREEN
        self.mode_until = 0.0
        self.sc_laps_left = 0
        self.sc_leader: int | None = None
        self.unlapping: set[int] = set()
        self._chasing: set[int] = set()
        self._unlap_called = False
        self._waits = 0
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
        self._waits = 0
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
                # still catching up: a big hole to the car ahead, judged car by car, not by slot
                # down the whole queue (a long queue concertinas and never looked formed up).
                # Gaps in time, not metres: in metres they stretch on the straights and close
                # in the slow bends, so they are compared with the queue's typical time gap.
                tg = [(c, (a.s - c.s) / max(c.v, 10.0)) for a, c in zip(q, q[1:])]
                typical = sorted(g for _, g in tg)[len(tg) // 2] if tg else 0.0
                limit = max(2.0 * typical, typical + 2.0)
                self._chasing = {c.number for c, g in tg
                                 if g > limit and (lead.s - c.s < L or c.number in self.unlapping)}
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
            if self._unlap_called and (self.unlapping or self._chasing) and self._waits < SC_MAX_WAIT_LAPS:
                self._waits += 1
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
