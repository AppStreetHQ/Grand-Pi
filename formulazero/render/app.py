"""The race display: runs the sim in real time (or faster) and draws it at 30 fps.

On the Pi this goes straight to HDMI via SDL's KMS/DRM backend (no desktop needed); on a Mac it
opens a window. Drawing is split in two, like PicoTank: the world and the HUD are pixel art drawn
at 480x270 and scaled up by the GPU with nearest-neighbour filtering, while the cars (and the
Safety Car) are hi-res sprites at the screen's native resolution, rotated and placed by the GPU
with sub-pixel precision, so they glide around the pixel world.

Keys: SPACE pause, UP/DOWN speed x2 / /2, R restart (new random race, or the same race again
if a --seed was given), F fullscreen, Q/ESC quit.
"""
from __future__ import annotations

import hashlib
import math
import os
import time
from pathlib import Path

import pygame
from pygame._sdl2 import video

from ..sim.entities import default_entries
from ..sim.race import DNF, RUNNING, Race
from ..sim.track import load_track
from .hud import Hud
from .sprites import make_car_hires
from .venue import TRACK_W, W, H, Projection, background

FPS = 30
PRE_GRID_S = 2.0       # show the grid before the lights
LIGHT_STEP_S = 1.0     # one red light per second
RESULTS_S = 30.0       # how long the results stay up in --loop mode
HUD_HZ = 15            # the pixel HUD is redrawn and re-uploaded this often
WINDOW_SCALE = 3       # windowed size: 480x270 x this
CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "formulazero" / "cars"


def _texture(renderer, surf, smooth: bool):
    """Upload a surface; smooth = linear filtering (hi-res sprites), else nearest (pixel art)."""
    os.environ["SDL_RENDER_SCALE_QUALITY"] = "1" if smooth else "0"   # read when the texture is made
    tex = video.Texture.from_surface(renderer, surf)
    tex.blend_mode = 1   # SDL_BLENDMODE_BLEND
    return tex


def _car_surface(body: str, accent: str, helmet: str, scale: float) -> pygame.Surface:
    """Hi-res car sprite, cached on disk (drawing them is slow-ish on the Pi Zero)."""
    key = hashlib.sha1(f"v1:{body}:{accent}:{helmet}:{scale:.3f}".encode()).hexdigest()[:16]
    path = CACHE / f"{key}.png"
    try:
        return pygame.image.load(str(path))
    except (FileNotFoundError, pygame.error):
        surf = make_car_hires(body, accent, helmet, scale)
        try:
            CACHE.mkdir(parents=True, exist_ok=True)
            pygame.image.save(surf, str(path))
        except OSError:
            pass
        return surf


