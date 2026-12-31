"""Team radio: short driver (and pit wall) messages, triggered only by what is happening in the
race (contact, damage, being held up, tyres fading late on, a win), never invented.

Kept occasional: at most one message every RADIO_GAP_S of real time, except the important ones
(contact, damage, retirement, the win), and each kind of moan only so often per driver. Phrases
are picked with a per-race random stream, so a replayed seed gives the same radio. The sim is
not touched: this only reads it.
"""
from __future__ import annotations

import random

from ..sim.race import RUNNING, Race
from ..sim.weather import SLICKS

RADIO_GAP_S = 45.0        # least real time between routine messages
RADIO_MIN_S = 6.0         # a message stays up at least this long...
RADIO_MAX_S = 20.0        # ...and at most this long
STALE_S = 8.0             # don't air things that happened more than this long ago (race seconds)
HELD_UP_S = 25.0          # race seconds stuck right behind someone before complaining
HELD_GAP_S = 0.9          # "right behind" = the very next car ahead, this close (seconds)
TYRES_WORN = 0.95         # tyre wear (1.0 = a set's life) from which a driver can say they're gone

LINES = {
    "hit": ["{X} JUST TORPEDOED ME!", "WHAT WAS {X} DOING?!", "{X} HIT ME. THAT HAS TO BE A PENALTY",
            "{X} LEFT ME NO ROOM AT ALL", "DID YOU SEE THAT? {X} JUST PUNTED ME"],
    "hitter": ["SORRY, I LOCKED UP", "THEY TURNED IN ON ME!", "I HAD THE INSIDE, WHERE WERE THEY GOING?"],
    "passed": ["{X} PUSHED ME WIDE THERE", "{X} BRAKED SO LATE, HOW DID THEY MAKE THAT CORNER?",
               "{X} FORCED ME OFF THE TRACK!", "OK, {X} WAS JUST QUICKER"],
    "wing": ["FRONT WING'S BROKEN, I'VE GOT UNDERSTEER", "I'VE LOST PART OF THE WING"],
    "floor": ["SOMETHING'S BROKEN, THE CAR FEELS STRANGE", "I THINK THE FLOOR'S DAMAGED"],
    "box": ["BOX! BOX! BOX!", "BOX THIS LAP. WE'LL CHANGE THE NOSE", "BOX, BOX. NEW NOSE READY"],
    "boxnow": ["BOX! BOX! BOX!"],
    "boxtyres": ["BOX THIS LAP FOR TYRES", "BOX, BOX. FRESH TYRES READY", "BOX THIS LAP. TYRES ARE READY"],
    "boxwets": ["BOX THIS LAP FOR WETS", "BOX, BOX. WET TYRES READY", "IT'S TOO WET FOR SLICKS. BOX NOW"],
    "boxslicks": ["BOX THIS LAP FOR SLICKS", "TRACK'S DRYING. BOX, BOX FOR SLICKS", "BOX, BOX. SLICKS ARE READY"],
    "rain": ["IT'S RAINING OUT HERE!", "RAIN ON MY VISOR. THE TRACK'S GOING", "IT'S GETTING REALLY SLIPPERY"],
    "aqua": ["I'VE GOT NO GRIP ON SLICKS! I NEED WETS", "THIS IS UNDRIVABLE ON SLICKS", "IT'S LIKE ICE OUT HERE! GET ME WETS"],
    "wetsdone": ["THE WETS ARE OVERHEATING", "THESE WETS ARE FALLING APART, IT'S TOO DRY"],
    "stuck": ["COME ON GUYS! WHAT HAPPENED?", "WHAT WAS THAT?! I SAT THERE FOREVER",
              "THE WHEEL WOULDN'T COME OFF? UNBELIEVABLE"],
    "stucksorry": ["SORRY, STUCK WHEEL. PUSH NOW", "WHEEL NUT STUCK, SORRY. KEEP PUSHING"],
    "teammate": ["I'M QUICKER THAN {X}. LET ME THROUGH", "TELL {X} TO MOVE OVER",
                 "WHY AM I STUCK BEHIND {X}?"],
    "teamorder": ["{X} IS QUICKER. LET THEM THROUGH", "TEAM ORDERS: LET {X} BY THIS LAP",
                  "PLEASE LET {X} PASS. WE'LL TALK LATER"],
    # pit wall to driver
    "push": ["KEEP PUSHING! GAP TO {X} IS {G}", "{X} IS {G} AHEAD AND YOU'RE CATCHING",
             "GOOD PACE. {X} IS {G} UP THE ROAD"],
    "defend": ["{X} IS RIGHT BEHIND YOU. DEFEND", "WATCH YOUR MIRRORS, {X} IS CLOSE",
               "KEEP IT TIDY, {X} IS ON YOUR GEARBOX"],
    "fastest": ["FASTEST LAP! GREAT JOB", "PURPLE LAP, KEEP IT UP", "THAT'S THE FASTEST LAP OF THE RACE"],
    "lastlap": ["LAST LAP. BRING IT HOME", "FINAL LAP. NO MISTAKES NOW"],
    "sc": ["SAFETY CAR, SAFETY CAR. KEEP THE TYRES WARM", "SAFETY CAR DEPLOYED. STAY CLOSE"],
    "manage": ["WE SEE THE DAMAGE. BRING IT HOME", "DAMAGE CONFIRMED. KEEP IT ON THE ROAD"],
    "held": ["{X} IS SO SLOW IN THE CORNERS", "I CAN'T GET CLOSE IN THE DIRTY AIR",
             "{X} IS ALL OVER THE PLACE"],
    "tyres": ["THESE TYRES ARE GONE, NO GRIP", "REAR TYRES ARE FINISHED", "I'M SLIDING EVERYWHERE"],
    # {G}: where it happened, by the turn numbers on screen ("AT TURN 6", "AFTER TURN 6")
    "crash": ["SORRY GUYS. I'M IN THE WALL {G}", "I LOST IT {G}. I'M OUT, SORRY"],
    "failure": ["I'VE LOST POWER! STOPPING {G}", "ENGINE'S GONE. I'M STOPPING {G}",
                "NO DRIVE! PULLING OVER {G}"],
    # Nige's favourite: once a race, a car its Team Principal runs, tyres going, no stop imminent
    "when": ["WHEN AM I STOPPING?"],
    "deciding": ["WE'RE STILL DECIDING"],
    "tea": ["HAVE A CUP OF TEA WHILE YOU'RE AT IT!"],
    "win": ["GET IN THERE! WHAT A RACE!", "YES! YES! WE DID IT!", "THANK YOU EVERYONE, WHAT A CAR!"],
}
URGENT = {"hit", "wing", "floor", "box", "boxnow", "boxtyres", "boxwets", "boxslicks", "rain", "stuck", "stucksorry", "crash", "failure", "win", "teammate", "teamorder", "lastlap",
          "sc", "manage", "when", "deciding", "tea"}
