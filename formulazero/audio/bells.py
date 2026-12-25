"""The Christmas sleigh round (North Pole GP): each sleigh's bells jingling, faster the faster it
goes, the lead sound, heard all the way round the lap (Nige: jingle bells on the sleighs, no crowd
bells). Under them the reindeer's hooves are a low rumble: the Moon buggies' ground rumble, voiced
for hooves in snow (engine.py kind "hooves"; Nige: a gallop was an uncomfortable beat, soft hoof
hits were crackle, "we need a low rumble" like the moon buggies).

Only venues whose cars are sleighs (track.json render.cars = "sleigh") send sleigh rows (kind
"sleigh"), so every other round sounds exactly as before. Cheap for the Pi: every bell is a
pre-made sound overlap-added where it falls.
"""
from __future__ import annotations

import math

import numpy as np

from .engine import DIST_EXP, NEAR_M, RATE, SEAT_H

SLEIGH_GAIN = 1.3               # one sleigh's bells at the seat's distance from a passing car: the lead sound
BRIGHT_M = 220.0                # far bells are duller: the bright set is heard mostly within about this distance
SLEIGH_RATE = (1.0, 16.0)       # jingles per second: standing still / flat out (scaled by speed)

def _dull(sig: np.ndarray) -> np.ndarray:
    """A bell heard from across the circuit: its brightest partials lost to the air."""
    k = np.ones(5) / 5
    d = np.convolve(np.convolve(sig, k, mode="same"), k, mode="same")
    return (d / max(1e-6, np.abs(d).max()) * 0.7).astype(np.float32)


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
            "far": [_dull(j) for j in [_jingle(r, p, 3) for p in (0.95, 1.0, 1.05, 1.1)]],
        }
        self.tail = np.zeros((2, int(0.5 * RATE)), dtype=np.float32)

    def render(self, sleighs, n: int) -> np.ndarray | None:
        """sleighs: car rows (key, "sleigh", team, lx, ly, vx, vy)."""
        if not sleighs and not self.tail.any():
            return None
        out = np.zeros((2, n + self.tail.shape[1]), dtype=np.float32)
        out[:, : self.tail.shape[1]] += self.tail
        rng = self.rng
        dt = n / RATE
        for key, _kind, _team, lx, ly, vx, vy in sleighs:
            r = math.sqrt(lx * lx + ly * ly + SEAT_H * SEAT_H)
            v = math.hypot(vx, vy)
            pan = 0.5 + 0.46 * max(-1.0, min(1.0, lx / r))
            near = 1.0 / (1.0 + r / NEAR_M) ** DIST_EXP          # the same distance law as the cars' engines
            # the bells: heard all the way round, like the engines elsewhere, duller when far
            rate = SLEIGH_RATE[0] + (SLEIGH_RATE[1] - SLEIGH_RATE[0]) * min(1.0, v / 80.0)
            g = SLEIGH_GAIN * near
            bright = math.exp(-r / BRIGHT_M)
            for _ in range(rng.poisson(rate * dt)):
                bank = self.sounds["sleigh" if rng.random() < bright else "far"]
                self._add(out, bank[rng.integers(len(bank))], int(rng.uniform(0, n)), g * rng.uniform(0.5, 1.0), pan)
        self.tail = out[:, n:].copy()
        return out[:, :n]

    def _add(self, out, snd, at: int, gain: float, pan: float) -> None:
        m = min(len(snd), out.shape[1] - at)
        out[0, at:at + m] += snd[:m] * (gain * math.cos(pan * math.pi / 2))
        out[1, at:at + m] += snd[:m] * (gain * math.sin(pan * math.pi / 2))
