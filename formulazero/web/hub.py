"""The hand-over point between the race loop (display or headless) and the web server.

The race loop owns the Race object; web threads never touch it. The loop calls publish() with a
plain-dict snapshot a couple of times a second and drains commands() once per frame.
"""
from __future__ import annotations

import json
import queue
import threading
import time

from ..sim.control import SC, SC_IN, VSC, VSC_ENDING
from ..sim.race import DNF, FINISHED, RUNNING, Race

PUBLISH_S = 0.5     # live timing refresh (about 2 Hz)
VIEW_S = 0.1        # race view (car positions) refresh: 10 Hz, the browser interpolates between


def sector_states(race: Race, c) -> list[str]:
    """Same rules as the HDMI tower's sector blocks: '' not yet, 'done', 'pb' (green), 'best' (purple).
    The finished lap stays up until sector 1 of the next one is done."""
    best = race.best_sector_overall
    shown = c.last_sectors if c.cur_sectors[0] is None and any(c.last_sectors) else c.cur_sectors
    out = []
    for k in range(3):
        t = shown[k]
        if t is None:
            out.append("")
        elif best[k] is not None and best[k][1] == c.number and t <= best[k][0] + 1e-9:
            out.append("best")
        elif c.best_sectors[k] is not None and t <= c.best_sectors[k] + 1e-9:
            out.append("pb")
        else:
            out.append("done")
    return out


def snapshot(race: Race, phase: str, paused: bool = False, speed: float = 1.0, extra: dict | None = None) -> dict:
    """Everything the live timing page shows, as JSON-ready data."""
    rows = []
    for r in race.tower():
        c = race.car(r["number"])
        rows.append(dict(
            pos=r["pos"], number=r["number"], code=r["code"], name=r["name"], team=r["team"],
            colour=r["colour"], helmet=c.entry.driver.helmet,
            status={RUNNING: "running", FINISHED: "finished", DNF: "out"}.get(r["status"], str(r["status"])),
            laps=r["laps"], gap=r["gap"], interval=r["interval"], laps_down=r["laps_down"],
            last_lap=r["last_lap"], best_lap=r["best_lap"], fastest=r["fastest"],
            sectors=sector_states(race, c), dnf_reason=r["dnf_reason"], pit=bool(r["pit"]), pits=c.pits,
            damaged=r["damaged"], team_id=c.entry.team.id,
            tyre=dict(compound=c.compound, next=c.next_compound, wear=round(c.tyre, 3), laps=c.tyre_laps,
                      **({"carrots": True} if race.track.carrots else {})),
            stops=[dict(lap=l, compound=k) for l, k in c.stop_laps], plan_lap=c.plan_lap, managed=c.managed,
            boxing=bool(c.pit_due and not c.in_pit),
            points=0))
    if race.finished:
        for row, res in zip(rows, race.results()):
            row["points"] = res["points"]
    fl = None
    if race.fastest:
        ft, num, flap = race.fastest
        fl = dict(time=ft, code=race.car(num).code, lap=flap)
    mode = race.control.mode
    flag = "chequered" if race.chequered else \
        "sc" if mode in (SC, SC_IN) else "vsc" if mode in (VSC, VSC_ENDING) else "green"
    # the TV tower's track status: a square flag (green, yellow, chequered) + the neutralisation label
    yellow = race.control.neutralised or "Y" in race.control.flags()
    label = None
    if race.control.neutralised and not race.chequered:
        label = race.track.venue_text({"VSC": "VSC", "VSC ENDING": "VSC END", "SC": "SC", "SC IN": "SC IN"}[mode])
    snap = dict(
        track=dict(id=race.track.id, name=race.track.name,
                   safety=race.track.venue_text("SAFETY CAR").capitalize(),
                   tyres=race.track.venue_text("Tyres"), car=race.track.venue_text("car"),
                   carrots=race.track.carrots),
        lap=race.leader_lap(), laps=race.laps, t=round(race.t, 1), seed=race.seed, code=race.code, grid=race.grid_mode,
        phase=phase, paused=paused, speed=speed, flag=flag, yellow=bool(yellow), flag_label=label, fastest=fl, rows=rows, chart=race.lap_chart(),
        weather=dict(sky=race.sky, wet=round(race.wet, 2), outlook=race.outlook, night=race.night),
        events=[dict(t=e.t, kind=e.kind, text=e.text) for e in race.events[-12:]][::-1],
    )
    if extra:
        snap.update(extra)
    return snap


class Channel:
    """One JSON message, replaced as it changes; any number of viewers wait on it (SSE)."""

    def __init__(self, first: str):
        self._cond = threading.Condition()
        self._json = first
        self._version = 0
        self.closed = False

    def publish(self, data: str) -> None:
        with self._cond:
            self._json = data
            self._version += 1
            self._cond.notify_all()

    def close(self) -> None:
        with self._cond:
            self.closed = True
            self._version += 1
            self._cond.notify_all()

    def latest(self) -> tuple[int, str]:
        with self._cond:
            return self._version, self._json

    def wait(self, after: int, timeout: float = 15.0) -> tuple[int, str]:
        with self._cond:
            self._cond.wait_for(lambda: self._version != after, timeout=timeout)
            return self._version, self._json


