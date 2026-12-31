"""Rain: when it falls, and how wet the track is.

A venue with a tracks/<id>/weather.json ({"rain": chance per race}) may get one shower in a race.
Whether, when, how long and how hard are drawn once, from a random stream of its own, so a seed
replays with the same weather and dry races are untouched. After that nothing is rolled: the wet
track costs grip (compound by compound, see grip_loss), and the slower laps, slides, spins and pit
calls all follow from that.

Wetness runs from 0 (dry) to 1 (soaked). It builds up over about a lap once the rain starts and
dries out over up to about two laps once it stops: how fast, and whether it goes quickly at first or
hangs about, differs each time. The pit walls don't know: they see how wet it is now and guess the
rest (see expect), so when to change tyres is a gamble.
"""
from __future__ import annotations

import random

# Short, sharp showers (Nige). Staying on slicks should nearly always lose. They can come late enough
# for the race to finish in the rain, or on a wet track.
START_AT = (0.08, 0.80)       # the shower starts this far through the race (share of the laps)...
LATE_P, LATE = 0.30, (0.80, 0.95)   # ...or, this often, late: a wet finish
LASTS = (0.10, 0.15)          # ...and lasts this share of the laps (2 or 3 of 20)...
LONG_P, LONG = 0.10, 0.20     # ...or, very occasionally, this much (4 of 20)...
MIN_LAPS = 2.0                # ...but at least this many laps
HEAVY = (0.80, 1.00)          # wetness it builds up to
SOAK_LAPS = (0.35, 0.90)      # laps for the track to get that wet
DRY_LAPS = (0.8, 2.2)         # laps for a soaked one to dry once the rain stops
DRY_CURVE = (0.6, 1.8)        # below 1 it stays wet, then goes all at once; above, a damp patch lingers
FADE_S = 8.0                  # the rain itself comes on and dies away over this long
DAMP = 0.02                   # below this the track counts as dry

# speed lost per compound on a dry track is in race.COMPOUNDS; this is what each loses, in the
# slow corners, on a soaked one. Slicks have no grooves to clear the water: they crawl.
SLICKS = ("soft", "medium", "hard")   # the dry compounds (all slicks: no grooves)
WET_LOSS = {"slick": 0.64, "inter": 0.15, "wet": 0.10}
SLICK_EARLY = 0.7
# how much a compound slides about on a soaked track (0 = as in the dry, 1 = slicks)
SLIDE = {"slick": 1.0, "inter": 0.30, "wet": 0.10}
# wear on a soaked track, x a slick's in the dry (the water cools and lubricates them)
WET_WEAR = {"slick": 0.6, "inter": 0.9, "wet": 0.8}
for _t in (WET_LOSS, SLIDE, WET_WEAR):          # every slick the same on water
    _t.update({k: _t["slick"] for k in SLICKS})
SLOW_V, FAST_V, FAST_SHARE = 40.0, 85.0, 0.45   # full loss up to SLOW_V (m/s), this share of it from FAST_V


def grip_loss(compound: str, wet: float, dry_loss: float) -> float:
    """Speed factor lost in slow corners on a track this wet."""
    if compound in SLICKS or compound == "slick":
        return WET_LOSS["slick"] * wet ** SLICK_EARLY    # it doesn't take much water to upset a slick
    return dry_loss * (1.0 - wet) + WET_LOSS[compound] * wet


def speed_share(v: float) -> float:
    """How much of the wet loss is felt at this speed: all of it in the slow stuff, less flat out
    (it eases off smoothly, so cars never slow in a step)."""
    u = (v - SLOW_V) / (FAST_V - SLOW_V)
    return 1.0 - (1.0 - FAST_SHARE) * max(0.0, min(1.0, u))


