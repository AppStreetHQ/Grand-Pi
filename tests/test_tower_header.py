import itertools
import unittest

import pygame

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
    def test_headings_never_touch(self):
        pygame.font.init()
        for venue in ("airfield", "moon"):                # the Moon has its own words for the Safety Car
            race = Race(load_track(venue), default_entries(), laps=88, seed=1, grid="pace", weather=False)
            hud = Hud(race, 10, 10)
            race.leader_lap = lambda: 88
            for sky, mode, chequered, pit in itertools.product(
                    ("dry", "rain", "wet", "drying"), ("GREEN", "VSC", "VSC ENDING", "SC", "SC IN"),
                    (False, True), (False, True)):
                race._sky, race.control.mode, race.chequered = sky, mode, chequered
                race.order()[0].pit_until = 1.0 if pit else None
                c = Boxes(pygame.Surface(((W - TRACK_W) * 4, H * 4)), 4.0, TRACK_W, 0)
                hud.tower(c)
                race.order()[0].pit_until = None
                for a, b in itertools.combinations(c.boxes, 2):
                    if "box" in (a[0], b[0]):             # a label sits inside its own box
                        t, r = (a, b) if b[0] == "box" else (b, a)
                        if t[1] >= r[1] and t[3] <= r[3] and t[2] >= r[2] and t[4] <= r[4]:
                            continue
                    self.assertFalse(a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4],
                                     (venue, sky, mode, chequered, pit, a, b))
                    self.assertLessEqual(max(a[3], b[3]), W)


if __name__ == "__main__":
    unittest.main()
