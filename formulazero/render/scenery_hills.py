"""Scenery for a figure-eight circuit in rolling hills (style "hills"): spring grass rolling in
soft bands, rows of clipped tea bushes on terraces, cherry trees in blossom, a big ferris wheel
in a little funfair, a koi pond, and grandstands. Original art, inspired by feel only.

Hints in track.json render.scenery (all in 480x270 map px):

``terraces_px``  [x0, y0, x1, y1] tea terraces: curving rows of bushes, clipped round the circuit
``ferris_px``    [x, y, r] ferris wheel: hub at (x, y), radius r, on an A-frame to the ground
``funfair_px``   [x0, x1, y] a row of striped stalls and a little carousel at the wheel's foot
``pond_px``      [x, y, rx, ry] a koi pond with a red footbridge
``woods_px``     [x0, y0, x1, y1] patches of mixed woodland: green trees with cherry trees among them
``blossom``      how many cherry trees to scatter (default 70); ``groves_px`` [[x, y, r], ...]
                 put clusters of them in particular spots
``stands_px``    extra grandstands as in the airfield style: [x0, x1, y] or [x, y0, y1, "v"]
"""
from __future__ import annotations

import math

import pygame

GRASS = (112, 160, 78)
GRASS_D = (100, 146, 70)
GRASS_L = (126, 172, 88)
HILL_FAR = (78, 118, 72)
TEA, TEA_D, TEA_L = (46, 104, 52), (34, 82, 42), (74, 136, 70)
BLOSSOM = [(248, 186, 206), (244, 168, 196), (252, 206, 222), (236, 150, 184)]
WATER, WATER_D, WATER_L = (70, 140, 170), (56, 120, 152), (150, 206, 226)


def _shade(c, d):
    return tuple(max(0, min(255, v + d)) for v in c)