class Display:
    def __init__(self, track_id: str, laps: int | None, seed: int, speed: float, grid: str = "pace"):
        self.track = load_track(track_id)
        self.laps, self.seed, self.speed, self.grid = laps, seed, speed, grid
        self.fixed_seed = seed is not None      # back-to-back testing: replay the same race
        self.entries = default_entries()
        self.proj = Projection(self.track)
        self.new_race(seed)

    def prepare(self, renderer, scale: float):
        """Make the textures for this renderer; scale = screen px per world px."""
        self.renderer, self.scale = renderer, scale
        self.bg_tex = _texture(renderer, background(self.track), smooth=False)
        self.car_tex = {e.number: _texture(renderer, _car_surface(e.team.primary, e.team.accent, e.driver.helmet, scale), True)
                        for e in self.entries}
        self.sc_tex = _texture(renderer, _car_surface("#e8e8e8", "#ff8c00", "#ff8c00", scale), True)
        tri = pygame.Surface((5, 3), pygame.SRCALPHA)
        pygame.draw.polygon(tri, (255, 230, 90), [(0, 0), (4, 0), (2, 2)])
        self.lead_tex = _texture(renderer, tri, smooth=False)
        self.hud_surf = pygame.Surface((W, H), pygame.SRCALPHA)
        self.hud_tex = None
        self.hud_at = -1.0

    def new_race(self, seed: int | None):
        self.race = Race(self.track, self.entries, laps=self.laps, seed=seed, grid=self.grid)
        self.seed = self.race.seed
        print(f"{self.track.name}: {self.race.laps} laps, seed {self.seed}", flush=True)
        self.hud = Hud(self.race)
        self.phase_t = 0.0          # real seconds spent in pre-race
        self.finished_at = None
        self.parked: dict[int, tuple[float, float, float]] = {}
        self.flag_posts = self._flag_posts()

    def _flag_posts(self) -> list[tuple[int, int]]:
        """Screen position of each marshal sector's flag post: at the start of the sector (warning
        of what's coming up), beside the track on the outside of the bend."""
        tr, n = self.track, self.track.n
        posts = []
        for sec in self.race.control.sectors:
            s = (sec.start + 15) % n
            ax, ay, _ = self.proj.at((s - 40) % n)
            bx, by, _ = self.proj.at((s + 40) % n)
            mx, my = (ax + bx) / 2, (ay + by) / 2           # chord midpoint lies inside the bend
            cands = [self.proj.at(s, side * 2.3) for side in (1, -1)]
            x, y, _ = max(cands, key=lambda p: (p[0] - mx) ** 2 + (p[1] - my) ** 2)
            posts.append((round(x), round(y)))
        return posts

    # ------------------------------------------------------------------ simulation pacing
    def advance(self, real_dt: float):
        race = self.race
        start_t = PRE_GRID_S + 5 * LIGHT_STEP_S + 0.6
        if self.phase_t < start_t:
            self.phase_t += real_dt
            return
        if race.finished:
            if self.finished_at is None:
                self.finished_at = time.monotonic()
            return
        target = race.t + real_dt * self.speed
        while race.t < target and not race.finished:
            race.step()

    # ------------------------------------------------------------------ drawing
    def draw(self, now_real: float, out_size: tuple[int, int]):
        race, r = self.race, self.renderer
        k = self.scale
        ox = (out_size[0] - W * k) / 2          # letterbox if the screen isn't 16:9
        oy = (out_size[1] - H * k) / 2
        r.draw_color = (0, 0, 0, 255)
        r.clear()
        self.bg_tex.draw(dstrect=pygame.FRect(ox, oy, W * k, H * k))

        def box(x, y, w, h, col):
            r.draw_color = col
            r.fill_rect(pygame.FRect(ox + x * k, oy + y * k, w * k, h * k))

        def car(tex, x, y, heading):
            w, h = tex.width, tex.height
            tex.draw(dstrect=pygame.FRect(ox + x * k - w / 2, oy + y * k - h / 2, w, h),
                     angle=math.degrees(heading), origin=(w / 2, h / 2))

        # marshal posts: a green or yellow square per section
        for (x, y), fl in zip(self.flag_posts, race.control.flags()):
            box(x - 3, y - 3, 6, 6, (15, 15, 20, 255))
            box(x - 2, y - 2, 4, 4, (255, 220, 0, 255) if fl == "Y" else (40, 200, 80, 255))
        # retired cars parked off the circuit, with a marshal's yellow flag
        for c in race.cars:
            if c.status == DNF:
                if c.number not in self.parked:
                    x, y, hd = self.proj.at(c.s % self.track.length, 2.4)
                    self.parked[c.number] = (x, y, hd + 0.9)
                x, y, hd = self.parked[c.number]
                car(self.car_tex[c.number], x, y, hd)
                box(x + 6, y - 7, 0.5, 5, (200, 200, 200, 255))
                box(x + 6.5, y - 7, 3, 2.5, (255, 220, 0, 255))
        # cars on track, back of the field first so leaders draw on top
        order = race.order()
        for c in reversed(order):
            if c.status != RUNNING and not (c.status == "FIN" and race.t - (c.finish_time or 0) < 4):
                continue
            if c.in_pit:
                continue   # no pit lane drawn in v1: the car is simply away from the track
            x, y, hd = self.proj.at(c.s, c.lateral)
            car(self.car_tex[c.number], x, y, hd)
        ctl = race.control
        if ctl.sc_leader is not None:
            x, y, hd = self.proj.at(race.car(ctl.sc_leader).s + 45.0, 0.0)
            car(self.sc_tex, x, y, hd)
            if int(race.t * 4) % 2:
                box(x - 0.75, y - 0.75, 1.5, 1.5, (255, 160, 0, 255))
        lead = order[0]
        if lead.status == RUNNING:
            x, y, _ = self.proj.at(lead.s, lead.lateral)
            self.lead_tex.draw(dstrect=pygame.FRect(ox + (x - 2.5) * k, oy + (y - 13) * k, 5 * k, 3 * k))
        # the pixel HUD, redrawn a few times a second
        if self.hud_tex is None or now_real - self.hud_at >= 1.0 / HUD_HZ or now_real < self.hud_at:
            self._draw_hud(now_real)
            self.hud_at = now_real
        self.hud_tex.draw(dstrect=pygame.FRect(ox, oy, W * k, H * k))

    def _draw_hud(self, now_real: float):
        s = self.hud_surf
        s.fill((0, 0, 0, 0))
        race = self.race
        self.hud.banner(s)
        self.hud.tower(s)
        self.hud.ticker_line(s, now_real)
        if self.phase_t < PRE_GRID_S + 5 * LIGHT_STEP_S + 0.6:
            lit = max(0, min(5, int((self.phase_t - PRE_GRID_S) / LIGHT_STEP_S) + 1)) if self.phase_t >= PRE_GRID_S else 0
            out = self.phase_t >= PRE_GRID_S + 5 * LIGHT_STEP_S
            self.hud.start_lights(s, lit, out)
        elif race.finished:
            self.hud.results(s)
        if self.hud_tex is None:
            self.hud_tex = _texture(self.renderer, s, smooth=False)
        else:
            self.hud_tex.update(s)


