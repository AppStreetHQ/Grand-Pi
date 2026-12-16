"""Race engine: fixed-step (default 50 Hz) simulation of a full race.

Each car follows its own precomputed speed profile (car + driver + track), scaled per lap by
driver consistency, fuel load and tyre wear. Cars interact when they close up: dirty air costs
corner speed, and a car can only get past at a braking zone (see zones.py: rated by the size of
the stop and the straight before it), with the odds set by the zone, the speed delta (slipstream),
the attacker's overtaking vs the defender's defending, late-braking skill, and how racy the attacker is. Drivers who choke make more mistakes under pressure.

The engine is deterministic for a given seed and never looks at the renderer.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from .entities import Entry
from .physics import speed_profile
from .track import Track
from .zones import find_zones, reference_profile

POINTS = [25, 18, 15, 12, 10, 8, 6, 4, 2, 1]

FUEL_START_KG = 105.0
FUEL_PACE_PER_KG = 0.00030     # speed factor lost per kg of fuel
TYRE_WEAR_PER_LAP = 0.00045    # speed factor lost per lap on the same tyres (no pits in v1)
MIN_GAP_M = 7.0                # closest a car can follow without being alongside (m, at low speed)
MIN_GAP_S = 0.30               # ...and in time at speed
DIRTY_AIR_S = 1.0              # following closer than this costs corner speed
DIRTY_AIR_LOSS = 0.012         # max corner speed lost in dirty air
PASS_TIME_S = 2.0              # window for a committed move (cars alongside)
PASS_BOOST = 0.025             # attacker gain / defender loss while alongside
ATTEMPT = 0.24                 # chance per braking zone that a driver right behind has a look (x zone factor)
ATTEMPT_ZONE_MIN = 0.25        # zone factor for attempts = MIN + (1 - MIN) * zone rating
PASS_ZONE = 0.22               # chance an attempted move sticks when evenly matched, x zone rating
PASS_PER_MS = 0.15             # + per m/s of speed advantage
PASS_BRAKE = 2.5               # + per unit of braking-skill advantage, x zone speed drop (late braking)
PASS_CRAFT = 0.60              # + per unit of (attacker overtaking - defender defending), ratings / 100
CONTACT = 0.06                 # chance a failed move ends in contact (scaled by raciness and skill)
ATTACK_S = 0.6                 # within this many seconds a follower can attempt a move
SLIP_S = 1.0                   # slipstream range (s)
SLIP_GAIN = 0.025              # max straight-line speed gain in the tow
GAP_BIN_M = 5.0
QUALI_NOISE = 0.0025             # std-dev of the 'qualifying' pace grid

RUNNING, FINISHED, DNF = "RUN", "FIN", "DNF"


@dataclass
class Event:
    t: float
    kind: str
    text: str
    cars: tuple = ()


@dataclass
class CarState:
    entry: Entry
    profile: list[float]
    grid_pos: int
    s: float                       # total distance from the start/finish line (negative on the grid)
    v: float = 0.0
    status: str = RUNNING
    laps: int = 0                  # completed laps
    lap_start: float = 0.0
    last_lap: float | None = None
    best_lap: float | None = None
    sector: int = 0
    sector_start: float = 0.0
    cur_sectors: list = field(default_factory=lambda: [None, None, None])
    last_sectors: list = field(default_factory=lambda: [None, None, None])
    best_sectors: list = field(default_factory=lambda: [None, None, None])
    pace: float = 1.0              # this lap's consistency factor
    dirty: float = 0.0             # dirty-air loss applied next tick
    error_at: float | None = None  # lap distance of a pending mistake this lap
    error_until: float = 0.0
    error_crash: bool = False
    fail_at: float | None = None   # lap distance of a pending mechanical failure this lap
    manoeuvre: tuple | None = None  # (defender number, time the move must be done by)
    slip: float = 0.0
    pass_extra: float = 0.0
    zone: int = -1                 # overtaking zone the car is in (-1 = none)
    finish_time: float | None = None
    dnf_reason: str = ""
    lateral: float = 0.0           # for the renderer: -1..1 across the track
    started: bool = False

    @property
    def code(self) -> str:
        return self.entry.driver.code

    @property
    def number(self) -> int:
        return self.entry.number


class Race:
    def __init__(self, track: Track, entries: list[Entry], laps: int | None = None, seed: int = 1,
                 grid: list[int] | str = "pace", hz: int = 50):
        self.track = track
        self.laps = laps or track.default_laps
        self.seed = seed
        self.rng = random.Random(seed)
        self.dt = 1.0 / hz
        self.t = 0.0
        self.events: list[Event] = []
        self.chequered = False
        self.finished = False
        self.fastest: tuple[float, int, int] | None = None   # (time, car number, lap)
        self.best_sector_overall = [None, None, None]
        L = track.length
        by_num = {e.number: e for e in entries}
        mass = 800.0 + FUEL_START_KG / 2   # profiles at mid-race fuel; fuel effect applied as a factor
        profiles = {e.number: speed_profile(track, e.team.physics(), mass, e.driver.corner_skill,
                                            e.driver.brake_skill) for e in entries}
        if grid == "random":
            order = self._random_grid(entries)
        elif grid == "pace":
            order = self._pace_grid(entries, profiles)
        else:
            order = list(grid)
        self.grid_order = order
        g = track.grid
        self.cars: list[CarState] = []
        for pos, num in enumerate(order):
            e = by_num[num]
            prof = profiles[num]
            s0 = -(g.get("first_slot_m", 6.0) + pos * g.get("spacing_m", 8.0))
            c = CarState(e, prof, pos + 1, s0)
            c.lateral = -0.5 if pos % 2 == 0 else 0.5
            self.cars.append(c)
        self._pos: dict[int, int] = {}
        self._samples: list[list[int]] = []
        self._next_sample = 1.0
        self._reported: set[tuple[int, int]] = set()
        self._first_arrival: list[float] = [math.inf] * int((self.laps + 1) * L / GAP_BIN_M + 10)
        self._by_num = {c.number: c for c in self.cars}
        self.zones, self._zmap = find_zones(reference_profile(list(profiles.values())))
        self.zone_stats = [[0, 0] for _ in self.zones]   # per zone: [attempts, successful moves]
        self._move_zone: dict[tuple[int, int], int] = {}
        for c in self.cars:
            self._new_lap_rolls(c)
        self.emit("start", f"LIGHTS OUT AT {track.name.upper()}!")

    # ------------------------------------------------------------------ helpers
    def _pace_grid(self, entries: list[Entry], profiles: dict) -> list[int]:
        """Stand-in for qualifying: ideal lap time with a little noise for the driver's day."""
        from .physics import lap_time
        times = {}
        for e in entries:
            noise = self.rng.gauss(0.0, QUALI_NOISE + e.driver.lap_sigma)
            times[e.number] = lap_time(profiles[e.number]) * (1 + noise)
        return sorted(times, key=times.get)

    def _random_grid(self, entries: list[Entry]) -> list[int]:
        nums = [e.number for e in entries]
        self.rng.shuffle(nums)
        return nums

    def emit(self, kind: str, text: str, cars: tuple = ()) -> None:
        self.events.append(Event(round(self.t, 3), kind, text, cars))

    def car(self, number: int) -> CarState:
        return self._by_num[number]

    def _new_lap_rolls(self, c: CarState) -> None:
        d, L, rng = c.entry.driver, self.track.length, self.rng
        c.pace = 1.0 + rng.gauss(0.0, d.lap_sigma)
        err = d.error_per_lap * (d.choke if c.laps > 0 and self._under_pressure(c) else 1.0)
        c.error_at = rng.uniform(0.05, 0.95) * L if rng.random() < err else None
        c.error_crash = rng.random() < 0.07
        c.fail_at = rng.uniform(0, L) if rng.random() < c.entry.team.failure_per_lap else None

    def _target(self, c: CarState, lap_s: float) -> float:
        i = self.track.idx(lap_s)
        v = c.profile[i] * c.pace
        fuel = max(0.0, FUEL_START_KG * (1 - c.laps / self.laps))
        v *= 1.0 - FUEL_PACE_PER_KG * (fuel - FUEL_START_KG / 2)
        v *= 1.0 - TYRE_WEAR_PER_LAP * c.laps
        if abs(self.track.curvature[i]) > 0.004:
            v *= 1.0 - c.dirty
        if self.t < c.error_until:
            v *= 0.55
        return v

    def _attempts(self, c: CarState, a: CarState, gap_t: float, rating: float = 1.0) -> bool:
        """Does the follower have a go? Racy drivers try more, especially late on or for the win."""
        d = c.entry.driver
        closeness = 1.0 - gap_t / ATTACK_S
        willing = 0.5 + d.raciness
        pos = self._pos.get(c.number, 22)
        late = c.laps >= 0.75 * self.laps
        if late or pos <= 3:
            willing *= 1.0 + d.raciness          # racers go for it
            if pos <= 10 and d.raciness < 0.6:
                willing *= 0.7                   # points collectors bank the result
        zone = ATTEMPT_ZONE_MIN + (1 - ATTEMPT_ZONE_MIN) * rating   # nobody fancies a move into a kink
        return self.rng.random() < ATTEMPT * closeness * willing * zone

    def _failed_move(self, c: CarState, a: CarState) -> None:
        d = c.entry.driver
        risk = CONTACT * (0.5 + d.raciness) * (1.2 - d.attack)
        r = self.rng.random()
        if r < risk * 0.08:
            self._retire(c, "collision")
            if self.rng.random() < 0.3:
                self._retire(a, "collision damage")
        elif r < risk:
            c.error_until = self.t + self.rng.uniform(2.0, 4.0)
            self.emit("contact", f"CONTACT! {c.code} TRIES A MOVE ON {a.code} AND SPINS", (c.number, a.number))
        else:
            c.error_until = self.t + 0.25           # lifted / ran slightly wide

    def _under_pressure(self, c: CarState) -> bool:
        L = self.track.length
        for o in self.cars:
            if o is c or o.status != RUNNING:
                continue
            behind = (c.s - o.s) % L
            if behind < L / 2 and behind / max(o.v, 1.0) < 1.0 and o.s < c.s:
                return True
        pos = self._pos.get(c.number, 22)
        return pos <= 3 and c.laps >= self.laps - 10

    # ------------------------------------------------------------------ main step
    def step(self) -> None:
        if self.finished:
            return
        dt, L, rng, tr = self.dt, self.track.length, self.rng, self.track
        t_prev = self.t
        self.t += dt
        running = [c for c in self.cars if c.status == RUNNING]

        # 1. free motion
        defenders = {m.manoeuvre[0] for m in running if m.manoeuvre and self.t < m.manoeuvre[1]}
        new_s: dict[int, float] = {}
        new_v: dict[int, float] = {}
        free_v: dict[int, float] = {}
        for c in running:
            if not c.started:
                if self.t < c.entry.driver.reaction:
                    new_s[c.number], new_v[c.number], free_v[c.number] = c.s, 0.0, 0.0
                    continue
                c.started = True
            lap_s = c.s % L
            target = self._target(c, lap_s) * (1 + c.slip)
            if c.number in defenders:
                target *= 1.0 - PASS_BOOST / 2
            if target >= c.v:
                v = min(target, c.v + c.entry.team.physics().accel(c.v, 850.0, tr.grip) * dt)
            else:
                v = target
            if c.manoeuvre and self.t < c.manoeuvre[1]:
                v_move = v + c.pass_extra   # extra closing speed to complete a committed move
            else:
                v_move = v
            free_v[c.number] = v
            new_v[c.number] = v
            new_s[c.number] = c.s + v_move * dt

        # 2. interactions, resolved front-to-back in physical (on-track) order
        phys = sorted(running, key=lambda c: new_s[c.number] % L, reverse=True)
        if len(phys) > 1:
            # start at the car with the largest gap in front of it so its leader is already resolved
            k0 = max(((new_s[phys[k - 1].number] - new_s[c.number]) % L, k) for k, c in enumerate(phys))[1]
            seq = phys[k0:] + phys[:k0]
            for k in range(1, len(seq)):
                c, a = seq[k], seq[k - 1]
                if not c.started:
                    continue
                dist = (new_s[a.number] - new_s[c.number]) % L
                vc = max(new_v[c.number], 1.0)
                gap_t = dist / vc
                lap_s = new_s[c.number] % L
                i = tr.idx(lap_s)
                cornering = abs(tr.curvature[i]) > 0.004
                zone = self._zmap[i]
                entering = zone >= 0 and zone != c.zone
                c.zone = zone
                # dirty air in corners, slipstream on straights
                c.dirty = DIRTY_AIR_LOSS * (1 - gap_t / DIRTY_AIR_S) if gap_t < DIRTY_AIR_S else 0.0
                c.slip = SLIP_GAIN * (1 - gap_t / SLIP_S) if (gap_t < SLIP_S and not cornering) else 0.0
                man = c.manoeuvre
                if man and man[0] == a.number:
                    if self.t < man[1]:
                        continue  # alongside and committed: no blocking between this pair
                    c.manoeuvre = None
                if a.manoeuvre and a.manoeuvre[0] == c.number and self.t < a.manoeuvre[1]:
                    continue
                min_gap = max(MIN_GAP_M, MIN_GAP_S * vc)
                if dist > L / 2 or gap_t > ATTACK_S:
                    continue
                lapping = c.s > a.s + L / 2      # c is a lap (or more) ahead of a: blue flags
                d_c, d_a = c.entry.driver, a.entry.driver
                if lapping:
                    p = 0.25 if dist < min_gap * 1.5 else 0.0
                else:
                    p = 0.0
                    zn = self.zones[zone] if entering else None
                    if zn and self._attempts(c, a, gap_t, zn.rating):   # one look per braking zone
                        self.zone_stats[zone][0] += 1
                        adv = self._target(c, lap_s) * (1 + c.slip) - self._target(a, new_s[a.number] % L)
                        p = (zn.rating * (PASS_ZONE + PASS_PER_MS * max(0.0, adv))   # tow only pays off into a real stop
                             + PASS_CRAFT * (d_c.attack - d_a.defence)
                             + PASS_BRAKE * (d_c.brake_skill - d_a.brake_skill) * zn.drop)
                        p = max(0.02, min(0.9, p))
                        if rng.random() >= p:
                            self._failed_move(c, a)
                            p = 0.0
                        else:
                            self.zone_stats[zone][1] += 1
                            self._move_zone[(c.number, a.number)] = zone
                            p = 1.0
                if p > 0 and (p >= 1.0 or rng.random() < min(p, 0.6)):
                    c.manoeuvre = (a.number, self.t + PASS_TIME_S)
                    c.pass_extra = (dist + MIN_GAP_M + 4.0) / PASS_TIME_S
                    c.lateral, a.lateral = 0.5, -0.5
                    continue
                if dist >= min_gap:
                    continue
                # blocked: hold station behind
                if dist < min_gap:   # use the on-track distance: a may be on a different lap
                    new_s[c.number] = max(c.s, new_s[c.number] - (min_gap - dist))
                new_v[c.number] = min(new_v[c.number], new_v[a.number])

        # 3. commit motion, timing lines, incidents
        for c in running:
            if c.status != RUNNING:
                continue   # retired in an incident this tick
            s0, s1 = c.s, new_s[c.number]
            c.v = new_v[c.number]
            c.s = s1
            if not (c.manoeuvre and self.t < c.manoeuvre[1]):
                c.lateral *= 0.97
            if s1 <= s0:
                continue
            self._cross_lines(c, s0, s1, t_prev)
            if c.status != RUNNING:
                continue
            lap_s0, lap_s1 = s0 % L, s1 % L
            if c.error_at is not None and lap_s0 <= c.error_at < lap_s1 and c.laps >= 1:
                c.error_at = None
                if c.error_crash:
                    self._retire(c, "crashed out")
                else:
                    c.error_until = self.t + rng.uniform(1.2, 3.5)
                    self.emit("error", f"{c.code} RUNS WIDE AND LOSES TIME", (c.number,))
            if c.fail_at is not None and lap_s0 <= c.fail_at < lap_s1 and c.laps >= 0 and c.s > 0:
                c.fail_at = None
                self._retire(c, rng.choice(["engine failure", "gearbox failure", "hydraulics", "power unit"]))

        # 4. gaps bookkeeping (first car to reach each distance bin)
        fa = self._first_arrival
        for c in running:
            if c.status == RUNNING and c.s > 0:
                b = int(c.s / GAP_BIN_M)
                while b >= 0 and fa[b] == math.inf:
                    fa[b] = self.t
                    b -= 1

        # 5. overtakes = race-order swaps among running cars
        if self.t >= self._next_sample:
            self._pos = {c.number: i + 1 for i, c in enumerate(self.order())}
        self._update_order()
        if all(c.status != RUNNING for c in self.cars):
            self._finish_race()

    def _cross_lines(self, c: CarState, s0: float, s1: float, t_prev: float) -> None:
        L = self.track.length
        starts = self.track.sector_starts
        for k in range(int(math.floor(s0 / L)), int(math.floor(s1 / L)) + 1):
            for si, off in enumerate(starts):
                b = k * L + off
                if not (s0 < b <= s1):
                    continue
                tc = t_prev + self.dt * (b - s0) / (s1 - s0)
                if b <= 0:
                    continue  # leaving the grid / crossing the line at the start
                prev = (si - 1) % 3
                sec_t = tc - c.sector_start
                c.sector_start = tc
                c.cur_sectors[prev] = sec_t
                if c.laps >= 1 or prev > 0 or k >= 1:
                    self._sector_done(c, prev, sec_t)
                if si == 0:
                    self._lap_done(c, tc)
                    if c.status != RUNNING:
                        return

    def _sector_done(self, c: CarState, si: int, sec_t: float) -> None:
        if c.laps == 0:
            return  # lap 1 from a standing start isn't representative
        if c.best_sectors[si] is None or sec_t < c.best_sectors[si]:
            c.best_sectors[si] = sec_t
        if self.best_sector_overall[si] is None or sec_t < self.best_sector_overall[si][0]:
            self.best_sector_overall[si] = (sec_t, c.number)

    def _lap_done(self, c: CarState, tc: float) -> None:
        lap_t = tc - c.lap_start
        c.lap_start = tc
        c.laps += 1
        c.last_lap = lap_t
        c.last_sectors = c.cur_sectors[:]
        c.cur_sectors = [None, None, None]
        if c.laps >= 2:  # ignore the standing-start lap for records
            if c.best_lap is None or lap_t < c.best_lap:
                c.best_lap = lap_t
            if self.fastest is None or lap_t < self.fastest[0]:
                had = self.fastest is not None
                self.fastest = (lap_t, c.number, c.laps)
                if had:
                    self.emit("fastest", f"FASTEST LAP: {c.code} {fmt_lap(lap_t)}", (c.number,))
        leader = self.order()[0]
        if not self.chequered and c.laps >= self.laps:
            self.chequered = True
            self.emit("chequered", f"CHEQUERED FLAG! {c.code} WINS THE {self.track.name.upper()}", (c.number,))
        if self.chequered:
            c.status = FINISHED
            c.finish_time = tc
            return
        if c is leader:
            if c.laps == self.laps - 1:
                self.emit("lastlap", f"FINAL LAP! {c.code} LEADS", (c.number,))
            elif c.laps % 10 == 0:
                self.emit("leader", f"LAP {c.laps + 1}/{self.laps}: {c.code} LEADS", (c.number,))
        self._new_lap_rolls(c)

    def _retire(self, c: CarState, reason: str) -> None:
        c.status = DNF
        c.dnf_reason = reason
        c.v = 0.0
        self.emit("dnf", f"{c.code} IS OUT: {reason.upper()}", (c.number,))

    def _update_order(self) -> None:
        """Report overtakes from order samples taken once a second, confirmed over two samples,
        so side-by-side moments and failed moves don't spam the feed."""
        if self.t < self._next_sample:
            return
        self._next_sample += 1.0
        sample = [c.number for c in self.order() if c.status == RUNNING]
        hist = self._samples
        hist.append(sample)
        if len(hist) > 3:
            hist.pop(0)
        if len(hist) < 3 or self.t < 4.0:
            return
        p0 = {n: i for i, n in enumerate(hist[0])}
        p1 = {n: i for i, n in enumerate(hist[1])}
        p2 = {n: i for i, n in enumerate(hist[2])}
        for n in hist[2]:
            if n not in p0 or n not in p1:
                continue
            for m in hist[2]:
                if m == n or m not in p0 or m not in p1:
                    continue
                if p0[m] < p0[n] and p1[n] < p1[m] and p2[n] < p2[m] and \
                        not (len(hist[0]) > 0 and p0[m] < p0[n] and p0.get(n, 0) - p0.get(m, 0) > 3):
                    if (n, m) in self._reported:
                        continue
                    self._reported.add((n, m))
                    self._reported.discard((m, n))
                    c, o = self._by_num[n], self._by_num[m]
                    pos = self.order().index(c) + 1
                    z = self._move_zone.pop((n, m), None)
                    where = f" INTO {self.zones[z].name}" if z is not None else ""
                    self.emit("overtake", f"OVERTAKE! {c.code} PASSES {o.code} FOR P{pos}{where}", (n, m))

    def _finish_race(self) -> None:
        self.finished = True
        res = self.results()
        if res and res[0]["status"] == FINISHED:
            self.emit("result", f"{res[0]['code']} WINS, {res[1]['code']} P2, {res[2]['code']} P3")

    # ------------------------------------------------------------------ queries
    def order(self) -> list[CarState]:
        """Live race order: finished cars by laps then time, running by distance, DNFs last."""
        L = self.track.length

        def key(c: CarState):
            if c.status == FINISHED:
                return (0, -c.laps, c.finish_time)
            if c.status == RUNNING:
                return (0, -(c.s / L), 0.0) if not self.chequered else (0, -c.laps - (c.s % L) / L, 1e12)
            return (1, -c.s, 0.0)
        return sorted(self.cars, key=key)

    def gap_to_leader(self, c: CarState) -> tuple[float | None, int]:
        """(seconds behind leader, laps behind). Laps > 0 means show '+N LAP'."""
        order = self.order()
        lead = order[0]
        L = self.track.length
        if c is lead:
            return (0.0, 0)
        if c.status == FINISHED and lead.status == FINISHED:
            if c.laps < lead.laps:
                return (None, lead.laps - c.laps)
            return (c.finish_time - lead.finish_time, 0)
        laps_down = int((lead.s - c.s) // L) if c.status == RUNNING else 0
        if laps_down >= 1:
            return (None, laps_down)
        if c.s <= 0:
            return (None, 0)
        b = int(c.s / GAP_BIN_M)
        fa = self._first_arrival[b] if b < len(self._first_arrival) else math.inf
        if fa == math.inf:
            return (0.0, 0)
        now = c.finish_time if c.status == FINISHED else self.t
        return (max(0.0, now - fa), 0)

    def tower(self) -> list[dict]:
        """Rows for the timing tower / live timing page."""
        rows = []
        prev_gap = 0.0
        for pos, c in enumerate(self.order(), start=1):
            gap, laps_down = self.gap_to_leader(c)
            interval = None
            if gap is not None and prev_gap is not None:
                interval = max(0.0, gap - prev_gap)
            rows.append(dict(
                pos=pos, number=c.number, code=c.code, name=c.entry.driver.name, team=c.entry.team.name,
                colour=c.entry.team.primary, status=c.status, laps=c.laps, gap=gap, laps_down=laps_down,
                interval=interval if pos > 1 else None, last_lap=c.last_lap, best_lap=c.best_lap,
                fastest=self.fastest is not None and self.fastest[1] == c.number,
                dnf_reason=c.dnf_reason))
            prev_gap = gap
        return rows

    def results(self) -> list[dict]:
        rows = self.tower()
        for i, r in enumerate(rows):
            r["points"] = POINTS[i] if i < len(POINTS) and r["status"] == FINISHED else 0
        return rows

    def leader_lap(self) -> int:
        return min(self.laps, self.order()[0].laps + 1)

    def run(self, until: float | None = None) -> None:
        while not self.finished and (until is None or self.t < until):
            self.step()


def fmt_lap(t: float | None) -> str:
    if t is None:
        return "-"
    m, s = divmod(t, 60)
    return f"{int(m)}:{s:06.3f}"


def fmt_gap(r: dict, interval: bool = False) -> str:
    if r["status"] == DNF:
        return "OUT"
    if r["pos"] == 1:
        return "INTERVAL" if interval else "LEADER"
    if r["laps_down"]:
        return f"+{r['laps_down']} LAP" + ("S" if r["laps_down"] > 1 else "")
    v = r["interval"] if interval else r["gap"]
    return "-" if v is None else f"+{v:.3f}"
