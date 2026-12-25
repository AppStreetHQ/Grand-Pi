"""The weather forecast symbol in the timing tower's header: sun (or a crescent moon at a night race),
sun behind a cloud, dark cloud, rain cloud, and snow (a cloud with falling flakes, at a snowy
venue). Drawn shapes, 13 x 10 world px; common.js has the same for the web pages."""
from __future__ import annotations

import math

SIZE = (13, 10)
SUN, NIGHT = (255, 205, 60), (225, 228, 245)
WHITE_CLOUD, DARK_CLOUD, RAIN_CLOUD = (225, 230, 242), (112, 120, 146), (150, 162, 192)
DROPS = (95, 170, 255)
FLAKES = (246, 250, 255)


def _sun(c, x, y, r, ground, night):
    if night:
        c.circle(NIGHT, (x, y), r * 1.25)
        c.circle(ground, (x + r * 0.75, y - r * 0.45), r * 1.1)      # bites the crescent out
        return
    c.circle(SUN, (x, y), r)
    for i in range(8):
        a = i * math.pi / 4
        c.line(SUN, (x + math.cos(a) * r * 1.4, y + math.sin(a) * r * 1.4),
               (x + math.cos(a) * r * 1.85, y + math.sin(a) * r * 1.85), 1.3)


def _cloud(c, x, y, colour, edge=None):
    """A cloud 11 wide and 6.6 high, top-left at (x, y); edge = a rim that sets it off the sun."""
    for col, g in ((edge, 0.7), (colour, 0.0)):
        if col is None:
            continue
        c.circle(col, (x + 2.3, y + 4.3), 2.3 + g)
        c.circle(col, (x + 5.2, y + 2.9), 2.9 + g)
        c.circle(col, (x + 8.6, y + 4.2), 2.4 + g)
        c.rect(col, (x + 2.3, y + 3.6 - g, 6.3, 3.0 + 2 * g))


def draw(c, outlook: str, x: float, y: float, ground, night: bool = False):
    """The symbol for an outlook (weather.Forecast) with its top-left at (x, y)."""
    if outlook == "clear":
        _sun(c, x + 6.5, y + 5, 2.6, ground, night)
    elif outlook == "chance":
        _sun(c, x + 8.7, y + 3.7, 2.0, ground, night)
        _cloud(c, x, y + 3.2, WHITE_CLOUD, edge=ground)
    elif outlook == "snow":
        _cloud(c, x + 1, y - 0.6, (186, 194, 214))
        for fx, fy in ((3.4, 8.2), (6.6, 9.0), (9.8, 8.2)):      # three flakes: a six-pointed star each
            for a in (0.0, math.pi / 3, 2 * math.pi / 3):
                dx, dy = math.cos(a) * 1.15, math.sin(a) * 1.15
                c.line(FLAKES, (x + fx - dx, y + fy - dy), (x + fx + dx, y + fy + dy), 0.9)
    elif outlook == "close":
        _cloud(c, x + 1, y + 1.7, DARK_CLOUD)
    else:
        _cloud(c, x + 1, y, RAIN_CLOUD)
        for k in range(3):
            c.line(DROPS, (x + 4.2 + k * 2.9, y + 7.4), (x + 3.2 + k * 2.9, y + 9.8), 1.8)
