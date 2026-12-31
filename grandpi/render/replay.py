"""Incident effects: an impact burst where cars touch, and a slow-motion replay of it, zoomed in,
in a picture-in-picture box (with a flashing R) while the live race carries on around it.

Every drawn frame's car poses are kept for the last few seconds of race time (a few KB). When a
contact happens, the burst shows on the map straight away; once the moments after it have been
recorded, the box replays from just before the hit to just after, at REPLAY_RATE, magnified ZOOM
times, in the corner of the track area with the least circuit in it.
"""
from __future__ import annotations

import math
from collections import deque

import pygame

from .venue import TRACK_W, H

BURST_S = 0.9            # how long an impact burst shows (race seconds)
BURST_PX = 22            # burst size on the map (world px)
BEFORE_S, AFTER_S = 2.5, 1.5    # replay window around the hit (race seconds)
REPLAY_RATE = 0.4        # replay speed (race seconds per real second): slow motion
ZOOM = 3.0
REPLAY_CAR = 0.5               # cars drawn at this fraction of their (larger than life) size in the inset
BOX_W, BOX_H = 160, 90   # inset size (world px)
ACTION_GAP_S = 40.0      # overtakes/spins: at most one replay per this many race seconds
ACTION_TOP = 5           # passes for these positions (and up) get a replay
PASS_WINDOW = (4.0, 2.0) # the picture shows the pass ~1-1.5 s before the sim calls it: this puts it just past the middle
SPIN_WINDOW = (1.5, 2.5)
TOUCH_PX = 2.0           # cars as drawn this close (world px) have met
TOUCH_WAIT_S = 2.0       # burst at the latest this long after the sim's contact
KEEP_S = 10.0            # race seconds of poses kept


def burst_surface(size_px: int) -> pygame.Surface:
    """A cartoon impact star: orange spikes, yellow body, white-hot centre (supersampled)."""
    ss = 3
    n = size_px * ss
    s = pygame.Surface((n, n), pygame.SRCALPHA)
    c = n / 2

    def star(r_out, r_in, spikes, rot, colour):
        pts = []
        for i in range(spikes * 2):
            r = r_out if i % 2 == 0 else r_in
            a = rot + math.pi * i / spikes
            # uneven spikes look more like a bang than a perfect star
            r *= 1.0 - 0.18 * ((i * 7) % 3) / 2
            pts.append((c + math.cos(a) * r, c + math.sin(a) * r))
        pygame.draw.polygon(s, colour, pts)

    star(n * 0.50, n * 0.26, 11, 0.2, (255, 110, 20))
    star(n * 0.36, n * 0.19, 9, 0.5, (255, 214, 60))
    pygame.draw.circle(s, (255, 252, 230), (c, c), n * 0.12)
    return pygame.transform.smoothscale(s, (size_px, size_px))


