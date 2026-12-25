import itertools
import unittest

import pygame

from formulazero.render import canvas, skyicon
from formulazero.render.canvas import Canvas
from formulazero.render.hud import Hud
from formulazero.render.venue import TRACK_W, W, H
from formulazero.sim.entities import default_entries
from formulazero.sim.race import Race
from formulazero.sim.track import load_track


class Boxes(Canvas):
    """Notes the box of every heading drawn above the first row."""

    def __init__(self, *a):
        super().__init__(*a)
        self.boxes = []

    def text(self, font, s, colour, pos, right=False, mid=None):
        w = super().text(font, s, colour, pos, right=right, mid=mid)
        if mid is not None and mid < 24:
            half = 5.0 if font == "big" else 2.8          # half the height of its capitals
            x = pos[0] - w if right else pos[0]
            self.boxes.append((s, x, mid - half, x + w, mid + half))
        return w

    def rect(self, colour, r, width=0, radius=0):
        super().rect(colour, r, width, radius)
        if r[1] + r[3] < 24 and r[2] > 3:
            self.boxes.append(("box", r[0], r[1], r[0] + r[2], r[1] + r[3]))


class TowerHeaderTests(unittest.TestCase):
    def setUp(self):
        pygame.font.init()
        canvas.reset()          # an earlier test may have quit pygame, and its fonts with it

    def test_headings_never_touch(self):
        for venue in ("airfield", "moon"):                # the Moon has its own words for the Safety Car
            race = Race(load_track(venue), default_entries(), laps=88, seed=1, grid="pace", weather=False)
            hud = Hud(race, 10, 10)
            race.leader_lap = lambda: 88
            self.assertEqual(race.outlook is None, venue == "moon")
            for sky, mode, chequered, pit in itertools.product(
                    ("dry", "rain", "wet", "drying"), ("GREEN", "VSC", "VSC ENDING", "SC", "SC IN"),
                    (False, True), (False, True)):
                race._sky, race.control.mode, race.chequered = sky, mode, chequered
                race.order()[0].pit_until = 1.0 if pit else None
                c = Boxes(pygame.Surface(((W - TRACK_W) * 4, H * 4)), 4.0, TRACK_W, 0)
                hud.tower(c)
                race.order()[0].pit_until = None
                if venue != "moon":
                    c.boxes.append(("forecast", TRACK_W + 81, 13, TRACK_W + 81 + skyicon.SIZE[0], 13 + skyicon.SIZE[1]))
                for a, b in itertools.combinations(c.boxes, 2):
                    if "box" in (a[0], b[0]):             # a label sits inside its own box
                        t, r = (a, b) if b[0] == "box" else (b, a)
                        if t[1] >= r[1] and t[3] <= r[3] and t[2] >= r[2] and t[4] <= r[4]:
                            continue
                    self.assertFalse(a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4],
                                     (venue, sky, mode, chequered, pit, a, b))
                    self.assertLessEqual(max(a[3], b[3]), W)

    def test_symbols_stay_in_their_box(self):
        for outlook in ("clear", "chance", "close", "rain"):
            for night in (False, True):
                surf = pygame.Surface((19 * 8, 16 * 8), pygame.SRCALPHA)
                skyicon.draw(Canvas(surf, 8.0), outlook, 3, 3, (0, 0, 0, 0), night)
                box = surf.get_bounding_rect()
                self.assertTrue(box.w > 40 and pygame.Rect(3 * 8, 3 * 8, 13 * 8 + 1, 10 * 8 + 1).contains(box), (outlook, night, box))

    def test_tyre_letter_clears_its_neighbours(self):
        """The W for wets, against the sector blocks and the widest things in the gap column."""
        race = Race(load_track("airfield"), default_entries(), laps=20, seed=1, grid="pace", weather=False)
        for car in race.cars:
            car.compound = "wet"
        hud = Hud(race)
        for race.t in (30.0, 90.0):                       # LEADER, INTERVAL
            seen = {}

            class Row(Canvas):
                def text(self, font, s, colour, pos, right=False, mid=None):
                    w = super().text(font, s, colour, pos, right=right, mid=mid)
                    if mid == 33.5:
                        seen[s] = (pos[0] - w, pos[0]) if right else (pos[0], pos[0] + w)
                    return w

                def rect(self, colour, r, width=0, radius=0):
                    super().rect(colour, r, width, radius)
                    if r[2] == 3.5 and r[1] < 40:
                        seen["sectors"] = (r[0], r[0] + r[2])

            hud.tower(Row(pygame.Surface(((W - TRACK_W) * 4, H * 4)), 4.0, TRACK_W, 0))
            head = seen["LEADER" if race.t < 60 else "INT"]
            self.assertLess(seen["sectors"][1], seen["W"][0])
            self.assertLess(seen["W"][1] + 0.5, head[0], seen)


    def test_row_items_never_touch(self):
        """Every row at its fullest (damage, stops, arrow, FL, sectors, tyre and its meter, the widest
        gaps and labels), in gap and interval mode, with the widest code in the field: nothing in a
        row overlaps anything else in it."""
        race = Race(load_track("airfield"), default_entries(), laps=20, seed=1, grid="pace", weather=False)
        race.run(until=200.0)
        hud = Hud(race)
        kinds = ("soft", "medium", "hard", "inter", "wet")
        for i, car in enumerate(race.cars):
            car.compound, car.tyre = kinds[i % 5], (i % 3) / 2
            hud.moved[car.number] = (1 if i % 2 else -1, race.t)
        orig = race.tower

        def tower():
            rows = orig()
            for i, r in enumerate(rows):
                r.update(pits=3, damaged=True, fastest=i < 3)
                if i:
                    r["gap"] = r["interval"] = 12.345
                if i in (7, 8):
                    r["laps_down"] = i - 6
                if i == 9:
                    r["pit"] = True
            return rows
        race.tower = tower
        for toggle in (1e9, race.t / 1.5):              # gaps, then intervals
            import formulazero.render.hud as hudmod
            keep, hudmod.TOGGLE_S = hudmod.TOGGLE_S, toggle
            rows = {}

            def note(y, item):
                if y >= 27:
                    rows.setdefault(int((y - 27) // 10), []).append(item)

            class Row(Canvas):
                def text(self, font, s, colour, pos, right=False, mid=None):
                    w = super().text(font, s, colour, pos, right=right, mid=mid)
                    x = pos[0] - w if right else pos[0]
                    if mid is not None:
                        note(mid, (s, x, x + w))
                    return w

                def rect(self, colour, r, width=0, radius=0):
                    super().rect(colour, r, width, radius)
                    if r[2] < 20:                        # (not the row stripes)
                        note(r[1] + r[3] / 2, ("rect", r[0], r[0] + r[2]))

                def circle(self, colour, centre, rad, width=0):
                    super().circle(colour, centre, rad, width)
                    if not width:
                        note(centre[1], ("helmet", centre[0] - rad, centre[0] + rad))

            try:
                hud.tower(Row(pygame.Surface(((W - TRACK_W) * 4, H * 4)), 4.0, TRACK_W, 0))
            finally:
                hudmod.TOGGLE_S = keep
            self.assertGreater(len(rows), 10)
            for k, items in rows.items():
                for a, b in itertools.combinations(items, 2):
                    inside = lambda t, r: r[0] == "rect" and t[1] >= r[1] - 0.01 and t[2] <= r[2] + 0.01
                    if inside(a, b) or inside(b, a):      # FL on its badge, a meter's fill in its slot
                        continue
                    self.assertFalse(a[1] < b[2] and b[1] < a[2], (toggle, k, a, b))


if __name__ == "__main__":
    unittest.main()
