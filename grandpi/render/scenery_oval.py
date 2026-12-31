"""Scenery for an American superspeedway at dusk (style "oval"): towering grandstands packed all
the way round the outside of the track, floodlight towers coming on, and an infield of mown grass
with motorhomes, a team transporter, hot dog, beer and milk stands, a big flag on a tall pole and
a winged racing tyre on a plinth as the centrepiece. Original art, inspired by feel only.

Hints in track.json render.scenery (all in 480x270 map px):

``tyre_px``      [x, y] the winged tyre centrepiece (base centre of its plinth)
``flag_px``      [x, y] the big flag's pole (base)
``trucks_px``    [[x, y, "#rrggbb"], ...] team transporters, side-on (x, y = rear wheels' foot)
``motorhomes_px`` [x0, y0, x1, y1] rows of motorhomes
``stalls_px``    [[x, y, kind], ...] food stands: "hotdog", "beer", "milk", "corndog", "candy"
                 (cotton candy), "popcorn" or "bbq" (a smoker trailer) (base centre)
``lights_px``    [[x, y], ...] floodlight towers
``pylon_px``     [x, y] a tall scoring pylon listing the running order (base centre)
``bricks``       true: a strip of old bricks across the track at the start line (trackhd)
"""
from __future__ import annotations

import math

import pygame

GRASS = (70, 112, 66)            # mown infield at dusk
GRASS_D = (62, 100, 60)
GRASS_L = (80, 124, 72)
TARMAC = (74, 76, 86)            # service roads
CONCRETE = (120, 120, 132)       # stand walkways
STAND = (48, 50, 66)
CROWD = [(230, 60, 60), (240, 240, 240), (60, 100, 210), (240, 200, 60), (230, 60, 60), (240, 240, 240),
         (40, 40, 52), (250, 140, 40), (60, 170, 90), (60, 100, 210), (200, 200, 210)]
RED, WHITE, NAVY = (200, 40, 52), (244, 244, 246), (40, 52, 110)
GOLD, GOLD_D, GOLD_L = (226, 178, 60), (176, 128, 40), (250, 220, 120)
DUSK = (60, 44, 110)             # blended over everything at the end, lights excepted


def _shade(c, d):
    return tuple(max(0, min(255, v + d)) for v in c)


