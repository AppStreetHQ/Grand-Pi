"""Pixel-art scenery for the ``harbour-town`` and ``riviera`` styles: sunny harbour street circuits.

A marina full of moored yachts on pontoons, stone quays, a hillside town of pastel houses with
terracotta roofs, umbrella pines, cypresses and palms along the waterfront, a grand domed casino
hotel with its gardens, and superyachts at anchor out at sea. Drawn side-on / 3/4 like the other
venues, in one pass at 480x270; the hi-res track layer goes on top.

Layout hints come from ``render.scenery`` in track.json (all optional, in world pixels):

``water_px``     rectangles [x0, y0, x1, y1] that are water wherever the circuit isn't
``pontoons_px``  jetties [x, y, length] running right from the quay, yachts moored both sides
``anchored_px``  superyachts at anchor [x, y, length]
``landmark_px``  [x, y] base centre of the domed casino hotel and its garden
``plazas_px``    circles [x, y, r] kept free of buildings (squares, gardens)
``old_town_px``  polygon of an old walled town: sandstone flat-roofed houses inside, a crenellated
                 wall round it (left out where it would touch the circuit)
``round_tower_px`` [x, y] an old round stone tower (base centre)
``towers_px``    modern flame-shaped glass towers [x, y, height] (base centre)
``promenade_px`` [x0, x1, y] a seafront promenade with palms and lamps
``supercars_px`` parked supercars [x, y] (left end of the car, at road level), any not clear of
                 the circuit and its retirement bays are skipped
"""
from __future__ import annotations

import math

import pygame

GROUND = (184, 170, 142)            # warm limestone paving
GROUND_SPECKLE = [(176, 162, 134), (192, 178, 150), (180, 166, 138)]
HILL = (128, 146, 92)               # scrubby hillside green, towards the top of the screen
SEA = (34, 104, 160)
SEA_DEEP = (26, 86, 140)
SEA_GLINT = (120, 190, 230)
QUAY = (214, 204, 182)
QUAY_EDGE = (120, 112, 98)
PONTOON = (150, 112, 70)

FACADES = [(238, 216, 172), (236, 186, 146), (226, 160, 128), (244, 232, 206), (214, 182, 124),
           (246, 240, 228), (232, 200, 180), (206, 214, 196)]
ROOFS = [(178, 86, 60), (160, 74, 52), (190, 104, 70), (140, 64, 48)]
SHUTTERS = [(70, 122, 92), (60, 96, 140), (150, 90, 60)]
GLASS = (58, 82, 110)


def _shade(c, d):
    return tuple(max(0, min(255, v + d)) for v in c)


