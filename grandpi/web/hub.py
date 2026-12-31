"""The hand-over point between the race loop (display or headless) and the web server.

The race loop owns the Race object; web threads never touch it. The loop calls publish() with a
plain-dict snapshot a couple of times a second and drains commands() once per frame.
"""
from __future__ import annotations

import base64
import json
import queue
import threading
import time

from ..sim.character import traits
from ..sim.control import SC, SC_IN, VSC, VSC_ENDING
from ..sim.race import DNF, FINISHED, RUNNING, WING_PIT, Race
from ..sim.track import tracks_dir
from .cast import Caster
from .png import png_bytes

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
            damaged=r["damaged"], nose=c.wing >= WING_PIT, team_id=c.entry.team.id,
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
                   carrots=race.track.carrots, character=traits(race)),
        lap=race.leader_lap(), laps=race.laps, t=round(race.t, 1), seed=race.seed, code=race.code, grid=race.grid_mode,
        phase=phase, paused=paused, speed=speed, flag=flag, yellow=bool(yellow), flag_label=label, fastest=fl, rows=rows, chart=race.lap_chart(),
        weather=dict(sky=race.sky, wet=round(race.wet, 2), outlook=race.outlook, night=race.night),
        events=[dict(t=e.t, kind=e.kind, text=e.text) for e in race.events[-12:]][::-1],
    )
    if extra:
        snap.update(extra)
    return snap


def setting_up(track_id: str, grid: str = "quali") -> tuple[str, str]:
    """(what is going on, the race's name) while a race is set up, for the TV and the web pages.
    Nearly all of that time is qualifying (sim/quali.py), unless the grid is set another way."""
    try:
        name = json.loads((tracks_dir() / track_id / "track.json").read_text())["name"]
    except (OSError, ValueError, KeyError):
        name = ""
    return "Qualifying under way" if grid == "quali" else "Forming the grid", name


class Channel:
    """One JSON message, replaced as it changes; any number of viewers follow it (SSE, web/cast.py)."""

    def __init__(self, first: str, caster: Caster):
        self._caster = caster
        self._state = (0, first)       # swapped whole, so readers need no lock

    def publish(self, data: str) -> None:
        self._state = (self._state[0] + 1, data)
        self._caster.wake()

    def latest(self) -> tuple[int, str]:
        return self._state


class ViewAssets:
    """The race view's pictures, as the display made them: the baked track (venue + hi-res
    track surface + turn labels), a figure-eight's bridge deck, and the car sprites, all at the
    display's scale k (screen px per world px). PNG-encoded lazily, once, by the first viewer
    (web/png.py, so the TV's picture keeps moving meanwhile); the pixels are let go after that."""

    def __init__(self, key: str, k: float, world, deck, cars: dict, sc: list):
        self.key, self.k = key, k
        self.rain: dict | None = None      # how to draw rain (render/rain.py), at venues that get it
        self._surfs = {"track": world, **({"deck": deck} if deck is not None else {}),
                       **{f"car{n}": s for n, s in cars.items()}, **{f"sc{i}": s for i, s in enumerate(sc)}}
        self._png: dict[str, bytes] = {}
        self._lock = threading.Lock()          # the dicts: held for moments only, the display takes it too
        self._encoding = threading.Lock()      # one viewer encodes, the others wait for the result
        self.sizes = {name: list(s.get_size()) for name, s in self._surfs.items()}
        self._sprites = [n for n in self._surfs if n not in ("track", "deck")]
        self._inline: dict[str, str] | None = None

    def add(self, name: str, surf) -> None:
        """A picture made during the race (the replay inset's hi-res window)."""
        with self._lock:
            self._surfs[name] = surf
            self.sizes[name] = list(surf.get_size())
            for old in [n for n in self.sizes if n.startswith("rp") and n != name]:
                del self.sizes[old]
                self._surfs.pop(old, None)
                self._png.pop(old, None)

    def meta(self) -> dict:
        """What the page needs to load: the small car pictures come along in it (one request, not 25)."""
        if self._inline is None:
            self._inline = {n: "data:image/png;base64," + base64.b64encode(self.png(n)).decode() for n in self._sprites}
        with self._lock:
            sizes = dict(self.sizes)
        return dict(key=self.key, k=self.k, sizes=sizes, rain=self.rain, data=self._inline)

    def png(self, name: str) -> bytes | None:
        with self._encoding:
            with self._lock:
                data, surf = self._png.get(name), self._surfs.get(name)
            if data is None and surf is not None:
                data = png_bytes(surf)
                with self._lock:
                    if name in self.sizes:           # (a replay picture may have been replaced meanwhile)
                        self._png[name] = data
                    self._surfs.pop(name, None)
            return data


class AudioCast:
    """The race sound for web listeners. Each chunk goes to every listener; one that falls
    behind just misses chunks, so nobody holds up the sound process or anyone else."""

    def __init__(self, caster: Caster):
        self._caster = caster
        self.available = False         # the display has a sound process to listen to

    def listening(self) -> bool:
        return self._caster.has_listeners

    def publish(self, frame: bytes) -> None:
        self._caster.sound(frame)


class Hub:
    def __init__(self):
        self.caster = Caster()         # the one thread that sends every live stream
        self.live = Channel(json.dumps({"phase": "idle"}), self.caster)      # live timing
        self._cmds: queue.Queue = queue.Queue()
        self._last_publish = 0.0
        self.trust_loopback = False    # tests and dev only: treat 127.0.0.1 as home
        self.season = "season-1"       # the championship the pages show and "next round" continues
        self.closed = False
        self.visitor = None            # called with each web visitor's IP (the display's hotspot panel)
        self.view = Channel(json.dumps({"key": None}), self.caster)   # race view frames (display only, not headless)
        self.view_assets: ViewAssets | None = None
        self.audio = AudioCast(self.caster)
        self._last_view = 0.0

    # ---- race loop side
    def due(self) -> bool:
        return time.monotonic() - self._last_publish >= PUBLISH_S

    def publish(self, snap: dict) -> None:
        self._last_publish = time.monotonic()
        self.live.publish(json.dumps(snap, separators=(",", ":")))

    def building(self, track_id: str, grid: str = "quali") -> None:
        """A race is about to be set up (several seconds on the Pi, with nothing published meanwhile):
        the pages show that instead of the race or standings before it, until its first snapshot."""
        doing, name = setting_up(track_id, grid)
        self.live.publish(json.dumps(dict(phase="building", doing=doing, track=dict(id=track_id, name=name))))
        if self.view_assets is not None:      # (skipping: what a page opened before this version understands)
            self.view.publish(json.dumps(dict(key=self.view_assets.key, building=doing, skipping=True)))

    def commands(self) -> list[dict]:
        out = []
        while True:
            try:
                out.append(self._cmds.get_nowait())
            except queue.Empty:
                return out

    def close(self) -> None:
        self.closed = True
        self.caster.close()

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
        return self.live.latest()
