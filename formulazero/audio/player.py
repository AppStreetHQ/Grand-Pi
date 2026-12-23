"""The race sound process: reads the cars from the display on standard input, synthesises the
grandstand's sound (engine.py) and plays it out of the HDMI port with aplay (on a Mac, through
pygame's mixer). Its own process, as PicoTank's sound is, so the mixing never competes with
the drawing loop for the interpreter.

  python -m formulazero.audio.player                       # (started by the display)
  python -m formulazero.audio.player --wav race.wav --track neon-strip --seconds 90
        # no playing: run a race headless and write what the grandstand hears to race.wav
"""
from __future__ import annotations

import argparse
import os
import queue
import struct
import subprocess
import sys
import threading
import time
import wave

# numpy's BLAS would start a thread per core for its matrix products; ours are tiny, and the
# cores are better left to the display and the synthesis workers
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

from .engine import CHUNK, RATE, Grandstand
from .scene import decode

MAX_EXTRAPOLATE_S = 0.2
LATENCY_S = 0.2                 # aplay's buffer (-B 200000): the cars are placed where they will be when heard
WEB_FRAME = struct.Struct("<d")  # web listeners: each chunk goes to the display stamped with when it is heard


class WebOut:
    """Chunks for the web race view, back to the display on standard output, but only while
    someone is listening (the display says so with an "L1"/"L0" line). A thread does the
    writing and a short queue sits in front of it: if the display is slow to take them, chunks
    are dropped here, so the speaker's sound never waits for the web."""

    def __init__(self):
        self.on = False
        self.q: queue.Queue = queue.Queue(maxsize=8)
        threading.Thread(target=self._send, daemon=True, name="web-out").start()

    def put(self, heard_at: float, data: bytes) -> None:
        if self.on:
            try:
                self.q.put_nowait(WEB_FRAME.pack(heard_at) + data)
            except queue.Full:
                pass

    def _send(self) -> None:
        out = sys.stdout.buffer
        while True:
            frame = self.q.get()
            try:
                out.write(frame)
                out.flush()
            except (OSError, ValueError):
                return


def log(msg: str) -> None:
    print("sound: " + msg, file=sys.stderr, flush=True)


class MixerSink:
    """pygame's mixer standing in for aplay on a Mac: queue a chunk behind the one playing."""

    def __init__(self):
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        import pygame
        self.pg = pygame
        pygame.mixer.init(frequency=RATE, size=-16, channels=2, buffer=1024)
        self.ch = pygame.mixer.Channel(0)

    def write(self, data: bytes) -> None:
        snd = self.pg.mixer.Sound(buffer=data)
        while True:
            if not self.ch.get_busy():
                self.ch.play(snd)
                return
            if self.ch.get_queue() is None:
                self.ch.queue(snd)
                return
            time.sleep(0.004)


class AplaySink:
    def __init__(self, device: str | None):
        cmd = ["aplay", "-q", "-t", "raw", "-f", "S16_LE", "-r", str(RATE), "-c", "2", "-B", "200000"]
        if device:
            cmd += ["-D", device]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, bufsize=0)  # stdout carries the web feed
        try:
            import fcntl
            fcntl.fcntl(self.proc.stdin.fileno(), 1031, 4096)   # F_SETPIPE_SZ: small, so the sound keeps up with the picture
        except Exception:
            pass

    def write(self, data: bytes) -> None:
        self.proc.stdin.write(data)


class Live:
    """The latest update from the display, moved on by each car's velocity to the moment heard."""

    def __init__(self):
        self.lock = threading.Lock()
        self.phase, self.speed, self.cars, self.at = "q", 1.0, [], 0.0

    def set(self, phase, speed, cars):
        with self.lock:
            self.phase, self.speed, self.cars, self.at = phase, speed, cars, time.monotonic()

    def now(self):
        with self.lock:
            phase, speed, cars, at = self.phase, self.speed, self.cars, self.at
        age = time.monotonic() - at
        if age > 2.0:                                   # the display has gone quiet (paused, or busy loading)
            return "q", []
        dt = (min(age, MAX_EXTRAPOLATE_S) + LATENCY_S) * speed
        return phase, [c[:5] + (c[5] + dt,) + c[6:] if len(c) == 8 else          # a pit stop: its clock moves on
                       (c[0], c[1], c[2], c[3] + c[5] * dt, c[4] + c[6] * dt, c[5], c[6]) for c in cars]


