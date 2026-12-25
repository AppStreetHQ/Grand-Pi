"""The Christmas sleigh round (North Pole GP) sounds: no engines, but each sleigh's reindeer
galloping through the snow (a muffled four-beat gallop whose rhythm follows the sleigh's speed)
and its sleigh bells jingling, faster the faster it goes (Nige: jingle bells on the sleighs, no
crowd bells; then "galloping sounds too").

Only venues whose cars are sleighs (track.json render.cars = "sleigh") send sleigh rows (kind
"sleigh"), so every other round sounds exactly as before. Cheap for the Pi: every hoof thud and
bell is a pre-made sound overlap-added where it falls (a few dozen small adds per chunk).
"""
from __future__ import annotations

import math

import numpy as np

from .engine import DIST_EXP, NEAR_M, RATE, SEAT_H

SLEIGH_GAIN = 0.32              # one sleigh's bells at the seat's distance from a passing car
SLEIGH_HEARD_M = 180.0          # sleigh bells further away than this are lost under the engines
SLEIGH_RATE = (1.0, 16.0)       # jingles per second: standing still / flat out (scaled by speed)
HOOF_GAIN = 0.9                 # one team's hooves at the seat's distance from a passing sleigh
HOOF_HEARD_M = 420.0            # hooves further away than this are lost in the snow
STRIDE_HZ = (1.6, 4.2)          # gallop strides per second, from a canter to flat out (v / 80 m/s)
GALLOP = (0.0, 0.14, 0.33, 0.47)  # the four hoof falls of a stride, as fractions of it


def _thud(rng, pitch: float) -> np.ndarray:
    """A hoof in packed snow: a soft low thump with a crunch of snow on top, no ring."""
    n = int(0.12 * RATE)
    t = np.arange(n) / RATE
    f = 95.0 * pitch
    body = np.sin(2 * np.pi * f * t * (1 - 0.35 * t / t[-1])) * np.exp(-t / 0.035)
    noise = rng.standard_normal(n)
    crunch = np.convolve(noise, np.ones(6) / 6, mode="same") * np.exp(-t / 0.018)
    sig = body + 0.6 * crunch
    sig *= np.minimum(1.0, t / 0.002)
    return (sig / np.abs(sig).max()).astype(np.float32)


def _jingle(rng, pitch: float, bells: int = 5) -> np.ndarray:
    """A shake of jingle bells: a few small bright bells, each struck a few ms apart, each a cluster
    of high inharmonic partials with a fast shimmer."""
    n = int(0.35 * RATE)
    t = np.arange(n) / RATE
    sig = np.zeros(n)
    for _ in range(bells):
        d = int(rng.uniform(0, 0.03) * RATE)
        f = rng.uniform(2400, 3600) * pitch
        tt = t[: n - d]
        b = sum(a * np.sin(2 * np.pi * f * m * tt + rng.uniform(0, 6.3)) * np.exp(-tt / dk)
                for a, m, dk in ((1.0, 1.0, 0.09), (0.6, 1.71, 0.06), (0.35, 2.47, 0.04), (0.2, 3.3, 0.025)))
        b += 0.3 * rng.standard_normal(len(tt)) * np.exp(-tt / 0.003)
        sig[d:] += b * rng.uniform(0.5, 1.0)
    sig *= np.minimum(1.0, t / 0.001)
    return (sig / np.abs(sig).max()).astype(np.float32)


class Bells:
    """Synthesises the sleighs' bells for each chunk, as (2, n) float stereo.
    Strikes are drawn at random (a Poisson rate) from a small set of pre-made bell sounds and
    overlap-added; a strike that runs past the chunk carries over into the next."""

    def __init__(self, seed: int = 23):
        self.rng = np.random.default_rng(seed)
        r = np.random.default_rng(seed + 1)
        self.sounds = {
            "sleigh": [_jingle(r, p, 3) for p in (0.95, 1.0, 1.05, 1.1)],
            "hoof": [_thud(r, p) for p in (0.8, 0.9, 1.0, 1.1, 1.25)],
        }
        self.stride: dict[str, float] = {}           # each team's place in its stride (0..1)
        self.tail = np.zeros((2, int(0.5 * RATE)), dtype=np.float32)

    def render(self, sleighs, n: int) -> np.ndarray | None:
        """sleighs: car rows (key, "sleigh", team, lx, ly, vx, vy)."""
        if not sleighs and not self.tail.any():
            return None
        out = np.zeros((2, n + self.tail.shape[1]), dtype=np.float32)
        out[:, : self.tail.shape[1]] += self.tail
        rng = self.rng
        dt = n / RATE
        stride = {}
        for key, _kind, _team, lx, ly, vx, vy in sleighs:
            r = math.sqrt(lx * lx + ly * ly + SEAT_H * SEAT_H)
            v = math.hypot(vx, vy)
            pan = 0.5 + 0.46 * max(-1.0, min(1.0, lx / r))
            ph = stride[key] = self.stride.get(key, rng.random())
            if v > 2.0:                                  # the gallop: four hoof falls a stride
                hz = STRIDE_HZ[0] + (STRIDE_HZ[1] - STRIDE_HZ[0]) * min(1.0, v / 80.0)
                stride[key] = (ph + hz * dt) % 1.0
                if r < HOOF_HEARD_M:
                    g = HOOF_GAIN / (1.0 + r / NEAR_M) ** DIST_EXP * (1.0 - r / HOOF_HEARD_M) * min(1.0, v / 20.0)
                    hooves = self.sounds["hoof"]
                    for k, off in enumerate(GALLOP):
                        at = off
                        x = (at - ph) % 1.0 / hz        # seconds from now
                        if x < dt:
                            h = hooves[(sum(map(ord, key)) + k) % len(hooves)]
                            self._add(out, h, int(x * RATE), g * (0.8 + 0.2 * rng.random()), pan)
            if r > SLEIGH_HEARD_M:
                continue
            rate = SLEIGH_RATE[0] + (SLEIGH_RATE[1] - SLEIGH_RATE[0]) * min(1.0, v / 80.0)
            g = SLEIGH_GAIN / (1.0 + r / NEAR_M) ** DIST_EXP * (1.0 - r / SLEIGH_HEARD_M)
            bank = self.sounds["sleigh"]
            for _ in range(rng.poisson(rate * dt)):
                self._add(out, bank[rng.integers(len(bank))], int(rng.uniform(0, n)), g * rng.uniform(0.5, 1.0), pan)
        self.stride = stride
        self.tail = out[:, n:].copy()
        return out[:, :n]

    def _add(self, out, snd, at: int, gain: float, pan: float) -> None:
        m = min(len(snd), out.shape[1] - at)
        out[0, at:at + m] += snd[:m] * (gain * math.cos(pan * math.pi / 2))
        out[1, at:at + m] += snd[:m] * (gain * math.sin(pan * math.pi / 2))