def _mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def draw(bk) -> None:
    from .venue import TRACK_W, H, circuit_colours
    rnd, s, scn = bk.rnd, bk.surf, bk.scn
    hw = bk.half
    tr, proj = bk.track, bk.proj

    # which side of the track is the infield
    poly = [proj.xy(tr.xs[i], tr.ys[i]) for i in range(0, tr.n, 10)]

    def inside(x, y):
        c = False
        for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
            if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
                c = not c
        return c

    # ------------------------------------------------------------------ infield grass, stands outside
    # distance from the centreline in whole px, painted as discs from far to near (fast)
    field = pygame.Surface((TRACK_W, H))
    field.fill((255, 0, 0))
    for r in range(80, -1, -1):
        for px_, py_, _ in bk.coarse:
            pygame.draw.circle(field, (r, 0, 0), (px_, py_), r + 0.5)
    infield = pygame.Surface((TRACK_W, H))
    pygame.draw.polygon(infield, (255, 255, 255), poly)
    dist = {}
    for y in range(H):
        for x in range(TRACK_W):
            if infield.get_at((x, y))[0] > 128:
                stripe = (int((x + y * 0.3) / 9) % 2)
                s.set_at((x, y), GRASS_L if stripe else GRASS)
            else:
                d = field.get_at((x, y))[0]
                dist[(x, y)] = d
                if d < hw + 4.5:
                    s.set_at((x, y), GRASS_D)                 # the apron behind the wall
                    continue
                band = int(d - hw - 4.5)
                if band % 6 == 5:
                    s.set_at((x, y), CONCRETE)               # a walkway between tiers
                elif band % 6 == 0:
                    s.set_at((x, y), _shade(STAND, 30))      # the tier's front rail
                elif (x + y) % 2 == 0 or rnd.random() < 0.55:
                    s.set_at((x, y), rnd.choice(CROWD))       # packed: standing room only
                else:
                    s.set_at((x, y), STAND)
    for x0 in range(0, TRACK_W, 22):                           # stairways up through the tiers
        for y in range(H):
            for dx in (0, 1):
                x = x0 + dx
                if (x, y) in dist and dist[(x, y)] > hw + 5.5 and not (abs(x - 170) < 30 and y > 236):
                    s.set_at((x, y), CONCRETE)
    for y0 in range(0, H, 22):
        for y in (y0, y0 + 1):
            for x in range(TRACK_W):
                if (x, y) in dist and dist[(x, y)] > hw + 5.5 and (x < 40 or x > 300):
                    s.set_at((x, y), CONCRETE)

    # infield service road round the inside of the apron, and the tunnel road in
    for i in range(0, tr.n, 2):
        x, y, hd = proj.at(i)
        nx, ny = -math.sin(hd), math.cos(hd)
        for side in (-1, 1):
            for d in (hw + 6.5, hw + 7.5, hw + 8.5):
                px_, py_ = x + nx * d * side, y + ny * d * side
                if inside(px_, py_):
                    bk.px(px_, py_, TARMAC)

    # ------------------------------------------------------------------ the circuit
    bk.circuit(**circuit_colours(tr))

    keep = []
    tyre = scn.get("tyre_px")
    flag = scn.get("flag_px")
    trucks = scn.get("trucks_px", [])
    mh = scn.get("motorhomes_px")
    stalls = scn.get("stalls_px", [])
    lights = scn.get("lights_px", [])
    sprites = []
    if mh:
        x0, y0, x1, y1 = mh
        for row, y in enumerate(range(y0 + 7, y1 + 1, 9)):
            x = x0 + (row % 2) * 6
            while x + 14 <= x1:
                sprites.append((y, "motorhome", (x, y)))
                x += 16 + rnd.randint(0, 3)
        keep.append((x0 - 2, y0 - 2, x1 + 2, y1 + 2))
    for t in trucks:
        sprites.append((t[1], "truck", tuple(t)))
        keep.append((t[0] - 3, t[1] - 12, t[0] + 36, t[1] + 3))
    for x, y, kind in stalls:
        sprites.append((y, "stall", (x, y, kind)))
        keep.append((x - 9, y - 14, x + 9, y + 6))
    if tyre:
        sprites.append((tyre[1], "tyre", tuple(tyre)))
        keep.append((tyre[0] - 22, tyre[1] - 26, tyre[0] + 22, tyre[1] + 4))
    pylon = scn.get("pylon_px")
    if pylon:
        sprites.append((pylon[1], "pylon", tuple(pylon)))
        keep.append((pylon[0] - 8, pylon[1] - 50, pylon[0] + 8, pylon[1] + 3))
    if flag:
        sprites.append((flag[1], "flag", tuple(flag)))
        keep.append((flag[0] - 2, flag[1] - 34, flag[0] + 30, flag[1] + 2))

    # a few infield trees, kept clear of everything
    for _ in range(scn.get("trees", 24) * 6):
        x, y = rnd.uniform(40, 300), rnd.uniform(56, 214)
        if (inside(x, y) and not bk.near(x, y, hw + 11) and not any(a - 4 <= x <= c + 4 and b - 2 <= y <= d + 10
                                                                  for a, b, c, d in keep)):
            sprites.append((y, "tree", (int(x), int(y))))
            keep.append((x - 4, y - 8, x + 4, y + 1))
            if sum(1 for sp in sprites if sp[1] == "tree") >= scn.get("trees", 24):
                break

    sprites.sort(key=lambda t: t[0])
    for _, kind, a in sprites:
        if kind == "motorhome":
            from .scenery_airfield import _caravan
            _caravan(bk, *a)
        elif kind == "truck":
            _truck(bk, *a)
        elif kind == "stall":
            _stall(bk, *a)
        elif kind == "tyre":
            _winged_tyre(bk, *a)
        elif kind == "flag":
            _big_flag(bk, *a)
        elif kind == "pylon":
            _pylon(bk, *a)
        elif kind == "tree":
            _tree(bk, *a)

    # infield fans round the stalls and along the apron
    for x, y, kind in stalls:
        for _ in range(22):
            fx, fy = x + rnd.uniform(-10, 10), y + rnd.uniform(1, 5)
            bk.px(fx, fy - 1, rnd.choice(CROWD)); bk.px(fx, fy, (40, 40, 50))
    bk.fans(colours=CROWD, keep=keep, infield_thin=0.6)

    # ------------------------------------------------------------------ dusk, then the lights
    dusk = pygame.Surface((TRACK_W, H), pygame.SRCALPHA)
    for y in range(H):
        a = int(110 - 40 * y / H)                   # deeper blue to the east-facing top of the sky
        pygame.draw.line(dusk, DUSK + (a,), (0, y), (TRACK_W, y))
    s.blit(dusk, (0, 0))
    glow = pygame.Surface((TRACK_W, H))
    pool = pygame.Surface((TRACK_W, H))
    for x, y in lights:
        for r in range(36, 0, -3):
            pool.fill((0, 0, 0))
            pygame.draw.circle(pool, (5, 4, 2), (x, y + 10), r)
            glow.blit(pool, (0, 0), special_flags=pygame.BLEND_ADD)
    s.blit(glow, (0, 0), special_flags=pygame.BLEND_ADD)
    for x, y in lights:
        _floodlight(bk, x, y)
    bk.start_finish()


