"""The race display: runs the sim in real time (or faster) and draws it at 30 fps.

On the Pi this goes straight to HDMI via SDL's KMS/DRM backend (no desktop needed); on a Mac it
opens a window. The game draws at 480x270 and SDL scales it up with nearest-neighbour filtering.

Keys: SPACE pause, UP/DOWN speed x2 / /2, R restart (new random race, or the same race again
if a --seed was given), F fullscreen, Q/ESC quit.
"""
from __future__ import annotations

import math
import os
import time

import pygame

from ..sim.entities import default_entries
from ..sim.race import DNF, RUNNING, Race
from ..sim.track import load_track
from .hud import Hud
from .sprites import make_car_sprites, sprite_for
from .venue import TRACK_W, W, H, Projection, background

FPS = 30
PRE_GRID_S = 2.0       # show the grid before the lights
LIGHT_STEP_S = 1.0     # one red light per second
RESULTS_S = 30.0       # how long the results stay up in --loop mode


class Display:
    def __init__(self, track_id: str, laps: int | None, seed: int, speed: float, grid: str = "pace"):
        self.track = load_track(track_id)
        self.laps, self.seed, self.speed, self.grid = laps, seed, speed, grid
        self.fixed_seed = seed is not None      # back-to-back testing: replay the same race
        self.entries = default_entries()
        self.proj = Projection(self.track)
        self.bg = None
        self.sprites = {}
        self.new_race(seed)

    def prepare(self):
        """Needs a display surface (for convert)."""
        bg = background(self.track)
        self.bg = bg.convert() if pygame.display.get_surface() else bg
        for e in self.entries:
            self.sprites[e.number] = make_car_sprites(e.team.primary, e.team.accent, e.driver.helmet)
        self.sc_sprites = make_car_sprites("#e8e8e8", "#ff8c00", "#ff8c00")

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
    def draw(self, surf: pygame.Surface, now_real: float):
        race = self.race
        surf.blit(self.bg, (0, 0))
        # retired cars parked off the circuit, with a marshal's yellow flag
        for c in race.cars:
            if c.status == DNF:
                if c.number not in self.parked:
                    x, y, hd = self.proj.at(c.s % self.track.length, 2.4)
                    self.parked[c.number] = (x, y, hd + 0.9)
                x, y, hd = self.parked[c.number]
                spr = sprite_for(self.sprites[c.number], hd)
                surf.blit(spr, (x - spr.get_width() / 2, y - spr.get_height() / 2))
                fx, fy = int(x + 6), int(y - 2)
                pygame.draw.line(surf, (200, 200, 200), (fx, fy - 5), (fx, fy))
                pygame.draw.rect(surf, (255, 220, 0), (fx + 1, fy - 5, 3, 3))
        # marshal posts: a green or yellow square per corner and straight
        for (x, y), fl in zip(self.flag_posts, race.control.flags()):
            pygame.draw.rect(surf, (15, 15, 20), (x - 3, y - 3, 6, 6))
            pygame.draw.rect(surf, (255, 220, 0) if fl == "Y" else (40, 200, 80), (x - 2, y - 2, 4, 4))
        # cars on track, back of the field first so leaders draw on top
        order = race.order()
        for c in reversed(order):
            if c.status != RUNNING and not (c.status == "FIN" and race.t - (c.finish_time or 0) < 4):
                continue
            if c.in_pit:
                continue   # no pit lane drawn in v1: the car is simply away from the track
            x, y, hd = self.proj.at(c.s, c.lateral)
            spr = sprite_for(self.sprites[c.number], hd)
            surf.blit(spr, (round(x - spr.get_width() / 2), round(y - spr.get_height() / 2)))
        ctl = race.control
        if ctl.sc_leader is not None:
            sc_s = race.car(ctl.sc_leader).s + 45.0
            x, y, hd = self.proj.at(sc_s, 0.0)
            spr = sprite_for(self.sc_sprites, hd)
            surf.blit(spr, (round(x - spr.get_width() / 2), round(y - spr.get_height() / 2)))
            if int(race.t * 4) % 2:
                pygame.draw.rect(surf, (255, 160, 0), (round(x) - 1, round(y) - 1, 2, 2))
        lead = order[0]
        if lead.status == RUNNING:
            x, y, _ = self.proj.at(lead.s, lead.lateral)
            pygame.draw.polygon(surf, (255, 230, 90), [(x - 2, y - 12), (x + 2, y - 12), (x, y - 10)])
        self.hud.banner(surf)
        self.hud.tower(surf)
        self.hud.ticker_line(surf, now_real)
        # start sequence / results
        if self.phase_t < PRE_GRID_S + 5 * LIGHT_STEP_S + 0.6:
            lit = max(0, min(5, int((self.phase_t - PRE_GRID_S) / LIGHT_STEP_S) + 1)) if self.phase_t >= PRE_GRID_S else 0
            out = self.phase_t >= PRE_GRID_S + 5 * LIGHT_STEP_S
            self.hud.start_lights(surf, lit, out)
        elif race.finished:
            self.hud.results(surf)


def run(track_id="neon-strip", laps=None, seed=1, speed=1.0, fullscreen=False, loop=False,
        grid="pace", show_fps=False) -> int:
    pygame.display.init()
    pygame.font.init()
    flags = pygame.SCALED | (pygame.FULLSCREEN if fullscreen else 0)
    screen = pygame.display.set_mode((W, H), flags, vsync=1)
    pygame.display.set_caption("FormulaZero")
    pygame.mouse.set_visible(not fullscreen)
    d = Display(track_id, laps, seed, speed, grid)
    d.prepare()
    clock = pygame.time.Clock()
    paused = False
    while True:
        real_dt = clock.tick(FPS) / 1000.0
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT or (ev.type == pygame.KEYDOWN and ev.key in (pygame.K_q, pygame.K_ESCAPE)):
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
                    pygame.display.toggle_fullscreen()
        if not paused:
            d.advance(min(real_dt, 0.1))
        if loop and d.finished_at and time.monotonic() - d.finished_at > RESULTS_S:
            d.new_race(d.seed if d.fixed_seed else None)
        d.draw(screen, time.monotonic())
        if show_fps:
            pygame.draw.rect(screen, (0, 0, 0), (TRACK_W - 64, 4, 60, 10))
            screen.blit(d.hud.f.small.render(f"{clock.get_fps():4.1f}fps x{d.speed:g}", False, (0, 255, 0)),
                        (TRACK_W - 62, 2))
        pygame.display.flip()


def screenshots(track_id: str, times: list[float], out_dir: str, laps=None, seed=1, grid="pace",
                scale: int = 4) -> list[str]:
    """Headless: run the race and save frames at the given race times (negative = start lights)."""
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    pygame.display.set_mode((W, H))
    d = Display(track_id, laps, seed, 1.0, grid)
    d.prepare()
    surf = pygame.Surface((W, H))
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
        d.draw(surf, real)
        p = os.path.join(out_dir, f"{track_id}-{k:02d}-t{int(t)}.png")
        pygame.image.save(pygame.transform.scale(surf, (W * scale, H * scale)), p)
        paths.append(p)
    pygame.quit()
    return paths
