"""The display's end of the race sound: starts the sound process and tells it, 20 times a
second, where every car is relative to the grandstand seat. Never waits on it: if the pipe is
full an update is simply dropped (the next one is 50 ms away)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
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


def read_exact(out, size: int):
    """Exactly size bytes from a raw pipe, which hands over whatever has arrived (often less);
    None at the end of the stream."""
    buf = bytearray()
    while len(buf) < size:
        part = out.read(size - len(buf))
        if not part:
            return None
        buf += part
    return bytes(buf)


class SoundLink:
    def __init__(self, device: str | None = None, workers: int | None = None, web=None):
        self.proc = None
        self.web = web                 # web listeners (web.hub.AudioCast), fed from the sound process
        self.web_on = False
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
            self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, bufsize=0,
                                         stdout=subprocess.PIPE if web is not None else None)
            os.set_blocking(self.proc.stdin.fileno(), False)
            if web is not None:
                threading.Thread(target=self._read_web, daemon=True, name="sound-web").start()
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
        msg = encode(phase, speed, cars)
        if self.web is not None and self.web.listening() != self.web_on:
            self.web_on = not self.web_on
            msg = (b"L1\n" if self.web_on else b"L0\n") + msg
        try:
            self.proc.stdin.write(msg)
        except BlockingIOError:                     # the sound process is behind: skip this one
            if msg[:1] == b"L":
                self.web_on = not self.web_on       # (and say the listener change again next time)
        except (BrokenPipeError, OSError):
            print("sound: the sound process has stopped", flush=True)
            self.proc = None

    def _read_web(self) -> None:
        """The sound process's chunks for web listeners, handed straight to them."""
        from .player import WEB_FRAME
        from .engine import CHUNK
        size = WEB_FRAME.size + CHUNK * 4
        out = self.proc.stdout
        while True:
            frame = read_exact(out, size)
            if frame is None:            # the sound process has gone
                self.web.available = False
                return
            try:
                self.web.publish(frame)
            except Exception as e:       # a listener's trouble must never stop the feed for the rest
                print(f"sound: web listener error ({e})", flush=True)

    def close(self) -> None:
        if self.proc is not None:
            try:
                self.proc.stdin.close()
                self.proc.wait(2)
            except Exception:
                self.proc.kill()
            self.proc = None