# ---------------------------------------------------------------------- sprites
def _tree(bk, x, y):
    s = bk.surf
    c = bk.rnd.choice([(52, 96, 54), (60, 106, 58), (46, 88, 50)])
    pygame.draw.line(s, (90, 70, 52), (x, y), (x, y - 3))
    pygame.draw.circle(s, _shade(c, -20), (x + 1, y - 6), 4)
    pygame.draw.circle(s, c, (x, y - 6), 4)
    bk.px(x - 2, y - 8, _shade(c, 30))


def _winged_tyre(bk, x, y):
    """The centrepiece: a fat racing slick standing on its edge on a stepped stone plinth, a
    five-point star on its hub, with a swept golden wing spreading from each side, three rows of
    feathers apiece, tips raised. Original design."""
    s = bk.surf
    pygame.draw.ellipse(s, (36, 60, 40), (x - 20, y - 1, 40, 6))               # its shadow
    pygame.draw.rect(s, (196, 190, 176), (x - 10, y - 4, 20, 4))               # plinth
    pygame.draw.rect(s, (172, 166, 152), (x - 7, y - 7, 14, 3))
    pygame.draw.line(s, (220, 214, 200), (x - 10, y - 4), (x + 9, y - 4))
    cx, cy = x, y - 16
    _wing(bk, cx, cy, -1)                                                        # far wing, behind
    pygame.draw.circle(s, (22, 22, 26), (cx, cy), 9)                            # the slick
    pygame.draw.circle(s, (54, 54, 62), (cx, cy), 9, 1)
    pygame.draw.circle(s, (12, 12, 14), (cx, cy), 6)
    pygame.draw.circle(s, (176, 180, 192), (cx, cy), 4)                          # rim
    pygame.draw.circle(s, (220, 224, 232), (cx, cy), 2)
    for a in range(0, 360, 45):                                                  # tread blocks
        bk.px(cx + math.cos(math.radians(a)) * 8, cy + math.sin(math.radians(a)) * 8, (70, 70, 80))
    _wing(bk, cx, cy, 1)                                                         # near wing, from the hub


