"""Rewind: keep a copy of the race every few seconds of race time, so the watcher can jump back
and see a stretch again. The race picks up from the copy with every dice stream exactly where it
was, so it plays out the same as the first time: rewinding never changes a result."""
from __future__ import annotations

from collections import deque

SNAP_EVERY_S = 5.0        # race seconds between copies (cheap: ~1 ms each, shared data not copied)
KEEP_S = 90.0             # how far back it can go
REWIND_S = 15.0           # one press goes back this far


class Rewind:
    def __init__(self):
        self.snaps: deque = deque()

    def note(self, race) -> None:
        """Call before each step: copies the race when it's due."""
        if race.finished or (self.snaps and race.t - self.snaps[-1].t < SNAP_EVERY_S):
            return
        self.snaps.append(race.snapshot())
        while self.snaps and race.t - self.snaps[0].t > KEEP_S + SNAP_EVERY_S:
            self.snaps.popleft()

    def back(self, race, secs: float = REWIND_S):
        """The race as it was about secs ago (the copy is handed over and forgotten), or None."""
        if race.finished or not self.snaps:
            return None
        want = race.t - secs
        keep = [s for s in self.snaps if s.t <= want]
        pick = keep[-1] if keep else self.snaps[0]
        if pick.t >= race.t:
            return None
        while self.snaps and self.snaps[-1].t >= pick.t:
            self.snaps.pop()
        return pick