class Incidents:
    def __init__(self, track_points: list[tuple[float, float]], avoid: tuple | None = None,
                 codes: dict | None = None):
        self.codes = codes or {}              # car number -> driver code, for the labels
        self.frames: deque = deque()          # (race_t, [(key, x, y, heading)])
        self.bursts: list[tuple[float, float, float]] = []   # (race_t, x, y) in world px
        self.touching: list[list] = []        # [contact time, cars, closest so far]: burst to come
        self.pending: list[tuple] = []        # (burst time, cars, contact time): replay to come
        self.action: tuple | None = None      # (t0, t1, car numbers): a pass or spin waiting for one
        self.action_at = -1e9                 # when the last pass/spin replay was taken
        self.replay: dict | None = None
        self.seen = 0
        self.boxes = self._boxes(track_points, avoid)

    @staticmethod
    def _boxes(pts, avoid=None) -> list[tuple[float, float, int]]:
        """Candidate inset positions (top-left, world px) with how much circuit each would hide;
        one that would cover the `avoid` rect (the team radio box) comes last."""
        cands = [(4, 40), (TRACK_W - BOX_W - 4, 4), (TRACK_W - BOX_W - 4, H - BOX_H - 22),
                 (4, H - BOX_H - 22), ((TRACK_W - BOX_W) / 2, 4)]
        out = []
        for x, y in cands:
            n = sum(1 for px, py in pts if x - 6 <= px <= x + BOX_W + 6 and y - 6 <= py <= y + BOX_H + 6)
            if avoid is not None:
                ax, ay, aw, ah = avoid
                if x < ax + aw + 2 and ax < x + BOX_W + 2 and y < ay + ah + 2 and ay < y + BOX_H + 2:
                    n += 100_000
            out.append((x, y, n))
        return sorted(out, key=lambda b: b[2])

    # ------------------------------------------------------------------ recording
    def record(self, race_t: float, poses: list, events: list) -> None:
        if not self.frames or race_t > self.frames[-1][0]:
            self.frames.append((race_t, poses))
        keep_from = race_t - KEEP_S
        if self.replay:
            keep_from = min(keep_from, self.replay["t0"])
        while self.frames and self.frames[0][0] < keep_from:
            self.frames.popleft()
        # new contacts: a burst between the two cars, and a replay to come
        where = {p[0]: (p[1], p[2]) for p in poses}
        for e in events[self.seen:]:
            if e.kind in ("overtake", "spin") and self.action is None and e.t - self.action_at >= ACTION_GAP_S:
                if e.kind == "spin":
                    # names from the car numbers, not the text (a venue can reword the commentary:
                    # Fulmine says SORPASSO, which left pass replays with no names)
                    who = self.codes.get(e.cars[0], "") if e.cars else ""
                    self.action = (e.t - SPIN_WINDOW[0], e.t + SPIN_WINDOW[1], e.cars, f"{who} SPIN".strip())
                else:
                    try:
                        pos = int(e.text.split(" FOR P")[1].split()[0])
                    except (IndexError, ValueError):
                        pos = 99
                    if pos <= ACTION_TOP:
                        w = [self.codes[n] for n in e.cars[:2] if n in self.codes]
                        why = f"{w[0]} ^ {w[1]}" if len(w) == 2 else "OVERTAKE"
                        self.action = (e.t - PASS_WINDOW[0], e.t + PASS_WINDOW[1], e.cars, why)
            if e.kind == "contact":
                self.touching.append([e.t, e.cars, None])
        self.seen = len(events)
        # the picture eases behind the sim, so cars as drawn can meet a moment after the sim's
        # contact: the burst goes off when they do (closest, or touching), not before
        for w in list(self.touching):
            pts = [where[n] for n in w[1] if n in where]
            if not pts:
                self.touching.remove(w)
                continue
            d = math.dist(pts[0], pts[-1])
            if not (len(pts) < 2 or d < TOUCH_PX or (w[2] is not None and d > w[2] + 0.02)
                    or race_t - w[0] > TOUCH_WAIT_S):
                w[2] = d if w[2] is None else min(w[2], d)
                continue
            self.touching.remove(w)
            x = sum(p[0] for p in pts) / len(pts)
            y = sum(p[1] for p in pts) / len(pts)
            self.bursts.append((race_t, x, y))
            if self.replay is None and not self.pending:
                self.pending.append((race_t, w[1], w[0]))
        self.bursts = [b for b in self.bursts if race_t - b[0] < max(BURST_S, KEEP_S)]
        if self.replay is None and self.pending and race_t >= self.pending[0][0] + AFTER_S:
            tc, who, te = self.pending.pop(0)
            b = next((b for b in self.bursts if b[0] == tc), None)
            if b is not None:
                names = [self.codes[n] for n in who if n in self.codes]
                why = "CONTACT " + " + ".join(names) if names else "CONTACT"    # "CONTACT MAI + TAN"
                self.replay = dict(tc=tc, t0=min(te, tc) - BEFORE_S, t1=tc + AFTER_S, cx=b[1], cy=b[2],
                                   started=None, box=self.boxes[0][:2], why=why)
        a = self.action
        if a and (self.pending or race_t > a[1] + 3.0):
            self.action = None                    # a crash comes first; or it's old news
        elif a and self.replay is None and race_t >= a[1]:
            # centre on the cars half way through the move
            f = self.frame_at((a[0] + a[1]) / 2)
            pts = [(p[1], p[2]) for p in (f[1] if f else []) if p[0] in a[2]]
            self.action = None
            if pts:
                self.action_at = race_t
                cx, cy = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
                t0, t1 = self._in_view(a[0], a[1], a[2], cx, cy)
                self.replay = dict(tc=-1e9, t0=t0, t1=t1, cx=cx, cy=cy, started=None,
                                   box=self.boxes[0][:2], why=a[3])

    def _in_view(self, t0, t1, cars, cx, cy):
        """Trim a pass/spin replay to the stretch where its cars are inside the zoomed window
        round (cx, cy): on fast tracks (the oval) they cross the window in a couple of seconds,
        and the rest of the clip showed an empty corner."""
        hw, hh = BOX_W / ZOOM / 2 - 3, BOX_H / ZOOM / 2 - 3
        mid = (t0 + t1) / 2
        seen = []
        for t, poses in self.frames:
            if t0 <= t <= t1:
                pts = [(p[1], p[2]) for p in poses if p[0] in cars]
                ok = bool(pts) and all(abs(x - cx) < hw and abs(y - cy) < hh for x, y in pts)
                seen.append((t, ok))
        lo = hi = None
        for t, ok in seen:                        # the in-view run that holds the middle
            if ok and lo is None:
                lo = t
            if ok:
                hi = t
            if not ok and lo is not None:
                if hi >= mid:
                    break
                lo = hi = None
        if lo is None or hi - lo < 1.0:
            return t0, t1
        return lo, hi

    # ------------------------------------------------------------------ playback
    def replay_time(self, now_real: float) -> float | None:
        r = self.replay
        if r is None:
            return None
        if r["started"] is None:
            r["started"] = now_real
        rt = r["t0"] + (now_real - r["started"]) * REPLAY_RATE
        if rt > r["t1"]:
            self.replay = None
            return None
        return rt

    def frame_at(self, rt: float):
        """Poses at race time rt, blended between the two recorded frames either side of it
        (the slow-motion replay would otherwise hold each frame and step)."""
        prev = None
        for f in self.frames:
            if f[0] > rt:
                if prev is None:
                    return f
                u = (rt - prev[0]) / max(1e-6, f[0] - prev[0])
                nxt = {p[0]: p for p in f[1]}
                out = []
                for key, x, y, hd in prev[1]:
                    q = nxt.get(key)
                    if q is None or abs(q[1] - x) + abs(q[2] - y) > 6:    # gone, or jumped (pits)
                        out.append((key, x, y, hd))
                        continue
                    dh = (q[3] - hd + math.pi) % (2 * math.pi) - math.pi
                    out.append((key, x + (q[1] - x) * u, y + (q[2] - y) * u, hd + dh * u))
                return (rt, out)
            prev = f
        return prev

    def live_bursts(self, race_t: float):
        return [b for b in self.bursts if 0 <= race_t - b[0] < BURST_S]
