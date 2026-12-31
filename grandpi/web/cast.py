"""Sends the live streams (timing, race view, sound) to every web viewer from one thread.

The web server runs inside the display process, so what it does per viewer comes out of the TV's
frame time. With a thread per stream, each one woke for every message; here one thread wakes
once, packs the message once (gzip) and hands the same bytes to everybody without ever waiting
for a slow connection: a viewer who can't keep up skips to the newest message.
"""
from __future__ import annotations

import socket
import threading
import time
import zlib
from collections import deque

PING_S = 5.0         # a quiet stream still says something this often
STUCK_S = 20.0       # nothing taken for this long: the viewer has gone, free the place
RETRY_S = 0.05       # how soon to try again on a connection that was full
SOUND_BACKLOG = 10   # chunks (50 ms each) kept for a listener who is behind
SEND_BUFFER = 65536  # little enough that a slow viewer gets recent data, not a long queue of old
GZIP_HEAD = b"\x1f\x8b\x08\0\0\0\0\0\0\xff"


class Packer:
    """gzip for a stream that viewers join at any point: every message ends in a full flush, so it
    unpacks without the ones before it and the same bytes do for everybody."""

    def __init__(self):
        self._z = zlib.compressobj(6, zlib.DEFLATED, -15)

    def __call__(self, data: bytes) -> bytes:
        return self._z.compress(data) + self._z.flush(zlib.Z_FULL_FLUSH)


class _Viewer:
    def __init__(self, sock: socket.socket, source, packed: bool, head: bytes):
        self.sock, self.source, self.packed = sock, source, packed      # source None: the sound
        self.version = -1
        self.pending = memoryview(head)
        self.queue: deque = deque()          # sound chunks waiting
        self.moved = self.said = time.monotonic()
        self.done = threading.Event()


class Caster:
    def __init__(self):
        self._cond = threading.Condition()
        self._viewers: list[_Viewer] = []
        self._chunks: list[bytes] = []       # sound since the last round
        self._dirty = False
        self._closed = False
        self._thread: threading.Thread | None = None
        self._packers: dict = {}
        self.has_listeners = False

    # ---- the display and the sound process's reader
    def wake(self) -> None:
        with self._cond:
            self._dirty = True
            self._cond.notify()

    def sound(self, frame: bytes) -> None:
        if self.has_listeners:
            with self._cond:
                self._chunks.append(frame)
                self._cond.notify()

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify()
            if self._thread is None:
                self._drop(self._viewers)

    # ---- a web request
    def serve(self, sock: socket.socket, source, packed: bool = False, head: bytes = b"") -> None:
        """Send source (a Channel, None = the sound) down sock until the viewer goes; returns then."""
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, SEND_BUFFER)
        except OSError:
            pass
        sock.setblocking(False)
        v = _Viewer(sock, source, packed, (GZIP_HEAD if packed else b"") + head)
        with self._cond:
            if self._closed:
                return
            self._viewers.append(v)
            self.has_listeners = any(x.source is None for x in self._viewers)
            self._dirty = True
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="gp-cast", daemon=True)
                self._thread.start()
            self._cond.notify()
        v.done.wait()

    # ---- the one thread
    def _drop(self, gone: list[_Viewer]) -> None:      # with the lock held
        self._viewers = [v for v in self._viewers if v not in gone]
        self.has_listeners = any(v.source is None for v in self._viewers)
        for v in gone:
            v.done.set()

    def _run(self) -> None:
        waiting = False
        while True:
            with self._cond:
                if not (self._dirty or self._chunks or self._closed):
                    self._cond.wait(RETRY_S if waiting else 1.0 if self._viewers else None)
                if self._closed:
                    self._drop(self._viewers)
                    return
                viewers, chunks = self._viewers, self._chunks
                self._chunks, self._dirty = [], False
            now, cache, gone, waiting = time.monotonic(), {}, [], False
            for v in viewers:
                try:
                    self._feed(v, chunks, cache, now)
                except OSError:
                    gone.append(v)
                    continue
                if v.pending or v.queue:
                    waiting = True
                    if now - v.moved > STUCK_S:
                        gone.append(v)
            if gone:
                with self._cond:
                    self._drop(gone)

    def _feed(self, v: _Viewer, chunks: list[bytes], cache: dict, now: float) -> None:
        if v.source is None:
            v.queue.extend(chunks)
            while len(v.queue) > SOUND_BACKLOG:
                v.queue.popleft()
        while True:
            if not v.pending:
                data = self._next(v, cache, now)
                if data is None:
                    v.moved = now
                    return
                v.pending = memoryview(data)
                v.said = now
            try:
                n = v.sock.send(v.pending)
            except (BlockingIOError, InterruptedError):
                return
            v.moved = now
            v.pending = v.pending[n:]

    def _next(self, v: _Viewer, cache: dict, now: float) -> bytes | None:
        """The next thing to send this viewer, if there is one."""
        if v.source is None:
            return v.queue.popleft() if v.queue else None
        src = v.source
        if src not in cache:
            cache[src] = src.latest()        # one version for everybody this round
        version, text = cache[src]
        if version == v.version:
            if now - v.said < PING_S:
                return None
            return self._bytes(src, ("ping", v.packed), "event: ping\ndata: 1", v.packed, cache)
        v.version = version
        return self._bytes(src, (src, v.packed), "data: " + text, v.packed, cache)

    def _bytes(self, src, key, text: str, packed: bool, cache: dict) -> bytes:
        if key not in cache:
            data = text.encode() + b"\n\n"
            if packed:
                if src not in self._packers:
                    self._packers[src] = Packer()
                data = self._packers[src](data)
            cache[key] = data
        return cache[key]
