"""Scenery for a fast circuit in an old royal park in Italy (style "royal-park"): late-summer
lawns, groves of broad park trees, rows of dark cypresses, an ochre villa with a red-tiled roof
and a formal garden with a fountain, a disused concrete banking from the circuit's early days with
the tifosi packed along its lip waving the tricolore, and grandstands awash with red.
Original art, inspired by feel only.

Hints in track.json render.scenery (all in 480x270 map px):

``villa_px``     [x0, x1, y] the villa, side-on: façade from x0 to x1 standing on y
``garden_px``    [x0, y0, x1, y1] a formal garden: clipped hedges, gravel paths, a fountain
``banking_px``   [x, y, r, a0, a1] the old banking: an arc of concrete about centre (x, y), radius
                 r, from angle a0 to a1 (degrees, 0 = east, clockwise on screen, 0..360); the crowd stands
                 on the outer lip, so put the centre on the far side from the track it watches
``cypresses_px`` [[x0, y0, x1, y1], ...] avenues of cypresses, planted along each line
``woods_px``     [[x0, y0, x1, y1], ...] soft-edged groves of park trees
``trees``        how many park trees to scatter elsewhere (default 120)
``flags_px``     [[x, y], ...] big tricolore flags on poles (base point)
``stands_px``    extra grandstands as in the airfield style: [x0, x1, y] or [x, y0, y1, "v"]
"""
from __future__ import annotations

import math

import pygame

GRASS = (118, 156, 72)
GRASS_D = (104, 142, 64)
GRASS_L = (134, 168, 82)
TREE = [(56, 104, 50), (66, 114, 54), (48, 94, 46), (74, 120, 56)]
CYPRESS, CYPRESS_D = (40, 74, 44), (28, 56, 34)
OCHRE, OCHRE_D, OCHRE_L = (226, 176, 98), (196, 146, 76), (240, 204, 140)
TILE, TILE_D = (186, 82, 56), (150, 62, 44)
GRAVEL = (214, 202, 176)
HEDGE, HEDGE_D = (58, 108, 52), (44, 88, 42)
CONCRETE, CONCRETE_D, CONCRETE_L = (176, 172, 162), (140, 136, 128), (206, 202, 192)
VERDE, BIANCO, ROSSO = (0, 146, 70), (244, 244, 240), (206, 43, 55)
TIFOSI = [ROSSO, ROSSO, ROSSO, (240, 200, 60), BIANCO, VERDE, (230, 60, 60), (40, 40, 50)]


def banking_box(b):
    """Bounding box (x0, y0, x1, y1) of the banking and its crowd, for labels and the radio box."""
    x, y, r, a0, a1 = b
    pts = [(x + math.cos(math.radians(a)) * rr, y + math.sin(math.radians(a)) * rr)
           for a in range(int(a0), int(a1) + 1, 5) for rr in (r - 6, r + 10)]
    return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))


def _shade(c, d):
    return tuple(max(0, min(255, v + d)) for v in c)


