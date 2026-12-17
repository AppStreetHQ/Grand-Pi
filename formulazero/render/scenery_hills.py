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
    from .venue import TRACK_W, H, circuit_colours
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
        px_, py_, rx, ry = pond
        pygame.draw.ellipse(s, (96, 90, 80), (px_ - rx - 1, py_ - ry - 1, 2 * rx + 2, 2 * ry + 2))
        pygame.draw.ellipse(s, WATER, (px_ - rx, py_ - ry, 2 * rx, 2 * ry))
        pygame.draw.ellipse(s, WATER_D, (px_ - rx + 2, py_ - ry + 2, 2 * rx - 4, 2 * ry - 3))
        for _ in range(rx):
            gx, gy = px_ + rnd.randint(-rx + 3, rx - 3), py_ + rnd.randint(-ry + 2, ry - 2)
            if rnd.random() < 0.5:
                pygame.draw.line(s, WATER_L, (gx, gy), (gx + 1, gy))
        for _ in range(5):                                               # koi
            gx, gy = px_ + rnd.randint(-rx + 4, rx - 4), py_ + rnd.randint(-ry + 3, ry - 3)
            c = rnd.choice([(240, 120, 40), (250, 250, 250), (230, 60, 40)])
            bk.px(gx, gy, c)
            bk.px(gx + 1, gy, c)
        # a little red arched footbridge across one end
        bx = px_ + rx // 2
        for k in range(-2, 3):
            bk.px(bx + k * 0 - 0, py_ + k * 2, (196, 48, 40))
        pygame.draw.line(s, (196, 48, 40), (bx - 2, py_ - ry + 1), (bx - 2, py_ + ry - 1))
        pygame.draw.line(s, (150, 34, 30), (bx + 2, py_ - ry + 1), (bx + 2, py_ + ry - 1))
        for yy in range(py_ - ry + 2, py_ + ry - 1, 2):
            pygame.draw.line(s, (170, 120, 80), (bx - 1, yy), (bx + 1, yy))
        keep.append((px_ - rx - 3, py_ - ry - 3, px_ + rx + 3, py_ + ry + 3))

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
            keep.append((st[0] - 3, st[2] - 13, st[1] + 3, st[2] + 3))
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
    bk.posts(320, (255, 240, 200), (96, 98, 106))
    bk.fans(keep=keep)
    for st in stands:
        if len(st) == 4:
            bk.stand(st[0], st[1], st[2], (196, 40, 60), vertical=True)
        else:
            bk.stand(st[0], st[1], st[2], (196, 40, 60))
    bk.grandstand(roof=(196, 40, 60))
    bk.start_finish()


# ---------------------------------------------------------------------- sprites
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
