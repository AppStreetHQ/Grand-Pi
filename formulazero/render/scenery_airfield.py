"""Pixel-art scenery for the ``airfield`` style: a circuit on an old wartime airfield in flat
English countryside, under a grey sky.

A patchwork of fields (pasture, mown stripes, ploughed earth, golden stubble with round hay bales)
split by hedgerows with the odd oak, the airfield's old concrete runways crossing under the circuit,
curved-roof hangars, a white control tower, a caravan and tent campsite, and grandstands. Drawn
side-on / 3/4 like the other venues; the hi-res track layer goes on top.

Layout hints from ``render.scenery`` in track.json (world pixels, all optional):

``runways_px``   [x0, y0, x1, y1, width] concrete runways and perimeter tracks
``hangars_px``   [x, y, width] hangars (base left corner)
``tower_px``     [x, y] control tower (base centre)
``campsite_px``  [x0, y0, x1, y1] caravans and tents in rows
``stands_px``    [x0, x1, y] extra grandstands (as ``grandstand_px``)
"""
from __future__ import annotations

import math

import pygame

GRASS = [(96, 128, 74), (104, 136, 78), (90, 122, 70), (112, 140, 82)]
STUBBLE = (196, 176, 108)
PLOUGH = (120, 96, 70)
RAPE = (198, 188, 98)
HEDGE, HEDGE_D, HEDGE_L = (52, 82, 46), (38, 64, 36), (74, 106, 60)
CONCRETE, CONCRETE_D = (168, 168, 162), (146, 146, 142)


def _shade(c, d):
    return tuple(max(0, min(255, v + d)) for v in c)


