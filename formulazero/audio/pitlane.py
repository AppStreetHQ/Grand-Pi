"""Pit stops as heard from the grandstand: the wheel guns.

A stop is four pneumatic wheel guns: off (a rattle of hammer blows, then the motor spinning up as
the nut comes free: "brrrZIP"), the wheels swapped, on again (the motor slowing as the nut bites,
the blows hardening: "zzzRAT"), and the car dropping off its jacks. A stuck wheel nut is one gun
hammering away again and again before the nut finally gives, then that wheel's change late.

Everything here is a pure function of the time since the car stopped, so it needs no state
from one chunk to the next: the display sends each stop's place, the seconds since it began and
its length; the sound process smooths that clock (see Grandstand) and asks for a chunk.

  (key, "guns" | "gunsn", team, lx, ly, elapsed, clean, total)
      gunsn: a nose change (the tyres go on during it, so the on-guns come late)
      gunsm / gunsnm: the same on the Moon: no air, so no whine or clatter, only the hammer blows
      and the jack drop felt through the ground as dull thuds (Nige: "go with rumble")
      clean: how long the stop would have been; total: how long it is (longer = a stuck wheel)
"""
from __future__ import annotations

import zlib

import numpy as np

from .engine import DIST_EXP, GROUND_NEAR_M, NEAR_M, RATE, SEAT_H

GUN_GAIN = 0.55                  # a gun at the seat's distance from a passing car, against an engine's 1.0
GUN_HZ = (1050.0, 1350.0)        # the air motor's whine, lowest / highest gun
HAMMER_HZ = (26.0, 34.0)         # hammer blows per second
OFF_S, ON_S = 0.30, 0.32         # a gun's burst, nut off / on
RETRY_EVERY_S, RETRY_S = 0.55, 0.40   # a stuck nut: the gun goes at it again this often, this long
JACK_GAIN = 0.8
GROUND_GAIN = 1.4                # the Moon's thuds, against the guns' level in air


def _u(key: str, i: int) -> float:
    return (zlib.crc32(f"{key}/{i}".encode()) % 10007) / 10006.0


def plan(key: str, clean: float, total: float, nose: bool = False) -> list[tuple]:
    """The stop's sounds: (start s, length s, kind, gun 0-3) with kind off / on / stuck / jack."""
    out = []
    stuck = max(0.0, total - clean)
    bad = int(_u(key, 9) * 4) % 4 if stuck > 0.3 else -1
    for g in range(4):
        off = 0.10 + 0.15 * _u(key, g)
        on = clean - 0.75 + 0.15 * _u(key, g + 4)
        if g == bad:
            k = 0
            while off + k * RETRY_EVERY_S < off + stuck - 0.2:
                out.append((off + k * RETRY_EVERY_S, RETRY_S, "stuck", g))
                k += 1
            off += stuck
            on += stuck
        out.append((off, OFF_S + 0.08 * _u(key, g + 8), "off", g))
        out.append((max(on, off + OFF_S + 0.4), ON_S, "on", g))
    out.append((total - 0.12, 0.25, "jack", -1))
    return out


class PitLane:
    """Synthesises every stop that's on this chunk, mixed to (2, n) float stereo."""

    def __init__(self, seed: int = 11):
        rng = np.random.default_rng(seed)
        self.noise = rng.standard_normal(RATE).astype(np.float32)
        self.noise = np.diff(self.noise, prepend=0.0).astype(np.float32) * 0.7        # bright: high-passed
        self.plans: dict[tuple, list] = {}

    def render(self, stops, n: int) -> np.ndarray | None:
        """stops: (key, kind, team, lx, ly, elapsed, clean, total), elapsed at this chunk's start."""
        if not stops:
            self.plans.clear()
            return None
        out = np.zeros((2, n), dtype=np.float32)
        live = set()
        tt = np.arange(n, dtype=np.float64) / RATE
        for key, kind, _team, lx, ly, el, clean, total in stops:
            pk = (key, round(clean, 2), round(total, 2), kind)
            live.add(pk)
            pl = self.plans.get(pk)
            if pl is None:
                pl = self.plans[pk] = plan(key, clean, total, kind.startswith("gunsn"))
            ground = kind.endswith("m")
            t = el + tt                                         # seconds since the car stopped
            sig = np.zeros(n, dtype=np.float32)
            for start, dur, what, g in pl:
                if start + dur < t[0] or start > t[-1]:
                    continue
                tau = t - start
                on = (tau >= 0) & (tau < dur)
                if not on.any():
                    continue
                sig += self._thud(key, what, g, tau, dur, on) if ground else self._burst(key, what, g, tau, dur, on)
            if not sig.any():
                continue
            r = (lx * lx + ly * ly + SEAT_H * SEAT_H) ** 0.5
            gain = GUN_GAIN / (1.0 + r / NEAR_M) ** DIST_EXP
            if ground:
                gain *= GROUND_GAIN / (1.0 + r / GROUND_NEAR_M) ** 0.8
            pan = 0.5 + (0.25 if ground else 0.46) * max(-1.0, min(1.0, lx / r))
            out[0] += sig * (gain * np.cos(pan * np.pi / 2))
            out[1] += sig * (gain * np.sin(pan * np.pi / 2))
        for pk in [k for k in self.plans if k not in live]:
            del self.plans[pk]
        return out

    def _thud(self, key: str, what: str, g: int, tau: np.ndarray, dur: float, on: np.ndarray) -> np.ndarray:
        """The Moon: what comes through the ground of a gun or the jack drop: low, dull thumps."""
        tau = np.where(on, tau, 0.0)
        if what == "jack":
            env = np.exp(-tau / 0.09) * on
            return (JACK_GAIN * env * (np.sin(2 * np.pi * 48.0 * tau) + 0.5 * np.sin(2 * np.pi * 75.0 * tau))).astype(np.float32)
        x = tau / dur
        h = HAMMER_HZ[0] + (HAMMER_HZ[1] - HAMMER_HZ[0]) * _u(key, 30 + g)
        blows = np.clip(1.4 - 1.6 * x, 0.15, 1.0) if what == "off" else \
            np.clip(0.3 + 1.2 * x, 0.3, 1.0) if what == "on" else np.ones_like(x)
        ph = np.mod(tau * h, 1.0) / h                          # seconds since the last blow
        f = 70.0 + 30.0 * _u(key, 20 + g)
        thump = np.exp(-ph / 0.018) * np.sin(2 * np.pi * f * ph)
        env = np.minimum(1.0, tau / 0.008) * np.minimum(1.0, (dur - tau) / 0.025)
        return (on * env * blows * thump).astype(np.float32)

    def _burst(self, key: str, what: str, g: int, tau: np.ndarray, dur: float, on: np.ndarray) -> np.ndarray:
        tau = np.where(on, tau, 0.0)
        x = tau / dur                                           # 0..1 through the burst
        if what == "jack":                                      # the car dropped off its jacks: a thump
            env = np.exp(-tau / 0.05) * on
            thump = np.sin(2 * np.pi * 70.0 * tau) + 0.4 * np.sin(2 * np.pi * 140.0 * tau)
            idx = (tau * RATE).astype(np.int64) % self.noise.size
            return (JACK_GAIN * env * (thump + 0.35 * self.noise[idx])).astype(np.float32)
        u = _u(key, 20 + g)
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
