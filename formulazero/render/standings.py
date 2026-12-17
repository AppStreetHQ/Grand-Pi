"""Championship standings screen: Drivers' table on the left, Constructors' on the right,
drawn over the whole 480x270 HUD after a round's results (and as the final table at season end)."""
from __future__ import annotations

from ..sim.championship import Championship
from .hud import DIMC, GREEN, PANEL, RED, STRIPE, WHITE, YELLOW
from .sprites import hex_rgb
from .venue import W, H

ROW = 10
GOLD = (255, 200, 60)


def _surname(name: str) -> str:
    return name.split(" ", 1)[-1].upper()


def _arrow(c, x, y, moved):
    if moved > 0:
        c.polygon(GREEN, [(x, y + 7), (x + 4, y + 7), (x + 2, y + 3.5)])
    elif moved < 0:
        c.polygon(RED, [(x, y + 3.5), (x + 4, y + 3.5), (x + 2, y + 7)])


def draw(c, champ: Championship, accent, next_name: str | None = None):
    """Draw on a hi-res Canvas covering the whole screen (world units)."""
    c.fill((*PANEL, 255))
    final = champ.complete
    last = champ.rounds[-1] if champ.rounds else None
    title = f"{champ.season.name.upper()}  {'FINAL STANDINGS' if final else 'CHAMPIONSHIP'}"
    c.rect(accent, (0, 0, W, 1))
    c.text("code", title, WHITE, (8, 5))
    sub = f"AFTER ROUND {champ.done}/{champ.total}" + (f"  {last['name'].upper()}" if last else "")
    c.text("small", sub, DIMC, (W - 8, 5), right=True)

    drivers, teams = champ.drivers(), champ.constructors()
    # ---- drivers (two blocks of 11 side by side would be wider than needed; one column fits)
    x0, y0 = 6, 22
    c.text("bold", "DRIVERS", accent, (x0, y0))
    y0 += 11
    for i, s in enumerate(drivers):
        y = y0 + i * ROW
        if i % 2:
            c.rect(STRIPE, (x0, y, 236, ROW))
        champ_col = GOLD if (final and i == 0) else WHITE
        c.text("monob", f"{s.pos}", champ_col, (x0 + 14, y + 1), right=True)
        _arrow(c, x0 + 17, y, s.moved)
        c.rect(hex_rgb(s.colour), (x0 + 24, y + 3, 1.5, 6))
        c.text("code", s.code, champ_col, (x0 + 29, y + 1))
        c.text("small", _surname(s.name)[:12], DIMC, (x0 + 56, y + 1))
        if s.gained:
            c.text("mono", f"+{s.gained}", GREEN, (x0 + 206, y + 1), right=True)
        c.text("monob", f"{s.points}", YELLOW, (x0 + 233, y + 1), right=True)

    # ---- constructors
    x1, y1 = 252, 22
    c.text("bold", "CONSTRUCTORS", accent, (x1, y1))
    y1 += 11
    for i, s in enumerate(teams):
        y = y1 + i * ROW
        if i % 2:
            c.rect(STRIPE, (x1, y, 222, ROW))
        champ_col = GOLD if (final and i == 0) else WHITE
        c.text("monob", f"{s.pos}", champ_col, (x1 + 14, y + 1), right=True)
        _arrow(c, x1 + 17, y, s.moved)
        c.rect(hex_rgb(s.colour), (x1 + 24, y + 3, 1.5, 6))
        c.text("code", s.name.upper()[:20], champ_col, (x1 + 29, y + 1))
        if s.gained:
            c.text("mono", f"+{s.gained}", GREEN, (x1 + 194, y + 1), right=True)
        c.text("monob", f"{s.points}", YELLOW, (x1 + 219, y + 1), right=True)

    # ---- footer: what's next, or the champions
    yb = y1 + len(teams) * ROW + 14
    if final and drivers and drivers[0].points:
        d, t = drivers[0], teams[0]
        c.text("bold", "WORLD CHAMPIONS", GOLD, (x1, yb))
        c.rect(hex_rgb(d.colour), (x1, yb + 14, 1.5, 6))
        c.text("code", d.name.upper(), WHITE, (x1 + 5, yb + 12))
        c.rect(hex_rgb(t.colour), (x1, yb + 26, 1.5, 6))
        c.text("code", t.name.upper(), WHITE, (x1 + 5, yb + 24))
    elif next_name:
        c.text("small", f"NEXT  ROUND {champ.done + 1}/{champ.total}", DIMC, (x1, yb))
        c.text("code", next_name.upper(), WHITE, (x1, yb + 12))
    # the calendar as a row of dots: raced (filled) and to come
    yc = H - 12
    for k, tid in enumerate(champ.season.calendar):
        cx = x1 + 4 + k * 12
        if k < champ.done:
            c.rect(accent, (cx - 3, yc, 7, 7), radius=1)
        else:
            c.rect(DIMC, (cx - 3, yc, 7, 7), 1, radius=1)
