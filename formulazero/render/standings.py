"""Championship standings screen: Drivers' table on the left, Constructors' on the right,
drawn over the whole 480x270 HUD after a round's results (and as the final table at season end)."""
from __future__ import annotations

import pygame

from ..sim.championship import Championship
from .hud import DIMC, GREEN, PANEL, RED, STRIPE, WHITE, YELLOW, Fonts, text
from .sprites import hex_rgb
from .venue import W, H

ROW = 10
GOLD = (255, 200, 60)


def _surname(name: str) -> str:
    return name.split(" ", 1)[-1].upper()


def _arrow(surf, x, y, moved):
    if moved > 0:
        pygame.draw.polygon(surf, GREEN, [(x, y + 6), (x + 4, y + 6), (x + 2, y + 3)])
    elif moved < 0:
        pygame.draw.polygon(surf, RED, [(x, y + 3), (x + 4, y + 3), (x + 2, y + 6)])


def draw(surf: pygame.Surface, f: Fonts, champ: Championship, accent, next_name: str | None = None):
    surf.fill((*PANEL, 255))
    final = champ.complete
    last = champ.rounds[-1] if champ.rounds else None
    title = f"{champ.season.name.upper()}  {'FINAL STANDINGS' if final else 'CHAMPIONSHIP'}"
    pygame.draw.rect(surf, accent, (0, 0, W, 1))
    text(surf, f.bold, title, WHITE, (8, 5))
    sub = f"AFTER ROUND {champ.done}/{champ.total}" + (f"  {last['name'].upper()}" if last else "")
    text(surf, f.small, sub, DIMC, (W - 8, 5), right=True)

    drivers, teams = champ.drivers(), champ.constructors()
    # ---- drivers (two blocks of 11 side by side would be wider than needed; one column fits)
    x0, y0 = 6, 22
    text(surf, f.small, "DRIVERS", accent, (x0, y0))
    y0 += 11
    for i, s in enumerate(drivers):
        y = y0 + i * ROW
        if i % 2:
            pygame.draw.rect(surf, STRIPE, (x0, y, 236, ROW))
        champ_col = GOLD if (final and i == 0) else WHITE
        text(surf, f.small, f"{s.pos:>2}", champ_col, (x0 + 2, y + 1))
        _arrow(surf, x0 + 17, y, s.moved)
        pygame.draw.rect(surf, hex_rgb(s.colour), (x0 + 24, y + 2, 2, 7))
        text(surf, f.bold, s.code, champ_col, (x0 + 29, y + 1))
        text(surf, f.small, _surname(s.name)[:12], DIMC, (x0 + 56, y + 1))
        if s.gained:
            text(surf, f.small, f"+{s.gained}", GREEN, (x0 + 206, y + 1), right=True)
        text(surf, f.bold, f"{s.points}", YELLOW, (x0 + 233, y + 1), right=True)

    # ---- constructors
    x1, y1 = 252, 22
    text(surf, f.small, "CONSTRUCTORS", accent, (x1, y1))
    y1 += 11
    for i, s in enumerate(teams):
        y = y1 + i * ROW
        if i % 2:
            pygame.draw.rect(surf, STRIPE, (x1, y, 222, ROW))
        champ_col = GOLD if (final and i == 0) else WHITE
        text(surf, f.small, f"{s.pos:>2}", champ_col, (x1 + 2, y + 1))
        _arrow(surf, x1 + 17, y, s.moved)
        pygame.draw.rect(surf, hex_rgb(s.colour), (x1 + 24, y + 2, 2, 7))
        text(surf, f.bold, s.name.upper()[:18], champ_col, (x1 + 29, y + 1))
        if s.gained:
            text(surf, f.small, f"+{s.gained}", GREEN, (x1 + 194, y + 1), right=True)
        text(surf, f.bold, f"{s.points}", YELLOW, (x1 + 219, y + 1), right=True)

    # ---- footer: what's next, or the champions
    yb = y1 + len(teams) * ROW + 14
    if final and drivers and drivers[0].points:
        d, t = drivers[0], teams[0]
        text(surf, f.small, "WORLD CHAMPIONS", GOLD, (x1, yb))
        pygame.draw.rect(surf, hex_rgb(d.colour), (x1, yb + 13, 2, 7))
        text(surf, f.bold, d.name.upper(), WHITE, (x1 + 5, yb + 12))
        pygame.draw.rect(surf, hex_rgb(t.colour), (x1, yb + 25, 2, 7))
        text(surf, f.bold, t.name.upper(), WHITE, (x1 + 5, yb + 24))
    elif next_name:
        text(surf, f.small, f"NEXT  ROUND {champ.done + 1}/{champ.total}", DIMC, (x1, yb))
        text(surf, f.bold, next_name.upper(), WHITE, (x1, yb + 12))
    # the calendar as a row of dots: raced (filled) and to come
    yc = H - 12
    for k, tid in enumerate(champ.season.calendar):
        cx = x1 + 4 + k * 12
        if k < champ.done:
            pygame.draw.rect(surf, accent, (cx - 3, yc, 7, 7))
        else:
            pygame.draw.rect(surf, DIMC, (cx - 3, yc, 7, 7), 1)
