"""Scenery for a snowy night circuit (style "snow"), the Christmas one-off: deep snow lit blue by
the moon, snow-capped pines, a toy workshop with glowing windows and a smoking chimney, a big
Christmas tree hung with lights, a reindeer paddock (one with a red nose), piles of presents,
elves, snowmen and a grandstand of fans in bobble hats. Original art, inspired by feel only.

Hints in track.json render.scenery (all in 480x270 map px):

``workshop_px``  [x0, y0, x1, y1] the toy workshop (with presents and elves round its door)
``tree_px``      [x, y, h] the big Christmas tree (base centre, height)
``paddock_px``   [x0, y0, x1, y1] the reindeer paddock (fenced)
``snowmen_px``   [[x, y], ...]
``presents_px``  [[x, y], ...] piles of wrapped presents
``lake_px``      [x0, y0, x1, y1] a frozen pond with skaters
``trees_px``     [[x, y, h], ...] smaller decorated Christmas trees
``aurora``       true: the Northern Lights shimmer along the top of the map
``forest``       {"spacing": px, "verge": px} snowy pines fill the free ground
"""
from __future__ import annotations

import math

import pygame

SNOW = (222, 230, 242)
SNOW_D = (204, 214, 230)
SNOW_L = (238, 244, 252)
NIGHT = (20, 28, 70)           # blended over everything at the end, lights excepted
WARM = (255, 214, 120)
FANS = [(200, 40, 48), (246, 246, 246), (40, 150, 70), (60, 100, 210), (240, 200, 60), (200, 40, 48),
        (130, 60, 160), (246, 246, 246)]


def _shade(c, d):
    return tuple(max(0, min(255, v + d)) for v in c)


def draw(bk) -> None:
    from .venue import TRACK_W, H, circuit_colours
    rnd, s, scn = bk.rnd, bk.surf, bk.scn
    hw = bk.half

    # ------------------------------------------------------------------ deep snow, gentle drifts
    s.fill(SNOW)
    for _ in range(90):                                    # drifts: soft blue-grey shadows
        x, y = rnd.uniform(0, TRACK_W), rnd.uniform(0, H)
        rx, ry = rnd.uniform(8, 26), rnd.uniform(3, 7)
        pygame.draw.ellipse(s, SNOW_D, (x - rx, y - ry, rx * 2, ry * 2))
        pygame.draw.ellipse(s, SNOW, (x - rx + 2, y - ry - 1, rx * 2 - 3, ry * 2 - 1))
    for _ in range(900):                                   # sparkle
        bk.px(rnd.uniform(0, TRACK_W), rnd.uniform(0, H), SNOW_L if rnd.random() < 0.8 else (255, 255, 255))
    bk.circuit(**circuit_colours(bk.track))
    bk.snap = s.copy()                                     # open ground, for fans()

    keep = []
    gs = scn.get("grandstand_px")
    if gs:
        keep.append((gs[0] - 4, gs[2] - 14, gs[1] + 4, gs[2] + 3))
    sprites = []
    ws = scn.get("workshop_px")
    if ws:
        sprites.append((ws[3], "workshop", tuple(ws)))
        keep.append((ws[0] - 4, ws[1] - 14, ws[2] + 4, ws[3] + 10))
    tree = scn.get("tree_px")
    if tree:
        sprites.append((tree[1], "xmas", tuple(tree)))
        keep.append((tree[0] - tree[2] * 0.4 - 3, tree[1] - tree[2] - 4, tree[0] + tree[2] * 0.4 + 3, tree[1] + 3))
    pd = scn.get("paddock_px")
    if pd:
        sprites.append((pd[1], "paddock", tuple(pd)))
        keep.append((pd[0] - 3, pd[1] - 6, pd[2] + 3, pd[3] + 3))
    lk = scn.get("lake_px")
    if lk:
        _lake(bk, *lk)
        keep.append((lk[0] - 3, lk[1] - 3, lk[2] + 3, lk[3] + 3))
    for x, y, h in scn.get("trees_px", []):
        sprites.append((y, "xmas", (x, y, h)))
        keep.append((x - h * 0.4 - 3, y - h - 4, x + h * 0.4 + 3, y + 3))
    for x, y in scn.get("snowmen_px", []):
        sprites.append((y, "snowman", (x, y)))
        keep.append((x - 4, y - 10, x + 4, y + 2))
    for x, y in scn.get("presents_px", []):
        sprites.append((y, "presents", (x, y)))
        keep.append((x - 7, y - 7, x + 7, y + 2))

    # snow-capped pines fill the free ground
    fo = scn.get("forest", {})
    spacing, verge = fo.get("spacing", 7), fo.get("verge", 7)
    for gy in range(6, H + 8, spacing):
        for gx in range(2, TRACK_W, spacing):
            x, y = gx + rnd.uniform(-2.5, 2.5), gy + rnd.uniform(-2.5, 2.5)
            if rnd.random() < 0.18 or bk.near(x, y, hw + verge) or bk.near(x, y - 6, hw + verge - 2):
                continue
            if x < 92 and y < 26:                         # under the title banner
                continue
            if any(a - 3 <= x <= c + 3 and b - 2 <= y <= d + 12 for a, b, c, d in keep):
                continue
            sprites.append((y, "pine", (int(x), int(y), rnd.randint(8, 13))))

    sprites.sort(key=lambda t: t[0])
    for _, kind, a in sprites:
        {"workshop": _workshop, "xmas": _xmas_tree, "paddock": _paddock, "snowman": _snowman,
         "presents": _presents, "pine": _pine}[kind](bk, *a)

    bk.fans(colours=FANS, keep=keep, infield_thin=0.5)
    if gs:
        bk.grandstand(roof=(236, 240, 248))               # a snowy roof
    _night(bk, TRACK_W, H, ws, [tree] + scn.get("trees_px", []) if tree else scn.get("trees_px", []),
           scn.get("aurora"))
    bk.posts(300, (255, 230, 160), (80, 84, 100))
    bk.start_finish()