class Weather:
    """One shower. Times are race seconds."""

    def __init__(self, start: float, stop: float, heavy: float, soak_s: float, dry_s: float,
                 curve: float = 1.0):
        self.start, self.stop = start, stop
        self.heavy, self.soak_s, self.dry_s, self.curve = heavy, soak_s, dry_s, curve
        self.peak = heavy * min(1.0, (stop - start) / soak_s)   # as wet as it got when the rain stopped
        self.dry_at = stop + dry_s * self.peak

    @classmethod
    def roll(cls, chance: float, key: str, laps: int, lap_s: float) -> "Weather | None":
        """The race's shower, or None if it stays dry. key (venue and seed) picks it."""
        rng = random.Random("weather:" + key)
        if rng.random() >= chance:
            return None
        late = rng.random() < LATE_P
        start = rng.uniform(*(LATE if late else START_AT)) * laps * lap_s
        share = rng.uniform(*LASTS)
        if rng.random() < LONG_P:
            share = LONG
        lasts = max(MIN_LAPS, share * laps) * lap_s
        # laps are slower in the wet, so a little longer in seconds
        heavy, dry_s = rng.uniform(*HEAVY), rng.uniform(*DRY_LAPS) * lap_s * 1.05
        return cls(start, start + lasts * 1.1, heavy, rng.uniform(*SOAK_LAPS) * lap_s, dry_s,
                   rng.uniform(*DRY_CURVE))

    def raining(self, t: float) -> bool:
        return self.start <= t < self.stop

    def rain(self, t: float) -> float:
        """How hard it is raining, 0..1 (for the picture)."""
        up, down = (t - self.start) / FADE_S, (self.stop + FADE_S - t) / FADE_S
        return self.heavy * max(0.0, min(1.0, up, down))

    def wetness(self, t: float) -> float:
        if t <= self.start or t >= self.dry_at:
            return 0.0
        if t < self.stop:
            return self.heavy * min(1.0, (t - self.start) / self.soak_s)
        return self.peak * (1.0 - (t - self.stop) / (self.dry_at - self.stop)) ** self.curve

    def expect(self, now: float, at: float, rain_s: float, soak_s: float, dry_s: float) -> float:
        """Wetness a pit wall expects at time `at`. It sees how wet the track is now; the rest is its
        own reckoning: rain_s more of rain, soak_s for a track to get soaked and dry_s to dry."""
        w = self.wetness(now)
        if now < self.start:
            return 0.0
        if now < self.stop:
            up = min(max(w, 0.9), w + min(at - now, rain_s) / soak_s)
            return max(0.0, up - max(0.0, at - now - rain_s) / dry_s)
        if w <= 0.0:
            return 0.0
        # the more of it has dried, the more they go by how long that took
        gone, took = 1.0 - w / self.peak, now - self.stop
        left = dry_s * w                                                 # by their hunch...
        if gone > 0.05:
            left += gone * (took * (1.0 - gone) / gone - left)           # ...and at the pace so far
        return w * max(0.0, 1.0 - (at - now) / max(1.0, left))

    def state(self, t: float) -> str:
        """'dry', 'rain' (falling), 'wet' (stopped, still soaked) or 'drying'."""
        if self.raining(t):
            return "rain"
        w = self.wetness(t)
        return "dry" if w < DAMP else "wet" if w > 0.6 else "drying"


# the forecast: a hint for the watcher, sometimes wrong
FAIR_P = (0.10, 0.40)          # says "set fair" from the start: races that do get rain / that stay dry
SEEN_P = 0.80                  # a shower that's coming is spotted this often...
SEEN_LAPS = (0.7, 3.0)         # ...this many laps ahead
SCARE_P = 0.45                 # dark clouds that come to nothing (in a wet race: before the real ones)
SCARE_LAPS = (1.0, 2.5)        # ...hang about this long


class Forecast:
    """What the sky looks like doing, for the symbol by the lap count: 'clear', 'chance' (it might
    rain), 'close' (dark clouds: rain looks near) or 'rain' (it's falling). Drawn once from a
    random stream of its own; the race itself never looks at it."""

    def __init__(self, chance: float, weather: Weather | None, key: str, laps: int, lap_s: float):
        rng = random.Random("forecast:" + key)
        self.weather = weather
        self.fair = chance <= 0.0 or rng.random() < FAIR_P[0 if weather else 1]
        self.dark: list[tuple[float, float]] = []        # when dark clouds are about
        race_s = laps * lap_s
        end = weather.start if weather else race_s
        if chance > 0.0 and rng.random() < SCARE_P:
            a = rng.uniform(0.05, 0.85) * end
            self.dark.append((a, min(end, a + rng.uniform(*SCARE_LAPS) * lap_s)))
        lead = rng.uniform(*SEEN_LAPS) * lap_s
        if weather and rng.random() < SEEN_P:
            self.dark.append((weather.start - lead, weather.start))

    def at(self, t: float) -> str:
        w = self.weather
        if w and w.raining(t):
            return "rain"
        if w and t >= w.stop:
            return "clear"                               # it has blown over
        if any(a <= t < b for a, b in self.dark):
            return "close"
        return "clear" if self.fair else "chance"