BOX = {"box", "boxnow", "boxtyres", "boxwets", "boxslicks"}    # calls that stand until the car is in
TEAM = BOX | {"stucksorry", "teamorder", "push", "defend", "fastest", "lastlap", "sc", "manage", "deciding"}   # pit wall speaking
TEA = {"when": "deciding", "deciding": "tea"}             # each line of the exchange brings the next
TEA_WORN = 0.8            # tyre wear from which the driver asks
PUSH_GAIN_S = 0.3         # catching: the gap to the car ahead shrank by this much...
PUSH_OVER_S = 20.0        # ...over this many race seconds
DEFEND_S = 15.0           # race seconds with a car under DEFEND_GAP_S behind before warning
DEFEND_GAP_S = 0.6


class Radio:
    def __init__(self, race: Race):
        self.race = race
        self.rng = random.Random(race.seed * 31 + 7)
        self.seen = 0
        self.current: tuple | None = None     # (code, colour hex, text)
        self.shown_at = -1e9
        self.queue: list[tuple] = []          # (race_t, kind, car, other)
        self.said: dict = {}                  # (kind, number) -> race time last said
        self.held_since: dict[int, tuple] = {}  # number -> (car ahead number, race t)
        self.tyre_moans = 0
        self.wet_moans = 0
        self.tea = False                      # the cup-of-tea exchange has had its one airing
        self.airing: tuple | None = None      # (kind, car, other) behind self.current
        self.gaps: list[tuple] = []           # (race t, {number: (car ahead number, interval)})
        self.follow: dict[int, object] = {}   # asker number -> team-mate told to let them by
        self.pressed_since: dict[int, tuple] = {}   # number -> (car behind number, race t)

    def _add(self, kind, car, other=None, every_s=120.0, extra=""):
        key = (kind, car.number)
        if self.race.t - self.said.get(key, -1e9) < every_s:
            return
        self.said[key] = self.race.t
        self.queue.append((self.race.t, kind, car, other, extra))

    def _events(self):
        race = self.race
        for e in race.events[self.seen:]:
            cars = [race.car(n) for n in e.cars]
            if e.kind == "contact" and len(cars) == 2:
                hitter, hit = cars
                self._add("hit", hit, hitter, every_s=0)
                if self.rng.random() < 0.4:
                    self._add("hitter", hitter, hit, every_s=60)
            elif e.kind == "overtake" and len(cars) == 2 and self.rng.random() < 0.12:
                self._add("passed", cars[1], cars[0], every_s=240)
            elif e.kind == "damage" and cars:
                wing = "WING" in e.text
                self._add("wing" if wing else "floor", cars[0], every_s=0)
                if not wing:
                    self._add("manage", cars[0], every_s=300)
            elif e.kind == "fastest" and cars and self.rng.random() < 0.5:
                self._add("fastest", cars[0], every_s=300)
            elif e.kind == "lastlap" and cars:
                self._add("lastlap", cars[0], every_s=0)
            elif e.kind == "sc":
                lead = race.order()[0]
                if lead.status == RUNNING:
                    self._add("sc", lead, every_s=0)
            elif e.kind == "dnf" and cars:
                c = cars[0]                      # already the car (cars are looked up above)
                where = race.track.where(c.s)
                turn = e.text.split("CRASHED AT T")[-1].split()[0] if "CRASHED AT T" in e.text else ""
                if turn.isdigit():
                    where = f"AT TURN {turn}"    # a crash goes off into the turn it named
                self._add("crash" if "CRASH" in e.text else "failure", c, every_s=0, extra=where)
            elif e.kind == "teamask" and len(cars) == 2:
                self._add("teammate", cars[0], cars[1], every_s=0)
            elif e.kind == "teamorder" and len(cars) == 2:
                # the answer only goes out right after its request has been heard (below)
                self.follow[cars[1].number] = cars[0]
            elif e.kind == "rain" and race.sky == "rain":
                out = [c for c in race.order() if c.status == RUNNING and not c.in_pit]
                if out:
                    self._add("rain", self.rng.choice(out[:8]), every_s=0)
            elif e.kind == "stuck" and cars:
                self._add("stuck" if self.rng.random() < 0.6 else "stucksorry", cars[0], every_s=0)
            elif e.kind == "chequered" and cars:
                self._add("win", cars[0], every_s=0)
        self.seen = len(race.events)

    def _state(self):
        race = self.race
        t = race.t
        for c in race.cars:                 # the Team Principal's Pit now: on air at once, SC or not
            if c.status == RUNNING and not c.in_pit and c.pit_due and getattr(c, "pit_now", False):
                self._add("boxnow", c, every_s=30)
        if race.control.neutralised:
            self.held_since.clear()
            return
        for c in race.cars:
            if c.status != RUNNING or c.in_pit:
                continue
            if c.pit_due and not getattr(c, "pit_now", False):
                kind = "box" if getattr(c, "pit_for", "nose") != "tyres" else "boxtyres" if c.next_compound == c.compound \
                    else "boxwets" if c.next_compound == "wet" else "boxslicks" if c.next_compound in SLICKS and c.compound not in SLICKS else "boxtyres"
                self._add(kind, c, every_s=600)
            if race.weather is not None and self.wet_moans < 4 and c.v > 0:
                on_slicks = c.compound in SLICKS and race.wet > 0.4
                cooked = c.compound == "wet" and race.wet < 0.1 and c.tyre > 0.8
                if (on_slicks or cooked) and self.rng.random() < 0.0015:
                    self.wet_moans += 1
                    self._add("aqua" if on_slicks else "wetsdone", c, every_s=10_000)
            ah = c.ahead
            if ah and ah[1] < HELD_GAP_S and ah[0].status == RUNNING:
                a = ah[0]
                since = self.held_since.get(c.number)
                if since is None or since[0] != a.number:
                    self.held_since[c.number] = (a.number, t)
                elif t - since[1] > HELD_UP_S and t > 90.0:
                    mate = a.entry.team is c.entry.team or a.entry.team.name == c.entry.team.name
                    if not mate and self.rng.random() < 0.01:   # team-mates: see the sim's team orders
                        self._add("held", c, a, every_s=900)
            else:
                self.held_since.pop(c.number, None)
            self._pressed(c, t)
            if not self.tea and getattr(c, "managed", False) and self._not_stopping(c) \
                    and c.tyre >= TEA_WORN and c.laps + 3 < race.laps and self.rng.random() < 0.003:
                self.tea = True
                self._add("when", c, every_s=0)
            if getattr(c, "tyre", 0.0) >= TYRES_WORN and c.behind_t < 0.8 and self.tyre_moans < 3 \
                    and self.rng.random() < 0.0015:
                self.tyre_moans += 1
                self._add("tyres", c, every_s=10_000)

    def _pressed(self, c, t):
        """A car sitting right on c's gearbox for a while: the pit wall warns c."""
        b = next((x for x in self.race.cars if x.ahead and x.ahead[0] is c and x.status == RUNNING
                  and x.ahead[1] < DEFEND_GAP_S), None) if c.behind_t < DEFEND_GAP_S else None
        if b is None:
            self.pressed_since.pop(c.number, None)
            return
        since = self.pressed_since.get(c.number)
        if since is None or since[0] != b.number:
            self.pressed_since[c.number] = (b.number, t)
        elif t - since[1] > DEFEND_S and self.rng.random() < 0.0005:
            self._add("defend", c, b, every_s=400)

    def _catching(self):
        """Every few seconds, note each car's interval to the car ahead; one that has closed in
        clearly over the last PUSH_OVER_S (and is not yet in the fight) is told to keep pushing."""
        race = self.race
        if race.control.neutralised or race.t < 120.0:
            self.gaps.clear()
            return
        if self.gaps and race.t - self.gaps[-1][0] < 5.0:
            return
        rows = race.tower()
        now, prev = {}, None
        for r in rows:
            if prev is not None and r["status"] == RUNNING and not r["pit"] and r["interval"] is not None \
                    and not r["laps_down"]:
                now[r["number"]] = (prev, r["interval"])
            prev = r["number"]
        self.gaps.append((race.t, now))
        old = next((g for t, g in self.gaps if race.t - t <= PUSH_OVER_S + 2.5), None)
        self.gaps = [(t, g) for t, g in self.gaps if race.t - t <= PUSH_OVER_S + 2.5]
        if not old:
            return
        for n, (a, gap) in now.items():
            was = old.get(n)
            if was and was[0] == a and 0.9 < gap < 3.0 and was[1] - gap >= PUSH_GAIN_S \
                    and self.rng.random() < 0.3:
                self._add("push", race.car(n), race.car(a), every_s=400, extra=f"{gap:.1f}")   # the number alone (Nige)

    @staticmethod
    def _not_stopping(c) -> bool:
        """Not called in, in the pits, or due in within a couple of laps on its Team Principal's plan."""
        return not c.pit_due and not c.in_pit and (c.plan_lap is None or c.plan_lap > c.laps + 2)

    @staticmethod
    def _still_true(kind, car, other) -> bool:
        """Being-held-up moans only make sense while the car is still right behind `other`:
        a queued one that is no longer true is dropped, an aired one is taken down."""
        if kind == "aqua":
            return car.status == RUNNING and car.compound in SLICKS and not car.in_pit
        if kind in BOX:     # the call stands until the car comes in
            return car.status == RUNNING and car.pit_due and not car.in_pit
        if kind == "when":
            return car.status == RUNNING and Radio._not_stopping(car)
        if kind not in ("teammate", "held"):
            return True
        ah = car.ahead
        return (car.status == RUNNING and ah is not None and ah[0] is other
                and ah[1] < HELD_GAP_S)

    def update(self, now_real: float):
        """The message to show now, or None: (driver code, team colour hex, text)."""
        self._events()
        self._state()
        self._catching()
        race = self.race
        keep = [q for q in self.queue if (race.t - q[0] <= STALE_S or q[1] == "win" or q[1] in BOX)
                and self._still_true(*q[1:4])]
        for q in self.queue:
            if q not in keep and q[1] == "teammate":
                self.follow.pop(q[2].number, None)    # request never aired: nor does its answer
        self.queue = keep
        if (self.current and self.airing and now_real - self.shown_at >= 2.0
                and not self._still_true(*self.airing)):
            self.current = self.airing = None
        busy = self.current is not None and now_real - self.shown_at < RADIO_MIN_S \
            and not any(q[1] == "boxnow" for q in self.queue)     # Pit now cuts in straight away
        if self.queue and not busy:
            urgent = sorted((q for q in self.queue if q[1] in URGENT), key=lambda q: q[1] != "boxnow")
            if urgent or now_real - self.shown_at >= RADIO_GAP_S:
                q = (urgent or self.queue)[0]
                self.queue.remove(q)
                _, kind, car, other, extra = q
                pool = self.race.track.radio.get(kind) or LINES[kind]        # a venue's own lines, if it has them
                line = self.race.track.venue_text(self.rng.choice(pool)).replace("{X}", other.code if other else "")
                line = line.replace("{G}", extra)
                self.current = (car.code, car.entry.team.primary, line, kind in TEAM)
                self.airing = (kind, car, other)
                if kind == "teammate" and car.number in self.follow:
                    mate = self.follow.pop(car.number)   # the pit wall answers the request next
                    self.queue.insert(0, (race.t, "teamorder", mate, car, ""))
                if kind in TEA:
                    self.queue.insert(0, (race.t, TEA[kind], car, None, ""))
                self.shown_at = now_real
        if self.current and now_real - self.shown_at > RADIO_MAX_S:
            self.current = self.airing = None
        return self.current