def _night(bk, W, H, ws, trees, aurora=False):
    """Moonlit night over the lot, then warm light where the windows and tree lights shine."""
    s = bk.surf
    dusk = pygame.Surface((W, H), pygame.SRCALPHA)
    dusk.fill(NIGHT + (118,))
    s.blit(dusk, (0, 0))
    glow = pygame.Surface((W, H))
    pool = pygame.Surface((W, H))
    spots = []
    if ws:
        x0, y0, x1, y1 = ws
        spots += [((x0 + x1) // 2, y1 + 2, 26), (x0 + 6, y1 - 4, 14), (x1 - 6, y1 - 4, 14)]
    for tree in trees:
        spots.append((tree[0], tree[1] - tree[2] // 2, tree[2]))
    for x, y, r in spots:
        for rr in range(r, 0, -3):
            pool.fill((0, 0, 0))
            pygame.draw.circle(pool, (6, 5, 2), (x, y), rr)
            glow.blit(pool, (0, 0), special_flags=pygame.BLEND_ADD)
    s.blit(glow, (0, 0), special_flags=pygame.BLEND_ADD)
    # windows and tree lights redrawn bright on top of the night
    if ws:
        _workshop_lights(bk, *ws)
    for tree in trees:
        _xmas_lights(bk, *tree)
    if aurora:                       # the Northern Lights: soft green and violet curtains up top
        sky = pygame.Surface((W, H))
        for x in range(W):
            y0 = 10 + 6 * math.sin(x * 0.045) + 3 * math.sin(x * 0.13 + 1.0)
            for y in range(0, int(y0) + 14):
                f = max(0.0, 1 - abs(y - y0) / 14) * (0.6 + 0.4 * math.sin(x * 0.21) ** 2)
                g = (int(10 * f), int(60 * f), int(34 * f)) if y > y0 - 4 else (int(34 * f), int(14 * f), int(46 * f))
                sky.set_at((x, y), g)
        s.blit(sky, (0, 0), special_flags=pygame.BLEND_ADD)


# ---------------------------------------------------------------------- sprites
def _pine(bk, x, y, h):
    """A snow-laden pine, side-on: dark green tiers with white snow lying on each."""
    s = bk.surf
    pygame.draw.ellipse(s, SNOW_D, (x - h * 0.3, y - 1, h * 0.75, 3))       # its blue shadow
    pygame.draw.line(s, (80, 56, 40), (x, y), (x, y - 2))
    top = y - h
    tiers = max(2, h // 4)
    for row in range(y - 2, top - 1, -1):
        t = (row - top) / max(1, (y - 2 - top))
        tier_t = (t * tiers) % 1.0
        half = (0.3 + 0.7 * t) * (h * 0.34) * (0.55 + 0.45 * tier_t)
        x0, x1 = int(round(x - half)), int(round(x + half))
        for xx in range(x0, x1 + 1):
            c = (30, 74, 52) if xx <= x else (22, 58, 42)
            if tier_t < 0.28:                              # snow on the top of each tier
                c = SNOW_L if xx <= x else SNOW_D
            bk.px(xx, row, c)
    bk.px(x, top, SNOW_L)


def _xmas_tree(bk, x, y, h):
    """The big Christmas tree: a tall tiered fir on a tub, baubles, and a gold star on top
    (its lights are drawn after the night falls, see _xmas_lights)."""
    s = bk.surf
    pygame.draw.ellipse(s, SNOW_D, (x - h * 0.45, y - 2, h * 0.9, 5))
    pygame.draw.rect(s, (150, 40, 40), (x - 3, y - 4, 7, 4))                # tub
    pygame.draw.line(s, (220, 190, 80), (x - 3, y - 3), (x + 3, y - 3))
    top = y - h
    tiers = 5
    for row in range(y - 4, top + 2, -1):
        t = (row - top) / max(1, (y - 4 - top))
        tier_t = (t * tiers) % 1.0
        half = (0.15 + 0.85 * t) * h * 0.36 * (0.6 + 0.4 * tier_t)
        for xx in range(int(round(x - half)), int(round(x + half)) + 1):
            c = (34, 96, 56) if xx <= x else (26, 76, 46)
            if tier_t < 0.18:
                c = SNOW_L
            bk.px(xx, row, c)
    for k in range(18):                                     # baubles
        t = (k * 0.618) % 1.0
        row = top + 4 + t * (h - 9)
        half = (0.15 + 0.85 * (row - top) / h) * h * 0.3
        bx = x + ((k * 0.37) % 1.0 * 2 - 1) * half
        bk.px(bx, row, [(220, 40, 50), (240, 200, 60), (60, 120, 230), (230, 230, 240)][k % 4])


def _xmas_lights(bk, x, y, h):
    top = y - h
    for k in range(26):                                     # strings of warm lights
        t = (k * 0.381 + 0.1) % 1.0
        row = top + 5 + t * (h - 10)
        half = (0.15 + 0.85 * (row - top) / h) * h * 0.32
        bx = x + ((k * 0.53) % 1.0 * 2 - 1) * half
        bk.px(bx, row, [(255, 236, 150), (255, 120, 120), (150, 220, 255)][k % 3])
    for dx, dy in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1), (-2, -1), (2, -1), (0, -2)):   # the star
        bk.px(x + dx, top + dy, (255, 226, 90) if (dx, dy) != (0, 0) else (255, 255, 230))


def _workshop(bk, x0, y0, x1, y1):
    """The toy workshop, side-on: a long log-built hall under a steep red roof heavy with snow,
    a chimney, a big arched door with a wreath, a row of windows (lit later) and a sign board."""
    s = bk.surf
    w = x1 - x0
    wall_top = y1 - 14
    pygame.draw.ellipse(s, SNOW_D, (x0 - 4, y1 - 2, w + 8, 6))
    pygame.draw.rect(s, (120, 74, 44), (x0, wall_top, w, y1 - wall_top))   # log walls
    for yy in range(wall_top + 1, y1, 2):
        pygame.draw.line(s, (100, 60, 36), (x0, yy), (x1 - 1, yy))
    roof = [(x0 - 3, wall_top), (x0 + 6, y0), (x1 - 6, y0), (x1 + 2, wall_top)]
    pygame.draw.polygon(s, (170, 40, 44), roof)                             # red roof
    for yy in range(y0, wall_top):                                          # snow on top of it
        f = (yy - y0) / max(1, wall_top - y0)
        a, b = x0 + 6 - 9 * f, x1 - 6 + 8 * f
        if f < 0.22 or (int(f * 9) % 3 == 0 and f < 0.6):
            pygame.draw.line(s, SNOW_L if f < 0.3 else SNOW, (a, yy), (b, yy))
    pygame.draw.line(s, SNOW_L, (x0 - 3, wall_top), (x1 + 2, wall_top))
    cx = x1 - 14                                                            # chimney + smoke
    pygame.draw.rect(s, (130, 60, 50), (cx, y0 - 6, 4, 8))
    pygame.draw.line(s, SNOW_L, (cx - 1, y0 - 6), (cx + 4, y0 - 6))
    for k, (dx, dy, r) in enumerate(((1, -9, 2), (3, -12, 2), (5, -15, 3), (8, -18, 3))):
        pygame.draw.circle(s, (176, 180, 196) if k % 2 else (196, 200, 214), (cx + dx, y0 + dy), r)
    mx = (x0 + x1) // 2                                                     # the big door
    pygame.draw.rect(s, (80, 44, 26), (mx - 4, y1 - 9, 9, 9))
    pygame.draw.circle(s, (80, 44, 26), (mx, y1 - 9), 4)
    pygame.draw.circle(s, (40, 120, 60), (mx, y1 - 11), 2)                  # wreath
    bk.px(mx, y1 - 9, (220, 40, 50))
    pygame.draw.rect(s, (236, 226, 200), (mx - 10, wall_top - 5, 21, 4))    # sign board
    for i in range(-8, 9, 2):
        bk.px(mx + i, wall_top - 3, (170, 40, 44) if i % 4 else (40, 120, 60))


def _workshop_lights(bk, x0, y0, x1, y1):
    s = bk.surf
    wall_top = y1 - 14
    mx = (x0 + x1) // 2
    for wx in list(range(x0 + 4, mx - 8, 8)) + list(range(mx + 8, x1 - 5, 8)):
        pygame.draw.rect(s, (255, 214, 120), (wx, wall_top + 4, 4, 4))
        bk.px(wx + 1, wall_top + 5, (255, 244, 200))
        pygame.draw.line(s, SNOW_L, (wx - 1, wall_top + 8), (wx + 4, wall_top + 8))   # snowy sill
    for i in range(x0 - 2, x1 + 2, 3):                                     # fairy lights on the eaves
        bk.px(i, wall_top + 1, [(255, 90, 90), (255, 230, 120), (120, 220, 255), (120, 255, 150)][(i // 3) % 4])
    pygame.draw.rect(s, (255, 200, 110), (mx - 2, y1 - 7, 5, 7))           # the door ajar, warm inside


def _paddock(bk, x0, y0, x1, y1):
    """A fenced reindeer paddock: trampled snow, a hay rack, reindeer grazing, one with a red nose."""
    s = bk.surf
    rnd = bk.rnd
    pygame.draw.rect(s, SNOW_D, (x0, y0, x1 - x0, y1 - y0))
    for _ in range(40):
        bk.px(rnd.uniform(x0 + 1, x1 - 1), rnd.uniform(y0 + 1, y1 - 1), (190, 196, 210))
    for yy in (y0, y1):                                                     # fence rails
        pygame.draw.line(s, (120, 84, 54), (x0, yy), (x1, yy))
    for xx in (x0, x1):
        pygame.draw.line(s, (120, 84, 54), (xx, y0), (xx, y1))
    for xx in range(x0, x1 + 1, 5):
        bk.px(xx, y0 - 1, (96, 64, 40)); bk.px(xx, y1 - 1, (96, 64, 40))
    hx = x0 + 6                                                             # hay rack
    pygame.draw.rect(s, (200, 170, 80), (hx, y0 + 4, 6, 4))
    pygame.draw.line(s, (120, 84, 54), (hx, y0 + 8), (hx + 5, y0 + 8))
    spots = [(x0 + 18, y0 + 10, 1), (x0 + 30, y0 + 16, -1), (x0 + 22, y1 - 6, 1), (x1 - 12, y0 + 12, -1),
             (x1 - 20, y1 - 8, 1), (x0 + 40, y1 - 14, -1)]
    for k, (rx, ry, face) in enumerate(spots):
        if x0 + 4 < rx < x1 - 4 and y0 + 4 < ry < y1 - 2:
            _reindeer(bk, rx, ry, face, red_nose=(k == 0))


def _reindeer(bk, x, y, face, red_nose=False):
    s = bk.surf
    body, dark = (140, 96, 60), (104, 70, 44)
    pygame.draw.ellipse(s, (170, 176, 192), (x - 4, y - 1, 9, 3))          # shadow
    pygame.draw.rect(s, body, (x - 3, y - 5, 7, 3))                         # body
    bk.px(x - 3 * face, y - 5, (236, 226, 210))                             # white tail
    for lx in (-2, 2):                                                      # legs
        pygame.draw.line(s, dark, (x + lx, y - 2), (x + lx, y))
    hx = x + 4 * face
    pygame.draw.line(s, body, (hx, y - 5), (hx, y - 7))                     # neck
    bk.px(hx + face, y - 7, body); bk.px(hx + 2 * face, y - 7, dark)        # head
    bk.px(hx + 3 * face, y - 7, (230, 40, 40) if red_nose else dark)        # nose
    for ax in (0, -1):                                                      # antlers
        bk.px(hx + ax * face, y - 8, (200, 170, 120)); bk.px(hx + ax * face, y - 9, (200, 170, 120))
    bk.px(hx + face, y - 10, (200, 170, 120)); bk.px(hx - 2 * face, y - 9, (200, 170, 120))


def _lake(bk, x0, y0, x1, y1):
    """A frozen pond: pale blue ice with a snowy rim, scratched figure-of-eight trails and
    skaters in bright scarves."""
    s = bk.surf
    rnd = bk.rnd
    r = pygame.Rect(x0, y0, x1 - x0, y1 - y0)
    pygame.draw.ellipse(s, SNOW_L, r.inflate(4, 4))
    pygame.draw.ellipse(s, (170, 200, 226), r)
    pygame.draw.ellipse(s, (190, 216, 236), r.inflate(-8, -8))
    cx, cy = r.center
    for k in range(60):                                     # skate trails
        t = k / 60 * 2 * math.pi
        bk.px(cx + math.sin(t) * r.w * 0.3, cy + math.sin(2 * t) * r.h * 0.22, (222, 236, 248))
    for k in range(6):                                      # skaters
        t = k / 6 * 2 * math.pi + 0.4
        sx, sy = cx + math.sin(t) * r.w * 0.3, cy + math.sin(2 * t) * r.h * 0.22
        c = [(200, 40, 48), (40, 140, 70), (60, 100, 210), (240, 200, 60), (150, 70, 170), (230, 120, 40)][k]
        bk.px(sx, sy - 1, (240, 200, 170)); bk.px(sx, sy, c); bk.px(sx, sy + 1, (40, 40, 60))
        bk.px(sx + 1, sy, _shade(c, -40))


def _snowman(bk, x, y):
    s = bk.surf
    pygame.draw.ellipse(s, SNOW_D, (x - 4, y - 1, 9, 3))
    pygame.draw.circle(s, (250, 252, 255), (x, y - 3), 3)
    pygame.draw.circle(s, (250, 252, 255), (x, y - 7), 2)
    bk.px(x + 1, y - 7, (240, 130, 40))                                     # carrot nose
    bk.px(x - 1, y - 8, (20, 20, 24))
    pygame.draw.line(s, (200, 40, 48), (x - 2, y - 5), (x + 2, y - 5))      # scarf
    pygame.draw.line(s, (20, 20, 24), (x - 2, y - 9), (x + 2, y - 9))       # hat
    pygame.draw.line(s, (20, 20, 24), (x - 1, y - 10), (x + 1, y - 10))
    bk.px(x - 3, y - 5, (110, 80, 50)); bk.px(x + 3, y - 5, (110, 80, 50))  # stick arms


def _presents(bk, x, y):
    """A pile of wrapped presents with ribbons, and an elf (green coat, red hat) beside it."""
    s = bk.surf
    boxes = [(-6, -4, 5, 4, (200, 40, 48)), (-1, -5, 6, 5, (40, 140, 70)), (4, -3, 4, 3, (60, 100, 210)),
             (-3, -8, 4, 3, (240, 200, 60)), (1, -9, 3, 4, (150, 70, 170))]
    pygame.draw.ellipse(s, SNOW_D, (x - 8, y - 1, 16, 3))
    for dx, dy, w, h, c in boxes:
        pygame.draw.rect(s, c, (x + dx, y + dy, w, h))
        rib = (250, 230, 140) if c != (240, 200, 60) else (200, 40, 48)
        pygame.draw.line(s, rib, (x + dx + w // 2, y + dy), (x + dx + w // 2, y + dy + h - 1))
        pygame.draw.line(s, rib, (x + dx, y + dy + h // 2), (x + dx + w - 1, y + dy + h // 2))
    ex = x + 9                                                              # the elf
    pygame.draw.line(s, (40, 140, 70), (ex, y - 1), (ex, y - 3))
    bk.px(ex, y - 4, (240, 200, 170))
    bk.px(ex, y - 5, (200, 40, 48)); bk.px(ex + 1, y - 6, (200, 40, 48)); bk.px(ex + 2, y - 6, (250, 250, 250))