def _mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def draw(bk, variant: str = "harbour-town") -> None:
    """Paint the venue into the baker's surface. ``bk`` is venue._Baker.

    variant "harbour-town": low pastel houses with terracotta roofs and a small domed hotel.
    variant "riviera": tall apartment blocks with balconies stacked up the hill and a grand
    belle-epoque casino on its own square with gardens.
    """
    riviera = variant == "riviera"
    from .venue import TRACK_W, H, circuit_colours

    rnd, s, scn = bk.rnd, bk.surf, bk.scn
    hw = bk.half

    # ------------------------------------------------------------------ ground: town paving, hill above
    for y in range(H):
        t = max(0.0, min(1.0, (110 - y) / 110))
        base = _mix(GROUND, HILL, t * (0.9 if riviera else 0.75))
        pygame.draw.line(s, base, (0, y), (TRACK_W - 1, y))
    for _ in range(4500):
        x, y = rnd.randrange(TRACK_W), rnd.randrange(H)
        c = rnd.choice(GROUND_SPECKLE)
        t = max(0.0, min(1.0, (110 - y) / 110))
        s.set_at((x, y), _mix(c, _shade(HILL, -8), t * 0.75))

    # ------------------------------------------------------------------ water and quays
    rects = scn.get("water_px", [])
    quay_r = hw + 4.6           # paving/quay between the barrier cover and the water

    def in_rects(x, y):
        return any(x0 <= x < x1 and y0 <= y < y1 for x0, y0, x1, y1 in rects)

    water = set()
    for x0, y0, x1, y1 in rects:
        for y in range(max(0, y0), min(H, y1)):
            for x in range(max(0, x0), min(TRACK_W, x1)):
                if (x, y) not in water and not bk.near(x, y, quay_r):
                    water.add((x, y))
    for (x, y) in water:
        deep = (x * 3 + y * 5) % 11 == 0
        s.set_at((x, y), SEA_DEEP if deep else SEA)
    for (x, y) in water:                 # quay edges: stone lip with a dark waterline under it
        for dx, dy in ((0, -1), (-1, 0), (1, 0), (0, 1)):
            q = (x + dx, y + dy)
            if q not in water and 0 <= q[0] < TRACK_W and 0 <= q[1] < H:
                s.set_at(q, QUAY)
                if dy == -1:
                    s.set_at((x, y), QUAY_EDGE)
    for _ in range(len(water) // 40):     # wave glints
        x, y = rnd.choice(tuple(water)) if water else (0, 0)
        if (x + 1, y) in water and (x + 2, y) in water:
            pygame.draw.line(s, SEA_GLINT, (x, y), (x + rnd.randint(1, 2), y))

    # ------------------------------------------------------------------ marina: pontoons and yachts
    boats = []
    for x, y, length in scn.get("pontoons_px", []):
        pygame.draw.line(s, PONTOON, (x, y), (x + length, y))
        pygame.draw.line(s, _shade(PONTOON, -30), (x, y + 1), (x + length, y + 1))
        for px in range(x + 3, x + length, 6):
            s.set_at((px, y + 1), _shade(PONTOON, -50))    # piles
        bx = x + 2
        while bx < x + length - 6:
            L = rnd.choice([7, 8, 9, 10, 11])
            if bx + L > x + length:
                break
            for side in (-1, 1):
                if rnd.random() < 0.85:
                    by = y - 2 if side < 0 else y + 5
                    boats.append((bx + rnd.randint(0, 1), by, L, rnd.random() < 0.35))
            bx += L + rnd.randint(1, 3)
    for x, y, L in scn.get("anchored_px", []):
        boats.append((x, y, L, False))
    boats.sort(key=lambda b: b[1])
    for x, y, L, sail in boats:
        _yacht(bk, x, y, L, sail, rnd)

    # ------------------------------------------------------------------ the circuit itself
    bk.circuit(**circuit_colours(bk.track))

    # ------------------------------------------------------------------ buildings, trees, landmark
    clear = hw + 5.5
    plazas = [tuple(p) for p in scn.get("plazas_px", [])]
    lm = scn.get("landmark_px")
    if lm:
        plazas.append((lm[0], lm[1] - 8, 27) if riviera else (lm[0], lm[1] - 6, 17))
    gs = scn.get("grandstand_px", [0, 0, -100])
    cars = [(int(cx), int(cy)) for cx, cy in scn.get("supercars_px", [])
            if not any(bk.near(cx + dx, cy - 1, hw + 4) for dx in (0, 4, 8))]
    plazas += [(cx + 4, cy - 1, 6) for cx, cy in cars]
    towers = scn.get("towers_px", [])
    keep_out = [(tx - 9, ty - th - 6, tx + 9, ty + 2) for tx, ty, th in towers]
    rt = scn.get("round_tower_px")
    if rt:
        keep_out.append((rt[0] - 7, rt[1] - 20, rt[0] + 7, rt[1] + 2))
    prom = scn.get("promenade_px")
    if prom:
        keep_out.append((prom[0], prom[2] - 12, prom[1], prom[2] + 3))
    old = [tuple(p) for p in scn.get("old_town_px", [])]

    def in_old(x, y):
        inside = False
        for (x0, y0), (x1, y1) in zip(old, old[1:] + old[:1]):
            if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
                inside = not inside
        return inside

    if old:                     # sandstone paving inside the walls
        pygame.draw.polygon(s, (204, 184, 140), old)
        for _ in range(1500):
            x, y = rnd.randrange(TRACK_W), rnd.randrange(H)
            if in_old(x, y) and not bk.near(x, y, hw + 3.5):
                s.set_at((x, y), rnd.choice([(196, 176, 132), (212, 192, 150)]))
        bk.circuit(**circuit_colours(bk.track))   # the circuit back on top of the paving

    def blocked(x, y, pad=0.0):
        if bk.near(x, y, clear + pad) or in_rects(x, y + 2):
            return True
        if any((x - px) ** 2 + (y - py) ** 2 < pr * pr for px, py, pr in plazas):
            return True
        if gs[0] - 4 <= x <= gs[1] + 4 and gs[2] - 14 <= y <= gs[2] + 4:
            return True
        if any(a <= x <= c and b <= y <= d for a, b, c, d in keep_out):
            return True
        if old and abs(in_old(x, y) - in_old(x, y + 3)):   # keep houses off the wall line
            return True
        return False

    sprites = []          # (base y, kind, args), painter-sorted
    boxes = []
    if riviera:
        _apartments(bk, blocked, sprites, boxes)
    else:
        for _ in range(2600):
            w = rnd.choice([7, 8, 9, 10, 11, 12, 14])
            h = rnd.choice([7, 8, 9, 10, 11, 12, 14, 16])
            x, y = rnd.randint(1, TRACK_W - w - 1), rnd.randint(4, H - 2)   # y = base (street level)
            corners = [(x, y), (x + w, y), (x, y - h), (x + w, y - h), (x + w / 2, y - h / 2)]
            if any(blocked(cx, cy) for cx, cy in corners):
                continue
            b = (x, y - h, x + w, y)
            if any(not (b[2] + 1 < o[0] or b[0] > o[2] + 1 or b[3] < o[1] + 4 or b[1] + 4 > o[3]) for o in boxes):
                continue
            if old and in_old(x, y) != in_old(x + w, y - h):
                continue
            boxes.append(b)
            sprites.append((y, "oldhouse" if old and in_old(x, y) else "house", (x, y, w, h)))
    taken = [(b[0], b[3] - 5, b[2], b[3]) for b in boxes] if riviera else [tuple(b) for b in boxes]
    for _ in range(1400 if riviera else 3000):
        x, y = rnd.uniform(2, TRACK_W - 3), rnd.uniform(6, H - 2)
        kind = rnd.choices(["pine", "cypress", "palm"], weights=[3, 3, 2 if y > 120 else 0.5])[0]
        hgt = {"pine": 7, "cypress": 11, "palm": 9}[kind]
        if blocked(x, y, -1.5) or blocked(x, y - hgt, -1.5):
            continue
        if any(b[0] - 2 <= x <= b[2] + 2 and b[1] - 2 <= y <= b[3] + 1 for b in taken):
            continue
        taken.append((x - 2, y - hgt, x + 2, y))
        sprites.append((y, kind, (int(x), int(y))))
    if lm:
        sprites.append((lm[1], "casino" if riviera else "landmark", (int(lm[0]), int(lm[1]))))
    for tx, ty, th in towers:
        sprites.append((ty, "flame", (int(tx), int(ty), int(th))))
    if rt:
        sprites.append((rt[1], "roundtower", (int(rt[0]), int(rt[1]))))
    if prom:
        for k, px in enumerate(range(prom[0] + 3, prom[1], 9)):
            if not bk.near(px, prom[2] - 4, hw + 5):
                sprites.append((prom[2], "palm" if k % 2 == 0 else "lamp", (px, prom[2])))
    for i, (cx, cy) in enumerate(cars):
        sprites.append((cy + 0.5, "supercar", (cx, cy, SUPERCAR_COLOURS[(i * 3) % len(SUPERCAR_COLOURS)])))
    sprites.sort(key=lambda t: t[0])
    for _, kind, a in sprites:
        {"house": _house, "block": _block, "pine": _pine, "cypress": _cypress, "palm": _palm,
         "landmark": _landmark, "casino": _casino, "supercar": _supercar, "oldhouse": _oldhouse,
         "flame": _flame_tower, "roundtower": _round_tower, "lamp": _lamp}[kind](bk, *a)
    if old:
        _walls(bk, old)

    bk.posts(250, (255, 246, 210), (90, 92, 100))       # street lamps along the barriers
    bk.fans()                                           # spectators along the barriers
    bk.grandstand(roof=(30, 120, 190))
    bk.start_finish()


# ---------------------------------------------------------------------- sprites
def _yacht(bk, x, y, L, sail, rnd):
    """Side-on motor yacht (or sailing boat) floating at (x, y) = left end of the waterline."""
    hull = rnd.choice([(250, 250, 252), (246, 246, 240), (236, 240, 246), (30, 40, 60)])
    trim = (40, 60, 110) if hull[0] > 100 else (220, 200, 150)
    bk.px(x + 1, y + 1, (20, 70, 120))                               # reflection under the bow
    pygame.draw.line(bk.surf, (20, 70, 120), (x + 1, y + 1), (x + L - 2, y + 1))
    pygame.draw.line(bk.surf, _shade(hull, -40), (x + 1, y), (x + L - 1, y))   # waterline shadow
    pygame.draw.line(bk.surf, hull, (x, y - 1), (x + L, y - 1))       # hull, bow at the right
    bk.px(x + L + 1, y - 2, hull)
    pygame.draw.line(bk.surf, hull, (x, y - 2), (x + L, y - 2))
    pygame.draw.line(bk.surf, trim, (x + 1, y - 1), (x + L - 2, y - 1))
    if sail:
        pygame.draw.line(bk.surf, (230, 230, 230), (x + L // 2, y - 3), (x + L // 2, y - 3 - L))
        pygame.draw.line(bk.surf, (250, 250, 250), (x + L // 2 + 1, y - 4), (x + L - 1, y - 4))
    else:
        cab = max(3, L // 2)
        cx = x + 2
        pygame.draw.line(bk.surf, hull, (cx, y - 3), (cx + cab, y - 3))
        pygame.draw.line(bk.surf, (60, 80, 110), (cx + 1, y - 3), (cx + cab - 1, y - 3))
        if L >= 10:
            pygame.draw.line(bk.surf, hull, (cx + 1, y - 4), (cx + cab - 2, y - 4))
            bk.px(cx + 2, y - 5, (200, 40, 40))                        # flag/radar


def _house(bk, x, y, w, h):
    rnd = bk.rnd
    face = rnd.choice(FACADES)
    roof = rnd.choice(ROOFS)
    sh = rnd.choice(SHUTTERS)
    top = y - h
    pygame.draw.rect(bk.surf, face, (x, top + 2, w + 1, h - 1))
    pygame.draw.line(bk.surf, _shade(face, -36), (x + w, top + 2), (x + w, y))          # shade side
    pygame.draw.line(bk.surf, _shade(face, -20), (x, y), (x + w, y))                     # street line
    # terracotta roof: two rows, ridge highlight, slight overhang
    pygame.draw.line(bk.surf, roof, (x - 1, top + 1), (x + w + 1, top + 1))
    pygame.draw.line(bk.surf, _shade(roof, 26), (x, top), (x + w, top))
    for wy in range(top + 4, y - 1, 3):
        for wx in range(x + 2, x + w - 1, 3):
            r = rnd.random()
            if r < 0.55:
                bk.px(wx, wy, GLASS)
                if r < 0.25:
                    bk.px(wx - 1, wy, sh)
                    bk.px(wx + 1, wy, sh)
    if w >= 9 and h >= 10 and rnd.random() < 0.4:                     # shop awning at street level
        aw = rnd.choice([(200, 50, 50), (40, 110, 170), (60, 140, 90), (230, 180, 40)])
        for ax in range(x + 1, x + w):
            bk.px(ax, y - 2, aw if ax % 2 else (246, 246, 246))
    else:
        bk.px(x + w // 2, y - 1, _shade(face, -70))                     # door


def _pine(bk, x, y):
    """Umbrella (stone) pine: a flat, wide canopy on a thin trunk."""
    pygame.draw.line(bk.surf, (110, 80, 54), (x, y), (x, y - 3))
    c = (52, 96, 50)
    pygame.draw.ellipse(bk.surf, c, (x - 4, y - 7, 9, 4))
    pygame.draw.line(bk.surf, _shade(c, 30), (x - 2, y - 7), (x + 1, y - 7))
    bk.px(x + 3, y - 5, _shade(c, -20))
    bk.px(x - 1, y - 2, (150, 136, 110))   # shadow on the paving


def _cypress(bk, x, y):
    dark, mid, light = (30, 70, 40), (40, 88, 48), (70, 120, 64)
    for k in range(10):
        half = 1 if 2 <= k <= 6 else 0
        for dx in range(-half, half + 1):
            bk.px(x + dx, y - 1 - k, dark if dx > 0 else mid)
        if half:
            bk.px(x - 1, y - 1 - k, light if k % 2 else mid)
    bk.px(x, y - 11, mid)
    bk.px(x, y, (110, 80, 54))


def _palm(bk, x, y):
    trunk = (140, 104, 70)
    lean = bk.rnd.choice([-1, 1])
    for k in range(7):
        bk.px(x + (lean if k > 4 else 0), y - k, trunk if k % 2 else _shade(trunk, -20))
    tx, ty = x + lean, y - 7
    leaf, leaf_d = (60, 140, 60), (40, 104, 44)
    for dx, dy in ((-3, 1), (-2, 0), (-1, 0), (1, 0), (2, 0), (3, 1), (-2, -1), (2, -1), (0, -1),
                   (-4, 2), (4, 2)):
        bk.px(tx + dx, ty + dy, leaf if dy <= 0 else leaf_d)
    bk.px(tx, ty + 1, (110, 80, 40))       # coconuts


def _landmark(bk, x, y):
    """A grand domed casino hotel (Belle Epoque-ish, fictional) behind a garden with a fountain."""
    s = bk.surf
    stone, shade, trim = (244, 232, 206), (214, 196, 166), (200, 170, 110)
    copper, copper_hi = (96, 170, 150), (150, 210, 190)
    # garden in front: lawn, flower beds, round fountain
    pygame.draw.ellipse(s, (88, 150, 70), (x - 15, y - 4, 31, 10))
    pygame.draw.ellipse(s, (110, 170, 84), (x - 13, y - 3, 27, 7))
    pygame.draw.circle(s, QUAY, (x, y + 1), 3)
    pygame.draw.circle(s, (80, 160, 220), (x, y + 1), 2)
    bk.px(x, y, (230, 250, 255))
    for fx in (-10, -7, 7, 10):
        bk.px(x + fx, y, (230, 70, 110))
        bk.px(x + fx, y + 2, (250, 200, 60))
    # main block with two corner towers and a central dome
    top = y - 18
    pygame.draw.rect(s, stone, (x - 13, top + 6, 27, 12))
    pygame.draw.line(s, shade, (x + 13, top + 6), (x + 13, y - 6))
    pygame.draw.line(s, trim, (x - 13, top + 6), (x + 13, top + 6))
    for wx in range(x - 11, x + 12, 3):
        for wy in (top + 9, top + 13):
            bk.px(wx, wy, GLASS)
            bk.px(wx, wy + 1, GLASS)
    for tx in (x - 13, x + 10):
        pygame.draw.rect(s, stone, (tx, top + 2, 4, 5))
        pygame.draw.line(s, copper, (tx, top + 1), (tx + 3, top + 1))
        bk.px(tx + 1, top, copper_hi)
        bk.px(tx + 2, top, copper)
    pygame.draw.ellipse(s, copper, (x - 5, top - 2, 11, 9))
    pygame.draw.line(s, copper_hi, (x - 3, top - 1), (x - 1, top - 1))
    pygame.draw.line(s, stone, (x - 5, top + 5), (x + 5, top + 5))
    bk.px(x, top - 3, (250, 210, 80))
    # entrance and steps
    pygame.draw.rect(s, (120, 90, 50), (x - 2, y - 9, 5, 3))
    pygame.draw.line(s, QUAY, (x - 4, y - 6), (x + 4, y - 6))


# ---------------------------------------------------------------------- riviera
APT_FACES = [(242, 232, 206), (236, 222, 186), (226, 196, 140), (248, 246, 238), (240, 214, 186),
             (232, 206, 196), (220, 210, 180), (246, 238, 220)]
APT_GLASS = [(64, 84, 108), (70, 104, 132), (54, 70, 92)]


def _apartments(bk, blocked, sprites, boxes):
    """Dense tall apartment blocks. Overlap freely up the hill (drawn back to front by base y), but
    no two share a footprint, so each block's street front shows."""
    from .venue import TRACK_W, H
    rnd = bk.rnd
    for _ in range(9000):
        w = rnd.choice([8, 9, 10, 11, 12, 13, 14, 16, 18])
        h = rnd.choice([14, 16, 18, 20, 22, 24, 26, 30])
        x, y = rnd.randint(1, TRACK_W - w - 1), rnd.randint(6, H - 2)
        pts = [(x, y), (x + w, y), (x, y - h), (x + w, y - h), (x + w / 2, y - h / 2),
               (x, y - h / 2), (x + w, y - h / 2), (x + w / 2, y), (x + w / 2, y - h)]
        if any(blocked(cx, cy) for cx, cy in pts):
            continue
        # footprint: the bottom 6 px of the facade must not overlap another block's footprint
        if any(not (x + w + 1 < o[0] or x > o[2] + 1 or y < o[3] - 6 or y - 6 > o[3]) for o in boxes):
            continue
        # don't bury an earlier block completely behind this one
        if any(o[0] >= x and o[2] <= x + w and o[1] >= y - h and o[3] <= y for o in boxes):
            continue
        boxes.append((x, y - h, x + w, y))
        sprites.append((y, "block", (x, y, w, h)))


def _block(bk, x, y, w, h):
    """A Riviera apartment block, side-on: flat roof with a terrace, rows of balconies."""
    rnd = bk.rnd
    s = bk.surf
    face = rnd.choice(APT_FACES)
    glass = rnd.choice(APT_GLASS)
    modern = rnd.random() < 0.3
    top = y - h
    pygame.draw.rect(s, face, (x, top + 1, w + 1, h))
    pygame.draw.line(s, _shade(face, -38), (x + w, top + 1), (x + w, y))           # shaded side
    pygame.draw.line(s, _shade(face, -60), (x, y), (x + w, y))
    # flat roof: parapet, terrace bits (plant pots, parasols, a pool on the big ones)
    pygame.draw.line(s, _shade(face, 14), (x, top), (x + w, top))
    pygame.draw.line(s, _shade(face, -24), (x, top + 1), (x + w, top + 1))
    if w >= 14 and rnd.random() < 0.35:
        pygame.draw.line(s, (90, 200, 230), (x + 3, top), (x + 7, top))
    elif rnd.random() < 0.5:
        px = x + rnd.randint(2, w - 2)
        col = rnd.choice([(230, 70, 60), (250, 250, 250), (40, 120, 190), (240, 190, 50)])
        bk.px(px - 1, top - 1, col)
        bk.px(px, top - 1, col)
        bk.px(px + 1, top - 1, col)
    # ground floor: shop fronts and awnings
    gf = y - 3
    aw = rnd.choice([(200, 50, 50), (40, 110, 170), (60, 140, 90), (230, 180, 40), (250, 250, 250)])
    for ax in range(x + 1, x + w):
        bk.px(ax, gf, aw if ax % 2 else _shade(aw, -30))
        bk.px(ax, gf + 1, (40, 44, 52) if ax % 3 else _shade(face, -50))
    # floors: windows on one row, balcony slab and railing on the next, every 3 px
    rail = (250, 250, 250) if not modern else (150, 200, 220)
    for fy in range(top + 3, gf - 1, 3):
        for wx in range(x + 1, x + w):
            if wx % 2 == 0 or modern:
                bk.px(wx, fy, glass)
            if rnd.random() < 0.06:
                bk.px(wx, fy, (250, 220, 140))       # a lit or sunlit window
        if fy + 1 < gf - 1:
            pygame.draw.line(s, rail, (x + 1, fy + 1), (x + w - 1, fy + 1))
            bk.px(x + w, fy + 1, _shade(rail, -60))   # balcony shadow on the side
    if not modern and rnd.random() < 0.5:           # striped awnings on some balconies
        c = rnd.choice([(60, 130, 90), (200, 80, 60), (60, 100, 160)])
        fy = top + 3 + 3 * rnd.randint(0, max(0, (gf - top - 6) // 3))
        for wx in range(x + 1, x + w, 2):
            bk.px(wx, fy - 1, c)


def _casino(bk, x, y):
    """A grand belle-epoque casino (fictional) facing a square with a fountain and gardens.
    (x, y) is the centre of the square's far edge, at the casino's front steps."""
    s = bk.surf
    stone, stone_d, stone_l = (246, 236, 212), (214, 198, 168), (255, 250, 236)
    trim = (206, 176, 112)
    roof, roof_l = (92, 112, 118), (128, 150, 156)          # slate-grey mansard
    copper, copper_l = (92, 168, 148), (150, 212, 192)
    # the square: pale paving, lawns, flower beds, palms, fountain
    pygame.draw.ellipse(s, (226, 218, 198), (x - 26, y - 2, 53, 20))
    for gx in (-18, 12):
        pygame.draw.rect(s, (84, 150, 70), (x + gx, y + 4, 7, 9))
        pygame.draw.rect(s, (104, 168, 84), (x + gx + 1, y + 5, 5, 7))
        for k in range(0, 7, 2):
            bk.px(x + gx + 1 + k % 5, y + 5 + k, (230, 70, 110))
            bk.px(x + gx + 2 + (k + 2) % 4, y + 6 + k, (250, 210, 70))
    pygame.draw.circle(s, (200, 190, 170), (x, y + 9), 5)
    pygame.draw.circle(s, (80, 160, 220), (x, y + 9), 4)
    pygame.draw.circle(s, (140, 200, 236), (x, y + 9), 2)
    bk.px(x, y + 7, (240, 250, 255))
    bk.px(x, y + 8, (240, 250, 255))
    for px in (-24, -22, 22, 24):
        _palm(bk, x + px, y + 10)
    # main facade
    top = y - 20
    pygame.draw.rect(s, stone, (x - 18, top + 6, 37, 15))
    pygame.draw.line(s, stone_d, (x + 18, top + 6), (x + 18, y))
    pygame.draw.line(s, trim, (x - 18, top + 11), (x + 18, top + 11))          # cornice band
    pygame.draw.line(s, trim, (x - 18, top + 6), (x + 18, top + 6))
    for wx in range(x - 16, x + 17, 3):                                         # arched windows
        if abs(wx - x) <= 3:
            continue
        bk.px(wx, top + 8, GLASS)
        bk.px(wx, top + 9, GLASS)
        bk.px(wx, top + 13, GLASS)
        bk.px(wx, top + 14, GLASS)
        bk.px(wx, top + 15, GLASS)
        bk.px(wx, top + 7, stone_l)
    pygame.draw.rect(s, roof, (x - 17, top + 3, 35, 3))                        # mansard roof
    pygame.draw.line(s, roof_l, (x - 17, top + 3), (x + 17, top + 3))
    for dx in range(-15, 16, 4):
        bk.px(x + dx, top + 4, stone_l)                                         # dormers
    # two corner pavilions with copper cupolas
    for tx in (x - 21, x + 16):
        pygame.draw.rect(s, stone, (tx, top + 1, 6, 20))
        pygame.draw.line(s, stone_d, (tx + 5, top + 1), (tx + 5, y))
        pygame.draw.ellipse(s, copper, (tx, top - 3, 6, 6))
        pygame.draw.line(s, copper_l, (tx + 1, top - 2), (tx + 2, top - 2))
        bk.px(tx + 2, top - 4, (250, 210, 80))
        for wy in (top + 5, top + 9, top + 14):
            bk.px(tx + 2, wy, GLASS)
            bk.px(tx + 2, wy + 1, GLASS)
    # central entrance pavilion, clock and dome
    pygame.draw.rect(s, stone_l, (x - 4, top + 2, 9, 19))
    pygame.draw.ellipse(s, copper, (x - 5, top - 5, 11, 9))
    pygame.draw.line(s, copper_l, (x - 3, top - 4), (x - 1, top - 4))
    pygame.draw.line(s, stone_l, (x - 5, top), (x + 5, top))
    bk.px(x, top - 6, (250, 210, 80))
    pygame.draw.circle(s, (250, 246, 230), (x, top + 5), 2)
    bk.px(x, top + 5, (60, 50, 40))
    pygame.draw.rect(s, (120, 86, 46), (x - 2, y - 7, 5, 6))                    # doors
    pygame.draw.line(s, (236, 220, 140), (x - 2, y - 7), (x + 2, y - 7))
    pygame.draw.line(s, (200, 190, 170), (x - 6, y), (x + 6, y))                # steps
    pygame.draw.line(s, (230, 222, 204), (x - 5, y - 1), (x + 5, y - 1))


SUPERCAR_COLOURS = [(255, 40, 30), (255, 200, 0), (255, 120, 0), (40, 200, 90), (30, 150, 255),
                    (240, 240, 245), (20, 22, 28), (200, 40, 200)]


def _supercar(bk, x, y, body):
    """A generic, unbadged mid-engined supercar, side-on, 9 px long, nose to the right."""
    dark = _shade(body, -70)
    hi = _shade(body, 60)
    glass = (40, 56, 76)
    # low wedge: body line, sloping roof and windscreen, wheels
    for dx in range(0, 9):
        bk.px(x + dx, y - 1, body)
    for dx in range(1, 8):
        bk.px(x + dx, y - 2, body if dx not in (3, 4, 5) else glass)
    bk.px(x + 3, y - 3, hi)
    bk.px(x + 4, y - 3, body)
    bk.px(x, y - 2, dark)                    # rear wing
    bk.px(x, y - 3, dark)
    bk.px(x + 1, y - 3, dark)
    bk.px(x + 8, y - 1, (255, 250, 220))     # headlight
    bk.px(x, y - 1, (200, 30, 30))           # tail light
    for wx in (x + 1, x + 6):                # wheels
        bk.px(wx, y, (18, 18, 22))
        bk.px(wx + 1, y, (60, 60, 66))
    for dx in range(0, 9):                   # shadow on the paving
        if bk.surf.get_at((x + dx, y + 1))[:3] != (18, 18, 22):
            bk.px(x + dx, y + 1, _shade(tuple(bk.surf.get_at((x + dx, y + 1)))[:3], -30))


# ---------------------------------------------------------------------- caspian-ish extras
SAND = [(214, 190, 140), (206, 180, 128), (222, 200, 154), (198, 172, 122)]
WALL, WALL_D, WALL_L = (190, 160, 108), (150, 122, 80), (226, 204, 156)


def _oldhouse(bk, x, y, w, h):
    """Old-town house: sandstone, flat roof, small deep windows, the odd wooden balcony."""
    rnd = bk.rnd
    face = rnd.choice(SAND)
    h = min(h, 11)
    top = y - h
    pygame.draw.rect(bk.surf, face, (x, top + 1, w + 1, h))
    pygame.draw.line(bk.surf, _shade(face, -34), (x + w, top + 1), (x + w, y))
    pygame.draw.line(bk.surf, _shade(face, 22), (x, top), (x + w, top))
    pygame.draw.line(bk.surf, _shade(face, -50), (x, y), (x + w, y))
    for wy in range(top + 3, y - 1, 3):
        for wx in range(x + 2, x + w - 1, 3):
            if rnd.random() < 0.5:
                bk.px(wx, wy, (70, 52, 36))
    if w >= 9 and rnd.random() < 0.4:
        by = top + 3
        pygame.draw.line(bk.surf, (120, 76, 44), (x + 2, by + 1), (x + w - 2, by + 1))
    bk.px(x + w // 2, y - 1, (90, 60, 36))


def _walls(bk, poly):
    """Crenellated old-town wall along the polygon, gaps where it would meet the circuit."""
    hw = bk.half
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        L = max(1, int(math.hypot(x1 - x0, y1 - y0)))
        for k in range(L + 1):
            x, y = x0 + (x1 - x0) * k / L, y0 + (y1 - y0) * k / L
            if bk.near(x, y, hw + 4.5):
                continue
            bk.px(x, y, WALL)
            bk.px(x, y - 1, WALL_L)
            bk.px(x, y + 1, WALL_D)
            if k % 3 == 0:
                bk.px(x, y - 2, WALL_L)                  # merlons
        if not bk.near(x0, y0, hw + 6):                  # a squat bastion at each corner
            pygame.draw.circle(bk.surf, WALL_D, (x0, y0 + 1), 3)
            pygame.draw.circle(bk.surf, WALL, (x0, y0), 3)
            bk.px(x0 - 1, y0 - 2, WALL_L)


def _round_tower(bk, x, y):
    """An old round stone tower (fictional), 9 px wide, with a flag."""
    s = bk.surf
    for k in range(18):
        half = 4
        row = y - k
        for dx in range(-half, half + 1):
            c = WALL if dx < 2 else WALL_D
            if dx == -half:
                c = WALL_L
            if k % 4 == 0 and dx % 2:
                c = _shade(c, -14)                       # stone courses
            bk.px(x + dx, row, c)
    for dx in range(-4, 5, 2):
        bk.px(x + dx, y - 18, WALL_L)                    # crenellations
    bk.px(x, y - 8, (60, 44, 30))
    bk.px(x, y - 13, (60, 44, 30))
    pygame.draw.line(s, (120, 110, 100), (x, y - 19), (x, y - 24))
    for fx in range(1, 4):
        bk.px(x + fx, y - 24, (40, 140, 200))
        bk.px(x + fx, y - 23, (220, 40, 40))
        bk.px(x + fx, y - 22, (40, 160, 80))


def _flame_tower(bk, x, y, h):
    """A modern glass tower shaped like a tongue of flame: wide base, curving to a pointed tip."""
    glass, glass_d, glass_l = (70, 130, 190), (44, 88, 140), (150, 200, 236)
    glow = (255, 150, 50)
    lean = 1 if (x // 7) % 2 else -1
    for k in range(h):
        t = k / max(1, h - 1)                            # 0 at the base, 1 at the tip
        half = 6.0 * (1 - t ** 1.6) + 0.4
        cx = x + lean * 3.0 * math.sin(t * math.pi * 0.9) * t
        x0, x1 = int(round(cx - half)), int(round(cx + half))
        for xx in range(x0, x1 + 1):
            c = glass_d if xx > cx + half * 0.3 else glass
            if xx == x0:
                c = glass_l
            if k % 3 == 0 and x0 < xx < x1:
                c = _shade(c, -12)                       # floor lines
            bk.px(xx, y - k, c)
        if k % 5 == 2:
            bk.px(x1, y - k, glow)                       # a warm sunset glint on the edge
    pygame.draw.line(bk.surf, (60, 64, 76), (x - 6, y + 1), (x + 6, y + 1))


def _lamp(bk, x, y):
    for k in range(6):
        bk.px(x, y - k, (70, 74, 84))
    bk.px(x - 1, y - 6, (255, 240, 190))
    bk.px(x + 1, y - 6, (255, 240, 190))