def _scale_for(size: tuple[int, int]) -> float:
    return min(size[0] / W, size[1] / H)


def run(track_id="neon-strip", laps=None, seed=1, speed=1.0, fullscreen=False, loop=False,
        grid="pace", show_fps=False) -> int:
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
    d = Display(track_id, laps, seed, speed, grid)
    size = window.size
    d.prepare(renderer, _scale_for(size))
    clock = pygame.time.Clock()
    paused = False
    fps_font = d.hud.f.small
    # Frame pacing: present() waits for vblank. Sleeping a fixed 1/30 s and then presenting drifts
    # against a 60 Hz vblank and drops frames (27-30 fps on the Zero). Instead, after each present,
    # sleep until just past the next vblank and draw then: the following present lands exactly on
    # the vblank after that, a steady 30 fps.
    try:
        refresh = max(pygame.display.get_desktop_refresh_rates()[0], 30)
    except Exception:
        refresh = 60
    vbl = 1.0 / refresh
    per = max(1, round(refresh / FPS))
    last_present = last_frame = time.perf_counter()
    blocking = 0.0          # how long present() waits on average: ~0 means no vsync (pace by clock)
    while True:
        if blocking > 0.002:
            wake = max(last_present + (per - 1) * vbl + 0.001, last_frame + 1.0 / FPS - 0.001)
        else:
            wake = last_frame + 1.0 / FPS
        delay = wake - time.perf_counter()
        if delay > 0:
            time.sleep(delay)
        now = time.perf_counter()
        real_dt, last_frame = now - last_frame, now
        clock.tick()
        for ev in pygame.event.get():
            if ev.type in (pygame.QUIT, pygame.WINDOWCLOSE) or \
                    (ev.type == pygame.KEYDOWN and ev.key in (pygame.K_q, pygame.K_ESCAPE)):
                pygame.quit()
                return 0
            if ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_SPACE:
                    paused = not paused
                elif ev.key == pygame.K_UP:
                    d.speed = min(64.0, d.speed * 2)
                elif ev.key == pygame.K_DOWN:
                    d.speed = max(0.25, d.speed / 2)
                elif ev.key == pygame.K_r:
                    d.new_race(d.seed if d.fixed_seed else None)
                elif ev.key == pygame.K_f:
                    fullscreen = not fullscreen
                    if fullscreen:
                        window.set_fullscreen(desktop=True)
                    else:
                        window.set_windowed()
        if window.size != size:                      # resized / fullscreen toggled: new car sprites
            size = window.size
            d.prepare(renderer, _scale_for(size))
        if not paused:
            d.advance(min(real_dt, 0.1))
        if loop and d.finished_at and time.monotonic() - d.finished_at > RESULTS_S:
            d.new_race(d.seed if d.fixed_seed else None)
        d.draw(time.monotonic(), size)
        if show_fps:
            img = fps_font.render(f"{clock.get_fps():4.1f}fps x{d.speed:g}", False, (0, 255, 0), (0, 0, 0))
            tex = _texture(renderer, img, smooth=False)
            k = d.scale
            tex.draw(dstrect=pygame.FRect((TRACK_W - 64) * k, 4 * k, img.get_width() * k, img.get_height() * k))
        t0 = time.perf_counter()
        renderer.present()
        last_present = time.perf_counter()
        blocking = 0.9 * blocking + 0.1 * (last_present - t0)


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
        d.hud_tex = None                                  # force a fresh HUD for this frame
        d.draw(real, size)
        p = os.path.join(out_dir, f"{track_id}-{k:02d}-t{int(t)}.png")
        pygame.image.save(renderer.to_surface(), p)
        paths.append(p)
    pygame.quit()
    return paths