def play(device: str | None, follow_parent: int, workers: int = -1) -> None:
    from .shards import default_workers
    if workers < 0:
        workers = default_workers()
    # the workers are forked first, before this process has any other thread
    stand = Grandstand(workers=workers)
    log(f"synthesising with {workers} worker process{'es' if workers != 1 else ''}" if workers else "synthesising in one process")
    live = Live()
    web = WebOut()
    stop = threading.Event()

    def read():
        try:
            for line in sys.stdin:
                if line.startswith("L"):                # web listeners: L1 someone is, L0 nobody
                    web.on = line[1:2] == "1"
                    continue
                u = decode(line)
                if u:
                    live.set(*u)
        except (OSError, ValueError):
            pass
        stop.set()                                      # the display has closed our standard input: done

    threading.Thread(target=read, daemon=True, name="updates").start()
    sink = None
    while not stop.is_set():
        if follow_parent and os.getppid() != follow_parent:
            break
        if sink is None:
            try:
                sink = MixerSink() if sys.platform == "darwin" else AplaySink(device)
                log("playing" + (" through pygame's mixer" if sys.platform == "darwin" else " with aplay"))
            except Exception as e:
                log(f"cannot play: {e}; trying again in 5 s")
                stop.wait(5)
                continue
        phase, cars = live.now()
        try:
            data = stand.chunk(cars, phase)
            web.put(time.monotonic() + LATENCY_S, data)     # heard on the TV about then
            sink.write(data)
        except (OSError, ValueError) as e:
            log(f"the player stopped ({e}); trying again in 3 s")
            sink = None
            stop.wait(3)
    stand.close()


def render_race(path: str, track_id: str, seconds: float, seed: int, skip: float, laps: int | None,
                workers: int = 0) -> None:
    """A race run headless, and what the seat hears of it written to a WAV file: two seconds of
    the grid, five red lights, lights out, and the race (skip = race seconds to fast-forward)."""
    from ..sim.entities import default_entries
    from ..sim.race import Race
    from ..sim.track import load_track
    from .scene import Seat, cars_heard
    track = load_track(track_id)
    race = Race(track, default_entries(), laps=laps, seed=seed, grid="pace")
    seat = Seat(track, race.cars[0].profile)
    stand = Grandstand(workers=workers)
    dt = CHUNK / RATE
    t = 0.0 if not skip else 7.6
    if skip:
        target = skip
        while race.t < target and not race.finished:
            race.step()
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        while t < seconds + (7.6 if skip else 0):
            if t < 2.0:
                phase = "g"
            elif t < 7.6:
                phase = "l"
            else:
                phase = "e" if race.finished else "r"
                target = race.t + dt
                while race.t < target and not race.finished:
                    race.step()
            cars = cars_heard(race, seat)
            w.writeframes(stand.chunk(cars, phase))
            t += dt
    stand.close()
    log(f"wrote {path} ({seconds:.0f} s of {track.name}, seed {seed})")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--device", default=None, help="ALSA device for aplay -D (default: the system's, HDMI on the Pi)")
    ap.add_argument("--follow-parent", type=int, default=0, help="exit when this process is no longer our parent")
    ap.add_argument("--wav", default=None, help="write a headless race's sound to this file instead of playing")
    ap.add_argument("--track", default="neon-strip")
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--skip", type=float, default=0.0, help="with --wav: start this many race seconds in (no grid)")
    ap.add_argument("--laps", type=int, default=None)
    ap.add_argument("--workers", type=int, default=-1,
                    help="extra processes sharing the synthesis (default: 2 on a 4-core Pi, 0 on a Mac; with --wav: 0)")
    args = ap.parse_args(argv)
    if args.wav:
        render_race(args.wav, args.track, args.seconds, args.seed, args.skip, args.laps, max(0, args.workers))
        return
    try:
        os.nice(5)
    except OSError:
        pass
    play(args.device, args.follow_parent, args.workers)


if __name__ == "__main__":
    main()
