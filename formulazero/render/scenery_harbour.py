"""Pixel-art scenery for the ``harbour`` style: a sunny harbour street circuit.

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


def draw(bk) -> None:
    """Paint the venue into the baker's surface. ``bk`` is venue._Baker."""
    from .venue import TRACK_W, H, circuit_colours

    rnd, s, scn = bk.rnd, bk.surf, bk.scn
    hw = bk.half

    # ------------------------------------------------------------------ ground: town paving, hill above
    for y in range(H):
        t = max(0.0, min(1.0, (110 - y) / 110))
        base = _mix(GROUND, HILL, t * 0.75)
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
        plazas.append((lm[0], lm[1] - 6, 17))
    gs = scn.get("grandstand_px", [0, 0, -100])

    def blocked(x, y, pad=0.0):
        if bk.near(x, y, clear + pad) or in_rects(x, y + 2):
            return True
        if any((x - px) ** 2 + (y - py) ** 2 < pr * pr for px, py, pr in plazas):
            return True
        if gs[0] - 4 <= x <= gs[1] + 4 and gs[2] - 14 <= y <= gs[2] + 4:
            return True
        return False

    sprites = []          # (base y, kind, args), painter-sorted
    boxes = []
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
        boxes.append(b)
        sprites.append((y, "house", (x, y, w, h)))
    taken = [(b[0], b[1], b[2], b[3]) for b in boxes]
    for _ in range(3000):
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
        sprites.append((lm[1], "landmark", (int(lm[0]), int(lm[1]))))
    sprites.sort(key=lambda t: t[0])
    for _, kind, a in sprites:
        {"house": _house, "pine": _pine, "cypress": _cypress, "palm": _palm,
         "landmark": _landmark}[kind](bk, *a)

    bk.posts(250, (255, 246, 210), (90, 92, 100))       # street lamps along the barriers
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