def draw(bk) -> None:
    from .venue import TRACK_W, H, circuit_colours
    rnd, s, scn = bk.rnd, bk.surf, bk.scn
    hw = bk.half

    # ------------------------------------------------------------------ fields and hedgerows
    fields = []

    def split(x0, y0, x1, y1, depth=0):
        w, h = x1 - x0, y1 - y0
        if depth > 5 or (w < 70 and h < 60 and rnd.random() < 0.6) or (w < 40 or h < 34):
            fields.append((x0, y0, x1, y1))
            return
        if w > h * 1.2 or (w > 40 and rnd.random() < 0.5 and h < w * 1.4):
            c = rnd.randint(x0 + int(w * 0.3), x1 - int(w * 0.3))
            split(x0, y0, c, y1, depth + 1)
            split(c, y0, x1, y1, depth + 1)
        else:
            c = rnd.randint(y0 + int(h * 0.3), y1 - int(h * 0.3))
            split(x0, y0, x1, c, depth + 1)
            split(x0, c, x1, y1, depth + 1)

    split(-4, -4, TRACK_W + 4, H + 4)
    stubble_fields = []
    for x0, y0, x1, y1 in fields:
        kind = rnd.choices(["grass", "stripes", "plough", "stubble", "rape"], weights=[6, 3, 2, 2, 0.6])[0]
        rect = (x0, y0, x1 - x0, y1 - y0)
        if kind in ("grass", "stripes"):
            g = rnd.choice(GRASS)
            pygame.draw.rect(s, g, rect)
            if kind == "stripes":
                for y in range(y0, y1, 4):
                    pygame.draw.rect(s, _shade(g, 10), (x0, y, x1 - x0, 2))
        elif kind == "plough":
            pygame.draw.rect(s, PLOUGH, rect)
            for y in range(y0, y1, 2):
                pygame.draw.line(s, _shade(PLOUGH, -14), (x0, y), (x1, y))
        elif kind == "stubble":
            pygame.draw.rect(s, STUBBLE, rect)
            for x in range(x0, x1, 3):
                pygame.draw.line(s, _shade(STUBBLE, -16), (x, y0), (x, y1))
            stubble_fields.append((x0, y0, x1, y1))
        else:
            pygame.draw.rect(s, RAPE, rect)
            for _ in range((x1 - x0) * (y1 - y0) // 12):
                s.set_at((rnd.randrange(max(0, x0), max(1, min(TRACK_W, x1))),
                          rnd.randrange(max(0, y0), max(1, min(H, y1)))), _shade(RAPE, 18))
    for _ in range(3000):                     # texture: a little noise everywhere
        x, y = rnd.randrange(TRACK_W), rnd.randrange(H)
        s.set_at((x, y), _shade(tuple(s.get_at((x, y)))[:3], rnd.choice([-8, 8])))

    # ------------------------------------------------------------------ old runways (under the circuit)
    for x0, y0, x1, y1, w in scn.get("runways_px", []):
        pygame.draw.line(s, CONCRETE_D, (x0, y0 + 1), (x1, y1 + 1), w)
        pygame.draw.line(s, CONCRETE, (x0, y0), (x1, y1), w)
        L = max(1, int(math.hypot(x1 - x0, y1 - y0)))
        for k in range(0, L, 6):                # expansion joints and the odd crack
            t = k / L
            cx, cy = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
            nx, ny = -(y1 - y0) / L, (x1 - x0) / L
            for j in range(-w // 2 + 1, w // 2):
                if (j + k) % 5 == 0:
                    bk.px(cx + nx * j, cy + ny * j, CONCRETE_D)
        for k in range(8, L - 8, 14):           # faded centre line
            t = k / L
            bk.px(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, (214, 214, 206))

    # hedgerows round each field, broken where the circuit or runways run
    hedges = []
    for x0, y0, x1, y1 in fields:
        for (ax, ay), (bx, by) in (((x0, y0), (x1, y0)), ((x0, y0), (x0, y1))):
            L = max(abs(bx - ax), abs(by - ay))
            for k in range(L):
                x = ax + (bx - ax) * k / L
                y = ay + (by - ay) * k / L
                if 0 <= x < TRACK_W and 0 <= y < H and not bk.near(x, y, hw + 6):
                    if tuple(s.get_at((int(x), int(y))))[:3] in (CONCRETE, CONCRETE_D):
                        continue
                    hedges.append((x, y))
    for x, y in hedges:
        bk.px(x, y, HEDGE)
        bk.px(x + 1, y + 1, HEDGE_D)
        bk.px(x, y - 1, HEDGE_L if (int(x) + int(y)) % 3 else HEDGE)
    oaks = [hedges[i] for i in range(0, len(hedges), 1) if rnd.random() < 0.035]

    # ------------------------------------------------------------------ the circuit
    bk.circuit(**circuit_colours(bk.track))

    # ------------------------------------------------------------------ buildings and props
    gs = scn.get("grandstand_px", [0, 0, -100])
    keep = []
    for x, y, w in scn.get("hangars_px", []):
        keep.append((x - 2, y - 12, x + w + 2, y + 2))
    tw = scn.get("tower_px")
    if tw:
        keep.append((tw[0] - 7, tw[1] - 20, tw[0] + 7, tw[1] + 2))
    camp = scn.get("campsite_px")
    if camp:
        keep.append(tuple(camp))
    stands = [tuple(st) for st in scn.get("stands_px", [])]
    for x0, x1, y in stands + ([tuple(gs)] if gs[2] > 0 else []):
        keep.append((x0 - 2, y - 12, x1 + 2, y + 2))

    def free(x, y, r=0.0):
        if bk.near(x, y, hw + 5.5 + r):
            return False
        return not any(a <= x <= c and b <= y <= d for a, b, c, d in keep)

    sprites = []
    for x, y in oaks:
        if free(x, y) and free(x, y - 7):
            sprites.append((y, "oak", (int(x), int(y))))
    for _ in range(26):                      # clumps of trees (copses) in the corners of fields
        cx, cy = rnd.uniform(5, TRACK_W - 5), rnd.uniform(8, H - 4)
        for _ in range(rnd.randint(4, 9)):
            x, y = cx + rnd.uniform(-7, 7), cy + rnd.uniform(-5, 5)
            if free(x, y, 1) and free(x, y - 7, 1):
                sprites.append((y, "oak", (int(x), int(y))))
    for x0, y0, x1, y1 in stubble_fields:    # round hay bales dotted across the stubble
        for _ in range(max(1, (x1 - x0) * (y1 - y0) // 260)):
            x, y = rnd.uniform(x0 + 3, x1 - 3), rnd.uniform(y0 + 4, y1 - 2)
            if 0 < x < TRACK_W and 0 < y < H and free(x, y, -2):
                sprites.append((y, "bale", (int(x), int(y))))
    for x, y, w in scn.get("hangars_px", []):
        sprites.append((y, "hangar", (int(x), int(y), int(w))))
    if tw:
        sprites.append((tw[1], "tower", (int(tw[0]), int(tw[1]))))
    if camp:
        x0, y0, x1, y1 = camp
        for y in range(y0 + 6, y1, 8):
            for x in range(x0 + 1, x1 - 8, 11):
                if free(x + 4, y, -4) or True:
                    if bk.near(x + 4, y - 2, hw + 5):
                        continue
                    if rnd.random() < 0.7:
                        sprites.append((y, "caravan", (x + rnd.randint(0, 2), y)))
                    elif rnd.random() < 0.8:
                        sprites.append((y, "tent", (x + 3, y)))
    sprites.sort(key=lambda t: t[0])
    for _, kind, a in sprites:
        {"oak": _oak, "bale": _bale, "hangar": _hangar, "tower": _tower,
         "caravan": _caravan, "tent": _tent}[kind](bk, *a)

    for x0, x1, y in stands:
        _stand(bk, x0, x1, y)
    bk.grandstand(roof=(200, 30, 50))
    bk.start_finish()


# ---------------------------------------------------------------------- sprites
def _oak(bk, x, y):
    s = bk.surf
    pygame.draw.line(s, (84, 64, 44), (x, y), (x, y - 2))
    c = bk.rnd.choice([(52, 88, 48), (60, 96, 52), (46, 80, 44)])
    pygame.draw.circle(s, _shade(c, -14), (x + 1, y - 5), 3)
    pygame.draw.circle(s, c, (x, y - 5), 3)
    bk.px(x - 1, y - 7, _shade(c, 26))
    bk.px(x, y - 7, _shade(c, 14))


def _bale(bk, x, y):
    s = bk.surf
    pygame.draw.circle(s, (176, 150, 80), (x, y - 1), 2)
    bk.px(x - 1, y - 2, (226, 204, 128))
    bk.px(x, y - 1, (150, 124, 64))
    bk.px(x + 2, y, (120, 110, 70))          # shadow


def _hangar(bk, x, y, w):
    """Curved-roof hangar, side-on: corrugated arched roof, big dark doors at the near end."""
    s = bk.surf
    roof, roof_d, roof_l = (126, 132, 120), (98, 104, 94), (160, 166, 154)
    h = 9
    for dx in range(w + 1):
        pygame.draw.line(s, roof if dx % 2 else roof_d, (x + dx, y - h), (x + dx, y))
    pygame.draw.line(s, roof_l, (x, y - h), (x + w, y - h))
    pygame.draw.line(s, roof_l, (x, y - h + 1), (x + w, y - h + 1))
    for k, dy in enumerate((-h + 2, -h + 1)):            # rounded ends of the arch
        bk.px(x - 1, y + dy + 2, roof_d)
        bk.px(x + w + 1, y + dy + 2, roof_d)
    end = min(w // 3, 9)
    pygame.draw.rect(s, (60, 62, 60), (x + w - end, y - h + 3, end, h - 3))     # end wall
    pygame.draw.rect(s, (36, 38, 40), (x + w - end + 1, y - h + 5, end - 2, h - 5))  # open doors
    pygame.draw.line(s, (70, 72, 68), (x - 1, y + 1), (x + w + 1, y + 1))         # apron edge


def _tower(bk, x, y):
    """Airfield control tower: white two-storey block, dark window band, glass cab on top."""
    s = bk.surf
    white, shade = (232, 232, 226), (196, 196, 190)
    pygame.draw.rect(s, white, (x - 6, y - 12, 13, 12))
    pygame.draw.line(s, shade, (x + 6, y - 12), (x + 6, y))
    pygame.draw.line(s, (40, 46, 56), (x - 5, y - 9), (x + 5, y - 9))           # window bands
    pygame.draw.line(s, (40, 46, 56), (x - 5, y - 4), (x + 5, y - 4))
    pygame.draw.line(s, (90, 90, 90), (x - 7, y - 13), (x + 7, y - 13))          # balcony rail
    pygame.draw.rect(s, (120, 170, 200), (x - 3, y - 17, 7, 4))                  # glass cab
    pygame.draw.line(s, white, (x - 3, y - 18), (x + 3, y - 18))
    pygame.draw.line(s, (90, 90, 90), (x, y - 19), (x, y - 22))                  # mast
    bk.px(x + 1, y - 22, (230, 60, 50))
    bk.px(x + 2, y - 21, (240, 240, 240))                                        # windsock
    bk.px(x + 3, y - 21, (240, 120, 40))


def _caravan(bk, x, y):
    s = bk.surf
    body = bk.rnd.choice([(240, 238, 228), (232, 226, 206), (226, 230, 236)])
    stripe = bk.rnd.choice([(200, 60, 50), (60, 110, 170), (80, 140, 90), (210, 150, 50)])
    pygame.draw.rect(s, body, (x, y - 4, 8, 4))
    pygame.draw.line(s, stripe, (x, y - 2), (x + 7, y - 2))
    bk.px(x + 2, y - 3, (70, 90, 110))
    bk.px(x + 5, y - 3, (70, 90, 110))
    bk.px(x + 3, y, (30, 30, 34))                                                 # wheel
    bk.px(x + 8, y - 1, (120, 120, 120))                                          # tow hitch
    pygame.draw.line(s, (80, 100, 64), (x, y + 1), (x + 8, y + 1))               # shadow


def _tent(bk, x, y):
    c = bk.rnd.choice([(220, 90, 40), (60, 130, 200), (70, 150, 80), (230, 200, 60)])
    for k in range(4):
        for dx in range(-3 + k, 4 - k):
            bk.px(x + dx, y - k, c if dx <= 0 else _shade(c, -40))


def _stand(bk, x0, x1, gy):
    s = bk.surf
    pygame.draw.rect(s, (60, 62, 80), (x0, gy - 8, x1 - x0, 7))
    crowd = [(230, 60, 60), (240, 200, 60), (90, 160, 255), (240, 240, 240), (60, 200, 120), (40, 40, 50)]
    for x in range(x0 + 1, x1):
        for y in range(gy - 7, gy - 1):
            if (x + y) % 2 == 0:
                s.set_at((x, y), bk.rnd.choice(crowd))
    pygame.draw.rect(s, (200, 30, 50), (x0, gy - 10, x1 - x0, 2))
