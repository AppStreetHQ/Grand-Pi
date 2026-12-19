"""The display's end of the race sound: starts the sound process and tells it, 20 times a
second, where every car is relative to the grandstand seat. Never waits on it: if the pipe is
full an update is simply dropped (the next one is 50 ms away)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time

from .scene import Seat, cars_heard, encode

SEND_EVERY_S = 0.05


def available() -> str | None:
    """Why there can be no sound here, or None if there can."""
    try:
        import numpy  # noqa: F401
    except ImportError:
        return "no numpy (pip install numpy)"
    if sys.platform != "darwin" and not shutil.which("aplay"):
        return "no aplay (sudo apt-get install alsa-utils)"
    return None


class SoundLink:
    def __init__(self, device: str | None = None, workers: int | None = None):
        self.proc = None
        self.seat = None
        self.seat_for = None
        self.sent_at = 0.0
        why = available()
        if why:
            print(f"sound: off ({why})", flush=True)
            return
        cmd = [sys.executable, "-m", "formulazero.audio.player", "--follow-parent", str(os.getpid())]
        if device:
            cmd += ["--device", device]
        if workers is not None:
            cmd += ["--workers", str(workers)]
        try:
            self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, bufsize=0)
            os.set_blocking(self.proc.stdin.fileno(), False)
        except OSError as e:
            print(f"sound: did not start ({e})", flush=True)
            self.proc = None

    def update(self, race, phase: str, speed: float) -> None:
        """phase: g (grid), l (red lights), r (racing), e (race over: fade out), q (quiet)."""
        if self.proc is None:
            return
        now = time.monotonic()
        if now - self.sent_at < SEND_EVERY_S:
            return
        self.sent_at = now
        if self.seat_for is not race.track:
            self.seat, self.seat_for = Seat(race.track, race.cars[0].profile), race.track
        cars = cars_heard(race, self.seat) if phase != "q" else []
        try:
            self.proc.stdin.write(encode(phase, speed, cars))
        except BlockingIOError:
            pass                                    # the sound process is behind: skip this one
        except (BrokenPipeError, OSError):
            print("sound: the sound process has stopped", flush=True)
            self.proc = None

    def close(self) -> None:
        if self.proc is not None:
            try:
                self.proc.stdin.close()
                self.proc.wait(2)
            except Exception:
                self.proc.kill()
            self.proc = None
