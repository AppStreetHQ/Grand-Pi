"""Pit stops as heard from the grandstand: the wheel guns.

A stop is four pneumatic wheel guns: off (a rattle of hammer blows, then the motor spinning up as
the nut comes free: "brrrZIP"), the wheels swapped, on again (the motor slowing as the nut bites,
the blows hardening: "zzzRAT"), all the guns layered on each other. A stuck wheel nut is one gun
hammering away again and again before the nut finally gives, then that wheel's change late.

Everything here is a pure function of the time since the car stopped, so it needs no state
from one chunk to the next: the display sends each stop's place, the seconds since it began and
its length; the sound process smooths that clock (see Grandstand) and asks for a chunk.

  (key, "guns" | "gunsn", team, lx, ly, elapsed, clean, total)
      gunsn: a nose change (the tyres go on during it, so the on-guns come late)
      guns6 / gunsn6: the Moon's six-wheeled buggies: six guns
      clean: how long the stop would have been; total: how long it is (longer = a stuck wheel)
"""
from __future__ import annotations

import zlib

import numpy as np

from .engine import DIST_EXP, NEAR_M, RATE, SEAT_H

MUNCH_GAIN = 0.9                 # a reindeer team's carrot munching, at a pit box (North Pole GP)
GUN_GAIN = 1.0                   # a gun at the seat's distance from a passing car, against an engine's 1.0
GUN_HZ = (1000.0, 1450.0)        # the air motor's whine, lowest / highest gun
HAMMER_HZ = (26.0, 34.0)         # hammer blows per second
OFF_S, ON_S = 0.60, 0.60         # a gun's burst, nut off / on (one straight after the other)
RETRY_EVERY_S, RETRY_S = 0.55, 0.40   # a stuck nut: the gun goes at it again this often, this long
JACK_GAIN = 0.8
GUN_STEP_S = 0.24                # each gun starts this long after the one before (its burst ~1.2 s: ~80% overlap)
WHEEL_PAN = 0.28                 # the guns spread this far either side of the car in the stereo picture


def _u(key: str, i: int) -> float:
    return (zlib.crc32(f"{key}/{i}".encode()) % 10007) / 10006.0


def plan(key: str, clean: float, total: float, nose: bool = False, wheels: int = 4) -> list[tuple]:
    """The stop's sounds: (start s, length s, kind, gun 0..wheels-1) with kind off / on / stuck."""
    out = []
    stuck = max(0.0, total - clean)
    bad = int(_u(key, 9) * wheels) % wheels if stuck > 0.3 else -1
    # one frenetic change, every gun layered on the others: each gun is one continuous burst (nut
    # off, straight back on), starting GUN_STEP_S after the one before (random order), about a fifth
    # of its length, so they overlap ~80% and each is heard: distinct pitch and stereo place too.
    # No clunks or jack drop: only the guns (Nige)
    order = sorted(range(wheels), key=lambda g: _u(key, 40 + g))
    span = OFF_S + ON_S + GUN_STEP_S * (wheels - 1)
    base = max(0.05, clean - span - 0.15)
    for g in range(wheels):
        off = base + order.index(g) * GUN_STEP_S + 0.02 * _u(key, g)
        d_off = OFF_S
        on = off + d_off
        if g == bad:
            k = 0
            while off + k * RETRY_EVERY_S < off + stuck - 0.2:
                out.append((off + k * RETRY_EVERY_S, RETRY_S, "stuck", g))
                k += 1
            off += stuck
            on += stuck
        out.append((off, d_off, "off", g))
        out.append((on, ON_S, "on", g))
    return out


