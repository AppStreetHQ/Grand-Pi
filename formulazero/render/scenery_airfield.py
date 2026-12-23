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
``stands_px``    [x0, x1, y] extra grandstands (as ``grandstand_px``), [x, y0, y1, "v"] for an
                 upright one beside a vertical stretch
``wing_px``      [x0, x1, y] a long, swooping modern pit and paddock building
``bank_px``      width of a mown spectator bank round the outside of the circuit (px past the edge)
``park_px``      [x0, y0, x1, y1] more parkland outside the circuit loop
``infield``      "park" turns everything inside the circuit into green parkland (mown grass,
                 tree clumps, paths) instead of farm fields
``carparks_px``  [x0, y0, x1, y1] car parks; ``marquees_px`` [x0, x1, y] a big hospitality marquee
``helipad_px``   [x, y] a helipad with parked helicopters round it
``bus_px``       [x, y] a red double-decker spectator bus, side-on (base left corner)
"""
from __future__ import annotations

import math
import random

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

    # ------------------------------------------------------------------ spectator banks
    # a band of mown grass all round the outside of the circuit, so grandstands and spectators
    # sit on banking, not in the crops; the fields start beyond it
    bank = scn.get("bank_px", 0)
    if bank:
        for i in range(0, bk.track.n, 6):
            x, y = bk.proj.xy(bk.track.xs[i], bk.track.ys[i])
            pygame.draw.circle(s, (100, 138, 76), (x, y), hw + bank)
        # the bank also runs behind every outer grandstand, out to the screen edge when it's
        # close, so no field pokes a point in between stands
        for st in scn.get("stands_px", []):
            if len(st) == 4:
                x0, y0, x1, y1 = st[0] - 10, st[1] - 10, st[0] + 19, st[2] + 10
            else:
                x0, y0, x1, y1 = st[0] - 10, st[2] - 22, st[1] + 10, st[2] + 10
            if x0 < 25:
                x0 = 0
            if x1 > TRACK_W - 25:
                x1 = TRACK_W
            if y0 < 25:
                y0 = 0
            if y1 > H - 25:
                y1 = H
            pygame.draw.rect(s, (100, 138, 76), (x0, y0, x1 - x0, y1 - y0), border_radius=6)
        for _ in range(1600):
            x, y = rnd.randrange(TRACK_W), rnd.randrange(H)
            if tuple(s.get_at((x, y)))[:3] == (100, 138, 76):
                s.set_at((x, y), rnd.choice([(108, 146, 82), (94, 130, 72)]))

    # ------------------------------------------------------------------ infield parkland
    park = scn.get("infield") == "park"
    poly = [bk.proj.xy(bk.track.xs[i], bk.track.ys[i]) for i in range(0, bk.track.n, 10)]

    def inside(x, y):
        c = False
        for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
            if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
                c = not c
        return c

    infield = set()
    if park:
        PARK = [(92, 138, 70), (100, 146, 76), (86, 130, 66)]
        for y in range(H):
            row = [x for x in range(TRACK_W) if inside(x + 0.5, y + 0.5) or
                   any(a <= x < c and b <= y < d for a, b, c, d in scn.get("park_px", []))]
            for x in row:
                infield.add((x, y))
        for x, y in infield:                     # broad mown bands, slightly different greens
            band = ((x + y // 2) // 9) % 2
            g = PARK[band]
            if ((x * 7 + y * 13) % 17) == 0:
                g = _shade(g, -10)
            s.set_at((x, y), g)
        for _ in range(9):                       # meadow patches left long
            cx, cy = rnd.choice(tuple(infield))
            pygame.draw.ellipse(s, (110, 140, 78), (cx - 10, cy - 6, 20, 12))
        for _ in range(500):
            x, y = rnd.choice(tuple(infield))
            s.set_at((x, y), (124, 156, 86))
        for a, b in scn.get("paths_px", []):     # gravel paths
            pygame.draw.line(s, (196, 188, 162), a, b, 2)
            pygame.draw.line(s, (176, 168, 142), (a[0], a[1] + 1), (b[0], b[1] + 1))
        for x0, y0, x1, y1 in scn.get("carparks_px", []):
            pygame.draw.rect(s, (120, 122, 124), (x0, y0, x1 - x0, y1 - y0))
            for y in range(y0 + 6, y1 - 1, 6):           # pale lines between the rows
                pygame.draw.line(s, (146, 148, 150), (x0 + 1, y), (x1 - 2, y))
            for y in range(y0 + 5, y1, 6):               # rows of parked cars, side-on
                x = x0 + 2
                while x <= x1 - 10:
                    if rnd.random() < 0.8:
                        _parked_car(bk, x, y, rnd.choice(CAR_COLOURS), rnd.random() < 0.3)
                    x += 10
        hp = scn.get("helipad_px")
        if hp:
            pygame.draw.circle(s, (150, 152, 150), hp, 9)
            pygame.draw.circle(s, (240, 240, 240), hp, 7, 1)
            hx, hy = hp
            for k in (-2, -1, 0, 1, 2):
                s.set_at((hx - 2, hy + k), (240, 240, 240))
                s.set_at((hx + 2, hy + k), (240, 240, 240))
            s.set_at((hx - 1, hy), (240, 240, 240))
            s.set_at((hx + 1, hy), (240, 240, 240))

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
                if (int(x), int(y)) in infield:
                    continue
                if 0 <= x < TRACK_W and 0 <= y < H and not bk.near(x, y, hw + max(6, bank + 1)):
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
    for st in stands + ([tuple(gs)] if gs[2] > 0 else []):
        if len(st) == 4:
            keep.append((st[0] - 3, st[1] - 3, st[0] + 12, st[2] + 2))
        else:
            keep.append((st[0] - 2, st[2] - 12, st[1] + 2, st[2] + 2))
    wing = scn.get("wing_px")
    if wing:
        keep.append((wing[0] - 2, wing[2] - 14, wing[1] + 2, wing[2] + 2))
    for x0, y0, x1, y1 in scn.get("carparks_px", []):
        keep.append((x0 - 1, y0 - 1, x1 + 1, y1 + 1))
    for x0, x1, y in scn.get("marquees_px", []):
        keep.append((x0 - 4, y - 23, x1 + 4, y + 3))
    bus = scn.get("bus_px")
    if bus:
        keep.append((bus[0] - 3, bus[1] - 14, bus[0] + 24, bus[1] + 3))
    hp = scn.get("helipad_px")
    if hp:
        keep.append((hp[0] - 37, hp[1] - 16, hp[0] + 34, hp[1] + 14))   # pad + helis + tree room

    placed: list[tuple[float, float, float, float]] = []   # props already put down

    def claim(x0, y0, x1, y1, ignore_camp=False) -> bool:
        """Reserve a prop's box if it touches nothing: track, bays, grandstands, concourses,
        buildings or another prop. Returns False (and reserves nothing) otherwise."""
        for px in (x0, (x0 + x1) / 2, x1):
            for py in (y0, (y0 + y1) / 2, y1):
                if bk.near(px, py, hw + 4.5) or not (0 <= px < TRACK_W and 0 <= py < H):
                    return False
        boxes = [k for k in keep if not (ignore_camp and camp and k == tuple(camp))] + placed
        if any(not (x1 < a or x0 > c or y1 < b or y0 > d) for a, b, c, d in boxes):
            return False
        placed.append((x0, y0, x1, y1))
        return True

    def free(x, y, r=0.0):
        if bk.near(x, y, hw + 5.5 + r):
            return False
        return not any(a <= x <= c and b <= y <= d for a, b, c, d in keep)

    # keep-out round the outside grandstands (no paved concourse: they stand on the grass bank)
    for st in stands:
        if len(st) == 4:
            keep.append((st[0] - 4, st[1] - 3, st[0] + 13, st[2] + 3))
        else:
            keep.append((st[0] - 3, st[2] - 13, st[1] + 3, st[2] + 3))

    # spectators lining the circuit: specks of colour on the grass just past the barrier, in loose
    # groups (thinner on the infield side), never in a bay, on a grandstand or on another prop
    if bank:
        fans = [(230, 60, 60), (240, 240, 240), (40, 40, 50), (60, 110, 200), (240, 200, 60),
                (250, 140, 40), (60, 170, 90)]
        tr = bk.track
        for i in range(0, tr.n, 3):
            if (i // 90) % 3 == 2 or rnd.random() < 0.35:
                continue                                  # gaps between groups
            x, y, hd = bk.proj.at(i)
            for side in (-1, 1):
                d = hw + rnd.uniform(4.2, 6.5)
                fx, fy = x - math.sin(hd) * d * side, y + math.cos(hd) * d * side
                if bk.near(fx, fy, hw + 4.0):
                    continue
                if (int(fx), int(fy)) in infield and rnd.random() < 0.5:
                    continue                              # thinner on the infield side
                if any(k[0] <= fx <= k[2] and k[1] <= fy <= k[3] for k in keep):
                    continue
                bk.px(fx, fy, rnd.choice(fans))

    sprites = []
    # hedgerow oaks: neighbours along a hedge merge into one loose clump (a few trees round a
    # point, not a cramped line); own RNG so the rest of the scenery stays put
    orng = random.Random(23)
    hubs: list[tuple[float, float]] = []
    for x, y in oaks:
        if any((x - a) ** 2 + (y - b) ** 2 < 14 ** 2 for a, b in hubs):
            continue
        hubs.append((x, y))
        for k in range(orng.randint(3, 5)):
            tx, ty = (x, y) if k == 0 else (x + orng.uniform(-6, 6), y + orng.uniform(-4, 4))
            if free(tx, ty) and free(tx, ty - 7) and \
                    all((tx - sx) ** 2 + (ty - sy) ** 2 >= 9 for sy, kind, (sx, *_) in sprites if kind == "oak"):
                sprites.append((ty, "oak", (int(tx), int(ty))))
    def roomy(x, y):
        """No oak stacked right above or below this one (a cramped column reads as a line)."""
        return all(not (abs(x - sx) < 2.5 and abs(y - sy) < 6) for sy, kind, (sx, *_) in sprites if kind == "oak")

    for _ in range(26):                      # clumps of trees (copses) in the corners of fields
        cx, cy = rnd.uniform(5, TRACK_W - 5), rnd.uniform(8, H - 4)
        for _ in range(rnd.randint(4, 9)):
            x, y = cx + rnd.uniform(-7, 7), cy + rnd.uniform(-5, 5)
            if free(x, y, 1) and free(x, y - 7, 1) and roomy(x, y):
                sprites.append((y, "oak", (int(x), int(y))))
    if park:
        inf = tuple(infield)
        for _ in range(14):
            cx, cy = rnd.choice(inf)
            for _ in range(rnd.randint(3, 8)):
                x, y = cx + rnd.uniform(-8, 8), cy + rnd.uniform(-5, 5)
                if (int(x), int(y)) in infield and free(x, y, 1) and free(x, y - 7, 1) and roomy(x, y):
                    sprites.append((y, "oak", (int(x), int(y))))
        for k, (x0, x1, y) in enumerate(scn.get("marquees_px", [])):
            sprites.append((y, "marquee", (x0, x1, y, MARQUEE_STRIPES[k % len(MARQUEE_STRIPES)])))
        if hp:
            # one on each corner, tails and rotors clear of the pad (radius 9 plus its rim)
            cols = [(30, 32, 40), (180, 30, 40), (220, 222, 228), (30, 70, 140)]
            for k, (dx, dy) in enumerate(((-17, -6), (22, -6), (-23, 12), (22, 11))):
                sprites.append((hp[1] + dy, "heli", (hp[0] + dx, hp[1] + dy, cols[k])))
    if wing:
        sprites.append((wing[2], "wing", tuple(wing)))
    for x0, y0, x1, y1 in stubble_fields:    # round hay bales dotted across the stubble
        for _ in range(max(1, (x1 - x0) * (y1 - y0) // 260)):
            x, y = rnd.uniform(x0 + 3, x1 - 3), rnd.uniform(y0 + 4, y1 - 2)
            if 0 < x < TRACK_W and 0 < y < H and free(x, y, -2) and (int(x), int(y)) not in infield:
                sprites.append((y, "bale", (int(x), int(y))))
    for x, y, w in scn.get("hangars_px", []):
        sprites.append((y, "hangar", (int(x), int(y), int(w))))
    if tw:
        sprites.append((tw[1], "tower", (int(tw[0]), int(tw[1]))))
    if camp:
        x0, y0, x1, y1 = camp
        crnd = random.Random(11)          # own stream: the mix stays put when other scenery changes
        for y in range(y0 + 7, y1 + 1, 8):
            x = x0 + 1
            while x < x1 - 8:
                r = crnd.random()
                if r < 0.18 and claim(x - 1, y - 6, x + 11, y + 1, ignore_camp=True):
                    vans = sum(1 for sp in sprites if sp[1] == "caravan")
                    # one baby-blue motorhome (Nige asked), the rest white/cream
                    sprites.append((y, "caravan", (x, y, BABY_BLUE if vans == 1 else None)))
                    x += 13
                elif r >= 0.18 and r < 0.92 and claim(x, y - 4, x + 7, y, ignore_camp=True):
                    sprites.append((y, "tent", (x + 3, y)))
                    x += crnd.choice([8, 9, 10])
                else:
                    x += 4
    if bus:
        sprites.append((bus[1], "bus", (int(bus[0]), int(bus[1]))))
    sprites.sort(key=lambda t: t[0])
    for _, kind, a in sprites:
        {"oak": _oak, "bale": _bale, "hangar": _hangar, "tower": _tower,
         "caravan": _caravan, "tent": _tent, "marquee": _marquee, "heli": _heli,
         "wing": _wing, "bus": _bus}[kind](bk, *a)

    for st in stands:
        if len(st) == 4:
            bk.stand(st[0], st[1], st[2], (200, 30, 50), vertical=True)
        else:
            bk.stand(st[0], st[1], st[2], (200, 30, 50))
    if not wing:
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


BABY_BLUE = (150, 200, 240)


def _caravan(bk, x, y, body=None):
    """A motorhome, side-on, nose to the right: boxy body, sleeper over the cab, sloping windscreen."""
    s = bk.surf
    pick = bk.rnd.choice([(240, 238, 228), (232, 228, 212), (226, 230, 236)])
    body = body or pick
    stripe = bk.rnd.choice([(200, 60, 50), (60, 110, 170), (80, 140, 90), (210, 150, 50), (120, 120, 130)])
    if body == BABY_BLUE:
        stripe = (250, 250, 252)
    pygame.draw.rect(s, body, (x, y - 5, 9, 4))           # living box
    pygame.draw.line(s, body, (x + 6, y - 6), (x + 9, y - 6))   # sleeper over the cab
    pygame.draw.line(s, body, (x + 9, y - 4), (x + 10, y - 2))  # cab nose
    bk.px(x + 10, y - 3, body)
    bk.px(x + 9, y - 4, (70, 96, 120))                   # windscreen
    pygame.draw.line(s, stripe, (x, y - 3), (x + 9, y - 3))
    bk.px(x + 2, y - 4, (70, 90, 110))
    bk.px(x + 4, y - 4, (70, 90, 110))
    bk.px(x + 6, y - 2, _shade(body, -50))                # door
    for wx in (x + 2, x + 8):                             # wheels
        bk.px(wx, y - 1, (30, 30, 34))
    bk.px(x + 10, y - 2, (250, 240, 200))                 # headlight
    pygame.draw.line(s, (80, 100, 64), (x, y), (x + 10, y))     # shadow


def _tent(bk, x, y):
    c = bk.rnd.choice([(220, 90, 40), (60, 130, 200), (70, 150, 80), (230, 200, 60), (200, 50, 60),
                       (150, 80, 170), (40, 170, 170), (240, 240, 236), (120, 140, 60)])
    for k in range(4):
        for dx in range(-3 + k, 4 - k):
            bk.px(x + dx, y - k, c if dx <= 0 else _shade(c, -40))


MARQUEE_STRIPES = [(200, 30, 50), (40, 90, 170), (30, 130, 80), (230, 160, 30)]
CAR_COLOURS = [(200, 40, 40), (230, 230, 232), (30, 30, 36), (60, 90, 170), (150, 150, 156),
               (40, 110, 70), (210, 180, 60), (120, 30, 40), (90, 140, 190)]


def _marquee(bk, x0, x1, y, stripe):
    """A big hospitality marquee: white walls with doorways, a striped ridged roof and a row of
    flags along the ridge. Taller the wider it is."""
    s = bk.surf
    w = x1 - x0
    wall, pitch = (9, 8) if w >= 56 else (7, 6) if w >= 34 else (6, 5)
    pygame.draw.rect(s, (236, 238, 240), (x0, y - wall, w, wall))
    pygame.draw.line(s, (200, 204, 210), (x1 - 1, y - wall), (x1 - 1, y - 1))
    for dx in range(4, w - 3, 7):                              # open doorways
        pygame.draw.line(s, (60, 60, 70), (x0 + dx, y - 3), (x0 + dx, y - 1))
    for k in range(pitch):                                     # roof, stripes running down it
        for dx in range(k, w + 2 - k):
            bk.px(x0 - 1 + dx, y - wall - 1 - k, stripe if (dx // 2) % 2 == 0 else (250, 250, 252))
    for dx in range(0, w, 2):                                  # scalloped valance
        bk.px(x0 + dx, y - wall, stripe)
    ridge = y - wall - pitch
    for fx in (x0 + 6, (x0 + x1) // 2, x1 - 7):                # flags along the ridge
        pygame.draw.line(s, (90, 90, 96), (fx, ridge), (fx, ridge - 3))
        for k in range(1, 4):
            bk.px(fx + k, ridge - 3, stripe)
            if k < 3:
                bk.px(fx + k, ridge - 2, _shade(stripe, -30))
    pygame.draw.line(s, (78, 110, 60), (x0, y + 1), (x1, y + 1))


def _parked_car(bk, x, y, body, sporty=False):
    """An everyday hatchback side-on, 8 px long, nose to the right, or (sporty) one of the
    Moneyco-style supercars."""
    if sporty:
        from .scenery_harbour import SUPERCAR_COLOURS, _supercar
        _supercar(bk, x, y, bk.rnd.choice(SUPERCAR_COLOURS))     # in a bright paint job
        return
    dark, glass = _shade(body, -60), (40, 56, 76)
    for dx in range(8):
        bk.px(x + dx, y - 1, body)
        bk.px(x + dx, y - 2, body)
    for dx in range(1, 6):                                     # cabin with windows
        bk.px(x + dx, y - 3, glass if dx in (2, 4) else body)
    bk.px(x + 1, y - 4, dark)
    bk.px(x + 2, y - 4, body)
    bk.px(x + 3, y - 4, body)
    bk.px(x + 4, y - 4, body)
    bk.px(x + 7, y - 1, (255, 250, 220))
    bk.px(x, y - 1, (200, 30, 30))
    for wx in (x + 1, x + 5):
        bk.px(wx, y, (18, 18, 22))
        bk.px(wx + 1, y, (60, 60, 66))


def _heli(bk, x, y, c):
    """A parked helicopter, side-on, facing right (x, y = middle of the skids): a rounded pod
    with a big glass nose, an engine hump, a tapering tail boom with fin and tail rotor, the
    main rotor on its mast, skids on struts, and a soft shadow on the grass."""
    s = bk.surf

    def dark(col, d):
        return tuple(max(0, min(255, v + d)) for v in col)
    for dx in range(-5, 8):                                    # shadow on the ground
        for dy in (1, 2):
            if dy == 2 and not -3 <= dx <= 6:
                continue
            px_, py_ = int(x + dx), int(y + dy)
            if 0 <= px_ < s.get_width() and 0 <= py_ < s.get_height():
                bk.px(px_, py_, dark(tuple(s.get_at((px_, py_)))[:3], -28))
    lit, shade = dark(c, 45), dark(c, -45)
    pod = {-6: (-2, 2), -5: (-3, 4), -4: (-4, 5), -3: (-4, 5), -2: (-3, 4)}
    for dy, (a, b) in pod.items():                             # the cabin pod, lit from above
        for dx in range(a, b + 1):
            bk.px(x + dx, y + dy, lit if dy == -6 else shade if dy == -2 else c)
    for dx, dy in ((3, -5), (4, -5), (4, -4), (5, -4), (5, -3), (3, -4)):   # glass nose
        bk.px(x + dx, y + dy, (120, 176, 214))
    bk.px(x + 4, y - 5, (214, 236, 250))                       # glint
    bk.px(x + 1, y - 5, (120, 176, 214)); bk.px(x, y - 5, (120, 176, 214))  # side window
    for dx in (-1, 0, 1):                                      # engine hump
        bk.px(x + dx, y - 7, dark(c, 20))
    for dx in range(-11, -4):                                  # tapering tail boom
        bk.px(x + dx, y - 5, c)
        if dx > -8:
            bk.px(x + dx, y - 4, shade)
    for dy in (-8, -7, -6):                                    # fin
        bk.px(x - 11, y + dy, c)
    bk.px(x - 12, y - 7, lit)
    for dy in (-9, -8, -7):                                    # tail rotor, edge-on
        bk.px(x - 13, y + dy, (150, 150, 156))
    bk.px(x, y - 8, (60, 60, 66))                              # mast and main rotor
    for dx in range(-9, 10):
        bk.px(x + dx, y - 9, (70, 72, 78) if abs(dx) < 7 else (110, 112, 120))
    for dx in range(-4, 6):                                    # skids on two struts
        bk.px(x + dx, y, (52, 52, 58))
    bk.px(x + 6, y - 1, (52, 52, 58))
    bk.px(x - 2, y - 1, (90, 90, 96)); bk.px(x + 3, y - 1, (90, 90, 96))


def _bus(bk, x, y):
    """A red double-decker bus parked side-on (the one fans hop on to warm up): two decks of
    windows, a cream band between them, a door at the front, two wheels. Faces right."""
    s = bk.surf
    red, red_d, glass = (200, 30, 40), (150, 20, 30), (150, 190, 215)
    w, h = 21, 11
    pygame.draw.rect(s, red, (x, y - h, w, h - 1))
    pygame.draw.line(s, red_d, (x, y - 2), (x + w - 1, y - 2))           # skirt shadow
    pygame.draw.line(s, (236, 228, 200), (x, y - 6), (x + w - 1, y - 6))  # cream band
    for wx in range(x + 2, x + w - 2, 4):                                 # upper deck windows
        pygame.draw.rect(s, glass, (wx, y - 10, 3, 2))
    for wx in range(x + 2, x + w - 6, 4):                                 # lower deck windows
        pygame.draw.rect(s, glass, (wx, y - 5, 3, 2))
    pygame.draw.rect(s, (60, 64, 72), (x + w - 4, y - 5, 2, 4))          # front door
    bk.px(x + w - 1, y - 9, glass); bk.px(x + w - 1, y - 4, glass)       # windscreens
    bk.px(x + w - 1, y - 2, (255, 230, 140))                              # headlamp
    for cx in (x + 4, x + w - 5):                                         # wheels
        pygame.draw.rect(s, (28, 28, 32), (cx - 1, y - 1, 3, 2))
        bk.px(cx, y - 1, (120, 120, 126))
    rnd = bk.rnd                                                          # a few fans beside it
    for k in range(5):
        bk.px(x + w + 2 + k * 2 + rnd.randint(0, 1), y - rnd.randint(0, 1),
              rnd.choice([(230, 60, 60), (240, 240, 240), (60, 110, 200), (240, 200, 60)]))


def _wing(bk, x0, x1, y):
    """A long modern pit/paddock building with a swooping, wing-like roof (original design):
    a glass-fronted body whose roof rises from a thin leading edge to a thick, upswept tip."""
    s = bk.surf
    w = x1 - x0
    glass, glass_d = (46, 62, 80), (32, 44, 58)          # dark tinted glass (Nige)
    roof, roof_d = (84, 88, 96), (58, 60, 66)            # dark grey roof
    for k in range(w + 1):
        t = k / max(1, w)
        top = y - (5 + 6 * math.sin(math.pi * min(1.0, t * 1.15)) ** 1.2)   # swoop up then down
        th = 1 + int(2 * t)                                                  # roof thickens to the tip
        x = x0 + k
        pygame.draw.line(s, glass if (k // 3) % 4 else glass_d, (x, int(top) + th + 1), (x, y - 1))
        pygame.draw.line(s, roof, (x, int(top)), (x, int(top) + th))
        bk.px(x, int(top) + th + 1, roof_d)
        if k % 6 == 0:
            bk.px(x, y - 2, (60, 70, 84))                                    # pit garage doors
    pygame.draw.line(s, (90, 92, 98), (x0, y), (x1, y))
    # people at the glass: loose, uneven groups along the paddock-club windows, always below
    # the roof line (never on it)
    rnd = bk.rnd
    people = [(220, 40, 40), (240, 240, 240), (40, 120, 220), (250, 200, 40), (40, 170, 90), (250, 140, 40)]
    k = rnd.randint(2, 6)
    while k < w - 2:
        t = k / max(1, w)
        top = y - (5 + 6 * math.sin(math.pi * min(1.0, t * 1.15)) ** 1.2)
        under = int(top) + 1 + int(2 * t) + 2                 # first glass row under the roof
        for j in range(rnd.randint(2, 5)):
            px = x0 + k + j
            rows = [r for r in (y - 4, y - 3) if r >= under]
            if px < x1 - 1 and rows and rnd.random() < 0.8:
                bk.px(px, rnd.choice(rows), rnd.choice(people))
        k += rnd.randint(7, 16)
