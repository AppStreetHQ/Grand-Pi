"""The race on screen keeps to real time and moves evenly, and the quick versions of the busiest
sums (the race step and the drawing run on a Pi Zero) give exactly what the plain ones do."""
import copy
import os
import random

import pytest

from formulazero.sim.entities import default_entries
from formulazero.sim.race import Race
from formulazero.sim.track import load_track


@pytest.fixture(scope="module")
def race():
    r = Race(load_track("park"), default_entries(), laps=3, seed=5, grid="pace")
    r.run(until=30)
    return r


def test_quick_sums_match_the_plain_ones(race):
    rnd, tr, foot = random.Random(1), race.track, race.foot
    for _ in range(300):
        s, dev = rnd.uniform(-50, 2 * tr.length), rnd.uniform(-1.2, 1.2)
        s2 = foot.station(s)
        ln = race.line_at(s2)
        plain = ln + foot.drawn_lateral(s2, ln + dev) - foot.drawn_lateral(s2, ln)
        assert foot.place(s, dev) == (s2, plain)
    for c in race.cars:
        phys = c.entry.team.physics()
        down, traction, drag, power = race._accel[c.number]
        for v in (0.0, 12.0, 47.0, 88.0):
            u = max(v, 1.0)
            quick = min(power / (850.0 * u), traction * (850.0 * 9.81 * tr.gravity + down * u * u) / 850.0) - drag * u * u / 850.0
            assert quick == phys.accel(v, 850.0, tr.grip, tr.gravity, tr.air)


def test_a_copy_of_the_race_is_complete_and_separate(race):
    back = race.snapshot()
    before = [(c.s, c.v, c.lateral, c.tyre) for c in back.cars]
    a = copy.deepcopy(back)
    race.run(until=race.t + 20)
    assert before == [(c.s, c.v, c.lateral, c.tyre) for c in back.cars]
    assert all(x is not y and x.rng is not y.rng for x, y in zip(back.cars, race.cars))
    assert all(c.ahead is None or c.ahead[0] in back.cars and any(c.ahead[0] is o for o in back.cars) for c in back.cars)
    for r in (back, a):
        r.run(until=race.t - 1e-9)
        assert [(c.s, c.v, c.lateral) for c in r.cars] == [(c.s, c.v, c.lateral) for c in race.cars]


@pytest.fixture(scope="module")
def display():
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame = pytest.importorskip("pygame")
    from pygame._sdl2 import video
    from formulazero.render import app
    pygame.display.init()
    pygame.font.init()
    renderer = video.Renderer(video.Window("test", size=(480, 270), hidden=True))
    d = app.Display("park", 5, 5, 1.0, "pace")
    d.prepare(renderer, 1.0)
    d.phase_t = 99.0
    yield d
    pygame.quit()


def test_race_keeps_to_the_clock(display):
    d, real = display, 0.0
    t0 = d.race.t
    for i in range(600):                     # 30 fps, with a freeze now and then
        dt = 0.6 if i in (100, 250) else 0.033 + 0.001 * (i % 3 == 0)
        real += dt
        d.advance(dt)
        assert d.race.t - t0 <= real + d.race.dt + 1e-6      # never ahead of the clock
    assert abs((d.race.t - t0) - real) < 0.05


def test_cars_move_evenly_between_sim_steps(display):
    d = display
    c = d.race.order()[0]
    at, moves = d._road_s(c), []
    for _ in range(60):
        d.advance(1 / 30)
        now = d._road_s(c)
        moves.append((now - at) * 30 / max(c.v, 1.0))
        at = now
    assert max(abs(b - a) for a, b in zip(moves, moves[1:])) < 0.15     # whole steps: 0.6 one frame, 1.2 the next


def test_tower_drawn_in_parts_is_the_same_picture(display):
    import pygame
    from formulazero.render.canvas import Canvas
    d = display
    x, y, w, h = d.hud.tower_rect()
    whole, parts = pygame.Surface((w, h)), pygame.Surface((w, h))
    d.hud.tower(Canvas(whole, 1.0, x, y))
    n = sum(1 for _ in d.hud.tower_parts(Canvas(parts, 1.0, x, y)))
    assert n >= 4 and pygame.image.tobytes(whole, "RGB") == pygame.image.tobytes(parts, "RGB")


def test_kept_pictures_and_results_stay_small(display, monkeypatch, tmp_path):
    """Hours of racing mustn't fill the Pi's memory: what's kept to save work has a limit."""
    import pygame
    from formulazero import cache
    from formulazero.render import canvas
    c = canvas.Canvas(pygame.Surface((400, 80)), 4.0)
    for i in range(3000):
        c.text("mono", f"+{i / 7:.3f}", (200, 200, 220), (5, 0))
        c.text("small", f"LAP {i}", (200, 200, 220), (5, 0))
    kept = sum(s.get_width() * s.get_height() * 4 for s in canvas._glyphs.values())
    assert kept == canvas._glyph_bytes <= canvas.KEEP_BYTES
    monkeypatch.setattr(cache, "ROOT", tmp_path)
    monkeypatch.setattr(cache, "_mem", {})
    for i in range(cache.KEEP * 2):
        assert cache.cached("test", i, lambda: i * 10) == i * 10
        assert cache.cached("test", 0, lambda: None) == 0        # in use all along: stays
    assert len(cache._mem) == cache.KEEP


def test_numbers_from_digits_look_the_same(display):
    import pygame
    from formulazero.render import canvas
    for k in (1.0, 2.0, 2.667, 4.0):
        for style in ("mono", "monob"):
            f, mid, _ = canvas.font(style, k)
            whole, built = (pygame.Surface((300, 60)) for _ in range(2))
            whole.blit(f.render("+1:23.456 -07.89", True, (200, 200, 220)), (0, round(30 - mid)))
            canvas.Canvas(built, k).text(style, "+1:23.456 -07.89", (200, 200, 220), (0, 0), mid=30 / k)
            assert pygame.image.tobytes(whole, "RGB") == pygame.image.tobytes(built, "RGB")


def test_the_last_cars_home_leave_the_picture_too(display):
    """The race clock stops as the last car takes the flag; the last few must still roll away and
    go, not stand past the line under the results (Nige, Fulmine)."""
    from formulazero.render.app import FIN_SHOW_S
    d = display
    d.new_race(5)
    d.phase_t = 1e3
    d.race.run()
    d.advance(1 / 30)
    assert d._shown(d.race)
    at = [d._road_s(c) for c in d._shown(d.race)]
    d.advance(1 / 30)
    assert all(b > a for a, b in zip(at, [d._road_s(c) for c in d._shown(d.race)]))
    for _ in range(int(FIN_SHOW_S * 30) + 2):
        d.advance(1 / 30)
    assert not d._shown(d.race)
