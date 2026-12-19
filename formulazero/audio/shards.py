"""Worker processes for the engine sound: each synthesises its share of the cars.

The Pi Zero 2 W has four cores, and one process's numpy uses one. So the sound process deals the
cars out: each worker owns a bank of voices (engine.Bank) and, once a chunk, gets the cars dealt
to it, synthesises them and sends back their stereo mix (2 x CHUNK float32, 8.8 KB), while the
sound process does its own share. A car stays with the bank it was first dealt to for as long as
it is heard, so its voice (gear, phase, wavetable, wander) carries on exactly as it would in one
process: the sound is the same, whichever process makes it.

Workers are forked from the sound process (numpy already loaded, so they cost little memory).
If one dies, its cars move to the sound process (they restart their voices: a moment's change
in tone, no silence) and the sound carries on with the rest.
"""
from __future__ import annotations

import multiprocessing as mp
import os
import sys

import numpy as np

from .engine import CHUNK, Bank

REPLY_TIMEOUT_S = 2.0           # a worker this late is taken as dead (a chunk is 50 ms)


def default_workers() -> int:
    """How many workers to start when none is asked for: on Linux (the Pi), one for every core
    beyond the two the display and the sound process itself use, at most two; none on a Mac
    (fork there is unsafe, and the sound has the power it needs)."""
    if not sys.platform.startswith("linux"):
        return 0
    return max(0, min(2, (os.cpu_count() or 1) - 2))


def _serve(conn, seed: int, parent: int, others: list) -> None:
    for c in others:                                # the sound process's ends of this and the earlier workers'
        c.close()                                   # pipes: held here, they would never see it close
    bank = Bank(seed)
    silent = np.zeros((2, CHUNK), dtype=np.float32)
    while True:
        try:
            if not conn.poll(2.0):
                if os.getppid() != parent:          # the sound process has gone: so do we
                    return
                continue
            cars, phase, dt = conn.recv()
        except (EOFError, OSError):
            return
        out = bank.render(cars, phase, dt)
        try:
            conn.send_bytes((silent if out is None else out.astype(np.float32, copy=False)).tobytes())
        except (BrokenPipeError, OSError):
            return


class Pool:
    def __init__(self, workers: int, seed: int = 7):
        ctx = mp.get_context("fork")
        self.conns = []
        self.procs = []
        self.owner: dict[str, int] = {}             # car key -> 0 (this process) or worker index + 1
        self.load = [0] * (workers + 1)             # cars dealt to each bank, this process first
        self.waiting: list[int] = []
        me = os.getpid()
        for _ in range(workers):
            here, there = ctx.Pipe()
            p = ctx.Process(target=_serve, args=(there, seed, me, self.conns + [here]), daemon=True, name="fz-sound-worker")
            p.start()
            there.close()
            self.conns.append(here)
            self.procs.append(p)

    def alive(self) -> bool:
        return any(c is not None for c in self.conns)

    def send(self, cars, phase: str, dt: float) -> list:
        """Deal this chunk's cars out and start the workers on theirs; returns this process's own."""
        dealt = [[] for _ in self.load]
        for car in cars:
            key = car[0]
            b = self.owner.get(key)
            if b is None or (b and self.conns[b - 1] is None):
                # a new car: to the bank with the fewest (this process last, it also mixes)
                live = [k for k in range(len(self.load)) if k == 0 or self.conns[k - 1] is not None]
                b = min(live, key=lambda k: (self.load[k], k == 0, k))
                self.owner[key] = b
                self.load[b] += 1
            dealt[b].append(car)
        # cars not heard this chunk: their banks fade them out now and forget them, so do we
        here = {car[0] for car in cars}
        for key in [k for k in self.owner if k not in here]:
            self.load[self.owner.pop(key)] -= 1
        self.waiting = []
        for w, conn in enumerate(self.conns):
            if conn is None:
                continue
            try:
                conn.send((dealt[w + 1], phase, dt))
                self.waiting.append(w)
            except (BrokenPipeError, OSError):
                self._lost(w)
        return dealt[0]

    def collect(self) -> list:
        """Each worker's stereo for this chunk (None where a worker had nothing or has died)."""
        out = []
        for w in self.waiting:
            conn = self.conns[w]
            try:
                if not conn.poll(REPLY_TIMEOUT_S):
                    raise TimeoutError
                out.append(np.frombuffer(conn.recv_bytes(), dtype=np.float32).reshape(2, CHUNK))
            except (EOFError, OSError, TimeoutError, ValueError):
                self._lost(w)
                out.append(None)
        self.waiting = []
        return out

    def _lost(self, w: int) -> None:
        print(f"sound: worker {w + 1} stopped; its cars move to the sound process", file=sys.stderr, flush=True)
        try:
            self.conns[w].close()
        except OSError:
            pass
        self.conns[w] = None
        p = self.procs[w]
        if p.is_alive():
            p.kill()
        for key in [k for k, b in self.owner.items() if b == w + 1]:
            del self.owner[key]                      # dealt again (to a live bank) next chunk
        self.load[w + 1] = 0

    def close(self) -> None:
        for w, conn in enumerate(self.conns):
            if conn is not None:
                conn.close()
                self.conns[w] = None
        for p in self.procs:
            p.join(1.0)
            if p.is_alive():
                p.kill()