def _wing(bk, cx, cy, side):
    """One raised, swept wing growing from the hub, like a bird's: an arched leading edge
    (shoulder to wrist) under a pale band of coverts, with separate long feathers fanning from
    it, short ones near the body hanging down and the long primaries at the tip reaching out and
    up, each feather edged so they read one by one."""
    s = bk.surf
    k_ = 0.75                                            # wing size relative to the slick
    arm = [(x * k_, y * k_) for x, y in [(0, -1), (4, -7), (9, -12), (15, -16), (21, -18)]]

    def along(t):
        i = min(int(t * (len(arm) - 1)), len(arm) - 2)
        f = t * (len(arm) - 1) - i
        (x0, y0), (x1, y1) = arm[i], arm[i + 1]
        return x0 + (x1 - x0) * f, y0 + (y1 - y0) * f
    n = 9

    def feather(k):
        t = 0.15 + 0.85 * k / (n - 1)
        bx, by = along(t)
        ang = math.radians(78 - 112 * (k / (n - 1)) ** 1.2)
        ln = (7 + 7 * (k / (n - 1))) * k_
        return bx + math.cos(ang) * ln, by + math.sin(ang) * ln
    body = arm + [feather(k) for k in range(n - 1, -1, -1)]
    pygame.draw.polygon(s, GOLD_D, [(cx + side * x, cy + y) for x, y in body])  # the solid web
    for k in range(n - 1, -1, -1):                      # tip primaries first, body ones over them
        t = 0.15 + 0.85 * k / (n - 1)
        bx, by = along(t)
        ang = math.radians(78 - 112 * (k / (n - 1)) ** 1.2)
        ln = (7 + 7 * (k / (n - 1))) * k_
        ex, ey = bx + math.cos(ang) * ln, by + math.sin(ang) * ln
        col = GOLD if k % 2 else _shade(GOLD, 14)
        p0, p1 = (cx + side * bx, cy + by), (cx + side * ex, cy + ey)
        pygame.draw.line(s, GOLD_D, (p0[0], p0[1] + 1), (p1[0], p1[1] + 1), 2)   # its shadowed edge
        pygame.draw.line(s, col, p0, p1, 2)
        bk.px(p1[0], p1[1], GOLD_L)
    pts = [(cx + side * x, cy + y) for x, y in arm]
    pygame.draw.lines(s, GOLD_L, False, pts, 3)                                  # coverts
    pygame.draw.lines(s, (255, 236, 160), False, [(x, y - 1) for x, y in pts], 1)
    pygame.draw.circle(s, GOLD_D, (cx, cy), 2)                                   # where it meets the hub
    bk.px(cx, cy, GOLD_L)


def _pylon(bk, x, y):
    """The scoring pylon: a tall slim dark tower on a splayed base, a lit panel at the top, then a
    column of glowing car numbers, leader first, each in a little slot."""
    s = bk.surf
    rnd = bk.rnd
    pygame.draw.ellipse(s, (36, 60, 40), (x - 6, y - 1, 16, 4))
    pygame.draw.polygon(s, (90, 92, 104), [(x - 5, y), (x + 5, y), (x + 3, y - 4), (x - 3, y - 4)])
    pygame.draw.rect(s, (34, 34, 42), (x - 4, y - 46, 9, 43))                    # the tower
    pygame.draw.line(s, (70, 72, 86), (x - 4, y - 46), (x - 4, y - 4))           # lit edge
    pygame.draw.rect(s, (220, 60, 60), (x - 4, y - 49, 9, 3))                    # crown
    pygame.draw.line(s, (250, 250, 250), (x - 3, y - 48), (x + 3, y - 48))
    nums = rnd.sample(range(2, 99), 11)
    for row in range(11):
        yy = y - 44 + row * 3 + (1 if row else 0)
        col = (255, 220, 110) if row == 0 else (236, 236, 240)
        n = 1 if row == 0 else nums[row]
        for i, ch in enumerate(f"{n:>2}"):
            if ch != " ":
                w = 1 + (int(ch) % 3 != 1)
                pygame.draw.line(s, col, (x - 2 + i * 3, yy), (x - 2 + i * 3 + w - 1, yy))
        bk.px(x - 3, yy, (90, 90, 100))