def _mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def draw(bk) -> None:
    from .venue import TRACK_W, H, circuit_colours, moved_flag_posts
    rnd, s, scn = bk.rnd, bk.surf, bk.scn
    hw = bk.half

    # ------------------------------------------------------------------ rolling ground
    # soft diagonal bands of light and shade read as gentle slopes; darker wooded hills on the
    # skyline along the top of the map
    for y in range(H):
        for x in range(TRACK_W):
            v = math.sin(x * 0.045 + y * 0.07) + 0.6 * math.sin(x * 0.021 - y * 0.05 + 1.3)
            c = GRASS_L if v > 0.9 else GRASS_D if v < -0.7 else GRASS
            if y < 26:
                c = _mix(HILL_FAR, c, y / 26)
            s.set_at((x, y), c)
    for _ in range(4200):
        x, y = rnd.randrange(TRACK_W), rnd.randrange(H)
        s.set_at((x, y), _shade(tuple(s.get_at((x, y)))[:3], rnd.choice([-9, 9])))

    def clear(x, y, pad=0.0):
        return not bk.near(x, y, hw + 5.0 + pad)

    # ------------------------------------------------------------------ tea terraces
    for x0, y0, x1, y1 in scn.get("terraces_px", []):
        ph = rnd.uniform(0, 6)
        for row, y in enumerate(range(y0 + 2, y1, 4)):
            for x in range(x0, x1):
                yy = y + 1.6 * math.sin(x * 0.09 + ph + row * 0.15)
                if not clear(x, yy, 1) or not (0 <= x < TRACK_W and 0 <= yy < H):
                    continue
                bk.px(x, yy + 1, _shade(GRASS_D, -18))                   # the terrace step
                bk.px(x, yy, TEA if (x + row) % 5 else TEA_D)
                bk.px(x, yy - 1, TEA_L if (x * 7 + row) % 3 == 0 else TEA)

    # ------------------------------------------------------------------ koi pond
    pond = scn.get("pond_px")
    keep = []
    if pond:
        _pond(bk, *pond)
        px_, py_, rx, ry = pond
        keep.append((px_ - rx - 4, py_ - ry - 4, px_ + rx + 4, py_ + ry + 4))

    # ------------------------------------------------------------------ the circuit
    bk.circuit(**circuit_colours(bk.track))

    # keep-out boxes for the bigger features, so trees don't grow through them
    fw = scn.get("ferris_px")
    if fw:
        x, y, r = fw
        keep.append((x - r - 3, y - r - 4, x + r + 3, y + r + 6))
    ff = scn.get("funfair_px")
    if ff:
        keep.append((ff[0] - 2, ff[2] - 9, ff[1] + 2, ff[2] + 2))
    gs = scn.get("grandstand_px")
    if gs:
        keep.append((gs[0] - 3, gs[2] - 13, gs[1] + 3, gs[2] + 3))
    stands = scn.get("stands_px", [])
    for st in stands:
        if len(st) == 4:
            keep.append((st[0] - 3, st[1] - 3, st[0] + 12, st[2] + 3))
        else:
            keep.append((st[0] - 3, st[2] - 13, st[1] + 3, st[2] + 14))   # and its view of the track
    for fx, fy in moved_flag_posts(bk.proj).values():     # a moved flag post stands in the clear
        keep.append((fx - 6, fy - 8, fx + 6, fy + 5))
    terr = [tuple(t) for t in scn.get("terraces_px", [])]

    def free(x, y, pad=0.0):
        if bk.near(x, y, hw + 5.5 + pad) or not (2 <= x < TRACK_W - 2 and 8 <= y < H):
            return False
        if any(a <= x <= c and b <= y <= d for a, b, c, d in keep):
            return False
        return not any(a - 2 <= x <= c + 2 and b - 6 <= y <= d + 2 for a, b, c, d in terr)

    # ------------------------------------------------------------------ trees: blossom and green
    sprites = []
    taken: list[tuple[float, float]] = []

    def plant(x, y, kind):
        if free(x, y) and free(x, y - 6) and not any(abs(x - a) < 5 and abs(y - b) < 4 for a, b in taken):
            taken.append((x, y))
            sprites.append((y, kind, (int(x), int(y))))

    for gx, gy, gr in scn.get("groves_px", []):
        for _ in range(int(gr * gr / 9)):
            a, d = rnd.uniform(0, 2 * math.pi), gr * math.sqrt(rnd.random())
            plant(gx + math.cos(a) * d, gy + math.sin(a) * d * 0.8, "blossom")
    for x0, y0, x1, y1 in scn.get("woods_px", []):          # soft-edged oval patches of wood
        cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
        for _ in range((x1 - x0) * (y1 - y0) // 30):
            a, d = rnd.uniform(0, 2 * math.pi), math.sqrt(rnd.random()) * rnd.uniform(0.8, 1.05)
            plant(cx + math.cos(a) * rx * d, cy + math.sin(a) * ry * d, "blossom" if rnd.random() < 0.4 else "pine")
    scattered = 0
    for _ in range(scn.get("blossom", 70) * 4):              # cherry trees dotted everywhere else
        if scattered >= scn.get("blossom", 70):
            break
        n0 = len(sprites)
        plant(rnd.uniform(4, TRACK_W - 4), rnd.uniform(14, H - 2), "blossom")
        scattered += len(sprites) - n0
    for _ in range(160):                                   # green trees, mostly on the skyline
        y = rnd.uniform(10, 60) if rnd.random() < 0.6 else rnd.uniform(14, H - 2)
        plant(rnd.uniform(4, TRACK_W - 4), y, "pine")
    if fw:
        sprites.append((fw[1] + fw[2] + 5, "ferris", tuple(fw)))
    if ff:
        sprites.append((ff[2], "funfair", tuple(ff)))
    sprites.sort(key=lambda t: t[0])
    for _, kind, a in sprites:
        {"blossom": _blossom, "pine": _pine, "ferris": _ferris, "funfair": _funfair}[kind](bk, *a)

    # ------------------------------------------------------------------ crowd and furniture
    bk.fans(keep=keep)
    for st in stands:
        if len(st) == 4:
            bk.stand(st[0], st[1], st[2], (196, 40, 60), vertical=True)
        else:
            bk.stand(st[0], st[1], st[2], (196, 40, 60))
    bk.grandstand(roof=(196, 40, 60))
    bk.start_finish()


# ---------------------------------------------------------------------- sprites
def _pond(bk, cx, cy, rx, ry):
    """A Japanese garden koi pond: an irregular, lobed outline edged with mossy stones, dark
    water with lily pads and koi, an arched red bridge across the narrow waist, a stone lantern."""
    s, rnd = bk.surf, bk.rnd
    lobes = [(cx - rx * 0.2, cy - ry * 0.55, rx * 0.95, ry * 0.5),     # upper pool
             (cx + rx * 0.25, cy + ry * 0.55, rx * 0.8, ry * 0.5),     # lower pool, offset
             (cx, cy, rx * 0.24, ry * 0.55)]                           # the narrow channel between

    def wet(x, y):
        return any(((x - a) / b) ** 2 + ((y - c) / d) ** 2 <= 1.0 for a, c, b, d in lobes)

    cells = [(x, y) for y in range(int(cy - ry - 2), int(cy + ry + 3))
             for x in range(int(cx - rx - 2), int(cx + rx + 3)) if wet(x + 0.5, y + 0.5)]
    water = set(cells)
    for x, y in cells:                                   # deeper in the middle, lighter at the edge
        edge = any((x + dx, y + dy) not in water for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
        s.set_at((x, y), WATER if edge else WATER_D)
    for x, y in cells:                                   # mossy stones and grass round the rim
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            q = (x + dx, y + dy)
            if q not in water and rnd.random() < 0.55:
                bk.px(*q, rnd.choice([(140, 138, 128), (118, 116, 108), (96, 120, 80), (162, 160, 150)]))
    for _ in range(max(3, len(cells) // 30)):            # lily pads, one or two in flower
        x, y = rnd.choice(cells)
        if (x + 1, y) in water:
            bk.px(x, y, (70, 138, 72)); bk.px(x + 1, y, (86, 152, 80))
            if rnd.random() < 0.3:
                bk.px(x, y - 1, (250, 200, 220))
    for _ in range(6):                                   # koi
        x, y = rnd.choice(cells)
        if (x + 1, y) in water:
            c = rnd.choice([(240, 120, 40), (250, 250, 250), (230, 60, 40), (250, 170, 60)])
            bk.px(x, y, c); bk.px(x + 1, y, c)
    # a few more koi in the top pool, from their own RNG so the rest of the scenery stays put
    import random
    krnd = random.Random(int(cx * 1000 + cy))
    deep = [(x, y) for x, y in cells if y < cy - ry * 0.25 and all((x + dx, y + dy) in water for dx in (-1, 0, 1, 2)
                                             for dy in (-1, 0, 1))]
    for _ in range(5):                                   # a few more, in the top pool
        if not deep:
            break
        x, y = krnd.choice(deep)
        head = krnd.choice([(240, 120, 40), (250, 250, 250), (230, 60, 40), (250, 170, 60), (255, 214, 90)])
        tail = krnd.choice([head, (250, 250, 250), (230, 60, 40)])
        d = krnd.choice((1, -1))
        bk.px(x, y, head); bk.px(x + d, y, tail)
    # an arched red bridge, side-on, across the channel where the water is narrowest
    rows = {}
    for x, y in cells:
        rows.setdefault(y, []).append(x)
    mid = [y for y in rows if abs(y - cy) <= ry * 0.25 and max(rows[y]) - min(rows[y]) >= 4]
    if mid:
        yb = min(mid, key=lambda y: max(rows[y]) - min(rows[y]))
        xa, xb = min(rows[yb]) - 1, max(rows[yb]) + 1
        span = xb - xa
        red, red_d = (206, 52, 42), (150, 34, 30)
        for x in range(xa, xb + 1):
            u = (x - xa) / max(1, span)
            lift = round(3 * math.sin(math.pi * u))                 # the arch
            bk.px(x, yb - lift, red)                                 # deck
            bk.px(x, yb - lift + 1, red_d)
            bk.px(x, yb - lift + 2, _shade(WATER_D, -25))            # its shadow on the water
            if (x - xa) % 3 == 0:
                bk.px(x, yb - lift - 2, red)                         # railing posts
            bk.px(x, yb - lift - 3, red)                             # handrail
    # a stone lantern on the bank
    lx, ly = int(cx + rx + 3), int(cy + ry * 0.3)
    pygame.draw.rect(s, (150, 148, 140), (lx - 1, ly - 4, 3, 4))
    pygame.draw.line(s, (120, 118, 110), (lx - 2, ly - 5), (lx + 2, ly - 5))
    bk.px(lx, ly - 3, (250, 220, 140))


def _blossom(bk, x, y):
    """A cherry tree in full blossom: dark trunk, round pink canopy with paler highlights and a
    few petals fallen on the grass."""
    s = bk.surf
    pygame.draw.line(s, (90, 58, 50), (x, y), (x, y - 3))
    c = bk.rnd.choice(BLOSSOM)
    pygame.draw.circle(s, _shade(c, -26), (x + 1, y - 6), 3)
    pygame.draw.circle(s, c, (x, y - 6), 3)
    bk.px(x - 1, y - 8, (255, 236, 244))
    bk.px(x + 1, y - 7, _shade(c, 18))
    for _ in range(2):
        bk.px(x + bk.rnd.randint(-3, 3), y + bk.rnd.randint(0, 1), (250, 214, 228))


def _pine(bk, x, y):
    """A rounded hillside pine, side-on."""
    s = bk.surf
    c = bk.rnd.choice([(44, 92, 56), (52, 100, 60), (38, 84, 50)])
    pygame.draw.line(s, (84, 60, 44), (x, y), (x, y - 2))
    pygame.draw.ellipse(s, _shade(c, -12), (x - 3, y - 8, 7, 6))
    pygame.draw.ellipse(s, c, (x - 3, y - 9, 6, 6))
    bk.px(x - 1, y - 8, _shade(c, 24))


def _ferris(bk, x, y, r):
    """A big ferris wheel: white rim and spokes, coloured gondolas round it, on an A-frame."""
    s = bk.surf
    frame = (220, 224, 232)
    base = y + r + 4
    for dx in (-r // 2, r // 2):                                   # the A-frame legs
        pygame.draw.line(s, (150, 154, 166), (x, y), (x + dx, base))
    pygame.draw.line(s, (120, 124, 136), (x - r // 2 - 2, base), (x + r // 2 + 2, base))
    for k in range(16):                                            # spokes
        a = k * math.pi / 8
        pygame.draw.line(s, (196, 200, 210), (x, y), (x + math.cos(a) * r, y + math.sin(a) * r))
    pygame.draw.circle(s, frame, (x, y), r, 1)
    pygame.draw.circle(s, (190, 196, 206), (x, y), r - 3, 1)
    cols = [(230, 60, 70), (250, 200, 50), (70, 150, 230), (90, 200, 120), (240, 130, 200), (250, 140, 50)]
    for k in range(12):                                            # gondolas hang below the rim
        a = k * math.pi / 6 + 0.13
        gx, gy = x + math.cos(a) * r, y + math.sin(a) * r
        pygame.draw.rect(s, cols[k % len(cols)], (round(gx) - 1, round(gy), 3, 3))
        bk.px(gx, gy + 3, _shade(cols[k % len(cols)], -50))
    pygame.draw.circle(s, (240, 240, 246), (x, y), 2)
    # a crowd milling round the base, queueing for a ride (own RNG: the rest of the scenery stays put)
    import random
    crnd = random.Random(x * 1000 + y)
    for _ in range(90):
        a = crnd.uniform(0, math.tau)
        d = crnd.uniform(0.35, 1.0)
        fx, fy = x + math.cos(a) * (r * 1.1) * d, base + 2 + math.sin(a) * 6 * d
        if abs(fx - x) < 2 and fy < base:
            continue
        bk.px(fx, fy, crnd.choice(bk.FANS))


def _funfair(bk, x0, x1, y):
    """A row of striped funfair stalls and a little carousel, with people milling about."""
    s, rnd = bk.surf, bk.rnd
    stripes = [(230, 60, 70), (70, 150, 230), (250, 200, 50), (90, 200, 120)]
    x = x0
    k = 0
    while x + 7 <= x1:
        if k == 2:                                                  # the carousel
            pygame.draw.polygon(s, (240, 90, 140), [(x, y - 5), (x + 4, y - 9), (x + 8, y - 5)])
            pygame.draw.line(s, (250, 230, 120), (x, y - 5), (x + 8, y - 5))
            for px in range(x + 1, x + 8, 2):
                pygame.draw.line(s, (230, 230, 236), (px, y - 4), (px, y - 1))
                bk.px(px, y - 2, rnd.choice(stripes))
            x += 11
        else:
            c = stripes[k % len(stripes)]
            pygame.draw.rect(s, (238, 236, 228), (x, y - 4, 7, 4))
            for dx in range(7):
                bk.px(x + dx, y - 5, c if dx % 2 == 0 else (250, 250, 250))
                bk.px(x + dx, y - 6, c if dx % 2 == 0 else (250, 250, 250))
            pygame.draw.rect(s, (60, 54, 50), (x + 2, y - 3, 3, 2))
            x += 9
        k += 1
    for _ in range((x1 - x0) // 3):
        bk.px(rnd.randint(x0, x1), y + rnd.randint(1, 2),
              rnd.choice([(230, 60, 60), (240, 240, 240), (60, 110, 200), (240, 200, 60), (40, 40, 50)]))