class PitLane:
    """Synthesises every stop that's on this chunk, mixed to (2, n) float stereo."""

    def __init__(self, seed: int = 11):
        rng = np.random.default_rng(seed)
        self.noise = rng.standard_normal(RATE).astype(np.float32)
        self.noise = np.diff(self.noise, prepend=0.0).astype(np.float32) * 0.7        # bright: high-passed
        self.plans: dict[tuple, list] = {}
        # a carrot crunch: noise kept to ~300-2800 Hz (a crisp bite, but none of the high hiss)
        spec = np.fft.rfft(rng.standard_normal(RATE))
        f = np.fft.rfftfreq(RATE, 1 / RATE)
        spec *= np.clip((f - 250) / 150, 0, 1) * np.clip((2800 - f) / 800, 0, 1) * (1 + 0.8 * np.exp(-((f - 900) / 300) ** 2))
        c = np.fft.irfft(spec, RATE)
        self.crunch = (c / np.abs(c).max()).astype(np.float32)

    def render(self, stops, n: int) -> np.ndarray | None:
        """stops: (key, kind, team, lx, ly, elapsed, clean, total), elapsed at this chunk's start."""
        if not stops:
            self.plans.clear()
            return None
        out = np.zeros((2, n), dtype=np.float32)
        live = set()
        tt = np.arange(n, dtype=np.float64) / RATE
        for key, kind, _team, lx, ly, el, clean, total in stops:
            if kind == "munch":                               # a carrot stop (North Pole GP): no guns
                live.add((key, "munch", round(total, 2)))
                self._munch(out, key, lx, ly, el, clean, total, n)
                continue
            pk = (key, round(clean, 2), round(total, 2), kind)
            live.add(pk)
            pl = self.plans.get(pk)
            if pl is None:
                pl = self.plans[pk] = plan(key, clean, total, kind.startswith("gunsn"), 6 if kind.endswith("6") else 4)
            t = el + tt                                         # seconds since the car stopped
            r = (lx * lx + ly * ly + SEAT_H * SEAT_H) ** 0.5
            gain = GUN_GAIN / (1.0 + r / NEAR_M) ** DIST_EXP
            centre = 0.5 + 0.46 * max(-1.0, min(1.0, lx / r))
            wheels = 6 if kind.endswith("6") else 4
            for start, dur, what, g in pl:
                if start + dur < t[0] or start > t[-1]:
                    continue
                tau = t - start
                on = (tau >= 0) & (tau < dur)
                if not on.any():
                    continue
                sig = self._burst(key, what, g, tau, dur, on)
                # each wheel's gun a little to its own side, so four (six) at once are heard as
                # four, not one (Nige)
                spread = 0.0 if g < 0 else (g / max(1, wheels - 1) - 0.5) * 2 * WHEEL_PAN
                pan = min(1.0, max(0.0, centre + spread))
                out[0] += sig * (gain * np.cos(pan * np.pi / 2))
                out[1] += sig * (gain * np.sin(pan * np.pi / 2))
        for pk in [k for k in self.plans if k not in live]:
            del self.plans[pk]
        return out

    def _munch(self, out, key, lx, ly, el, clean, total, n):
        """Reindeer munching carrots (Nige: "don't have tyre guns, have carrot munching"): a few
        quick crunches, spaced a little differently every stop, more of them when the stop runs
        long. Each crunch is soft-edged, band-limited noise (no clicks, nothing up in the hiss)."""
        pl = self.plans.get((key, "munch", round(total, 2)))
        if pl is None:
            rng = np.random.default_rng(zlib.crc32(key.encode()))
            t, pl = 0.3 + 0.2 * rng.random(), []
            while t < total - 0.4:
                pl.append((t, rng.uniform(0.07, 0.13), rng.uniform(0.6, 1.0), rng.uniform(0.8, 1.25)))
                t += rng.uniform(0.18, 0.42) if t < clean else rng.uniform(0.22, 0.55)
            self.plans[(key, "munch", round(total, 2))] = pl
        r = (lx * lx + ly * ly + SEAT_H * SEAT_H) ** 0.5
        gain = MUNCH_GAIN / (1.0 + r / NEAR_M) ** DIST_EXP
        pan = 0.5 + 0.46 * max(-1.0, min(1.0, lx / r))
        tt = el + np.arange(n) / RATE
        for start, dur, amp, tone in pl:
            if start + dur < tt[0] or start > tt[-1]:
                continue
            tau = tt - start
            on = (tau >= 0) & (tau < dur)
            if not on.any():
                continue
            env = np.where(on, np.sin(np.pi * np.clip(tau / dur, 0, 1)) ** 1.5 * np.exp(-tau / (dur * 0.6)), 0.0)
            idx = ((tau * RATE * tone).astype(np.int64) + int(start * 7919)) % len(self.crunch)
            sig = (self.crunch[idx] * env * amp).astype(np.float32)
            out[0] += sig * (gain * np.cos(pan * np.pi / 2))
            out[1] += sig * (gain * np.sin(pan * np.pi / 2))

    def _burst(self, key: str, what: str, g: int, tau: np.ndarray, dur: float, on: np.ndarray) -> np.ndarray:
        tau = np.where(on, tau, 0.0)
        x = tau / dur                                           # 0..1 through the burst
        if what == "jack":                                      # the car dropped off its jacks: a thump
            env = np.exp(-tau / 0.05) * on
            thump = np.sin(2 * np.pi * 70.0 * tau) + 0.4 * np.sin(2 * np.pi * 140.0 * tau)
            idx = (tau * RATE).astype(np.int64) % self.noise.size
            return (JACK_GAIN * env * (thump + 0.35 * self.noise[idx])).astype(np.float32)
        u = (g * 0.618034 + _u(key, 20)) % 1.0                 # the guns' pitches well apart, whatever their number
        f0 = GUN_HZ[0] + (GUN_HZ[1] - GUN_HZ[0]) * u
        h = HAMMER_HZ[0] + (HAMMER_HZ[1] - HAMMER_HZ[0]) * _u(key, 30 + g)
        if what == "off":            # blows, then the nut is free and the motor spins up
            glide, blows = 0.35, np.clip(1.4 - 1.6 * x, 0.15, 1.0)
        elif what == "on":           # the motor spins the nut down, then the blows bite
            glide, blows = -0.18, np.clip(0.3 + 1.2 * x, 0.3, 1.0)
        else:                        # stuck: hammering, the motor labouring, nothing gives
            glide, blows = -0.08, np.ones_like(x)
        # the motor: pitch gliding linearly over the burst (phase in closed form, so no state)
        ph = 2 * np.pi * f0 * (tau + glide * tau * tau / (2 * dur))
        motor = np.sin(ph) + 0.5 * np.sin(2 * ph) + 0.22 * np.sin(3 * ph)
        # the hammer: a sharp blow h times a second, each a click of noise and a metallic ring
        blow = np.exp(-np.mod(tau * h, 1.0) / 0.14)
        idx = ((tau + 0.37 * g) * RATE).astype(np.int64) % self.noise.size
        ring = np.sin(2 * np.pi * (3100.0 + 400.0 * u) * tau)
        hit = blow * blows * (0.8 * self.noise[idx] + 0.35 * ring)
        env = np.minimum(1.0, tau / 0.008) * np.minimum(1.0, (dur - tau) / 0.025)
        return (on * env * (0.32 * motor * (0.55 + 0.45 * blow) + hit)).astype(np.float32)
