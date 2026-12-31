"""The Christmas sleigh round (North Pole GP) sounds: no engines, but each sleigh's reindeer
galloping through the snow (a soft, irregular four-beat gallop whose pace follows the sleigh's
speed, well under the bells: Nige found a regular one an uncomfortable beat) and its sleigh bells
jingling, faster the faster it goes, the lead sound, heard all the way round the lap (Nige: jingle bells on the sleighs, no
crowd bells; then "galloping sounds too").

Only venues whose cars are sleighs (track.json render.cars = "sleigh") send sleigh rows (kind
"sleigh"), so every other round sounds exactly as before. Cheap for the Pi: every hoof thud and
bell is a pre-made sound overlap-added where it falls (a few dozen small adds per chunk).
"""
from __future__ import annotations

import math

import numpy as np

from .engine import DIST_EXP, NEAR_M, RATE, SEAT_H

SLEIGH_GAIN = 1.3               # one sleigh's bells at the seat's distance from a passing car: the lead sound
BRIGHT_M = 220.0                # far bells are duller: the bright set is heard mostly within about this distance
FAR_M, FAR_EXP = 60.0, 0.6      # on top of the engines' distance law, sleighs fade more with distance (Nige:
                                # constant jingling from the far side got annoying): ~9 dB down across the
                                # circuit, unchanged at the stand: x ((1 + 27/FAR_M) / (1 + r/FAR_M)) ** FAR_EXP
SLEIGH_RATE = (1.0, 11.0)       # jingles per second: standing still / flat out (scaled by speed)
HOOF_GAIN = 0.6                 # one team's hooves at the seat's distance: texture, well under the bells
HOOF_NEAR_M = 70.0              # hooves fade faster with distance than bells (x 1 / (1 + r / this))
HOOF_HEARD_M = 300.0            # ...and beyond this are lost in the snow
HOOF_JITTER_S = 0.045            # each hoof fall lands up to this early or late (no two strides alike)
HOOF_SKIP = 0.25                # ...and this share of them aren't heard at all (soft snow)
STRIDE_HZ = (1.6, 4.2)          # gallop strides per second, from a canter to flat out (v / 80 m/s)
STRIDE_SPREAD = 0.14            # each team's own stride rate, up to this much either side (no lock-step)
GALLOP = (0.0, 0.14, 0.33, 0.47)  # the four hoof falls of a stride, as fractions of it

def _thud(rng, pitch: float) -> np.ndarray:
    """A hoof in packed snow: a soft low thump with a crunch of snow on top, no ring."""
    n = int(0.22 * RATE)
    t = np.arange(n) / RATE
    f = 62.0 * pitch
    sweep = 2 * np.pi * f * (t - 0.25 * t * t / t[-1])
    body = (np.sin(sweep) + 0.45 * np.sin(2 * sweep)) * np.exp(-t / 0.07)   # (the 2nd harmonic: heard on TV speakers)
    noise = rng.standard_normal(n)
    k = np.ones(24) / 24
    crunch = np.convolve(np.convolve(noise, k, mode="same"), k, mode="same") * np.exp(-t / 0.05)
    sig = body + 0.25 * crunch / max(1e-6, np.abs(crunch).max())
    sig *= np.minimum(1.0, t / 0.018) ** 2             # a soft, rounded landing, no click
    return (sig / np.abs(sig).max()).astype(np.float32)


def _dull(sig: np.ndarray) -> np.ndarray:
    """A bell heard from across the circuit: its brightest partials lost to the air."""
    k = np.ones(5) / 5
    d = np.convolve(np.convolve(sig, k, mode="same"), k, mode="same")
    return (d / max(1e-6, np.abs(d).max()) * 0.7).astype(np.float32)


def _jingle(rng, pitch: float, bells: int = 5) -> np.ndarray:
    """A shake of jingle bells: a few small bright bells, each struck a few ms apart, each a cluster
    of high inharmonic partials with a fast shimmer."""
    n = int(0.5 * RATE)
    t = np.arange(n) / RATE
    sig = np.zeros(n)
    for _ in range(bells):
        d = int(rng.uniform(0, 0.03) * RATE)
        f = rng.uniform(2200, 3300) * pitch
        tt = t[: n - d]
        # partials above the sample rate's limit would fold back down as hiss (they did: the
        # "static" Nige heard), so only those that fit are rung
        b = sum(a * np.sin(2 * np.pi * f * m * tt + rng.uniform(0, 6.3)) * np.exp(-tt / dk)
                for a, m, dk in ((1.0, 1.0, 0.14), (0.55, 1.71, 0.09), (0.3, 2.47, 0.05), (0.15, 3.3, 0.03))
                if f * m < 0.42 * RATE)
        tink = np.convolve(rng.standard_normal(len(tt)), np.ones(4) / 4, mode="same")
        b += 0.06 * tink * np.exp(-tt / 0.002)               # the clapper's tiny tick, not a burst of noise
        b *= np.minimum(1.0, tt / 0.0015)                    # each bell eases in: no click at its strike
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
            near = 1.0 / (1.0 + r / NEAR_M) ** DIST_EXP          # the cars' engines' distance law...
            near *= min(1.0, ((1.0 + 27.0 / FAR_M) / (1.0 + r / FAR_M)) ** FAR_EXP)   # ...and quieter far off
            seed = sum(map(ord, key))
            ph = stride[key] = self.stride.get(key, rng.random())
            if v > 2.0:                                  # the gallop: four hoof falls a stride
                hz = STRIDE_HZ[0] + (STRIDE_HZ[1] - STRIDE_HZ[0]) * min(1.0, v / 80.0)
                hz *= 1.0 + STRIDE_SPREAD * ((seed * 37 % 101) / 50.0 - 1.0)
                stride[key] = (ph + hz * dt) % 1.0
                if r < HOOF_HEARD_M:
                    g = (HOOF_GAIN * near / (1.0 + r / HOOF_NEAR_M) * (1.0 - r / HOOF_HEARD_M)
                         * min(1.0, v / 20.0))
                    hooves = self.sounds["hoof"]
                    for k, off in enumerate(GALLOP):
                        x = (off - ph) % 1.0 / hz        # seconds from now
                        if x < dt and rng.random() > HOOF_SKIP:
                            at = int(min(dt, max(0.0, x + rng.uniform(-HOOF_JITTER_S, HOOF_JITTER_S))) * RATE)
                            h = hooves[(seed + k) % len(hooves)]
                            self._add(out, h, min(at, n - 1), g * rng.uniform(0.5, 1.0), pan)
            # the bells: heard all the way round, like the engines elsewhere, duller when far
            rate = SLEIGH_RATE[0] + (SLEIGH_RATE[1] - SLEIGH_RATE[0]) * min(1.0, v / 80.0)
            g = SLEIGH_GAIN * near
            bright = math.exp(-r / BRIGHT_M)
            for _ in range(rng.poisson(rate * dt)):
                bank = self.sounds["sleigh" if rng.random() < bright else "far"]
                self._add(out, bank[rng.integers(len(bank))], int(rng.uniform(0, n)), g * rng.uniform(0.5, 1.0), pan)
        self.stride = stride
        self.tail = out[:, n:].copy()
        return out[:, :n]

    def _add(self, out, snd, at: int, gain: float, pan: float) -> None:
        m = min(len(snd), out.shape[1] - at)
        out[0, at:at + m] += snd[:m] * (gain * math.cos(pan * math.pi / 2))
        out[1, at:at + m] += snd[:m] * (gain * math.sin(pan * math.pi / 2))
