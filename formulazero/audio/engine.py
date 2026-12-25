"""Race sound as heard from the grandstand at the start/finish line: every car's engine, synthesised.

Each car is one voice. Its engine note is a wavetable played at the engine-cycle frequency
(rpm / 120: a V6 fires six times every two turns of the crank, so its strongest tone is at
rpm / 20, about 600 Hz flat out). Once a chunk (50 ms) the table is rebuilt from the car's
harmonic spectrum (one inverse FFT): strong firing orders, weaker half orders that make the
rasp, a per-team formant curve (each power unit sounds a little different), and the air
taking away the highs the further away the car is. Within a chunk everything slides sample by
sample (pitch, loudness, old table into new), so nothing steps or clicks.

The physics that matter for the ear:
- Doppler: the pitch heard is f * c / (c + v_r), v_r the speed away from the listener. At
  300 km/h that is about +5 semitones coming and -4 going: the "neeeee-owww".
- Loudness falls with distance (softened, so the far side of the track is a hum, not silence)
  and far cars are dull (the high harmonics die first).
- Stereo: where the car is, left or right of the seat.
- A gearbox per car (8 gears), so engines climb through the shifts out of the last corner and
  past the stands, and blip down the gears braking for turn 1.

numpy only. All the cars are synthesised together, as (cars x samples) arrays, so a chunk costs
about twenty vector operations whatever the number of cars (cheap enough for the Pi Zero 2 W).
On the Pi the cars are also dealt out between the sound process and worker processes
(shards.py), one bank of voices each, so the synthesis runs on the cores the display leaves idle.
"""
from __future__ import annotations

import math
import sys
import os
import zlib

import numpy as np

RATE = 22050
CHUNK = RATE // 20                 # frames per chunk (50 ms)
TABLE = 512                        # wavetable length (one engine cycle; harmonics up to 255)
NYQ_SAFE = 0.45 * RATE             # harmonics above this would alias
C_SOUND = 343.0                    # m/s
SEAT_H = 10.0                      # the seat is this far up the stand: never closer to a car than this (m)
NEAR_M = 25.0                      # loudness = 1 / (1 + r / NEAR_M) ** DIST_EXP
DIST_EXP = 0.62                    # (1 = inverse distance; less, so the far side of the track stays a hum)
AIR_HZ_M = 420_000.0               # high-frequency loss: harmonic f at r metres x exp(-f r / AIR_HZ_M)
OFF_GAIN = 0.45                    # off the throttle (lifting, braking) the engine is this much quieter...
OFF_BRIGHT = 0.55                  # ...and duller
RASP_NEAR_M = 120.0                # the exhaust's crackle is heard this close; further, only its rumble
MASTER = 0.55
END_FADE_S = 1.2                   # after the race: the sound dies away with this time constant (gone in ~7 s)
SHIFT_CUT = 0.5                    # an upshift's ignition cut: the engine drops this much, for a moment (0.8 tried: spoilt the start crescendo)
SHIFT_CRACKLE = 0.0                # ...and its exhaust crackle as it cuts: rasp x (1 + this) (3 tried, Nige preferred without)

# Variation knobs, each 0..1 (or more): 0 = off (every car the same in that respect), 1 = as
# shipped in 12982d3. All 0 by default: Nige compared them and prefers the sound without (Dec 19);
# kept for experiments. Override without editing, e.g. FZ_SOUND_VARY="lifts=0,wander=0.5" (display or
# `fz sound`), or `fz sound --vary lifts=0`.
VARY = {
    "team_timbre": 0.0,   # each team's engine voice: formants, roughness (half/uneven orders), brightness, rasp, redline
    "team_ratios": 0.0,   # each team's gearbox ratios (+-5%), so the same speed is a different pitch
    "shift_points": 0.0,  # each driver's upshift point (94-99% of the redline), varied a little at every shift
    "wander": 0.0,        # slow random drift of pitch (~1%) and loudness (~5%)
    "lifts": 0.0,         # short lifts off the throttle now and then (about one every 17 s per car at 1)
    "lateral": 0.0,       # cars heard where they are across the track (near or far side of the stand)
}


