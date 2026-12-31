"""`grandpi web`: the web pages with a race running headless (no screen, no pygame).

Handy on a Mac without the display, and for testing the pages. Races run in real time (or
--speed x) with the same grid/lights pause as the HDMI display; the pages start them.
"""
from __future__ import annotations

import time

from ..sim.entities import default_entries
from ..sim.race import Race
from ..sim.rewind import Rewind
from ..sim.track import load_track, watched_laps
from . import server
from .hub import Hub, snapshot

LIGHTS_S = 10.6     # grid (5 s) + five lights, as on the display


class Runner:
    def __init__(self, hub: Hub, speed: float = 1.0):
        self.hub, self.speed = hub, speed
        self.race: Race | None = None
        self.champ = None
        self.round_no = 1
        self.wait = 0.0
        self.paused = False

    def start(self, track: str, laps, seed, grid: str = "quali", champ=None, hold_start: bool = False):
        self.hub.building(track, grid)
        self.champ = champ
        entries = champ.entries() if champ else default_entries()
        self.round_no = min(champ.done + 1, champ.total) if champ else 1
        t = load_track(track)
        self.race = Race(t, entries, laps=watched_laps(t, laps), seed=seed, grid=grid)
        self.setup = (track, laps, grid)
        self.rewinder = Rewind()
        self.wait = LIGHTS_S
        self.paused = False
        self.recorded = False
        from ..sim.entities import load_settings
        self.waiting = (champ is not None or hold_start) and not load_settings().get("autorun")   # as the display
        print(f"{self.race.track.name}: {self.race.laps} laps, seed {self.race.seed}", flush=True)

    def _rebuild_for_boosts(self):
        """As the display: round 1's grid rebuilt with boosts picked while it was held."""
        champ, held = self.champ, self.race
        if champ is None or held is None or champ.done != 0 or held.t > 0:
            return
        from ..sim.championship import Championship
        fresh = Championship.load(champ.season.id)
        if fresh.done != 0 or fresh.boosts == champ.boosts:
            return
        self.champ = fresh
        self.race = Race(held.track, fresh.entries(), laps=held.laps, seed=held.seed, grid=self.setup[2])
        self.race.take_grid_calls(held)
        self.rewinder = Rewind()

    def handle(self, cmd: dict):
        c = cmd["cmd"]
        if c == "start":
            self.start(cmd["track"], cmd["laps"], cmd["seed"], cmd["grid"], hold_start=True)
        elif c == "restart" and self.race is not None and not (self.champ is not None and self.race.finished):
            track, laps, grid = self.setup
            self.start(track, laps, None, grid, champ=self.champ, hold_start=True)
        elif c == "next_round":
            from ..sim.championship import Championship
            champ = Championship.load(self.hub.season)
            if not champ.complete:
                self.start(champ.next_round()[1], None, None, champ=champ)
        elif c == "go":
            self._rebuild_for_boosts()
            self.waiting = False
        elif c in ("pause", "resume"):
            self.paused = c == "pause"
        elif c == "rewind" and self.race is not None and self.wait <= 0:
            back = self.rewinder.back(self.race)
            if back is not None:
                back.keep_calls(self.race)
                self.race = back
        elif c == "strategy" and self.race is not None:
            self.race.set_strategy(cmd["number"], cmd.get("tyre"), cmd.get("plan_lap", "keep"), cmd.get("pit_now"))
        elif c == "skip" and self.race is not None:
            self.wait = 0
            self.race.run()
        elif c == "faster":
            self.speed = min(64.0, self.speed * 2)
        elif c == "slower":
            self.speed = max(0.25, self.speed / 2)

    def tick(self, dt: float):
        r = self.race
        if r is None or self.paused:
            return
        if self.wait > 0:
            if not getattr(self, "waiting", False):
                self.wait -= dt
            return
        target = r.t + dt * self.speed
        while r.t < target and not r.finished:
            self.rewinder.note(r)
            r.step()
        if r.finished and self.champ is not None and not self.recorded:
            self.champ.record(r)
            self.recorded = True

    def snap(self) -> dict:
        r = self.race
        phase = "finished" if r.finished else ("grid" if self.wait > 0 else "racing")
        mode = dict(kind="season", season=self.champ.season.name, round=self.round_no, rounds=self.champ.total) \
            if self.champ is not None else dict(kind="one-off")
        return snapshot(r, phase, self.paused, self.speed, dict(mode=mode, waiting=getattr(self, "waiting", False)))


def run(port: int | None = None, track: str | None = None, laps=None, seed=None, speed: float = 1.0,
        season: str = "season-1") -> int:
    hub = Hub()
    hub.season = season
    web = server.start(hub, port)
    if web is None:
        return 1
    runner = Runner(hub, speed)
    if track:
        runner.start(track, laps, seed)
    last = time.monotonic()
    try:
        while True:
            time.sleep(0.05)
            now = time.monotonic()
            dt, last = min(now - last, 0.2), now
            for cmd in hub.commands():
                runner.handle(cmd)
            runner.tick(dt)
            if runner.race is not None and hub.due():
                hub.publish(runner.snap())
    except KeyboardInterrupt:
        web.stop()
        return 0