class ViewAssets:
    """The race view's pictures, as the display made them: the baked track (venue + hi-res
    track surface + turn labels), a figure-eight's bridge deck, and the car sprites, all at the
    display's scale k (screen px per world px). PNG-encoded lazily, once, by the first viewer."""

    def __init__(self, key: str, k: float, world, deck, cars: dict, sc: list):
        self.key, self.k = key, k
        self.rain: dict | None = None      # how to draw rain (render/rain.py), at venues that get it
        self._surfs = {"track": world, **({"deck": deck} if deck is not None else {}),
                       **{f"car{n}": s for n, s in cars.items()}, **{f"sc{i}": s for i, s in enumerate(sc)}}
        self._png: dict[str, bytes] = {}
        self._lock = threading.Lock()
        self.sizes = {name: list(s.get_size()) for name, s in self._surfs.items()}

    def add(self, name: str, surf) -> None:
        """A picture made during the race (the replay inset's hi-res window)."""
        with self._lock:
            self._surfs[name] = surf
            self.sizes[name] = list(surf.get_size())
            for old in [n for n in self._surfs if n.startswith("rp") and n != name]:
                del self._surfs[old], self.sizes[old]
                self._png.pop(old, None)

    def meta(self) -> dict:
        return dict(key=self.key, k=self.k, sizes=self.sizes, rain=self.rain)

    def png(self, name: str) -> bytes | None:
        with self._lock:
            if name not in self._png:
                surf = self._surfs.get(name)
                if surf is None:
                    return None
                import io
                import pygame
                buf = io.BytesIO()
                pygame.image.save(surf, buf, "x.png")
                self._png[name] = buf.getvalue()
            return self._png[name]


class AudioCast:
    """The race sound for web listeners: each gets its own short queue of chunks; one that
    falls behind just misses chunks, so nobody holds up the sound process or anyone else."""

    def __init__(self):
        self._lock = threading.Lock()
        self._queues: set[queue.Queue] = set()
        self.available = False         # the display has a sound process to listen to

    def listening(self) -> bool:
        return bool(self._queues)

    def join(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=10)
        with self._lock:
            self._queues.add(q)
        return q

    def leave(self, q: queue.Queue) -> None:
        with self._lock:
            self._queues.discard(q)

    def publish(self, frame: bytes) -> None:
        with self._lock:
            qs = list(self._queues)
        for q in qs:
            try:
                q.put_nowait(frame)
            except queue.Full:
                pass


class Hub:
    def __init__(self):
        self._cond = threading.Condition()
        self._json = json.dumps({"phase": "idle"})
        self._version = 0
        self._cmds: queue.Queue = queue.Queue()
        self._last_publish = 0.0
        self.trust_loopback = False    # tests and dev only: treat 127.0.0.1 as home
        self.season = "season-1"       # the championship the pages show and "next round" continues
        self.closed = False
        self.visitor = None            # called with each web visitor's IP (the display's hotspot panel)
        self.view = Channel(json.dumps({"key": None}))   # race view frames (display only, not headless)
        self.view_assets: ViewAssets | None = None
        self.audio = AudioCast()
        self._last_view = 0.0

    # ---- race loop side
    def due(self) -> bool:
        return time.monotonic() - self._last_publish >= PUBLISH_S

    def publish(self, snap: dict) -> None:
        self._last_publish = time.monotonic()
        data = json.dumps(snap, separators=(",", ":"))
        with self._cond:
            self._json = data
            self._version += 1
            self._cond.notify_all()

    def commands(self) -> list[dict]:
        out = []
        while True:
            try:
                out.append(self._cmds.get_nowait())
            except queue.Empty:
                return out

    def close(self) -> None:
        with self._cond:
            self.closed = True
            self._version += 1
            self._cond.notify_all()
        self.view.close()

    def view_due(self) -> bool:
        return time.monotonic() - self._last_view >= VIEW_S

    def publish_view(self, assets: ViewAssets, frame: dict) -> None:
        self._last_view = time.monotonic()
        self.view_assets = assets
        frame = dict(frame, key=assets.key)
        self.view.publish(json.dumps(frame, separators=(",", ":")))

    # ---- web side
    def send(self, cmd: dict) -> None:
        self._cmds.put(cmd)

    def latest(self) -> tuple[int, str]:
        with self._cond:
            return self._version, self._json

    def wait(self, after: int, timeout: float = 15.0) -> tuple[int, str]:
        with self._cond:
            self._cond.wait_for(lambda: self._version != after, timeout=timeout)
            return self._version, self._json
