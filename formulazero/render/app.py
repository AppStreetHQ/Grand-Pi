"""The race display: runs the sim in real time (or faster) and draws it at 30 fps.

On the Pi this goes straight to HDMI via SDL's KMS/DRM backend (no desktop needed); on a Mac it
opens a window. Drawing is split in two, like PicoTank: the world and the HUD are pixel art drawn
at 480x270 and scaled up by the GPU with nearest-neighbour filtering, while the cars (and the
Safety Car) are hi-res sprites at the screen's native resolution, rotated and placed by the GPU
with sub-pixel precision, so they glide around the pixel world.

Season mode (--season): races the championship's rounds in calendar order, each followed by
its results and then the standings, saving them after every round; a restart carries on at the
next round. N skips ahead (results -> standings -> next round).

Keys: SPACE pause, LEFT rewind 15 s, UP/DOWN speed x2 / /2, R restart (new random race, or the same race again
if a --seed was given; not in season mode), N next screen (season mode), F fullscreen, Q/ESC quit.
"""
from __future__ import annotations

import ctypes
import gc
import hashlib
import math
import os
import threading
import time
from pathlib import Path

import pygame
from pygame._sdl2 import video

from ..sim.character import traits
from ..sim.entities import default_entries
from ..sim.race import DNF, RUNNING, Race
from ..sim.track import load_track, watched_laps
from . import hotspot, rain, standings
from .canvas import Canvas, reset as canvas_reset
from .hud import Fonts, Hud
from .sprites import (buggy_hires_pixel, car_hires_pixel, make_car_hires, sb_hires_pixel, sc_hires_pixel,
                      sleigh_hires_pixel, sr_hires_pixel,
                      reindeer_hires_pixel, REINDEER_AHEAD)
from .trackhd import circuit, track_layer, track_window
from ..sim.rewind import REWIND_S, Rewind
from .replay import BOX_H, BOX_W, BURST_PX, BURST_S, REPLAY_CAR, ZOOM, Incidents, burst_surface
from ..sim.footprint import rects_overlap
from ..sim.line import half_width_m
from ..web.hub import ViewAssets, setting_up
from .venue import (TRACK_W, W, H, Projection, background, flag_post_xy, moved_flag_posts,
                    retirement_bays, turn_labels)

FPS = 30
PRE_GRID_S = 5.0       # engines idling on the grid before the lights (Nige: hear them before the revs rise)
LIGHT_STEP_S = 1.0     # one red light per second
RESULTS_S = 30.0       # how long the results stay up in --loop / --season mode
STANDINGS_S = 30.0     # then the championship standings (season mode)
SKIP_HZ = 25           # sim rate while a race is skipped (as batch runs; the display races at 50)
FRAME_MAX_S = 0.1      # a frame that took longer than this moves the race on by this much...
LATE_MAX_S, CATCH_UP = 10.0, 0.10   # ...and the rest (up to so many seconds) is made up again by
                       # running this share quicker, so the race keeps to the clock without a jump
HUD_HZ = 15            # the pixel HUD is redrawn and re-uploaded this often
HEADING_TAU_S = 0.08   # drawn heading eases towards the path direction (no angle flicker)
# room: cars drawn side by side keep at least a car's width apart (Nige: "hard but fair"), except
# right after real contact. Drawn offsets only; the sim (and the results) are untouched.
# cars on the map are drawn at 70% of their sprite: full size, a car covered ~60 m of track,
# so a bunched train could only be drawn side by side or on top of each other; smaller, followers
# keep the racing line one behind the other (Nige: realistic lines for followers)
MAP_CAR = 0.7
ROOM_SEP = 0.82        # centre-to-centre across the track when alongside (half-widths; car 5.25 px = 0.75)
TOUCH_SEP = 0.65        # cars in a real contact are drawn this close across (they touch)
ROOM_ALONG = (6.3, 8.75)   # fully alongside closer than this along the track (world px), free once nose-to-tail (car 8.75)
ROOM_MAX = 0.9         # never pushed out wider than this (half-widths), unless already there
ROOM_RATE = 0.6        # fastest a car moves over to make room (half-widths per second)
ROOM_OMEGA = 2.5       # how briskly it eases over (spring rate, 1/s)
ROOM_SHARE_M = 6.0     # closer than this in the sim (m, about a car) they're side by side and share the room
ROOM_INLINE = 0.5      # cars closer than this across (half-widths) are one behind the other: they queue, not stagger
ROOM_SWAP = 0.6        # a pair only swaps sides when the sim has them this far the other way round (half-widths)
ROOM_FORGET_S = 3.0    # ...and remembers which side each held this long after they part
ROOM_CONTACT_S = 3.0   # pairs in contact are left to touch for this long (the picture meets ~1 s after the sim)
DEV_TAU_S = 0.6       # drawn moves off the racing line are smoothed over this long (s)
DEV_RATE = 0.8         # ...and never faster than this across the track (half-widths per second)
ON_EDGE = 1.0          # a car on the road is drawn no further across than this (half-widths)...
OFF_EDGE = 1.2         # ...and one sliding off no further than this, short of the spectators
EDGE_RATE = 0.3        # the limit closes back in at this rate as it rejoins (half-widths per second)
BACK_MAX_PX = 30.0     # most a car is drawn dropped back to clear the car ahead (world px)
BACK_STEP_PX = 1.0
STEP_MOST_M = 8.0      # a car further on than this in one step jumped (a pit stop), it didn't drive
FIN_SHOW_S = 1.5       # a car is shown this long after it takes the flag, rolling on...
FIN_FADE_S = 1.0       # ...and fades away over the last of it, just past the line
SPIN_DRAW_S = 1.6      # a spinning car is drawn turning one full circle over this long (race s)
CRAB_MAX = 0.14        # sideways on screen never more than this x forward distance (~6 degrees): a car
                       # eases across the track as it goes, never darts across it (Nige: "perpendicular")
BACK_FWD_SHARE = 0.4   # dropping back never takes more than this share of the car's forward speed
BACK_LOOK_M = 120.0    # cars this far ahead (m, drawn) are checked
BACK_OMEGA = 5.0       # spring rate of the drop-back (1/s)...
BACK_RATE = 12.0       # ...never faster than this (world px per second)
PATH_DS = 3.0          # metres either side of a car used to find its path direction
WINDOW_SCALE = 3       # windowed size: 480x270 x this
CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "formulazero" / "cars"


def _texture(renderer, surf, smooth: bool):
    """Upload a surface; smooth = linear filtering (hi-res sprites), else nearest (pixel art)."""
    os.environ["SDL_RENDER_SCALE_QUALITY"] = "1" if smooth else "0"   # read when the texture is made
    tex = video.Texture.from_surface(renderer, surf)
    tex.blend_mode = 1   # SDL_BLENDMODE_BLEND
    return tex


def _overlap(a, b) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _car_surface(body: str, accent: str, helmet: str, scale: float, kind: str = "car") -> pygame.Surface:
    """Hi-res car sprite, cached on disk (drawing them is slow-ish on the Pi Zero).
    kind "sc" is the Safety Car (a road-going sports coupe), "buggy" a race car as a moon buggy
    ("sb" its Safety Buggy), "sleigh" one as a Christmas sleigh ("sr" its Safety Reindeer sleigh),
    otherwise a race car."""
    tag = "v1" if kind == "car" else f"{kind}-v3" if kind in ("sleigh", "sr", "rd") else f"{kind}-v1"
    key = hashlib.sha1(f"{tag}:{body}:{accent}:{helmet}:{scale:.3f}".encode()).hexdigest()[:16]
    path = CACHE / f"{key}.png"
    try:
        return pygame.image.load(str(path))
    except (FileNotFoundError, pygame.error):
        surf = make_car_hires(body, accent, helmet, scale,
                              pixel={"sc": sc_hires_pixel, "sb": sb_hires_pixel, "buggy": buggy_hires_pixel,
                                     "sleigh": sleigh_hires_pixel, "sr": sr_hires_pixel,
                                     "rd": reindeer_hires_pixel}.get(kind, car_hires_pixel))
        try:
            CACHE.mkdir(parents=True, exist_ok=True)
            pygame.image.save(surf, str(path))
        except OSError:
            pass
        return surf


def _tidy_memory() -> None:
    """Let go of the race before, now rather than whenever, and hand the memory back to the system
    (the C library keeps it otherwise, in pieces: the display grew race by race on the Pi)."""
    gc.collect()
    try:
        ctypes.CDLL(None).malloc_trim(0)
    except (AttributeError, OSError, TypeError):
        pass                                   # (not Linux)