def _big_flag(bk, x, y):
    """A big stars-and-stripes flag flying from a tall pole: seven stripes, a navy canton dotted
    with white stars."""
    s = bk.surf
    pygame.draw.line(s, (210, 212, 220), (x, y), (x, y - 33))
    bk.px(x, y - 34, GOLD)
    w, h = 26, 14
    for j in range(h):
        for i in range(w):
            wave = int(1.2 * math.sin(i * 0.45))
            c = RED if (j * 7 // h) % 2 == 0 else WHITE
            if i < 11 and j < 8:
                c = NAVY if (i + j) % 2 or i % 3 else WHITE
            bk.px(x + 1 + i, y - 32 + j + wave, _shade(c, -14) if i % 6 > 3 else c)


def _truck(bk, x, y, colour):
    """A team transporter, side-on, nose to the right: a long box trailer in team colours with a
    pale stripe, a tall cab, chrome stacks and big wheels. Generic, no logos."""
    s = bk.surf
    body = tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5)) if isinstance(colour, str) else colour
    pygame.draw.ellipse(s, (36, 60, 40), (x - 2, y - 1, 38, 4))
    pygame.draw.rect(s, body, (x, y - 10, 26, 8))                                # trailer
    pygame.draw.line(s, _shade(body, 40), (x, y - 10), (x + 25, y - 10))
    pygame.draw.line(s, (236, 236, 240), (x + 1, y - 6), (x + 24, y - 6))        # stripe
    pygame.draw.rect(s, _shade(body, -40), (x + 27, y - 9, 7, 7))                # cab
    pygame.draw.rect(s, (130, 170, 210), (x + 31, y - 8, 3, 3))                  # windscreen
    pygame.draw.line(s, (200, 204, 214), (x + 27, y - 12), (x + 27, y - 9))      # stack
    for wx in (x + 3, x + 6, x + 22, x + 30):
        pygame.draw.circle(s, (20, 20, 24), (wx, y - 1), 2)
        bk.px(wx, y - 1, (150, 150, 160))


STALLS = {
    "hotdog": ((236, 200, 60), RED),
    "beer": ((232, 170, 50), (250, 246, 236)),
    "milk": ((80, 140, 220), (250, 250, 252)),
    "corndog": ((236, 200, 60), (60, 110, 200)),
    "candy": ((240, 130, 190), (250, 250, 252)),
    "popcorn": ((210, 40, 50), (250, 250, 252)),
}