def _mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def draw(bk) -> None:
    from .venue import TRACK_W, H, circuit_colours, moved_flag_posts
    rnd, s, scn = bk.rnd, bk.surf, bk.scn
    hw = bk.half

    # ------------------------------------------------------------------ lawns
    for y in range(H):
        for x in range(TRACK_W):
            v = math.sin(x * 0.05 + y * 0.03) + 0.7 * math.sin(x * 0.017 - y * 0.06 + 2.1)
            s.set_at((x, y), GRASS_L if v > 1.0 else GRASS_D if v < -0.8 else GRASS)
    for _ in range(5000):
        x, y = rnd.randrange(TRACK_W), rnd.randrange(H)
        s.set_at((x, y), _shade(tuple(s.get_at((x, y)))[:3], rnd.choice([-8, 8])))

    keep = []
    garden = scn.get("garden_px")
    if garden:
        _garden(bk, *garden)
        keep.append((garden[0] - 3, garden[1] - 2, garden[2] + 3, garden[3] + 3))
    bank = scn.get("banking_px")
    if bank:
        _banking(bk, *bank)

    # ------------------------------------------------------------------ the circuit
    bk.circuit(**circuit_colours(bk.track))

    villa = scn.get("villa_px")
    if villa:
        keep.append((villa[0] - 4, villa[2] - 30, villa[1] + 6, villa[2] + 3))
    gs = scn.get("grandstand_px")
    if gs:
        keep.append((gs[0] - 3, gs[2] - 13, gs[1] + 3, gs[2] + 3))
    stands = scn.get("stands_px", [])
    for st in stands:
        if len(st) == 4:
            keep.append((st[0] - 3, st[1] - 3, st[0] + 12, st[2] + 3))
        else:
            keep.append((st[0] - 3, st[2] - 13, st[1] + 3, st[2] + 14))
    for fx, fy in moved_flag_posts(bk.proj).values():
        keep.append((fx - 6, fy - 8, fx + 6, fy + 5))
    flags = [tuple(f) for f in scn.get("flags_px", [])]
    for fx, fy in flags:
        keep.append((fx - 2, fy - 14, fx + 12, fy + 2))

    if bank:                                   # no trees between the banking crowd and the track
        bx0, by0, bx1, by1 = banking_box(bank)
        keep.append((min(bx0, bank[0]), by0, max(bx1, bank[0]), by1))

    def on_bank(x, y, pad):
        if not bank:
            return False
        bx, by, r, a0, a1 = bank
        d = math.hypot(x - bx, y - by)
        a = math.degrees(math.atan2(y - by, x - bx)) % 360
        return abs(d - r) < 7 + pad and a0 - 8 <= a <= a1 + 8

    def free(x, y, pad=0.0):
        if bk.near(x, y, hw + 5.5 + pad) or not (2 <= x < TRACK_W - 2 and 10 <= y < H):
            return False
        if any(a <= x <= c and b <= y <= d for a, b, c, d in keep):
            return False
        return not on_bank(x, y, pad + 4)

    # ------------------------------------------------------------------ trees
    sprites = []
    taken: list[tuple[float, float]] = []

    def plant(x, y, kind, gap=5):
        if free(x, y) and free(x, y - 7) and not any(abs(x - a) < gap and abs(y - b) < 4 for a, b in taken):
            taken.append((x, y))
            sprites.append((y, kind, (int(x), int(y))))
            return True
        return False

    for x0, y0, x1, y1 in scn.get("cypresses_px", []):       # avenues: evenly along each line
        n = max(1, int(math.hypot(x1 - x0, y1 - y0) / 5))
        for k in range(n + 1):
            plant(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n, "cypress", gap=3)
    for x0, y0, x1, y1 in scn.get("woods_px", []):
        cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
        for _ in range((x1 - x0) * (y1 - y0) // 28):
            a, d = rnd.uniform(0, 2 * math.pi), math.sqrt(rnd.random()) * rnd.uniform(0.8, 1.05)
            plant(cx + math.cos(a) * rx * d, cy + math.sin(a) * ry * d,
                  "cypress" if rnd.random() < 0.08 else "tree")
    placed = 0
    for _ in range(scn.get("trees", 120) * 5):              # park trees dotted in loose clumps
        if placed >= scn.get("trees", 120):
            break
        hx, hy = rnd.uniform(6, TRACK_W - 6), rnd.uniform(14, H - 4)
        for _ in range(rnd.randint(1, 4)):
            placed += plant(hx + rnd.uniform(-7, 7), hy + rnd.uniform(-4, 4), "tree")
    if villa:
        sprites.append((villa[2], "villa", tuple(villa)))
    sprites.sort(key=lambda t: t[0])
    for _, kind, a in sprites:
        {"tree": _tree, "cypress": _cypress, "villa": _villa, "flag": _flag}[kind](bk, *a)

    # ------------------------------------------------------------------ the tifosi
    if bank:
        _bank_crowd(bk, *bank)
    for fx, fy in flags:                                    # big flags wave above the crowd
        _flag(bk, fx, fy)
    bk.fans(colours=TIFOSI, keep=keep)
    for st in stands:
        if len(st) == 4:
            bk.stand(st[0], st[1], st[2], ROSSO, vertical=True)
        else:
            bk.stand(st[0], st[1], st[2], ROSSO)
    bk.grandstand(roof=ROSSO)
    _redden_stands(bk, stands + ([gs] if gs else []))
    bk.start_finish()


# ---------------------------------------------------------------------- sprites
def _tree(bk, x, y):
    """A broad park tree (plane or chestnut), side-on: short trunk, a big round crown lit from
    the west, shade on its east side."""
    s = bk.surf
    c = bk.rnd.choice(TREE)
    pygame.draw.line(s, (96, 72, 52), (x, y), (x, y - 3))
    pygame.draw.circle(s, _shade(c, -22), (x + 1, y - 6), 4)
    pygame.draw.circle(s, c, (x, y - 6), 4)
    pygame.draw.circle(s, _shade(c, 14), (x - 1, y - 7), 2)
    bk.px(x - 2, y - 8, _shade(c, 30))


def _cypress(bk, x, y):
    """An Italian cypress: tall, narrow and very dark, a flame of green."""
    s = bk.surf
    h = 11 + (x * 7 + y * 3) % 3
    pygame.draw.ellipse(s, CYPRESS, (x - 1, y - h, 4, h))
    pygame.draw.line(s, CYPRESS_D, (x + 1, y - h + 2), (x + 1, y - 1))
    bk.px(x, y - h + 1, _shade(CYPRESS, 18))
    bk.px(x, y - h + 4, _shade(CYPRESS, 12))


def _villa(bk, x0, x1, y):
    """An ochre villa, side-on: two storeys of tall windows with white surrounds, a central
    block that rises a storey higher under a pediment, red-tiled roofs, and a balustrade."""
    s = bk.surf
    w = x1 - x0
    pygame.draw.rect(s, _shade(GRASS, -30), (x0 + 3, y - 1, w, 3))              # shadow east
    pygame.draw.rect(s, OCHRE, (x0, y - 16, w, 16))                              # wings
    pygame.draw.rect(s, TILE, (x0 - 1, y - 19, w + 2, 3))                        # roof
    pygame.draw.line(s, TILE_D, (x0 - 1, y - 17), (x1, y - 17))
    cw = max(14, w // 3)
    cx0 = x0 + (w - cw) // 2
    pygame.draw.rect(s, OCHRE_L, (cx0, y - 24, cw, 24))                          # central block
    pygame.draw.polygon(s, OCHRE_L, [(cx0 - 1, y - 24), (cx0 + cw, y - 24), (cx0 + cw // 2, y - 29)])
    pygame.draw.lines(s, BIANCO, False, [(cx0 - 1, y - 24), (cx0 + cw // 2, y - 29), (cx0 + cw, y - 24)])
    pygame.draw.line(s, BIANCO, (cx0, y - 24), (cx0 + cw - 1, y - 24))
    bk.px(cx0 + cw // 2, y - 26, (90, 130, 170))                                 # oculus
    pygame.draw.line(s, BIANCO, (x0, y - 8), (x1 - 1, y - 8))                    # string course
    for wx in range(x0 + 2, x1 - 1, 4):                                          # windows
        top = y - 22 if cx0 <= wx < cx0 + cw - 1 else y - 14
        for wy in range(top, y - 2, 6):
            pygame.draw.rect(s, BIANCO, (wx - 1, wy - 1, 3, 5))
            pygame.draw.rect(s, (70, 84, 100), (wx, wy, 1, 3))
    pygame.draw.rect(s, (110, 70, 44), (cx0 + cw // 2 - 1, y - 5, 3, 5))         # great door
    pygame.draw.line(s, OCHRE_D, (x0, y - 1), (x1 - 1, y - 1))
    for k, fx in enumerate((x0 + 4, x1 - 6)):                                     # flag on the roof
        if k == 0:
            pygame.draw.line(s, (120, 120, 120), (cx0 + cw // 2, y - 29), (cx0 + cw // 2, y - 36))
            for j, c in enumerate((VERDE, BIANCO, ROSSO)):
                pygame.draw.rect(s, c, (cx0 + cw // 2 + 1 + j * 2, y - 36, 2, 4))


def _garden(bk, x0, y0, x1, y1):
    """A formal Italian garden: gravel paths in a cross and a ring round a fountain, box hedges
    clipped into neat beds, and urns at the corners."""
    s = bk.surf
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    pygame.draw.rect(s, GRAVEL, (x0, y0, x1 - x0, y1 - y0))
    for bx0, by0, bx1, by1 in ((x0 + 2, y0 + 2, cx - 3, cy - 3), (cx + 3, y0 + 2, x1 - 2, cy - 3),
                               (x0 + 2, cy + 3, cx - 3, y1 - 2), (cx + 3, cy + 3, x1 - 2, y1 - 2)):
        pygame.draw.rect(s, HEDGE_D, (bx0, by0, bx1 - bx0, by1 - by0))
        pygame.draw.rect(s, HEDGE, (bx0 + 1, by0 + 1, bx1 - bx0 - 2, by1 - by0 - 2))
        pygame.draw.rect(s, GRASS_L, (bx0 + 3, by0 + 2, bx1 - bx0 - 6, by1 - by0 - 4))
        bmx, bmy = (bx0 + bx1) // 2, (by0 + by1) // 2
        for dx in (-1, 0, 1):
            bk.px(bmx + dx, bmy, (220, 80, 90))                                  # flower beds
        bk.px(bmx, bmy - 1, (240, 200, 80))
    r = max(4, min(x1 - x0, y1 - y0) // 6)
    pygame.draw.ellipse(s, GRAVEL, (cx - r - 2, cy - r + 1, 2 * r + 5, 2 * r))
    pygame.draw.ellipse(s, (200, 196, 186), (cx - r, cy - r // 2 - 1, 2 * r + 1, r + 2))  # basin rim
    pygame.draw.ellipse(s, (80, 150, 190), (cx - r + 1, cy - r // 2, 2 * r - 1, r))      # water
    pygame.draw.line(s, (230, 240, 250), (cx, cy - 1), (cx, cy - 4))             # the jet
    bk.px(cx - 1, cy - 4, (200, 226, 244)); bk.px(cx + 1, cy - 4, (200, 226, 244))


def _banking(bk, x, y, r, a0, a1):
    """The old banking, seen from above: a broad band of weathered concrete laid on an arc,
    darker where it dips to the inside, a pale lip and railing along the top, expansion joints
    every few metres and weeds in the cracks."""
    rnd = bk.rnd
    width = 9
    for ai in range(int(a0 * 4), int(a1 * 4) + 1):
        a = math.radians(ai / 4)
        ca, sa = math.cos(a), math.sin(a)
        joint = ai % 36 == 0
        for k in range(width + 1):
            t = k / width
            rr = r - width / 2 + k
            c = _mix(CONCRETE_D, CONCRETE_L, t)                    # banked up towards the outside
            if joint:
                c = _shade(c, -26)
            elif rnd.random() < 0.03:
                c = _shade(c, rnd.choice([-14, 10]))
            elif rnd.random() < 0.008:
                c = GRASS_D                                         # weeds in the cracks
            bk.px(x + ca * rr, y + sa * rr, c)
        bk.px(x + ca * (r + width / 2 + 1), y + sa * (r + width / 2 + 1), (236, 236, 232))  # railing
        bk.px(x + ca * (r - width / 2 - 1), y + sa * (r - width / 2 - 1), _shade(GRASS, -26))


def _bank_crowd(bk, x, y, r, a0, a1):
    """The tifosi pack the old banking: a solid sea of red from the lip down most of its face,
    standing room only on the top, small tricolores waving everywhere among them."""
    rnd = bk.rnd
    for ai in range(int(a0 * 5), int(a1 * 5) + 1):            # every pixel along the arc
        a = math.radians(ai / 5)
        ca, sa = math.cos(a), math.sin(a)
        for k in range(14):                                    # from low on the face up past the lip
            rr = r - 2.5 + k
            dens = 0.6 if k < 3 else 0.97 if k < 11 else 0.55
            if rnd.random() < dens:
                bk.px(x + ca * rr, y + sa * rr, rnd.choice(TIFOSI))
    step = 7                                                   # waving flags among them
    for ad in range(int(a0) + 3, int(a1) - 2, step):
        a = math.radians(ad + rnd.uniform(-2, 2))
        rr = r + rnd.uniform(1, 9)
        fx, fy = int(x + math.cos(a) * rr), int(y + math.sin(a) * rr)
        for j, c in enumerate((VERDE, BIANCO, ROSSO)):
            bk.px(fx + j, fy, c); bk.px(fx + j, fy - 1, c)
        bk.px(fx - 1, fy + 1, (90, 90, 96))


def _flag(bk, x, y):
    """A huge tricolore on a pole, waved by the crowd."""
    s = bk.surf
    pygame.draw.line(s, (90, 90, 96), (x, y), (x, y - 12))
    for j, c in enumerate((VERDE, BIANCO, ROSSO)):
        for i in range(3):
            for row in range(6):
                bk.px(x + 1 + j * 3 + i, y - 12 + row + (1 if (j * 3 + i) % 4 == 3 else 0), c)


def _redden_stands(bk, stands):
    """The tifosi turn the grandstands red: most seats re-coloured red, with flags of colour."""
    rnd, s = bk.rnd, bk.surf
    seat_cols = {(230, 60, 60), (240, 200, 60), (90, 160, 255), (240, 240, 240), (60, 200, 120), (40, 40, 50)}
    for st in stands:
        if len(st) == 4:
            box = (st[0], st[1], st[0] + 9, st[2])
        else:
            box = (st[0], st[2] - 10, st[1], st[2])
        for xx in range(int(box[0]), int(box[2])):
            for yy in range(int(box[1]), int(box[3])):
                c = tuple(s.get_at((xx, yy)))[:3]
                if c in seat_cols and rnd.random() < 0.85:
                    s.set_at((xx, yy), rnd.choice([ROSSO, ROSSO, (230, 60, 60), VERDE, BIANCO]))