class Display:
    _view_n = 0
    want_view = False      # set by the loop when the web race view is due a frame

    def __init__(self, track_id: str, laps: int | None, seed: int, speed: float, grid: str = "quali",
                 champ=None, hold_start: bool = False):
        self.track = load_track(track_id)
        laps = watched_laps(self.track, laps)
        self.laps, self.seed, self.speed, self.grid = laps, seed, speed, grid
        self.fixed_seed = seed is not None      # back-to-back testing: replay the same race
        self.champ = champ                      # season mode: the championship this round counts for
        self.round_no = min(champ.done + 1, champ.total) if champ else 1
        self.entries = champ.entries() if champ else default_entries()
        # a championship round, and a race started from the web, holds on the grid until Start race,
        # so Team Principals can set tyres and stops first (Nige); autorun (Settings) lets races
        # start by themselves, and a repeating one-off (--loop) always does
        from ..sim.entities import load_settings
        self.waiting = ((champ is not None and not champ.complete) or hold_start) and not load_settings().get("autorun")
        self.proj = Projection(self.track)
        self.new_race(seed)

    def prepare(self, renderer, scale: float):
        """Make the textures for this renderer; scale = screen px per world px."""
        self.renderer, self.scale = renderer, scale
        canvas_reset()
        # Pixel-art venue scaled up (nearest) with the hi-res track surface on top, baked into
        # one opaque screen-size texture: no extra draw or blending per frame on the Pi's GPU.
        size = (round(W * scale), round(H * scale))
        self.bg_small = background(self.track)
        self.labels_small = turn_labels(self.track, self.flag_posts)
        self.replay_bg = None             # (replay, texture): the replay's window drawn hi-res
        circuit(self.track)               # (worked out now, not during the race at the first replay)
        self.replay_job = None            # (replay, [surface]): that window being drawn in the background
        world = pygame.transform.scale(self.bg_small, size)
        world.blit(track_layer(self.track, scale), (0, 0))
        world.blit(pygame.transform.scale(self.labels_small, size), (0, 0))
        self.bg_tex = _texture(renderer, world, smooth=False)
        self.bg_tex.blend_mode = 0   # opaque
        # a figure-eight's bridge deck, drawn again over the cars passing underneath it
        deck = track_layer(self.track, scale, deck=True) if self.track.bridge else None
        self.deck_tex = _texture(renderer, deck, smooth=False) if deck is not None else None
        cars = {e.number: _car_surface(e.team.primary, e.team.accent, e.driver.helmet, scale,
                                       kind=self.track.render.get("cars", "car")) for e in self.entries}
        if self.track.render.get("cars") == "sleigh":     # each sleigh's reindeer: their own sprite, "rd"
            cars["rd"] = _car_surface("#000000", "#000000", "#000000", scale, kind="rd")
        self.car_tex = {n: _texture(renderer, surf, True) for n, surf in cars.items()}
        self.rd_tex = self.car_tex.get("rd")
        self.pose_at = {}
        # two frames of the Safety Car, its light bar flashing between them
        sc = [_car_surface("#d8dce2", a, a, scale, kind={"buggy": "sb", "sleigh": "sr"}.get(self.track.render.get("cars"), "sc"))
              for a in ("#ff7a00", "#ffc428")]
        self.sc_tex = [_texture(renderer, surf, True) for surf in sc]
        tri = pygame.Surface((5, 3), pygame.SRCALPHA)
        pygame.draw.polygon(tri, (255, 230, 90), [(0, 0), (4, 0), (2, 2)])
        self.lead_tex = _texture(renderer, tri, smooth=False)
        self.snow = bool(self.track.render.get("snow"))      # a snowy venue: flakes fall all race
        self.rain_tex = _texture(renderer, rain.sprite(), smooth=False) if self.track.rain else None
        self.snow_tex = _texture(renderer, rain.snow_sprite(), smooth=False) if self.snow else None
        self.burst_tex = _texture(renderer, burst_surface(max(8, round(BURST_PX * scale))), True)
        # the same pictures for the web race view (the browser draws its own copy)
        Display._view_n += 1
        self.view_assets = ViewAssets(f"{os.getpid():x}{int(time.time()) % 1000000:x}x{Display._view_n}", scale, world, deck, cars, sc)
        if self.track.rain:
            self.view_assets.rain = rain.web_config()
        elif self.snow:
            self.view_assets.rain = rain.web_config(snow=True)
        self.layers: dict = {}       # hi-res HUD pieces: name -> [key, texture, world rect]
        self.hud_at = -1.0
        _tidy_memory()

    def rebuild_for_boosts(self):
        """Round 1 of a season: pit walls may have picked their boosts while the grid was held,
        after this race was built. Rebuild it (same seed) with them, keeping the grid calls."""
        if self.champ is None or self.champ.done != 0 or self.race.t > 0:
            return
        from ..sim.championship import Championship
        fresh = Championship.load(self.champ.season.id)
        if fresh.done != 0 or fresh.boosts == self.champ.boosts:
            return
        held = self.race
        self.champ, self.entries = fresh, fresh.entries()
        self.new_race(held.seed)
        self.race.take_grid_calls(held)

    def new_race(self, seed: int | None):
        self.race = Race(self.track, self.entries, laps=self.laps, seed=seed, grid=self.grid)
        self.seed = self.race.seed
        print(f"{self.track.name}: {self.race.laps} laps, seed {self.seed}, race code {self.race.code}", flush=True)
        self.hud = Hud(self.race, self.round_no, self.champ.total if self.champ else 1)
        self.layers = {}
        self.tower_job = None       # (key, surface, the rest of the drawing) of the tower's next picture
        self.hud_at = -1.0
        self.recorded = False
        self.skipping = False
        self.standings_at = None    # season mode: when the standings screen went up
        self.idle = False           # a finished championship's final standings: no race behind them
        self.phase_t = 0.0          # real seconds spent in pre-race
        self._sync_clock()
        self.finished_at = None
        self.rolled_s = 0.0         # time run on since the race ended, for the last cars home (_since_flag)
        self.parked: dict[int, tuple[float, float, float]] = {}
        self.heading: dict[int, float] = {}      # smoothed drawn heading per car
        self.edges: dict = {}                    # how far across each car may be drawn (pose)
        self.room: dict[int, float] = {}         # eased sideways offset making room (_make_room)
        self.room_v: dict[int, float] = {}       # ...and how fast it's changing
        self.back: dict[int, float] = {}         # drawn drop-back behind a car ahead (world px, _make_queue)
        self.back_v: dict[int, float] = {}       # ...and how fast it's changing
        self.spins: dict[int, float] = {}        # car -> race time it spun (drawn as a full 360)
        self._spin_seen = 0
        self.drawn_s2: dict[int, float] = {}     # last drawn station, and forward speed on screen
        self.drawn_fwd: dict[int, float] = {}
        self.dev_drawn: dict = {}                # smoothed drawn offset from the racing line (_calm)
        self.dev_rate_drawn: dict = {}           # ...and its rate (half-widths per second)
        self.room_side: dict[tuple, tuple] = {}  # (side, last seen) each alongside pair holds
        self.max_slope = 0.25 / half_width_m(self.track)
        self.drawn_at = None
        self.flag_posts = self._flag_posts()
        self.bays = retirement_bays(self.track)
        self.incidents = Incidents([self.proj.at(i)[:2] for i in range(0, self.track.n, 10)],
                                   avoid=self.hud.radio_rect(), codes={c.number: c.code for c in self.race.cars})
        self.rewinder = Rewind()

    def rewind(self, now_real: float, secs: float = REWIND_S) -> bool:
        """Jump back about secs of race time and carry on from there (same race, same result)."""
        if self.phase_t < PRE_GRID_S + 5 * LIGHT_STEP_S + 0.6:
            return False
        back = self.rewinder.back(self.race, secs)
        if back is None:
            return False
        went = self.race.t - back.t
        back.keep_calls(self.race)            # the pit walls' calls made since still stand
        self.race = back
        self._sync_clock()
        n = len(back.events)
        self.hud = Hud(back, self.round_no, self.champ.total if self.champ else 1)
        self.hud.ticker.seen = self.hud.radio.seen = n      # nothing already said is said again
        self.hud.ticker.current, self.hud.ticker.shown_at = f"REWIND: BACK {went:.0f} SECONDS", now_real
        self.layers, self.hud_at, self.tower_job = {}, -1.0, None
        self.parked = {}
        self.incidents = Incidents([self.proj.at(i)[:2] for i in range(0, self.track.n, 10)],
                                   avoid=self.hud.radio_rect(), codes={c.number: c.code for c in self.race.cars})
        self.incidents.seen = n
        return True

    def _park(self, s: float) -> tuple[float, float, float]:
        """Where a stopped car is put: the next retirement bay it could roll to (or the nearest),
        angled off the track, nudged along if another car is already there."""
        L = self.track.length
        if not self.bays:
            x, y, hd = self.proj.at(s, 2.4)
            return x, y, hd + 0.9, None
        ahead = [b for b in self.bays if (b[0] - s) % L < 250.0]
        bay = min(ahead, key=lambda b: (b[0] - s) % L) if ahead else \
            min(self.bays, key=lambda b: min((b[0] - s) % L, (s - b[0]) % L))
        n = sum(1 for p in self.parked.values() if p[3] == bay[0])
        _, x, y, hd = bay
        # three slots side by side, like cars parked in echelon (the bay is 14 px across); a 4th
        # car on stacks on the first ones
        side = (0, 1, -1)[n % 3] * 4.6
        tx, ty, _ = self.proj.at(bay[0] % L)
        ox, oy = x - tx, y - ty                      # outwards, from the track to the bay
        d = math.hypot(ox, oy) or 1.0
        ox, oy = ox / d, oy / d
        # parked angled off the track, nose turned away from it (as if it pulled in), and the
        # group set a little further out so no nose or tail pokes onto the tarmac
        turn = 0.5 if math.cos(hd) * oy - math.sin(hd) * ox > 0 else -0.5
        ch = hd + turn
        x += ox * 4.0 - math.sin(ch) * side
        y += oy * 4.0 + math.cos(ch) * side
        return x, y, ch, bay[0]

    def _flag_posts(self) -> list[tuple[int, int]]:
        """Screen position of each marshal sector's flag post: at the start of the sector (warning
        of what's coming up), beside the track on the outside of the bend, unless the venue moves it."""
        moved = moved_flag_posts(self.proj)
        return [moved.get(sec.name) or flag_post_xy(self.proj, (sec.start + 15) % self.track.n)
                for sec in self.race.control.sectors]

    # ------------------------------------------------------------------ web pages
    def web_snapshot(self, paused: bool) -> dict:
        from ..web.hub import snapshot
        if self.standings_at is not None:
            phase = "standings"
        elif self.race.finished:
            phase = "finished"
        elif self.phase_t < PRE_GRID_S + 5 * LIGHT_STEP_S + 0.6:
            phase = "grid"
        else:
            phase = "racing"
        mode = dict(kind="season", season=self.champ.season.name, round=self.round_no, rounds=self.champ.total) \
            if self.champ is not None else dict(kind="one-off")
        snap = snapshot(self.race, phase, paused, self.speed, dict(mode=mode, grid=self.grid, waiting=self.waiting))
        if self.standings_at is not None:
            snap["standings"] = self._web_standings()
        if self.idle:                      # no race behind the final standings: nothing to time
            snap.update(idle=True, rows=[], events=[], fastest=None, lap=0, t=0)
        return snap

    def _web_standings(self) -> dict:
        """The TV's standings screen, for the web pages to draw the same way."""
        champ = self.champ
        key = (champ.done, champ.complete)
        if getattr(self, "_stand_key", None) == key:
            return self._stand
        last = champ.rounds[-1] if champ.rounds else None
        nxt = champ.next_round()

        def rows(table, team):
            return [dict(pos=s.pos, moved=s.moved, colour=s.colour, code=s.code,
                         name=s.name if team else s.name.split(" ", 1)[-1], gained=s.gained, points=s.points)
                    for s in table]
        drivers, teams = champ.drivers(), champ.constructors()
        self._stand = dict(season=champ.season.name, final=champ.complete, done=champ.done, total=champ.total,
                           last=last["name"] if last else None,
                           next=load_track(nxt[1]).name if nxt else None,
                           drivers=rows(drivers, False), constructors=rows(teams, True),
                           champions=dict(driver=drivers[0].name, driver_colour=drivers[0].colour,
                                          team=teams[0].name, team_colour=teams[0].colour)
                           if champ.complete and drivers and drivers[0].points else None)
        self._stand_key = key
        return self._stand

    def sound_phase(self) -> str:
        """For the grandstand sound: g (on the grid), l (red lights: revs up), r (racing), e (race over:
        fade out), q (quiet)."""
        if self.standings_at is not None or (self.skipping and not self.race.finished) or self.waiting:
            return "q"                          # held on the grid: engines off until Start race fires them up
        if self.race.finished:
            return "e"                          # the cars stop moving: fade the sound away
        if self.phase_t < PRE_GRID_S:
            return "g"
        if self.phase_t < PRE_GRID_S + 5 * LIGHT_STEP_S + 0.6:
            return "l"
        return "r"

    # ------------------------------------------------------------------ simulation pacing
    def _sync_clock(self):
        """The race clock starts from where the race is (a new race, or after a rewind)."""
        self.clock = self.race.t                 # race time the picture has got to, by the real clock
        self.late = 0.0                          # real seconds lost to slow frames, still to be made up
        self.was: dict[int, float] = {}          # each car's distance a sim step ago (_road_s)

    @property
    def ahead_s(self) -> float:
        """How far the sim, which goes in whole steps, is ahead of the clock (s; under one step)."""
        return max(0.0, min(self.race.dt, self.race.t - self.clock))

    def advance(self, real_dt: float):
        race = self.race
        if self.idle:                      # the final standings: nothing races behind them
            return
        start_t = PRE_GRID_S + 5 * LIGHT_STEP_S + 0.6
        if self.phase_t < start_t:
            if not self.waiting:
                self.phase_t += min(real_dt, FRAME_MAX_S)      # (setting a race up isn't time on the grid)
            return
        if race.finished:
            self.rolled_s += min(real_dt, FRAME_MAX_S) * self.speed
            if self.finished_at is None:
                self.finished_at = time.monotonic()
            if self.champ is not None and not self.recorded:
                self.champ.record(race)
                self.recorded = True
            return
        if self.skipping:                  # "skip": race on flat out, ~1 s at a time (the screen is a still card)
            until = time.perf_counter() + 1.0
            while not race.finished and time.perf_counter() < until:
                race.step()
            return
        # The clock runs on by exactly the time that passed, and the sim is stepped until it's there.
        # (Counted from race.t each frame, the part-steps added up: at 30 fps a race ran 20% fast.)
        go = min(real_dt, FRAME_MAX_S)
        self.late = min(LATE_MAX_S, self.late + real_dt - go)
        extra = min(self.late, go * CATCH_UP)
        self.late -= extra
        self.clock += (go + extra) * self.speed
        while race.t < self.clock and not race.finished:
            self.rewinder.note(race)
            if race.t + race.dt >= self.clock:
                self.was = {c.number: c.s for c in race.cars}
            race.step()

    def _waiting_card(self, c):
        """While a round waits on the grid: what the circuit is like (Nige: "long straights",
        "tight street circuit", "changeable weather"), to help pick a strategy, and how to start."""
        x, y, w, h = TRACK_W // 2 - 110, 96, 220, 52
        c.rect((10, 11, 24), (x, y, w, h), radius=4)
        c.rect(self.hud.accent, (x, y, w, 3))
        words = traits(self.race)
        lines, cur = [], ""
        for t in words:                               # the phrases, a line or two of them
            nxt = f"{cur}  ·  {t}" if cur else t
            if cur and c.size("small", nxt) > w - 12:
                lines.append(cur)
                nxt = t
            cur = nxt
        lines.append(cur)
        rows = [("code", "WAITING FOR THE START", (240, 240, 250))]
        rows += [("small", ln, self.hud.accent) for ln in lines[:2]]
        rows.append(("small", "Set strategy on the pit wall, then press Start race", (150, 152, 175)))
        step = (h - 12) / len(rows)
        for k, (style, text, col) in enumerate(rows):
            c.text(style, text, col, (x + w / 2 - c.size(style, text) / 2, y + 6 + k * step))

    def _skip_screen(self, c, race):
        c.fill((10, 11, 24))
        c.text("big", race.track.name.upper(), self.hud.accent, (W / 2 - c.size("big", race.track.name.upper()) / 2, 100))
        msg = "SIMULATING THE REST OF THE RACE"
        c.text("code", msg, (240, 240, 250), (W / 2 - c.size("code", msg) / 2, 125))
        lap = f"Lap {min(race.leader_lap(), race.laps)} of {race.laps}"
        c.text("small", lap, (150, 152, 175), (W / 2 - c.size("small", lap) / 2, 140))

    def place(self, s: float, dev: float) -> tuple[float, float]:
        """Where a car at lap distance s, dev half-widths off the racing line, is drawn: (station
        on the drawn track, lateral). The map's track is drawn far wider than a real one, so the
        racing line through a bend is much shorter on screen than the centreline the sim
        measures; stations are spaced so a car on the line moves at an even pace on screen
        (it doesn't crawl round the apex), and moves off the line towards the inside of a bend
        are squeezed (drawn_lateral) so a car there doesn't crawl either."""
        return self.race.foot.place(s, dev)

    def _touching(self, race) -> set:
        """Pairs of cars that have just hit each other: they're drawn touching, not kept apart."""
        out = set()
        for e in reversed(race.events):
            if race.t - e.t > ROOM_CONTACT_S:
                break
            if e.kind == "contact" and len(e.cars) >= 2:
                out.add(frozenset(e.cars[:2]))
        return out

    def _since_flag(self, c) -> float:
        """Seconds since a car took the flag. The race clock stops as the last car finishes, so the
        time since then is added: otherwise the last few home stood on the road under the results."""
        return self.race.t + self.rolled_s - (c.finish_time or 0)

    def _road_s(self, c) -> float:
        """How far round a car is for the picture: a finished car rolls on past the flag for the
        few seconds it's still shown, instead of stopping on the line for the next to land on.
        The sim goes in steps of 1/50 s, which don't fit a 1/30 s frame evenly: a car is drawn
        between its last two steps, where the clock is, so it moves evenly from frame to frame."""
        ahead = self.ahead_s
        if c.status == "FIN":
            return c.s + c.v * min(FIN_SHOW_S, max(0.0, self._since_flag(c) - ahead))
        moved = c.s - self.was.get(c.number, c.s)
        return c.s - moved * ahead / self.race.dt if 0.0 < moved < STEP_MOST_M else c.s

    def _shown(self, race) -> list:
        """The cars out on the road in the picture."""
        return [c for c in race.cars if (c.status == RUNNING or c.status == "FIN" and self._since_flag(c) < FIN_SHOW_S)
                and not c.in_pit and c.started]

    def _calm(self, key, dev: float, dt: float, ease: float, free: bool = False) -> float:
        """The car's drawn move off the racing line, smoothed: the sim's small, quick lateral
        adjustments (peeks, stagger, tow, a twitch of defence) would read on screen as cars
        sliding side to side. A steady move (a pass, a defensive line) still comes through."""
        cur = self.dev_drawn.get(key)
        if cur is None or dt <= 0.0:
            new, rate = dev, self.dev_rate_drawn.get(key, 0.0) if cur is not None else 0.0
        else:
            want = cur + (dev - cur) * ease            # ease: the share of the way it goes in dt
            step = (DEV_RATE * 3 if free else min(DEV_RATE, self._crab(key))) * dt   # free: sliding off
            new = cur + max(-step, min(step, want - cur))
            rate = (new - cur) / dt
        self.dev_drawn[key] = new
        self.dev_rate_drawn[key] = rate              # how fast it's moving across, as drawn
        return new

    def _crab(self, key) -> float:
        """Fastest a car may move across on screen (half-widths/s): a share of how fast it's going
        forward, so a car never slides sideways without moving along (nothing on the grid)."""
        fwd = self.drawn_fwd.get(key)
        return 1e9 if fwd is None else CRAB_MAX * fwd / self.proj.half_w

    def _make_room(self, race, dt: float, at: dict, touched: set):
        """Ease each car's drawn sideways offset (self.room) so cars alongside each other on
        screen keep a car's width apart. The map squeezes the inside of bends and draws cars
        larger than life, so two cars a sim-width apart can still land on top of each other.
        Targets come from pairwise pushes (a few relaxation passes); each car then moves towards
        its target at a limited rate, so nothing ever jumps. at: car number -> (drawn station,
        lateral) before any of this."""
        L, ppm = self.track.length, self.proj.ppm
        base = at
        nums = sorted(base, key=lambda n: base[n][0])
        target = {n: 0.0 for n in nums}
        pairs = []
        for i, a in enumerate(nums):
            sa, la = base[a]
            for j in range(i + 1, i + len(nums)):           # cars just ahead, round the lap
                b = nums[j % len(nums)]
                sb, lb = base[b]
                gap = (sb - sa) % L
                if gap * ppm >= ROOM_ALONG[1]:
                    break
                hit = bool(touched) and frozenset((a, b)) in touched
                if not hit and abs(lb - la) < ROOM_INLINE:
                    continue        # one behind the other on the same line: it queues (_make_queue)
                f = min(1.0, (ROOM_ALONG[1] - gap * ppm) / (ROOM_ALONG[1] - ROOM_ALONG[0]))
                # the car behind gives room (it's the one that has to avoid): the car ahead keeps
                # its line, unless the two are truly side by side, when they share the space
                lead_share = 0.5 * max(0.0, 1.0 - gap / ROOM_SHARE_M)
                pairs.append((a, b, f, hit, lead_share))
        # which side of each other a pair runs: kept (sticky) unless the sim really has them the
        # other way round, so columns of cars don't swap over and back
        sides = {}
        for a, b, f, hit, _ in pairs:
            key = (a, b) if a < b else (b, a)
            sgn = 1.0 if key == (a, b) else -1.0             # stored as seen from the lower number
            bd = (base[b][1] - base[a][1]) * sgn
            old = self.room_side.get(key)
            if old is None:
                shown = bd + (self.room.get(key[1], 0.0) - self.room.get(key[0], 0.0))
                side = 1.0 if shown >= 0 else -1.0
            else:
                side = old[0]
                if bd * side < -ROOM_SWAP:
                    side = -side
            self.room_side[key] = (side, race.t)
            sides[(a, b)] = side * sgn
        def clamp(n, off):                                   # stay on the circuit
            lat = base[n][1]
            return max(min(-ROOM_MAX, lat) - lat, min(max(ROOM_MAX, lat) - lat, off))

        for _ in range(6 if pairs else 0):                  # (nobody alongside: nobody moves over)
            for a, b, f, hit, lead_share in pairs:
                la, lb = base[a][1] + target[a], base[b][1] + target[b]
                d = lb - la
                side = sides[(a, b)]
                if hit:                                      # a real contact: drawn together, touching
                    need = min(0.0, TOUCH_SEP - d * side)
                else:
                    need = ROOM_SEP * f - d * side
                    if need <= 0:
                        continue
                if hit:
                    target[a] -= side * need / 2
                    target[b] += side * need / 2
                    continue
                # a (behind) moves over; what it can't (it's at the edge) the car ahead gives,
                want_a = target[a] - side * need * (1.0 - lead_share)
                target[a] = clamp(a, want_a)
                short = abs(want_a - target[a])
                # (only when they're side by side: a car ahead never gets shoved off its line
                # by a queue behind it, the queue just tucks in as best it can)
                target[b] = clamp(b, target[b] + side * (need + short) * lead_share)
            for n in nums:
                target[n] = clamp(n, target[n])
        # a critically damped spring towards the target, speed capped: no jumps, no jerks
        w = ROOM_OMEGA
        for n in nums:
            x, v = self.room.get(n, 0.0), self.room_v.get(n, 0.0)
            cap = min(ROOM_RATE, self._crab(n))
            for _ in range(2):
                h = dt / 2
                v += (w * w * (target[n] - x) - 2 * w * v) * h
                v = max(-cap, min(cap, v))
                x += v * h
            self.room[n], self.room_v[n] = x, v
        self.room_side = {k: v for k, v in self.room_side.items() if race.t - v[1] < ROOM_FORGET_S
                          and k[0] in base and k[1] in base}

    def _make_queue(self, race, dt: float, cars: list, at: dict, touched: set):
        """Each car on screen is a rectangle (its sprite's body). Working back from the front of
        each queue, a car whose rectangle would overlap one ahead of it drops back a little on
        screen until it's clear (as far as BACK_MAX), eased so it never jumps. The sideways room
        (_make_room) still sorts out cars that are side by side; this stops queues stacking up
        on top of each other at an apex, where the drawn inside lane is short. Drawing only."""
        L, ppm = self.track.length, self.proj.ppm
        if not cars:
            return
        info = []
        for c in cars:
            s2, lat = at[c.number]
            info.append((s2 % L, lat + self.room.get(c.number, 0.0), c))
        # each car's own forward speed on screen (its station moves slower round a tight bend)
        for s2, _, c in info:
            ps = self.drawn_s2.get(c.number)
            self.drawn_fwd[c.number] = ((s2 - ps) % L) * ppm / dt if ps is not None and dt > 0 \
                and (s2 - ps) % L < L / 2 else 0.0
            self.drawn_s2[c.number] = s2
        info.sort(key=lambda t: t[0])
        # start from the front of a queue: the car just behind the biggest gap on the lap
        gaps = [((info[(i + 1) % len(info)][0] - info[i][0]) % L, i) for i in range(len(info))]
        top = max(gaps)[1]
        order = [info[(top - k) % len(info)] for k in range(len(info))]
        placed = []                                  # (x, y, heading, s2, car number, road s)
        target = {}
        half, line_at, at_px = L / 2, race.line_at, self.proj.at
        for s2, lat, c in order:
            b, n, road = 0.0, c.number, self._road_s(c)
            near = [p for p in placed if -BACK_LOOK_M < (p[3] - s2 + half) % L - half < BACK_LOOK_M
                    and (p[5] - road) % L > ROOM_SHARE_M                     # genuinely ahead
                    and not (touched and frozenset((n, p[4])) in touched)]
            hd_car = self.heading.get(n)                     # as it's drawn: turned on its path
            off = lat - line_at(s2)
            x, y, hd = at_px(s2, off + line_at(s2))
            hd = hd if hd_car is None else hd_car
            while near and any([rects_overlap(x, y, hd, p[0], p[1], p[2]) for p in near]) and b < BACK_MAX_PX:
                b += BACK_STEP_PX
                x, y, hd = at_px(s2 - b / ppm, off + line_at(s2 - b / ppm))
                hd = hd if hd_car is None else hd_car
            target[n] = b
            placed.append((x, y, hd, s2 - b / ppm, n, road))
        w = BACK_OMEGA                               # a critically damped spring, speed capped:
        for c in cars:                               # no jumps, no surges
            n = c.number
            x, v = self.back.get(n, 0.0), self.back_v.get(n, 0.0)
            # dropping back only ever eats into part of the car's own forward speed: a car on
            # screen never stops or goes backwards (and on the grid it stays in its slot)
            fwd = self.drawn_fwd.get(n, 0.0)        # how fast it's moving along on screen (px/s)
            up = min(BACK_RATE, BACK_FWD_SHARE * fwd) if c.started else 0.0
            for _ in range(2):
                h = dt / 2
                v += (w * w * (target.get(n, 0.0) - x) - 2 * w * v) * h
                v = max(-BACK_RATE, min(up, v))
                x += v * h
            self.back[n], self.back_v[n] = max(0.0, x), v

    def drawn_lateral(self, s: float, lateral: float) -> float:
        """Where across the drawn track a car at `lateral` (half-widths) is shown (footprint.py)."""
        return self.race.foot.drawn_lateral(s, lateral)

    def skip(self):
        """Finish the race now (it still counts for the championship), straight to the result."""
        self.phase_t = max(self.phase_t, PRE_GRID_S + 5 * LIGHT_STEP_S + 0.6)
        self.skipping = True
        self.race.dt = max(self.race.dt, 1.0 / SKIP_HZ)    # half the steps, as the batch runs use

    # ------------------------------------------------------------------ drawing
    def draw(self, now_real: float, out_size: tuple[int, int]):
        race, r = self.race, self.renderer
        k = self.scale
        ox = (out_size[0] - W * k) / 2          # letterbox if the screen isn't 16:9
        oy = (out_size[1] - H * k) / 2
        r.draw_color = (0, 0, 0, 255)
        r.clear()
        if self.skipping and not race.finished:      # nothing to see: only the "simulating" card
            self.hud_order = []
            self._layer("skipping", race.leader_lap(), (0, 0, W, H), lambda c: self._skip_screen(c, race), opaque=True)
            tex = self.layers["skipping"][1]
            tex.draw(dstrect=pygame.FRect(ox, oy, tex.width, tex.height))
            self.view_frame = dict(skipping=True)
            return
        self.bg_tex.draw(dstrect=pygame.FRect(ox, oy, W * k, H * k))

        def box(x, y, w, h, col):
            r.draw_color = col
            r.fill_rect(pygame.FRect(ox + x * k, oy + y * k, w * k, h * k))

        shown_t = race.t - self.ahead_s             # race time in the picture
        dt = 0.0 if self.drawn_at is None else min(0.2, now_real - self.drawn_at)
        self.drawn_at = now_real
        ease = 1.0 - math.exp(-dt / HEADING_TAU_S)
        calm = 1.0 - math.exp(-dt / DEV_TAU_S)

        def pose(key, s, lateral, dev_rate, v, edge=ON_EDGE):
            """Position, and heading along the car's actual path: the racing line's curve plus
            any move across the track, eased a little so it flows and never flickers."""
            dev = self._calm(key, lateral - race.line_at(s), dt, calm, free=edge > ON_EDGE)
            # the car points where it's actually going on screen: the drawn (smoothed) move
            # across plus any easing over to make room, not the sim's raw steering
            across = self.dev_rate_drawn.get(key, 0.0) + self.room_v.get(key, 0.0)
            slope = across / max(v, 8.0)            # half-widths per metre, but never crabbing
            slope = max(-self.max_slope, min(self.max_slope, slope))   # more than ~20 degrees
            # heading: the centreline's direction turned by the move across the track, measured
            # against the centreline (not the car's own lane, which on the inside of a tight
            # bend is very short and swings wildly: cars spun in place at Fulmine T8)
            room = self.room.get(key, 0.0)
            back = self.back.get(key, 0.0) / self.proj.ppm   # dropped back to clear the car ahead (m)
            # a car dropped back to clear the one ahead is drawn on the racing line where it's
            # drawn, not shifted back with the line's offset from further up the road (through
            # a chicane that put queued cars across the track, veering at right angles: Nige)
            s2, lat = self.place(s - back, dev)
            sa, la = self.place(s - back - PATH_DS, dev - slope * PATH_DS)
            sb, lb = self.place(s - back + PATH_DS, dev + slope * PATH_DS)
            # never drawn off the road (or, sliding off, over the spectators); the limit eases
            # back in as a car rejoins, so it never snaps across
            e = self.edges.get(key, edge)
            e = edge if edge >= e else max(edge, e - EDGE_RATE * dt)
            self.edges[key] = e
            lat, la, lb = (max(-e, min(e, q + room)) for q in (lat, la, lb))
            x, y, hd_c = self.proj.at(s2, lat)
            along = ((sb - sa) % self.track.length) * self.proj.ppm
            want = hd_c + math.atan2((lb - la) * self.proj.half_w, max(along, 1e-6))
            prev = self.heading.get(key)
            if prev is None or ease >= 1.0:
                hd = want
            else:
                hd = prev + ((want - prev + math.pi) % (2 * math.pi) - math.pi) * ease
            self.heading[key] = hd
            self.pose_at[key] = (s2, lat, (hd - hd_c + math.pi) % (2 * math.pi) - math.pi)
            t0 = self.spins.get(key)
            if t0 is not None and 0.0 <= shown_t - t0 < SPIN_DRAW_S:
                # a spin: one full turn, quick at first and slowing as it scrubs off speed
                u = (shown_t - t0) / SPIN_DRAW_S
                hd += 2 * math.pi * (1.0 - (1.0 - u) ** 2)
            return x, y, hd

        def car(tex, x, y, heading, fade=1.0):
            w, h = tex.width * MAP_CAR, tex.height * MAP_CAR
            tex.alpha = int(255 * fade)
            tex.draw(dstrect=pygame.FRect(ox + x * k - w / 2, oy + y * k - h / 2, w, h),
                     angle=math.degrees(heading), origin=(w / 2, h / 2))
            tex.alpha = 255                     # (the replay inset draws with it too)

        def reindeer(key, x, y, hd, below, fade=1.0):
            """A sleigh's reindeer, a fixed distance ahead of it but pointing along the track
            there, so the team swings round a bend ahead of the sleigh (and turns with it when
            it slides or spins)."""
            d = REINDEER_AHEAD * MAP_CAR
            ang, hr = hd, hd
            st = self.pose_at.get(key)
            if st is not None and abs(st[2]) < 0.6:
                s2, lat, yaw = st
                px, py, hdr = self.proj.at(s2 + 1.4 * d / self.proj.ppm, lat)
                ang, hr = math.atan2(py - y, px - x), hdr + yaw
                ang = hd + ((ang - hd + math.pi) % (2 * math.pi) - math.pi)
            rx, ry = x + d * math.cos(ang), y + d * math.sin(ang)
            car(self.rd_tex, rx, ry, hr, fade)
            poses.append((("rd", key), rx, ry, hr))       # keyed by its sleigh, so replays never swap teams
            if view:
                vcars.append([f"rd:{key}", round(rx, 2), round(ry, 2), round(hr, 3), int(below), round(fade, 2)])

        view = self.want_view
        vcars, vparked, vflags = [], [], []
        # marshal posts: a green or yellow square per section
        for (x, y), fl in zip(self.flag_posts, race.control.flags()):
            if view:
                vflags.append([round(x, 1), round(y, 1), fl == "Y"])
            box(x - 3, y - 3, 6, 6, (15, 15, 20, 255))
            box(x - 2, y - 2, 4, 4, (255, 220, 0, 255) if fl == "Y" else (40, 200, 80, 255))
        # retired cars parked off the circuit, with a marshal's yellow flag
        for c in race.cars:
            if c.status == DNF:
                if c.number not in self.parked:
                    self.parked[c.number] = self._park(c.s % self.track.length)
                x, y, hd = self.parked[c.number][:3]
                car(self.car_tex[c.number], x, y, hd)
                if view:
                    vparked.append([c.number, round(x, 2), round(y, 2), round(hd, 3)])
                box(x + 6, y - 7, 0.5, 5, (200, 200, 200, 255))
                box(x + 6.5, y - 7, 3, 2.5, (255, 220, 0, 255))
        # cars on track, back of the field first so leaders draw on top; on a figure-eight, the
        # cars passing under the bridge go first and the bridge deck is drawn over them
        order = race.order()
        shown = self._shown(race)
        at = {c.number: self.place(self._road_s(c), self.dev_drawn.get(c.number, c.lateral - race.line_at(c.s))) for c in shown}
        touched = self._touching(race)
        self._make_room(race, dt, at, touched)
        self._make_queue(race, dt, shown, at, touched)
        if self._spin_seen > len(race.events):              # rewound
            self._spin_seen = 0
        for e in race.events[self._spin_seen:]:
            if e.kind == "spin" and e.cars:
                self.spins[e.cars[0]] = e.t
        self._spin_seen = len(race.events)
        poses = []
        ctl = race.control
        tr = self.track
        under = (lambda s: tr.under_bridge(s % tr.length)) if self.deck_tex else (lambda s: False)
        s_sc = self._road_s(race.car(ctl.sc_leader)) + max(45.0, ctl.queue_m) if ctl.sc_leader is not None else None
        for below in ((True, False) if self.deck_tex else (False,)):
            for c in reversed(order):
                if c.status != RUNNING and not (c.status == "FIN" and self._since_flag(c) < FIN_SHOW_S):
                    continue
                if c.in_pit:
                    self.heading.pop(c.number, None)   # rejoins facing the track, not swivelling round
                    self.dev_drawn.pop(c.number, None)
                    continue   # no pit lane drawn in v1: the car is simply away from the track
                road_s = self._road_s(c)
                if self.deck_tex and under(road_s) != below:
                    continue
                x, y, hd = pose(c.number, road_s, c.lateral - race.line_at(c.s) + race.line_at(road_s), c.dev_rate, c.v,
                                OFF_EDGE if c.off else ON_EDGE)
                fade = min(1.0, (FIN_SHOW_S - self._since_flag(c)) / FIN_FADE_S) if c.status == "FIN" else 1.0
                car(self.car_tex[c.number], x, y, hd, fade)
                poses.append((c.number, x, y, hd))
                if self.rd_tex is not None:
                    reindeer(c.number, x, y, hd, below, fade)
                if view:
                    vcars.append([c.number, round(x, 2), round(y, 2), round(hd, 3), int(below), round(fade, 2)])
            if s_sc is not None and (not self.deck_tex or under(s_sc) == below):
                x, y, hd = pose("sc", s_sc, race.line_at(s_sc), 0.0, 30.0)
                sc_frame = int(race.t * 4) % 2
                car(self.sc_tex[sc_frame], x, y, hd)
                poses.append((("sc", sc_frame), x, y, hd))
                if self.rd_tex is not None:
                    reindeer("sc", x, y, hd, below)
                if view:
                    vcars.append([f"sc{sc_frame}", round(x, 2), round(y, 2), round(hd, 3), int(below)])
            if below:
                self.deck_tex.draw(dstrect=pygame.FRect(ox, oy, self.deck_tex.width, self.deck_tex.height))
        lead = order[0]
        vlead = None
        if lead.status == RUNNING:
            s2, lat = self.place(self._road_s(lead), self.dev_drawn.get(lead.number, lead.lateral - race.line_at(lead.s)))
            x, y, _ = self.proj.at(s2, lat + self.room.get(lead.number, 0.0))
            self.lead_tex.draw(dstrect=pygame.FRect(ox + (x - 2.5) * k, oy + (y - 13) * k, 5 * k, 3 * k))
            vlead = lead.number
        # incidents: an impact burst where cars touched, and the slow-motion replay inset
        inc = self.incidents
        inc.record(shown_t, poses, race.events)
        vbursts = []
        for bt, bx, by in inc.live_bursts(shown_t):
            self._burst(ox + bx * k, oy + by * k, (shown_t - bt) / BURST_S)
            vbursts.append([round(bx, 1), round(by, 1), round((shown_t - bt) / BURST_S, 2)])
        # rain falls over the whole map (the tower, radio and commentary stay dry on top)
        wx = race.weather
        falling = wx.rain(race.t) if wx is not None and self.rain_tex and not race.finished else 0.0
        if falling > 0.0:
            tex, rw, rh = self.rain_tex, rain.SPR_W * k, rain.SPR_H * k
            for x, y in rain.places(now_real % 3600.0, falling):
                tex.draw(dstrect=(ox + x * k, oy + y * k, rw, rh))
        elif self.snow_tex is not None:
            falling = rain.SNOW_STRENGTH                  # the web view draws it from the same numbers
            tex, rw, rh = self.snow_tex, rain.SPR_W * k, rain.SPR_H * k
            for x, y in rain.places(now_real % 3600.0, falling, snow=True):
                tex.draw(dstrect=(ox + x * k, oy + y * k, rw, rh))
        if view and self.standings_at is not None:      # the standings screen covers everything on the TV
            view = False
            self.view_frame = dict(standings=True)
        if view:
            self.view_frame = dict(t=round(now_real, 3), rain=round(falling, 2), cars=vcars, parked=vparked, flags=vflags,
                                   lead=vlead, bursts=vbursts, track=TRACK_W, mapcar=MAP_CAR, w=W, h=H,
                                   **getattr(self, "view_text", {}))
        rt = inc.replay_time(now_real) if self._replay_ready() else None
        if rt is not None:
            self._draw_replay(rt, ox, oy)
            if view:
                self.view_frame["replay"] = self._view_replay(rt, now_real)
        # the HUD: hi-res pieces, each redrawn only when what it shows changes
        if not self.layers or now_real - self.hud_at >= 1.0 / HUD_HZ or now_real < self.hud_at:
            self._update_hud(now_real)
            self.hud_at = now_real
        self._tower_step()
        for name in self.hud_order:
            key, tex, (x, y, w, h) = self.layers[name]
            tex.draw(dstrect=pygame.FRect(ox + x * k, oy + y * k, tex.width, tex.height))

    def _burst(self, x: float, y: float, age: float, zoom: float = 1.0):
        """Impact burst centred on (x, y) screen px; age 0..1 over its life: pops, then fades."""
        tex = self.burst_tex
        grow = 0.55 + 0.75 * min(1.0, age * 4)
        w = tex.width * grow * zoom
        tex.alpha = int(255 * (1.0 - max(0.0, age - 0.5) * 2))
        tex.draw(dstrect=pygame.FRect(x - w / 2, y - w / 2, w, w), angle=age * 40)
        tex.alpha = 255

    def _draw_replay(self, rt: float, ox: float, oy: float):
        """Replay inset: the map round the incident, zoomed, with the cars as they were at rt."""
        inc, r, k = self.incidents, self.renderer, self.scale
        rp = inc.replay
        bx, by = rp["box"]
        dst = pygame.Rect(round(ox + bx * k), round(oy + by * k), round(BOX_W * k), round(BOX_H * k))
        sx, sy, sw, sh = self._replay_src(rp)
        self.replay_bg[1].draw(dstrect=dst)
        r.set_viewport(dst)
        f = inc.frame_at(rt)
        if f is not None:
            for key, x, y, hd in f[1]:
                tex = (self.sc_tex[key[1]] if key[0] == "sc" else self.rd_tex) if isinstance(key, tuple) \
                    else self.car_tex[key]
                w, h = tex.width * ZOOM * REPLAY_CAR, tex.height * ZOOM * REPLAY_CAR
                px, py = (x * k - sx) * ZOOM, (y * k - sy) * ZOOM
                if -w < px < dst.w + w and -w < py < dst.h + w:
                    tex.draw(dstrect=pygame.FRect(px - w / 2, py - h / 2, w, h),
                             angle=math.degrees(hd), origin=(w / 2, h / 2))
        age = (rt - rp["tc"]) / BURST_S
        if 0.0 <= age < 1.0:
            self._burst((rp["cx"] * k - sx) * ZOOM, (rp["cy"] * k - sy) * ZOOM, age, zoom=ZOOM * 0.45)
        r.set_viewport(None)

    def _view_replay(self, rt: float, now_real: float) -> dict:
        """The replay inset for the web race view, in world px: where the inset sits, the patch of
        map it zooms into (top-left), and the cars as they were at rt."""
        rp, k = self.incidents.replay, self.scale
        sw, sh = BOX_W / ZOOM, BOX_H / ZOOM
        sx = min(max(rp["cx"] - sw / 2, 0), TRACK_W - sw)
        sy = min(max(rp["cy"] - sh / 2, 0), H - sh)
        f = self.incidents.frame_at(rt)
        cars = [[(f"sc{key[1]}" if key[0] == "sc" else f"rd:{key[1]}") if isinstance(key, tuple) else key, round(x, 2), round(y, 2), round(hd, 3)]
                for key, x, y, hd in (f[1] if f is not None else [])
                if sx - 8 < x < sx + sw + 8 and sy - 8 < y < sy + sh + 8]
        age = (rt - rp["tc"]) / BURST_S
        return dict(box=list(rp["box"]), size=[BOX_W, BOX_H], src=[round(sx, 2), round(sy, 2)], zoom=ZOOM,
                    car=REPLAY_CAR, cars=cars, rt=round(rt, 3), why=rp.get("why", "") or "REPLAY",
                    img=getattr(self, "replay_img", None),
                    flash=int(now_real * 2.5) % 2 == 0,
                    burst=[rp["cx"], rp["cy"], round(age, 2)] if 0.0 <= age < 1.0 else None)

    def _replay_src(self, rp):
        """The replay's source window, in screen px of the full-size map."""
        k = self.scale
        sw, sh = round(BOX_W * k) / ZOOM, round(BOX_H * k) / ZOOM
        sx = min(max(rp["cx"] * k - sw / 2, 0), TRACK_W * k - sw)
        sy = min(max(rp["cy"] * k - sh / 2, 0), H * k - sh)
        return sx, sy, sw, sh

    def _replay_ready(self) -> bool:
        """Is the replay waiting to show ready to play? Its hi-res window is drawn in a background
        thread first, so the race carries on smoothly; the replay starts once it's done."""
        rp = self.incidents.replay
        if rp is None:
            return False
        if self.replay_bg is not None and self.replay_bg[0] is rp:
            return True
        job = self.replay_job
        if job is None or job[0] is not rp:
            k = self.scale
            sx, sy, sw, sh = self._replay_src(rp)
            size = (round(BOX_W * k), round(BOX_H * k))
            # (the thread gets the pictures it needs, not the display: if a new race replaced this
            # one meanwhile, the display's textures would be let go on the wrong thread)
            box, window = [], (self.track, self.bg_small, self.labels_small, sx / k, sy / k, sw / k, sh / k, size)
            threading.Thread(target=lambda: box.append(_replay_window(*window)), daemon=True).start()
            self.replay_job = job = (rp, box)
        if not job[1]:
            return False
        win = job[1][0]
        self.replay_bg = (rp, _texture(self.renderer, win, smooth=False))   # upload on this thread
        Display._view_n += 1
        self.replay_img = f"rp{Display._view_n}"
        self.view_assets.add(self.replay_img, win)          # the web race view's copy
        self.replay_job = None
        return True

    def _layer(self, name: str, key, rect, draw, opaque: bool = False):
        """Keep HUD piece `name` (world rect) up to date: redraw it hi-res only if key changed."""
        self.hud_order.append(name)
        cur = self.layers.get(name)
        if cur is not None and cur[0] == key and cur[2] == rect:
            return
        k = self.scale
        x, y, w, h = rect
        size = (max(1, round(w * k)), max(1, round(h * k)))
        surf = pygame.Surface(size) if opaque else pygame.Surface(size, pygame.SRCALPHA)
        if not opaque:
            surf.fill((0, 0, 0, 0))
        draw(Canvas(surf, k, x, y))
        if cur is not None and (cur[1].width, cur[1].height) == size:
            cur[1].update(surf)
            tex = cur[1]
        else:
            tex = _texture(self.renderer, surf, smooth=False)
            if opaque:
                tex.blend_mode = 0
        self.layers[name] = [key, tex, rect]

    def _tower_step(self):
        """The next few rows of the tower's new picture; it's shown once it's all there."""
        if self.tower_job is None:
            return
        key, surf, parts = self.tower_job
        if next(parts, self) is self:              # (nothing more to draw)
            self.layers["tower"][0] = key
            self.layers["tower"][1].update(surf)
            self.tower_job = None

    def _update_hud(self, now_real: float):
        hud, race = self.hud, self.race
        self.hud_order = []
        self._layer("banner", race.track.name, hud.banner_rect(), hud.banner)
        # the tower changes a few times a second at most
        # (and whenever a pit wall changes a car's tyres, the grid included, where the clock stands still)
        tkey = (int(race.t * 4), race.finished, race.chequered, race.control.mode,
                tuple(c.compound for c in race.cars))
        if "tower" not in self.layers or self.hud_at < 0:
            self._layer("tower", tkey, hud.tower_rect(), hud.tower, opaque=True)
            self.tower_job = None
        else:                                              # its next picture is drawn over a few frames
            self.hud_order.append("tower")
            if self.tower_job is None and self.layers["tower"][0] != tkey:
                x, y, _, _ = hud.tower_rect()
                tex = self.layers["tower"][1]
                surf = pygame.Surface((tex.width, tex.height))
                self.tower_job = (tkey, surf, hud.tower_parts(Canvas(surf, self.scale, x, y)))
        line = "" if self.waiting else hud.ticker_text(now_real)   # nothing to report until the lights go out
        if not self.waiting:
            self._layer("ticker", line, hud.ticker_rect(), lambda c: hud.ticker_line(c, line))
        rp = self.incidents.replay
        # the radio never draws over the replay inset: if they would meet, it waits
        clash = rp is not None and _overlap(hud.radio_rect(), hud.replay_rect(rp["box"], (BOX_W, BOX_H)))
        msg = None if clash else hud.radio_msg(now_real)
        self.view_text = dict(ticker=line, radio=list(msg) if msg else None,
                              radio_xy=list(hud.radio_xy) if msg else None)
        if msg:
            self._layer("radio", msg, hud.radio_rect(), lambda c: hud.radio_line(c, msg))
        if rp is not None and rp.get("started") is not None:     # once it's playing
            flash = int(now_real * 2.5) % 2 == 0
            why = rp.get("why", "")
            self._layer("replay", (tuple(rp["box"]), flash, why), hud.replay_rect(rp["box"], (BOX_W, BOX_H)),
                        lambda c: hud.replay_frame(c, rp["box"], (BOX_W, BOX_H), flash, why))
        if self.phase_t < PRE_GRID_S + 5 * LIGHT_STEP_S + 0.6:
            lit = max(0, min(5, int((self.phase_t - PRE_GRID_S) / LIGHT_STEP_S) + 1)) if self.phase_t >= PRE_GRID_S else 0
            out = self.phase_t >= PRE_GRID_S + 5 * LIGHT_STEP_S
            self._layer("lights", (lit, out), hud.lights_rect(), lambda c: hud.start_lights(c, lit, out))
        elif self.standings_at is not None:
            nxt = self.champ.next_round()
            nxt_name = load_track(nxt[1]).name if nxt else None
            self._layer("standings", (self.champ.done, nxt_name), (0, 0, W, H),
                        lambda c: standings.draw(c, self.champ, hud.accent, nxt_name), opaque=True)
        elif race.finished:
            self._layer("results", race.seed, hud.results_rect(), hud.results)
        if self.skipping and not race.finished:      # skip: hide the race while it is simulated
            self._layer("skipping", race.leader_lap(), (0, 0, W, H), lambda c: self._skip_screen(c, race), opaque=True)
        if self.waiting:
            self._layer("waiting", (self.round_no, self.race.track.id), (TRACK_W // 2 - 110, 96, 220, 52), self._waiting_card)
        mon = hotspot.MONITOR
        if mon is not None and mon.showing():         # friends' night: how to join, until someone does
            self._layer("hotspot", mon.cfg["url"], hotspot.rect(TRACK_W),
                        lambda c: hotspot.draw(c, mon, TRACK_W, hud.accent))


def _replay_window(track, bg, labels, wx: float, wy: float, ww: float, wh: float, size) -> pygame.Surface:
    """The replay's (wx, wy, ww, wh) world-px window at the inset's size: pixel venue zoomed,
    with the circuit (kerbs, lines) drawn afresh at that zoom so it stays crisp."""
    S = size[0] / ww
    x0, y0 = int(wx), int(wy)
    x1, y1 = min(math.ceil(wx + ww), W), min(math.ceil(wy + wh), H)
    out = pygame.Surface(size)
    for small in (bg, None, labels):
        if small is None:
            out.blit(track_window(track, S, (wx, wy, ww, wh)), (0, 0))
            continue
        big = pygame.transform.scale(small.subsurface((x0, y0, x1 - x0, y1 - y0)),
                                     (round((x1 - x0) * S), round((y1 - y0) * S)))
        out.blit(big, (round((x0 - wx) * S), round((y0 - wy) * S)))
    return out


def _scale_for(size: tuple[int, int]) -> float:
    return min(size[0] / W, size[1] / H)


def _setting_up_card(renderer, size: tuple[int, int], track_id: str, grid: str) -> None:
    """On the TV while a race is set up: that holds the display for several seconds on a Pi, and it
    used to freeze on whatever came before. Sits where the "waiting for the start" box will be."""
    doing, name = setting_up(track_id, grid)
    k = _scale_for(size)
    surf = pygame.Surface((round(W * k), round(H * k)))
    surf.fill((10, 11, 24))
    c = Canvas(surf, k)
    x, y, w, h = TRACK_W // 2 - 110, 96, 220, 52
    c.rect((22, 24, 44), (x, y, w, h), radius=4)
    c.rect((255, 210, 60), (x, y, w, 3))
    for style, text, col, dy in (("big", name.upper(), (240, 240, 250), 9), ("code", doing.upper(), (255, 210, 60), 31)):
        c.text(style, text, col, (x + w / 2 - c.size(style, text) / 2, y + dy))
    tex = _texture(renderer, surf, smooth=False)
    tex.blend_mode = 0
    for _ in range(2):              # twice: a page flip can leave the newest frame waiting for the next one
        renderer.draw_color = (0, 0, 0, 255)
        renderer.clear()
        tex.draw(dstrect=pygame.FRect((size[0] - surf.get_width()) / 2, (size[1] - surf.get_height()) / 2, *surf.get_size()))
        renderer.present()


def run(track_id="neon-strip", laps=None, seed=1, speed=1.0, fullscreen=False, loop=False,
        grid="quali", show_fps=False, max_fps: int = FPS, season: str | None = None,
        web_port: int | None = 0, sound: bool = True, sound_device: str | None = None,
        sound_workers: int | None = None) -> int:
    if os.environ.get("SDL_VIDEODRIVER") == "kmsdrm":
        # Pi Zero 2 W (vc4, Mesa): without these the frames never reach HDMI and the screen stays black
        os.environ.setdefault("SDL_RENDER_DRIVER", "opengles2")
        os.environ.setdefault("SDL_VIDEO_DOUBLE_BUFFER", "1")
    pygame.display.init()
    pygame.font.init()
    window = video.Window("FormulaZero", size=(W * WINDOW_SCALE, H * WINDOW_SCALE),
                          fullscreen_desktop=fullscreen)
    renderer = video.Renderer(window, vsync=True)
    pygame.mouse.set_visible(not fullscreen)
    champ = None
    if season:
        from ..sim.championship import Championship
        champ = Championship.load(season)
        if champ.complete:
            print(f"{champ.season.name} is complete (fz season reset to start again): showing the final standings")
            track_id = champ.season.calendar[-1]
        else:
            track_id = champ.next_round()[1]
    if not (champ is not None and champ.complete):    # (then it goes to the final standings instead)
        _setting_up_card(renderer, window.size, track_id, grid)
    d = Display(track_id, laps, seed, speed, grid, champ=champ)
    if champ is not None and champ.complete:
        d.standings_at = time.monotonic()
        d.idle = True
    size = window.size
    d.prepare(renderer, _scale_for(size))
    clock = pygame.time.Clock()

    def setting_up_next(tid: str, how: str) -> None:       # said on the TV and the web pages before each set-up
        _setting_up_card(renderer, window.size, tid, how)
        if hub is not None:
            hub.building(tid, how)

    paused = False
    muted = False
    fps_font = Fonts().small
    hub = web = None
    if web_port is not None:                     # 0: port 80 (plus 8080), or 8080 if 80 isn't allowed
        from ..web.hub import Hub
        from ..web import server
        hub = Hub()
        hub.season = season or "season-1"
        web = server.start(hub, web_port or None)
        if web is not None:
            hotspot.WEB_PORT = web.port          # the address the TV's hotspot panel shows
    hotspot.MONITOR = hotspot.Monitor()
    if hub is not None:
        hub.visitor = hotspot.MONITOR.web_request
    link = None
    if sound:
        from ..audio.link import SoundLink
        link = SoundLink(sound_device, sound_workers, web=hub.audio if hub is not None else None)
        if hub is not None:
            hub.audio.available = link.proc is not None     # the race view's sound button
    # Frame pacing: a plain clock cap. present() waits for vblank where there is one (KMS/DRM
    # queues the page flip and blocks on the next frame instead), so finer tricks misfire on the
    # Pi. --max-fps 60 lets it follow a 60 Hz display if the frame fits in 16 ms.
    while True:
        real_dt = clock.tick(max_fps) / 1000.0
        for ev in pygame.event.get():
            if ev.type in (pygame.QUIT, pygame.WINDOWCLOSE) or \
                    (ev.type == pygame.KEYDOWN and ev.key in (pygame.K_q, pygame.K_ESCAPE)):
                if web:
                    web.stop()
                if link:
                    link.close()
                pygame.quit()
                return 0
            if ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_SPACE:
                    paused = not paused
                elif ev.key == pygame.K_LEFT:
                    d.rewind(time.monotonic())
                elif ev.key == pygame.K_m:
                    muted = not muted
                elif ev.key == pygame.K_UP:
                    d.speed = min(64.0, d.speed * 2)
                elif ev.key == pygame.K_DOWN:
                    d.speed = max(0.25, d.speed / 2)
                elif ev.key == pygame.K_r and d.champ is None:
                    d.new_race(d.seed if d.fixed_seed else None)
                elif ev.key == pygame.K_n and d.champ is not None and d.race.finished:
                    if d.standings_at is None:
                        d.standings_at = time.monotonic()
                    elif not champ.complete:
                        d.standings_at = -1.0           # move on now
                elif ev.key == pygame.K_f:
                    fullscreen = not fullscreen
                    if fullscreen:
                        window.set_fullscreen(desktop=True)
                    else:
                        window.set_windowed()
        if hub is not None:                          # requests from the web pages
            for cmd in hub.commands():
                if cmd["cmd"] == "pause":
                    paused = True
                elif cmd["cmd"] == "resume":
                    paused = False
                elif cmd["cmd"] == "go":                 # Start race: the held round's lights come on
                    d.rebuild_for_boosts()
                    d.waiting = False
                elif cmd["cmd"] == "rewind":
                    d.rewind(time.monotonic())
                elif cmd["cmd"] == "strategy":
                    d.race.set_strategy(cmd["number"], cmd.get("tyre"), cmd.get("plan_lap", "keep"), cmd.get("pit_now"))
                elif cmd["cmd"] == "skip":
                    d.skip()
                    paused = False
                elif cmd["cmd"] == "faster":
                    d.speed = min(64.0, d.speed * 2)
                elif cmd["cmd"] == "slower":
                    d.speed = max(0.25, d.speed / 2)
                elif cmd["cmd"] == "start":            # a one-off race: never counts for the championship
                    setting_up_next(cmd["track"], cmd["grid"])
                    d = Display(cmd["track"], cmd["laps"], cmd["seed"], d.speed, cmd["grid"], hold_start=True)
                    d.hold = True                      # stays on its results screen (no --loop restart)
                    d.prepare(renderer, _scale_for(size))
                    paused = False
                elif cmd["cmd"] == "restart" and not d.idle and not (d.champ is not None and d.race.finished):
                    # same venue, laps and grid, a fresh race from the lights (a round restarts uncounted)
                    hold = getattr(d, "hold", False)
                    setting_up_next(d.track.id, d.grid)
                    d = Display(d.track.id, d.laps, None, d.speed, d.grid, champ=d.champ, hold_start=hold)
                    d.hold = hold
                    d.prepare(renderer, _scale_for(size))
                    paused = False
                elif cmd["cmd"] == "next_round":
                    if champ is None:
                        from ..sim.championship import Championship
                        champ = Championship.load(hub.season)
                    champ = type(champ).load(champ.season.id)    # pick up rounds saved since
                    if not champ.complete:
                        setting_up_next(champ.next_round()[1], grid)
                        d = Display(champ.next_round()[1], laps, None, d.speed, grid, champ=champ)
                        d.prepare(renderer, _scale_for(size))
                        paused = False
            if hub.due():
                hub.publish(d.web_snapshot(paused))
            d.want_view = hub.view_due()
        if window.size != size:                      # resized / fullscreen toggled: new car sprites
            size = window.size
            d.prepare(renderer, _scale_for(size))
        if not paused:
            d.advance(real_dt)
        if d.champ is not None:
            now = time.monotonic()
            if d.finished_at and d.standings_at is None and now - d.finished_at > RESULTS_S:
                d.standings_at = now
            if d.standings_at is not None and not d.champ.complete and \
                    (d.standings_at < 0 or now - d.standings_at > STANDINGS_S):
                setting_up_next(d.champ.next_round()[1], grid)
                d = Display(d.champ.next_round()[1], laps, None, d.speed, grid, champ=d.champ)
                d.prepare(renderer, _scale_for(size))
        elif loop and not getattr(d, "hold", False) and d.finished_at and time.monotonic() - d.finished_at > RESULTS_S:
            d.new_race(d.seed if d.fixed_seed else None)
        if link is not None:
            link.update(d.race, "q" if (paused or muted) else d.sound_phase(), d.speed)
        d.draw(time.monotonic(), size)
        if d.want_view:
            hub.publish_view(d.view_assets, d.view_frame)
            d.want_view = False
        if show_fps:
            img = fps_font.render(f"{clock.get_fps():4.1f}fps x{d.speed:g}", False, (0, 255, 0), (0, 0, 0))
            tex = _texture(renderer, img, smooth=False)
            k = d.scale
            tex.draw(dstrect=pygame.FRect((TRACK_W - 64) * k, 4 * k, img.get_width() * k, img.get_height() * k))
        renderer.present()


def screenshots(track_id: str, times: list[float], out_dir: str, laps=None, seed=1, grid="pace",
                scale: int = 4) -> list[str]:
    """Headless: run the race and save frames at the given race times (negative = start lights),
    rendered exactly as on screen at 480x270 x scale."""
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    size = (W * scale, H * scale)
    window = video.Window("FormulaZero", size=size, hidden=True)
    renderer = video.Renderer(window)
    d = Display(track_id, laps, seed, 1.0, grid)
    d.prepare(renderer, float(scale))
    paths = []
    start_t = PRE_GRID_S + 5 * LIGHT_STEP_S + 0.6
    real = 0.0
    for k, t in enumerate(sorted(times)):
        if t < 0:
            d.phase_t = start_t + t
        else:
            d.phase_t = start_t
            while d.race.t < t and not d.race.finished:
                d.race.step()
                real += d.race.dt
                if int(d.race.t * 50) % 25 == 0:
                    d.hud.ticker.update(d.race, real)   # keep the ticker paced in race time
        d.hud_at = -1.0                                   # force a fresh HUD for this frame
        d.draw(real, size)
        p = os.path.join(out_dir, f"{track_id}-{k:02d}-t{int(t)}.png")
        pygame.image.save(renderer.to_surface(), p)
        paths.append(p)
    pygame.quit()
    return paths