def _stall(bk, x, y, kind):
    """A food stand under a striped awning, with a sign on top: a hot dog, a frothy glass of
    beer, or a bottle of milk for the winner's tradition (with churns beside it)."""
    s = bk.surf
    if kind == "bbq":
        _bbq(bk, x, y)
        return
    a, b = STALLS.get(kind, STALLS["hotdog"])
    pygame.draw.rect(s, (40, 60, 44), (x - 7, y, 15, 2))
    pygame.draw.rect(s, (240, 238, 230), (x - 6, y - 6, 12, 6))                  # counter
    pygame.draw.rect(s, (70, 60, 56), (x - 4, y - 5, 8, 2))
    for dx in range(14):
        for j in range(2):
            bk.px(x - 7 + dx, y - 9 + j, a if (dx // 2) % 2 else b)             # awning
    if kind == "hotdog":
        pygame.draw.line(s, (220, 170, 100), (x - 3, y - 12), (x + 3, y - 12))   # bun
        pygame.draw.line(s, (190, 70, 50), (x - 4, y - 13), (x + 4, y - 13))     # sausage
        pygame.draw.line(s, (220, 170, 100), (x - 3, y - 14), (x + 3, y - 14))
        bk.px(x - 1, y - 13, (240, 210, 60)); bk.px(x + 1, y - 13, (240, 210, 60))   # mustard
    elif kind == "beer":
        pygame.draw.rect(s, (230, 160, 40), (x - 2, y - 15, 5, 5))               # the glass
        pygame.draw.line(s, (252, 250, 240), (x - 2, y - 16), (x + 2, y - 16))   # froth
        bk.px(x + 3, y - 13, (200, 200, 210)); bk.px(x + 4, y - 13, (200, 200, 210))
        pygame.draw.circle(s, (150, 100, 60), (x + 9, y - 2), 2)                 # a keg
    elif kind == "corndog":
        pygame.draw.line(s, (200, 170, 120), (x + 2, y - 10), (x + 3, y - 11))   # the stick
        pygame.draw.ellipse(s, (206, 140, 50), (x - 4, y - 17, 5, 8))            # batter
        bk.px(x - 2, y - 15, (240, 190, 90))
        bk.px(x - 1, y - 14, (230, 60, 50)); bk.px(x - 2, y - 13, (240, 210, 60))    # ketchup, mustard
    elif kind == "candy":
        pygame.draw.line(s, (240, 240, 240), (x, y - 10), (x, y - 13))            # the paper stick
        for cx, cy in ((x - 2, y - 15), (x + 2, y - 15), (x, y - 17), (x, y - 14)):
            pygame.draw.circle(s, (246, 150, 200), (cx, cy), 2)                  # the pink cloud
        bk.px(x - 1, y - 17, (255, 200, 230)); bk.px(x + 1, y - 16, (255, 200, 230))
    elif kind == "popcorn":
        for i in range(5):                                                        # striped box
            pygame.draw.line(s, (210, 40, 50) if i % 2 == 0 else (250, 250, 252),
                             (x - 2 + i, y - 10), (x - 2 + i, y - 14))
        for px_, py_ in ((x - 2, y - 15), (x, y - 16), (x + 2, y - 15), (x - 1, y - 16), (x + 1, y - 17)):
            bk.px(px_, py_, (252, 244, 200))
    else:
        pygame.draw.rect(s, (250, 250, 252), (x - 1, y - 15, 3, 5))              # the bottle
        pygame.draw.line(s, (80, 140, 220), (x - 1, y - 13), (x + 1, y - 13))
        bk.px(x, y - 16, (250, 250, 252)); bk.px(x, y - 17, (80, 140, 220))
        for cx in (x + 9, x + 12):                                               # churns
            pygame.draw.rect(s, (200, 204, 212), (cx - 1, y - 4, 3, 4))
            bk.px(cx, y - 5, (230, 232, 238))


def _bbq(bk, x, y):
    """A BBQ smoker trailer, side-on: a black barrel on a little two-wheeled chassis, firebox at
    one end, a chimney puffing grey smoke, and a red-checked serving awning beside it."""
    s = bk.surf
    pygame.draw.rect(s, (40, 60, 44), (x - 9, y, 20, 2))
    pygame.draw.line(s, (80, 80, 90), (x - 8, y - 2), (x + 6, y - 2))           # chassis
    pygame.draw.circle(s, (20, 20, 24), (x - 3, y - 1), 2)
    pygame.draw.ellipse(s, (34, 34, 38), (x - 8, y - 8, 12, 6))                  # the barrel
    pygame.draw.line(s, (90, 90, 100), (x - 6, y - 8), (x + 1, y - 8))           # its sheen
    pygame.draw.rect(s, (46, 46, 52), (x + 4, y - 7, 4, 5))                      # firebox
    bk.px(x + 5, y - 4, (240, 120, 40)); bk.px(x + 6, y - 4, (250, 180, 60))     # glowing coals
    pygame.draw.line(s, (60, 60, 66), (x - 7, y - 8), (x - 7, y - 13))           # chimney
    for i, (dx, dy, r) in enumerate(((-7, -14, 1), (-5, -15, 1), (-3, -16, 2))):
        pygame.draw.circle(s, (150, 150, 160) if i % 2 else (176, 176, 186), (x + dx, y + dy), r)
    for dx in range(8):                                                           # serving awning
        for j in range(2):
            bk.px(x + 4 + dx, y - 12 + j, (200, 40, 50) if (dx + j) % 2 else (250, 250, 252))
    pygame.draw.line(s, (200, 200, 210), (x + 11, y - 10), (x + 11, y - 1))


def _floodlight(bk, x, y):
    """A floodlight tower: a lattice mast and a bank of lamps on top, coming on in the dusk."""
    s = bk.surf
    pygame.draw.line(s, (150, 150, 160), (x, y + 10), (x, y))
    for j in range(y + 1, y + 10, 2):
        bk.px(x - 1, j, (110, 110, 120)); bk.px(x + 1, j, (110, 110, 120))
    pygame.draw.rect(s, (60, 60, 70), (x - 3, y - 3, 7, 4))
    for i in range(-2, 3):
        for j in (-2, -1):
            bk.px(x + i, y + j, (255, 250, 210) if (i + j) % 2 else (255, 230, 150))