def set_vary(spec: str | None) -> None:
    """Apply "name=value,name=value" to VARY (unknown names are reported and ignored)."""
    for part in (spec or "").split(","):
        if "=" in part:
            name, val = (x.strip() for x in part.split("=", 1))
            if name in VARY:
                VARY[name] = float(val)
            else:
                print(f"sound: no variation knob {name!r} (have: {', '.join(VARY)})", file=sys.stderr, flush=True)


set_vary(os.environ.get("FZ_SOUND_VARY"))


def _spread(x: float, knob: str) -> float:
    """A random factor x (around 1) scaled towards 1 by its knob."""
    return 1.0 + (x - 1.0) * VARY[knob]

_CAR_GEARS = [12500 / v for v in (31, 40, 50, 59, 68, 77, 86, 97)]       # rpm per m/s, 1st to 8th
KINDS = {
    "car": dict(redline=12500, idle=4200, gears=_CAR_GEARS, formant=(650, 1500, 3000), rasp=0.32, gain=1.0),
    # the Safety Car: a flat-six road car, lower and growlier, never revving like the racers
    "sc": dict(redline=8200, idle=1100, gears=[8200 / v for v in (25, 36, 48, 60, 72, 84, 95)],
               formant=(300, 800, 1900), rasp=0.45, gain=0.8),
    # the Moon buggies: no air, so nothing airborne. What a spectator feels is the ground: a low,
    # muffled rumble of six wheels through the regolith and the stand, as a buggy goes by (Nige)
    "buggy": dict(redline=0, idle=0, gears=[], formant=(70, 140, 260), rasp=0.55, gain=0.9),
    # the North Pole sleighs' reindeer: the same ground rumble, a little lower and softer, as of
    # hooves drumming through packed snow (Nige: like the moon buggies)
    "hooves": dict(redline=0, idle=0, gears=[], formant=(60, 125, 240), rasp=0.4, gain=0.75),
    # ...and the spectator dome's own air plant: a faint, steady hum
    "dome": dict(redline=0, idle=0, gears=[], formant=(55, 110, 180), rasp=0.25, gain=0.07),
}
GROUND_KINDS = ("buggy", "dome", "hooves")     # felt, not heard through air: no Doppler, no crackle
GROUND_NEAR_M = 60.0                 # ground-borne rumble fades faster with distance: x 1 / (1 + r / this) ** 0.8
_K = np.arange(TABLE // 2 + 1, dtype=np.float32)
# the exhaust's puffs through one engine cycle (six firings), looked up by table index: cos^8
_PUFF = (np.cos(np.arange(TABLE, dtype=np.float64) * (np.pi * 6.0 / TABLE)) ** 8).astype(np.float32)


def _harmonic_weights(kind: str) -> np.ndarray:
    """Base loudness of each harmonic of the engine cycle (index k = k-th harmonic)."""
    w = np.zeros(_K.size, dtype=np.float32)
    if kind == "hooves":             # the buggy's rumble, with a touch more just above it for small speakers
        w = _harmonic_weights("buggy")
        w[12] = 0.6
        w[15] = 0.3
        w[18] = 0.15
        return w
    if kind == "buggy":              # wheels and suspension thumping: low orders only
        w[1:25] = 0.05
        for h, a in ((2, 0.3), (3, 0.6), (6, 1.0), (9, 0.4), (12, 0.2)):
            w[h] = a
        return w
    if kind == "dome":               # mains-like hum of fans and pumps, with a little of its harmonics
        for h, a in ((3, 0.15), (6, 1.0), (12, 0.6), (18, 0.25)):
            w[h] = a
        return w
    w[1:] = 0.10                       # every order a little: the uneven, rough part
    w[3::3] = 0.30                     # half orders (once a crank turn)
    w[6::6] = 1.0                      # the firing orders: the note itself
    w[1:] /= np.sqrt(_K[1:] / 6.0)     # gentle roll-off
    return w


_BASE = {kind: _harmonic_weights(kind) for kind in KINDS}


class Voice:
    """One car's engine: its gearbox and the state carried from chunk to chunk."""

    def __init__(self, key: str, kind: str, team: str):
        self.key, self.kind = key, kind if kind in KINDS else "car"
        self.spec = sp = KINDS[self.kind]
        rng = np.random.default_rng(zlib.crc32(f"{team}".encode()))     # team-mates share a power unit
        self.phases = np.exp(1j * rng.uniform(0, 2 * np.pi, _K.size)).astype(np.complex64)
        # each team's power unit has its own character: where its exhaust resonates (low and
        # throaty to high and shrill), how rough it is (half orders, uneven orders, exhaust rasp),
        # how bright (roll-off) and how high it revs
        tim = VARY["team_timbre"]
        jit = rng.uniform(0.72, 1.4) * rng.uniform(0.9, 1.1, 3)
        self.formants = [f * (1.0 + (j - 1.0) * tim) for f, j in zip(sp["formant"], jit)]
        self.rasp = sp["rasp"] * _spread(rng.uniform(0.5, 1.7), "team_timbre")
        self.base = _BASE[self.kind].copy()
        if self.kind not in ("buggy", "hooves"):
            k = _K
            half, uneven, tilt = rng.uniform(0.4, 2.2), rng.uniform(0.3, 2.5), rng.uniform(-0.35, 0.35)
            # (at 0: the plain engine of _harmonic_weights: half orders 0.3, the rest 0.1 of the firing orders)
            half, uneven, tilt = 1.0 + (half - 1.0) * tim, 1.0 + (uneven - 1.0) * tim, tilt * tim
            w = np.where(k % 6 == 0, 1.0, np.where(k % 3 == 0, half, uneven)).astype(np.float32)
            w[0] = 0.0
            self.base = self.base * w * ((k + 1) / 7.0) ** tilt
        self.redline = sp["redline"] * (_spread(rng.uniform(0.94, 1.06), "team_timbre") if sp["redline"] else 1.0)
        stretch = _spread(rng.uniform(0.95, 1.06), "team_ratios")      # each team's own gearbox ratios
        self.gears = [r * stretch * _spread(rng.uniform(0.985, 1.015), "team_ratios") * (self.redline / sp["redline"] if sp["redline"] else 1)
                      for r in sp["gears"]]
        own = np.random.default_rng(zlib.crc32(key.encode()))           # ...but each driver is their own
        self.rng = own
        self.phase = float(own.uniform(0, 1))
        self.noise_at = int(own.integers(0, RATE))
        self.hold = own.uniform(0.7, 0.86)       # where this driver holds the revs for the start
        self.wobble = own.uniform(4.0, 11.0)     # ...and how quickly they dance on the pedal
        self.t = 0.0
        self.gear = 0
        self.rpm = float(sp["idle"])
        self.dop = 1.0
        self.table = np.zeros(TABLE + 1, dtype=np.float32)
        self.gl = self.gr = 0.0                  # stereo gains at the end of the last chunk
        self.v_prev = None
        self.throttle = 1.0
        self.blip = 0.0                          # a throttle blip (downshift, or revving on the grid), fading
        self.cut = 0.0                           # an upshift's ignition cut, fading
        self.crack = 0.0                         # ...and this chunk's share of it, for the crackle
        self.last = None
        self.shift_at = 0.975 + (own.uniform(0.94, 0.99) - 0.975) * VARY["shift_points"]   # upshift point (redline fraction)
        self.rough = 0.0                         # slow random wander of pitch and loudness: no two fly-bys alike
        self.rough_g = 0.0
        self.lift = 0.0                          # a short lift off the throttle (traffic, a twitch, saving fuel)

    def _engine(self, v: float, accel: float, phase: str, dt: float) -> float:
        """Engine speed for this road speed (m/s) and acceleration, shifting gears as needed."""
        sp = self.spec
        self.t += dt
        if self.kind == "hooves":
            return 450.0 + v * 26.0              # (its main thump ~ rpm / 20: ~ 90 Hz at full gallop)
        if self.kind == "buggy":
            return 500.0 + v * 30.0              # wheel 'rpm': its main thump is rpm / 20 (~115 Hz flat out)
        if self.kind == "dome":
            return 1200.0 * (1.0 + 0.01 * math.sin(self.t * 0.3))        # 60 Hz, drifting a hair
        if phase == "g":                         # on the grid: idling, the odd blip of the throttle
            if self.rng.random() < dt * 0.3:
                self.blip = 1.0
            return sp["idle"] * (1.0 + 0.03 * math.sin(self.t * 5.0) + 0.9 * self.blip)
        if phase == "l":                         # lights on: holding the revs for the launch
            return self.hold * self.redline * (1.0 + 0.05 * math.sin(self.t * self.wobble))
        g = self.gears
        braking = accel < -2.0
        rpm = v * g[self.gear]
        if not braking:
            while rpm > self.redline * self.shift_at and self.gear < len(g) - 1:
                self.gear += 1
                self.cut = 1.0
                self.shift_at = min(0.995, max(0.92, self.shift_at + self.rng.normal(0, 0.015) * VARY["shift_points"]))
                rpm = v * g[self.gear]
        while self.gear > 0 and rpm < self.redline * (0.62 if braking else 0.5):
            self.gear -= 1
            rpm = v * g[self.gear]
            if braking:
                self.blip = 1.0
        if self.gear == 0 and v < 15.0 and accel > 0.5:      # pulling away: the clutch slips
            rpm = max(rpm, 0.75 * self.redline)
        return min(self.redline, max(sp["idle"], rpm))

    def step(self, lx, ly, vx, vy, phase, dt, fade=1.0):
        """This chunk's numbers: (pitch at start, at end, gains L0 R0 L1 R1, distance, brightness)."""
        self.last = (lx, ly, vx, vy)
        v = math.hypot(vx, vy)
        accel = 0.0 if self.v_prev is None or dt <= 0 else (v - self.v_prev) / dt
        self.v_prev = v
        # rough edges: pitch and loudness wander a little, and now and then a short lift
        wd = VARY["wander"] * math.sqrt(dt / 0.05)
        self.rough += -self.rough * dt / 0.6 + self.rng.normal(0, 0.012) * wd
        self.rough_g += -self.rough_g * dt / 0.4 + self.rng.normal(0, 0.05) * wd
        if phase == "r" and self.lift <= 0 and self.rng.random() < dt * 0.06 * VARY["lifts"]:
            self.lift = self.rng.uniform(0.15, 0.5)
        lifting = self.lift > 0
        self.lift -= dt
        on = 1.0 if ((accel > -2.0 and not lifting) or phase in "gl") else 0.0
        self.throttle += (on - self.throttle) * 0.5
        rpm0, rpm1 = self.rpm, self._engine(v, accel, phase, dt) * (1.0 + self.rough) * (0.97 if lifting else 1.0)
        self.rpm = rpm1
        r = math.sqrt(lx * lx + ly * ly + SEAT_H * SEAT_H)
        ground = self.kind in GROUND_KINDS
        # through the ground sound runs at km/s: no Doppler to speak of
        dop = 1.0 if ground else C_SOUND / (C_SOUND + max(-0.8 * C_SOUND, (lx * vx + ly * vy) / r))
        f0, f1 = rpm0 / 120.0 * self.dop, rpm1 / 120.0 * dop
        self.dop = dop
        sp = self.spec
        thr = self.throttle
        g = sp["gain"] * fade / (1.0 + r / NEAR_M) ** DIST_EXP
        if ground:
            g /= (1.0 + r / GROUND_NEAR_M) ** 0.8
            if self.kind in ("buggy", "hooves"):
                g *= min(1.0, v / 45.0) ** 1.3             # a standing buggy makes no rumble; a fast one most
        g *= (OFF_GAIN + (1 - OFF_GAIN) * thr) * (1.0 + 0.4 * self.blip) * (1.0 - SHIFT_CUT * self.cut) * (1.0 + self.rough_g)
        if sp["redline"]:
            g *= 0.45 + 0.55 * min(1.0, rpm1 / self.redline)              # revving harder = louder
        pan = 0.5 + (0.25 if ground else 0.46) * max(-1.0, min(1.0, lx / r))   # (felt through the body: vaguer)
        gl0, gr0 = self.gl, self.gr
        self.gl, self.gr = g * math.cos(pan * math.pi / 2), g * math.sin(pan * math.pi / 2)
        self.crack = self.cut
        self.blip *= math.exp(-dt / 0.12)
        self.cut *= math.exp(-dt / 0.05)
        bright = OFF_BRIGHT + (1 - OFF_BRIGHT) * thr
        return f0, f1, gl0, gr0, self.gl, self.gr, r, bright


class Bank:
    """A set of voices and their synthesis: give it this chunk's cars, get back float stereo (2 x
    CHUNK), unmixed. The Grandstand has one; with worker processes (shards.py) each worker has one
    too, and each car is always synthesised by the same bank, so its voice keeps its state."""

    def __init__(self, seed: int = 7):
        self.voices: dict[str, Voice] = {}
        rng = np.random.default_rng(seed)
        white = rng.standard_normal(RATE * 2)
        bright = np.diff(white, prepend=0.0) * 0.6 + white * 0.4                # a little high-passed
        dull = white.copy()
        for _ in range(3):                                                     # box-car passes: low-passed
            dull = np.convolve(dull, np.ones(9) / 9, mode="same")
        self.noise_b = (bright / np.max(np.abs(bright))).astype(np.float32)
        self.noise_d = (dull / np.max(np.abs(dull))).astype(np.float32)
        # the noise as overlapping CHUNK-long windows (wrapping round): a car's noise this chunk is
        # one row, a straight copy instead of a gather of every sample
        L = self.noise_b.size
        self.win_b = np.lib.stride_tricks.sliding_window_view(np.concatenate([self.noise_b, self.noise_b[:CHUNK]]), CHUNK)[:L]
        self.win_d = np.lib.stride_tricks.sliding_window_view(np.concatenate([self.noise_d, self.noise_d[:CHUNK]]), CHUNK)[:L]
        self.ramp = (np.arange(1, CHUNK + 1, dtype=np.float32) / CHUNK)
        j = np.arange(1, CHUNK + 1, dtype=np.float64)
        # the phase after j samples of a pitch sliding linearly from f0 to f1 over the chunk, in cycles:
        # (f0 * j + (f1 - f0) * j (j + 1) / 2n) / RATE (the running sum, done in closed form)
        self.ph_a = j / RATE
        self.ph_b = j * (j + 1) / (2.0 * CHUNK * RATE)

    def render(self, cars, phase: str, dt: float = CHUNK / RATE) -> np.ndarray | None:
        """cars: (key, kind, team, lx, ly, vx, vy) as Grandstand.chunk takes them, only this bank's.
        Voices not among them fade out over this chunk and are dropped. None: nothing to hear."""
        rows = []                                   # (voice, its numbers this chunk)
        seen = set()
        if phase != "q":
            for key, kind, team, lx, ly, vx, vy in cars:
                vo = self.voices.get(key)
                if vo is None or vo.kind != (kind if kind in KINDS else "car"):
                    vo = self.voices[key] = Voice(key, kind, team)
                seen.add(key)
                rows.append((vo, vo.step(lx, ly, vx, vy, phase, dt)))
        for key in [k for k in self.voices if k not in seen]:
            vo = self.voices.pop(key)               # gone (retired, pitted, the race over): fades out over this chunk
            if vo.last is not None:
                rows.append((vo, vo.step(*vo.last, "r" if phase == "q" else phase, dt, fade=0.0)))
        return self._synth(rows, CHUNK) if rows else None

    def _synth(self, rows, n) -> np.ndarray:
        V = len(rows)
        num = np.array([r[1] for r in rows], dtype=np.float32)          # (V, 8)
        f0, f1, gl0, gr0, gl1, gr1, dist, bright = num.T
        # the spectrum each car is heard with: its engine's own, its formants, the air's loss
        fk = _K[None, :] * np.maximum(f1, 1.0)[:, None]                 # (V, K) Hz of each harmonic
        form = np.array([vo.formants for vo, _ in rows], dtype=np.float32)
        a1, a2, a3 = (form[:, i:i + 1] for i in range(3))
        shape = (1.0 / (1.0 + ((fk - a1) / (0.9 * a1)) ** 2)
                 + 0.7 / (1.0 + ((fk - a2) / (0.6 * a2)) ** 2)
                 + 0.4 * bright[:, None] / (1.0 + ((fk - a3) / (0.5 * a3)) ** 2))
        base = np.stack([vo.base for vo, _ in rows]) * shape
        amp = base * np.exp(-fk * (dist[:, None] / AIR_HZ_M))
        amp[fk > NYQ_SAFE] = 0.0
        phases = np.stack([vo.phases for vo, _ in rows])
        tab = np.fft.irfft(amp * phases, TABLE, axis=1).astype(np.float32)
        # each table at a level that keeps a far, dull car from vanishing: its loss of highs is heard
        # as a duller sound, not only a quieter one
        peak = np.maximum(np.max(np.abs(tab), axis=1), 1e-9)
        keep = np.minimum(1.0, amp.sum(axis=1) / np.maximum(base.sum(axis=1), 1e-9))
        tab *= ((0.35 + 0.65 * keep) / peak)[:, None]
        new = np.empty((V, TABLE + 1), dtype=np.float32)
        new[:, :TABLE] = tab
        new[:, TABLE] = tab[:, 0]
        old = np.stack([vo.table for vo, _ in rows])
        # play the tables through the chunk, pitch sliding from f0 to f1, old table into new
        ramp = self.ramp
        ph0 = np.array([vo.phase for vo, _ in rows], dtype=np.float64)
        f0d = f0.astype(np.float64)
        ph = ph0[:, None] + f0d[:, None] * self.ph_a + (f1 - f0d)[:, None] * self.ph_b
        frac = ph - np.floor(ph)                                        # (much cheaper than ph % 1.0)
        pos = (frac * TABLE).astype(np.float32)
        i = np.minimum(pos.astype(np.int32), TABLE - 1)      # (float32 can round 0.99999 up to a whole cycle)
        fr = pos - i
        flat = i + (np.arange(V, dtype=np.int32) * (TABLE + 1))[:, None]
        o_a, o_b = old.ravel().take(flat), old.ravel().take(flat + 1)
        n_a, n_b = new.ravel().take(flat), new.ravel().take(flat + 1)
        o = o_a + (o_b - o_a) * fr
        sig = o + ((n_a + (n_b - n_a) * fr) - o) * ramp[None, :]
        # exhaust rasp: noise bursts at every firing, crackly close by, a rumble further off
        rasp = np.array([vo.rasp * (1.0 + SHIFT_CRACKLE * vo.crack) for vo, _ in rows], dtype=np.float32)
        if rasp.any():
            c = _PUFF.take(i)                                           # cos^8: a puff per firing
            at = np.array([vo.noise_at for vo, _ in rows])
            near = (np.exp(-dist / RASP_NEAR_M) * bright).astype(np.float32)[:, None]
            near *= np.array([vo.kind not in GROUND_KINDS for vo, _ in rows], dtype=np.float32)[:, None]   # (ground: rumble only)
            nb = self.win_b[at]
            nd = self.win_d[at]
            c *= rasp[:, None]
            sig += c * (near * nb + (1 - near) * 0.6 * nd)
        for k, (vo, _) in enumerate(rows):
            vo.phase = float(frac[k, -1])
            vo.table = new[k]
            vo.noise_at = (vo.noise_at + n) % self.noise_b.size
        # the gains slide linearly through the chunk: g(t) = g0 + (g1 - g0) ramp(t), so the mix down
        # to two channels is four (V)x(V x n) products instead of two big multiply-and-sums
        g0 = np.stack([gl0, gr0])                                       # (2, V)
        gd = np.stack([gl1 - gl0, gr1 - gr0])
        return g0 @ sig + (gd @ sig) * ramp[None, :]


class Grandstand:
    """All the voices, mixed: give it the cars once a chunk, get back 16-bit stereo.

    workers > 0: that many extra processes (shards.py) share the synthesis, each with its own
    bank of voices; the cars are dealt out between them and this process's own bank, so the Pi's
    otherwise idle cores do most of the work. The sound is the same either way."""

    def __init__(self, seed: int = 7, workers: int = 0):
        self.bank = Bank(seed)
        self.pool = None
        if workers > 0:
            from .shards import Pool
            self.pool = Pool(workers, seed)
        from .pitlane import PitLane
        self.pit = PitLane()
        from .bells import Bells
        self.bells = Bells()
        self.pit_clock: dict[str, float] = {}                                    # each stop's smoothed clock
        self.echo = np.zeros((2, int(0.045 * RATE)), dtype=np.float32)          # the stand roof's slap-back
        self.level = 0.0
        self.end = 1.0                       # the end-of-race fade (1 = full)
        self.ramp = self.bank.ramp

    @property
    def voices(self) -> dict[str, Voice]:
        """The voices synthesised in this process (all of them, without workers)."""
        return self.bank.voices

    def chunk(self, cars, phase: str, dt: float = CHUNK / RATE, gain: float = 1.0) -> bytes:
        """cars: iterable of (key, kind, team, lx, ly, vx, vy): each car's place and velocity relative
        to the seat (x to the listener's right, y ahead, metres). phase: g (on the grid), l (red
        lights: revs up), r (racing), e (the race is over: the cars are no longer moving, so the
        sound fades away over END_FADE_S), q (quiet: paused, or between races). Pit stops
        (8-tuples, see pitlane.py) come in the same list and are mixed in here."""
        n = CHUNK
        if phase == "e":
            self.end *= math.exp(-dt / END_FADE_S)
            phase = "r" if self.end > 0.003 else "q"
        else:
            self.end = 1.0
        cars = list(cars)
        stops = [c for c in cars if len(c) == 8] if phase != "q" else []
        if stops:
            cars = [c for c in cars if len(c) != 8]
        stops = self._smooth(stops, dt)
        sleighs = [c for c in cars if c[1] == "sleigh"]          # no engine: bells (bells.py) and hooves:
        if sleighs:                                              # a ground rumble like the Moon buggies'
            cars = [c[:1] + ("hooves",) + c[2:] if c[1] == "sleigh" else c for c in cars]
        if self.pool is not None and self.pool.alive():
            mine = self.pool.send(cars if phase != "q" else [], phase, dt)   # the workers start on theirs...
            parts = [self.bank.render(mine, phase, dt)]                       # ...while this one does its own
            parts += self.pool.collect()
        else:
            parts = [self.bank.render(cars, phase, dt)]
        parts.append(self.pit.render(stops, n))
        parts.append(self.bells.render(sleighs if phase != "q" else [], n))
        parts = [p for p in parts if p is not None]
        both = np.zeros((2, n), dtype=np.float32) if not parts else parts[0]
        for p in parts[1:]:
            both = both + p
        target = gain * MASTER * self.end
        # the stand roof's slap-back: a faint copy 45 ms later
        tail = np.concatenate([self.echo, both], axis=1)
        both = both + 0.18 * tail[:, :n]
        self.echo = tail[:, -self.echo.shape[1]:]
        lvl = self.level + (target - self.level) * self.ramp
        self.level = target
        both = np.tanh(both * lvl)                  # soft limit: twenty cars at once never clip
        out = np.empty(2 * n, dtype=np.int16)
        out[0::2] = both[0] * 32000
        out[1::2] = both[1] * 32000
        return out.tobytes()

    def _smooth(self, stops, dt: float):
        """Each stop's clock runs on by a chunk at a time; an update only moves it if it is
        clearly out (the updates come with their own jitter, which would click)."""
        clock, out = {}, []
        for s in stops:
            el = s[5]
            prev = self.pit_clock.get(s[0])
            if prev is not None and abs(prev + dt - el) < 0.15:
                el = prev + dt
            clock[s[0]] = el
            out.append(s[:5] + (el,) + s[6:])
        self.pit_clock = clock
        return out

    def close(self) -> None:
        if self.pool is not None:
            self.pool.close()
            self.pool = None
