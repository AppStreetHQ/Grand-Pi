"""Scenery for a fast circuit in an old royal park in Italy (style "royal-park"): dense autumn
woods with the old banked oval looping through them, or late-summer lawns, groves of broad park trees, rows of dark cypresses, an ochre villa with a red-tiled roof
and a formal garden with a fountain, a ruined amphitheatre, a leaning marble tower, and grandstands awash with red.
Original art, inspired by feel only.

Hints in track.json render.scenery (all in 480x270 map px):

``villa_px``     [x0, x1, y] the villa, side-on: façade from x0 to x1 standing on y
``garden_px``    [x0, y0, x1, y1] a formal garden: clipped hedges, gravel paths, a fountain
``colosseum_px`` [x, y, rx, ry] a ruined Roman amphitheatre: oval of arched tiers round a sandy
                 arena, its outer wall broken away on one side
``tower_px``     [x, y] a leaning bell tower in white marble (base centre)
``lake_px``      [x, y, rx, ry] an ornamental lake with a gondola and its gondolier
``pizza_px``     [x, y] a pizza stand with a wood-fired oven glowing, a queue of fans (base centre)
``carpark_px``   [x0, y0, x1, y1] a gravel car park of little Italian city cars, red supercars
                 and angular wedge supercars in lime and orange (all generic, no badges)
``gelato_px``    [x, y] a gelato stand under a striped awning, a queue of fans (base centre)
``banking_px``   [x, y, r, a0, a1] the old banking: an arc of concrete about centre (x, y), radius
                 r, from angle a0 to a1 (degrees, 0 = east, clockwise on screen, 0..360); the crowd stands
                 on the outer lip, so put the centre on the far side from the track it watches
``cypresses_px`` [[x0, y0, x1, y1], ...] avenues of cypresses, planted along each line
``woods_px``     [[x0, y0, x1, y1], ...] soft-edged groves of umbrella pines (and a few cypresses)
``paths_px``     [[[x, y], ...], ...] gravel avenues, lined with cypresses, tifosi strolling on them
``piazza_px``    [x0, y0, x1, y1] a paved piazza (put the lake and the food stalls in it)
``trees``        how many park trees to scatter elsewhere (default 120)
``flags_px``     [[x, y], ...] big tricolore flags on poles (base point)
``oval_px``      [x0, y0, x1, y1] the old high-speed oval, long out of use: only its west banked
                 curve survives, overgrown, fading into the woods at each end; nobody on it
``lush``         true for watered green verges instead of sun-baked grass
``forest``       {"verge": px, "spacing": px, "clearings": [[x0, y0, x1, y1], ...]}: dense woods of
                 broadleaf trees in autumn colours fill every free spot, leaving a grass verge of
                 ``verge`` px along the track and open grass in each clearing
``stands_px``    extra grandstands as in the airfield style: [x0, x1, y] or [x, y0, y1, "v"]
"""
from __future__ import annotations

import math

import pygame

SUNBAKED = ((140, 156, 80), (126, 142, 70), (158, 168, 92), (186, 172, 104))   # late-summer grass
LUSH = ((104, 158, 62), (94, 146, 56), (118, 170, 70), (130, 172, 76))         # watered, mown verges
GRASS = (140, 156, 80)          # sun-baked late-summer grass
GRASS_D = (126, 142, 70)
GRASS_L = (158, 168, 92)
GRASS_DRY = (186, 172, 104)
TREE = [(56, 104, 50), (66, 114, 54), (48, 94, 46), (74, 120, 56)]
CYPRESS, CYPRESS_D = (40, 74, 44), (28, 56, 34)
OCHRE, OCHRE_D, OCHRE_L = (226, 176, 98), (196, 146, 76), (240, 204, 140)
TILE, TILE_D = (186, 82, 56), (150, 62, 44)
GRAVEL = (214, 202, 176)
HEDGE, HEDGE_D = (58, 108, 52), (44, 88, 42)
CONCRETE, CONCRETE_D, CONCRETE_L = (176, 172, 162), (140, 136, 128), (206, 202, 192)
VERDE, BIANCO, ROSSO = (0, 146, 70), (244, 244, 240), (206, 43, 55)
TIFOSI = [ROSSO, ROSSO, ROSSO, (240, 200, 60), BIANCO, VERDE, (230, 60, 60), (40, 40, 50),
          (90, 160, 255), (250, 140, 40)]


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
    global GRASS, GRASS_D, GRASS_L, GRASS_DRY
    GRASS, GRASS_D, GRASS_L, GRASS_DRY = LUSH if scn.get("lush") else SUNBAKED

    # ------------------------------------------------------------------ lawns
    for y in range(H):
        for x in range(TRACK_W):
            v = math.sin(x * 0.05 + y * 0.03) + 0.7 * math.sin(x * 0.017 - y * 0.06 + 2.1)
            s.set_at((x, y), GRASS_L if v > 1.0 else GRASS_D if v < -0.8 else GRASS)
    for _ in range(5000):
        x, y = rnd.randrange(TRACK_W), rnd.randrange(H)
        s.set_at((x, y), _shade(tuple(s.get_at((x, y)))[:3], rnd.choice([-8, 8])))
    for _ in range(0 if scn.get("lush") else 26):           # dry golden patches
        cx, cy, r = rnd.uniform(0, TRACK_W), rnd.uniform(0, H), rnd.uniform(4, 12)
        for _ in range(int(r * r * 1.5)):
            a, d = rnd.uniform(0, math.tau), r * math.sqrt(rnd.random())
            bk.px(cx + math.cos(a) * d, cy + math.sin(a) * d * 0.6, GRASS_DRY if rnd.random() < 0.6 else GRASS_L)

    keep = []
    oval = scn.get("oval_px")
    if oval:
        _oval(bk, *oval)
    paths = [[tuple(p) for p in pl] for pl in scn.get("paths_px", [])]
    for pl in paths:
        _path(bk, pl)
    piazza = scn.get("piazza_px")
    if piazza:
        _piazza(bk, *piazza)
        keep.append((piazza[0] + 4, piazza[1] + 2, piazza[2] - 4, piazza[3] - 2))
    garden = scn.get("garden_px")
    if garden:
        _garden(bk, *garden)
        keep.append((garden[0] - 3, garden[1] - 2, garden[2] + 3, garden[3] + 3))
    bank = scn.get("banking_px")
    if bank:
        _banking(bk, *bank)

    # ------------------------------------------------------------------ the circuit
    bk.circuit(**circuit_colours(bk.track))

    lake = scn.get("lake_px")
    if lake:
        _lake(bk, *lake)
        keep.append((lake[0] - lake[2] - 3, lake[1] - lake[3] - 3, lake[0] + lake[2] + 3, lake[1] + lake[3] + 3))
    cpk = scn.get("carpark_px")
    if cpk:
        keep.append((cpk[0] - 2, cpk[1] - 6, cpk[2] + 2, cpk[3] + 2))
    pizza = scn.get("pizza_px")
    if pizza:
        keep.append((pizza[0] - 12, pizza[1] - 14, pizza[0] + 14, pizza[1] + 4))
    gelato = scn.get("gelato_px")
    if gelato:
        keep.append((gelato[0] - 12, gelato[1] - 12, gelato[0] + 12, gelato[1] + 4))
    colo = scn.get("colosseum_px")
    if colo:
        _colosseum(bk, *colo)
        keep.append((colo[0] - colo[2] - 3, colo[1] - colo[3] - 10, colo[0] + colo[2] + 6, colo[1] + colo[3] + 4))
    tower = scn.get("tower_px")
    if tower:
        keep.append((tower[0] - 11, tower[1] - 68, tower[0] + 30, tower[1] + 6))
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

    def on_path(x, y, d=4.0):
        for pl in paths:
            for (ax, ay), (bx, by) in zip(pl, pl[1:]):
                vx, vy = bx - ax, by - ay
                t = max(0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / (vx * vx + vy * vy or 1)))
                if math.hypot(ax + vx * t - x, ay + vy * t - y) < d:
                    return True
        return False

    def in_piazza(x, y, k=1.0):
        if not piazza:
            return False
        pcx, pcy = (piazza[0] + piazza[2]) / 2, (piazza[1] + piazza[3]) / 2
        prx, pry = (piazza[2] - piazza[0]) / 2, (piazza[3] - piazza[1]) / 2
        return ((x - pcx) / prx) ** 2 + ((y - pcy) / pry) ** 2 < k

    def on_oval(x, y, pad=0.0):
        if not oval:
            return False
        return abs(_oval_d(oval, x, y)) < 5 + pad and _oval_left(oval, x) > 0.7

    def free(x, y, pad=0.0):
        if bk.near(x, y, hw + 5.5 + pad) or not (2 <= x < TRACK_W - 2 and 10 <= y < H):
            return False
        if on_path(x, y, 12) or on_path(x, y - 6, 12):      # tree crowns stay off the avenues
            return False
        if any(a <= x <= c and b <= y <= d for a, b, c, d in keep):
            return False
        return not on_bank(x, y, pad + 4) and not on_oval(x, y, pad + 1) and not on_oval(x, y - 4, pad)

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
    for pl in paths:                                         # cypress avenues both sides of each path
        for (ax, ay), (bx, by) in zip(pl, pl[1:]):
            L = math.hypot(bx - ax, by - ay)
            nx, ny = -(by - ay) / L, (bx - ax) / L
            for k in range(int(L / 7) + 1):
                t = k * 7 / L
                for side in (-5.5, 5.5):
                    cx_, cy_ = ax + (bx - ax) * t + nx * side, ay + (by - ay) * t + ny * side
                    if not bk.near(cx_, cy_, hw + 6) and not in_piazza(cx_, cy_ - 11, 1.15) and not any(
                            a <= cx_ <= c and b <= cy_ <= d for a, b, c, d in keep):
                        sprites.append((cy_, "cypress", (int(cx_), int(cy_))))
    for x0, y0, x1, y1 in scn.get("woods_px", []):
        cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
        for _ in range((x1 - x0) * (y1 - y0) // 28):
            a, d = rnd.uniform(0, 2 * math.pi), math.sqrt(rnd.random()) * rnd.uniform(0.8, 1.05)
            plant(cx + math.cos(a) * rx * d, cy + math.sin(a) * ry * d,
                  "cypress" if rnd.random() < 0.12 else "pine", gap=7)
    placed = 0
    for _ in range(scn.get("trees", 120) * 5):              # park trees dotted in loose clumps
        if placed >= scn.get("trees", 120):
            break
        hx, hy = rnd.uniform(6, TRACK_W - 6), rnd.uniform(14, H - 4)
        for _ in range(rnd.randint(1, 3)):
            r_ = rnd.random()
            kind = "pine" if r_ < 0.55 else "olive" if r_ < 0.8 else "cypress"
            placed += plant(hx + rnd.uniform(-8, 8), hy + rnd.uniform(-4, 4), kind, gap=7 if kind == "pine" else 4)
    forest = scn.get("forest")
    if forest:                                              # the old royal park's woods, in autumn
        sp, verge = forest.get("spacing", 6), forest.get("verge", 8)
        clear = [tuple(c) for c in forest.get("clearings", [])]
        y = 12.0
        row = 0
        while y < H + 4:
            x = 2.0 + (sp / 2 if row % 2 else 0)
            while x < TRACK_W:
                tx, ty = x + rnd.uniform(-2, 2), y + rnd.uniform(-1.5, 1.5)
                if not bk.near(tx, ty, hw + verge + rnd.uniform(0, 3)) and not any(
                        a - rnd.uniform(0, 4) <= tx <= c + rnd.uniform(0, 4) and b - rnd.uniform(0, 3) <= ty <= d
                        for a, b, c, d in clear):
                    plant(tx, ty, "autumn", gap=0)
                x += sp
            y += sp * 0.62
            row += 1
    if villa:
        sprites.append((villa[2], "villa", tuple(villa)))
    if tower:
        sprites.append((tower[1], "tower", tuple(tower)))
    if gelato:
        sprites.append((gelato[1], "gelato", tuple(gelato)))
    if pizza:
        sprites.append((pizza[1], "pizza", tuple(pizza)))
    if cpk:
        _carpark(bk, *cpk)
    sprites.sort(key=lambda t: t[0])
    for _, kind, a in sprites:
        {"tree": _tree, "autumn": _autumn, "pine": _pine, "olive": _olive, "cypress": _cypress, "villa": _villa, "flag": _flag, "tower": _tower, "gelato": _gelato, "pizza": _pizza}[kind](bk, *a)

    # ------------------------------------------------------------------ the tifosi
    if bank:
        _bank_crowd(bk, *bank)
    for fx, fy in flags:                                    # big flags wave above the crowd
        _flag(bk, fx, fy)
    for pl in paths:                                         # tifosi strolling along the avenues
        for (ax, ay), (bx, by) in zip(pl, pl[1:]):
            for _ in range(int(math.hypot(bx - ax, by - ay) / 3)):
                t, o = rnd.random(), rnd.uniform(-1.2, 1.2)
                L = math.hypot(bx - ax, by - ay)
                bk.px(ax + (bx - ax) * t - (by - ay) / L * o, ay + (by - ay) * t + (bx - ax) / L * o,
                      rnd.choice(TIFOSI))
    if piazza:
        for _ in range((piazza[2] - piazza[0]) * (piazza[3] - piazza[1]) // 70):
            px_, py_ = rnd.uniform(piazza[0] + 1, piazza[2] - 1), rnd.uniform(piazza[1] + 1, piazza[3] - 1)
            pcx, pcy = (piazza[0] + piazza[2]) / 2, (piazza[1] + piazza[3]) / 2
            if ((px_ - pcx) / ((piazza[2] - piazza[0]) / 2)) ** 2 + ((py_ - pcy) / ((piazza[3] - piazza[1]) / 2)) ** 2 > 0.85:
                continue
            if lake and ((px_ - lake[0]) / (lake[2] + 3)) ** 2 + ((py_ - lake[1]) / (lake[3] + 3)) ** 2 < 1:
                continue
            bk.px(px_, py_, rnd.choice(TIFOSI))
    for st in (pizza, gelato):                               # a crowd of customers round each stall
        if st:
            for _ in range(26):
                cx_, cy_ = st[0] + rnd.uniform(-12, 14), st[1] + rnd.uniform(1, 5)
                bk.px(cx_, cy_ - 1, rnd.choice(TIFOSI)); bk.px(cx_, cy_, (60, 60, 70))
    for _ in range(8):                                      # packed: the tifosi turn out in force
        bk.fans(colours=TIFOSI, keep=keep, infield_thin=0.3)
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


AUTUMN = [(70, 120, 50), (84, 134, 52), (60, 108, 46), (104, 146, 56), (138, 156, 56),
          (176, 160, 60), (196, 140, 52), (204, 112, 44), (186, 80, 40), (96, 140, 60)]
AUTUMN_W = [18, 18, 16, 12, 8, 5, 3, 2, 1, 12]


def _autumn(bk, x, y):
    """A broadleaf park tree in early autumn (oak, chestnut, plane), seen from above at an angle:
    a big round crown, mostly green, some turning gold, orange or red, lit from the west."""
    s = bk.surf
    c = bk.rnd.choices(AUTUMN, AUTUMN_W)[0]
    r = bk.rnd.choice((4, 4, 5))
    pygame.draw.circle(s, _shade(c, -30), (x + 1, y - r + 1), r)
    pygame.draw.circle(s, c, (x, y - r), r)
    pygame.draw.circle(s, _shade(c, 16), (x - 1, y - r - 1), max(1, r - 2))
    bk.px(x - 2, y - r - 2, _shade(c, 34))


def _oval_d(o, x, y):
    """Signed distance (px) from (x, y) to the centre line of the old oval [x0, y0, x1, y1]: a
    stadium, two straights joined by half-circles; negative inside."""
    x0, y0, x1, y1 = o
    r = (y1 - y0) / 2
    cy = (y0 + y1) / 2
    cx = min(max(x, x0 + r), x1 - r)
    return math.hypot(x - cx, y - cy) - (r - 4)


def _oval_left(o, x):
    """How much of the old oval survives at x: 1 round the middle of the west banking, fading to
    0 as the curve straightens out, where the woods have taken the rest back."""
    x0, y0, x1, y1 = o
    r = (y1 - y0) / 2
    edge = x0 + r + 10                                    # no straights: it fades out of the curve
    return max(0.0, min(1.0, (edge - x) / 26))


def _oval(bk, x0, y0, x1, y1):
    """The old high-speed oval, long out of use: a band of weathered concrete looping through
    the woods, steeply banked round the two ends (pale outer wall, dark foot), flat on the
    straights, with cracks and weeds."""
    rnd = bk.rnd
    r = (y1 - y0) / 2
    for y in range(int(y0) - 2, int(y1) + 3):
        for x in range(int(x0) - 2, int(x1) + 3):
            d = _oval_d((x0, y0, x1, y1), x + 0.5, y + 0.5)
            left = _oval_left((x0, y0, x1, y1), x)
            if abs(d) > 4.5 or rnd.random() > left:
                continue
            end = x < x0 + r or x > x1 - r                       # banked round the curve
            t = (d + 4.5) / 9
            c = _mix(CONCRETE_D, CONCRETE_L, t) if end else _mix(CONCRETE_D, CONCRETE_L, 0.45 + 0.15 * t)
            if rnd.random() < 0.05:
                c = _shade(c, rnd.choice([-14, 10]))
            elif rnd.random() < 0.03 + 0.25 * (1 - left):
                c = GRASS_D                                       # weeds in the cracks
            if d > 3.6 and end:
                c = (236, 236, 232)                               # the wall on the lip
            bk.px(x, y, c)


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


def _colosseum(bk, x, y, rx, ry):
    """The great ruined amphitheatre seen from the south and a little above: the bowl of
    travertine tiers round a sandy arena, and in front its famous outer wall of stacked arcades,
    three storeys of arches and an attic, standing full height on the west and broken away in
    jagged steps on the east. Lit from the west, shadow thrown east."""
    s = bk.surf
    TRAV, TRAV_D, TRAV_L = (218, 200, 162), (172, 152, 116), (238, 226, 196)
    ARCH = (112, 88, 60)
    by = y - 5                                                     # the bowl sits behind the wall
    pygame.draw.ellipse(s, _shade(GRASS, -30), (x - rx + 5, by - ry + 4, 2 * rx, 2 * ry + 4))   # shadow
    pygame.draw.ellipse(s, TRAV_D, (x - rx, by - ry, 2 * rx, 2 * ry))
    for k in range(1, 6):                                          # seating tiers
        t = k / 6
        c = _mix(TRAV_L, TRAV_D, t * 0.7) if k % 2 else _mix(TRAV, TRAV_D, t * 0.5)
        pygame.draw.ellipse(s, c, (x - rx + k * 2, by - ry + k * 1.6, 2 * (rx - k * 2), 2 * (ry - k * 1.6)))
    arx, ary = rx * 0.5, ry * 0.42                                 # arena with its underground rooms
    pygame.draw.ellipse(s, (206, 176, 120), (x - arx, by - ary, 2 * arx, 2 * ary))
    for k in range(-2, 3):
        pygame.draw.line(s, (150, 122, 84), (x - arx + 3, by + k * 2), (x + arx - 3, by + k * 2))
    pygame.draw.line(s, (150, 122, 84), (x, by - ary + 2), (x, by + ary - 2))
    rnd = bk.rnd
    for _ in range(int(rx * ry / 20)):                             # tourists in the arena
        a, d = rnd.uniform(0, math.tau), math.sqrt(rnd.random())
        bk.px(x + math.cos(a) * arx * 0.8 * d, by + math.sin(a) * ary * 0.8 * d,
              rnd.choice([ROSSO, BIANCO, (90, 160, 255), (240, 200, 60)]))
    for i in range(-rx + 1, rx):                                   # the far rim: a low parapet
        u = i / rx
        top = by - ry * math.sqrt(max(0.0, 1 - u * u))
        for j in range(3):
            bk.px(x + i, top - j, TRAV_L if j == 2 else (ARCH if i % 3 == 0 and j == 1 else TRAV))
    # the outer wall along the front: 3 arcaded storeys and an attic, 4 px each
    full = 16
    for i in range(-rx, rx + 1):
        u = i / rx
        base = by + ry * math.sqrt(max(0.0, 1 - u * u)) + 6
        if u < 0.15:
            hgt = full
        else:                                                      # ruined east side, stepped
            hgt = max(6, full - 4 * (1 + int((u - 0.15) * 7) % 3) - int((u - 0.15) * 6))
        lit = _mix(TRAV_L, TRAV_D, (u + 1) / 2)                    # round wall, lit from the west
        for j in range(hgt):
            yy = base - j
            storey, row = divmod(j, 4)
            if row == 3:
                c = _shade(lit, 14)                                 # cornice between storeys
            elif storey < 3 and i % 3 != 0 and row in (0, 1, 2) and not (row == 2 and i % 3 == 2):
                c = _mix(ARCH, lit, 0.15) if row < 2 else _mix(ARCH, lit, 0.35)   # arch openings
            elif storey == 3 and i % 4 == 1 and row == 1:
                c = ARCH                                            # attic windows
            else:
                c = lit
            bk.px(x + i, yy, c)
        bk.px(x + i, base + 1, _shade(GRASS, -34))                  # its foot in shadow


def _tower(bk, x, y):
    """A leaning bell tower, side-on: a white marble cylinder of stacked arcaded galleries, a
    smaller belfry on top, leaning well over to the east, its shadow on the lawn."""
    s = bk.surf
    MARBLE, MARBLE_D, MARBLE_L = (236, 232, 220), (196, 190, 176), (252, 250, 244)
    pygame.draw.ellipse(s, _shade(GRASS, -26), (x - 7, y - 3, 46, 9))       # shadow
    lean = 0.16                                                               # px east per px up
    levels, lh, w = 8, 7, 16
    for lv in range(levels):
        for j in range(lh):
            h = lv * lh + j
            cx = x + h * lean
            ww = w if lv < levels - 1 else w - 2
            for i in range(ww):
                xx = cx - ww / 2 + i
                c = MARBLE_D if i >= ww - 3 else MARBLE_L if i <= 1 else MARBLE
                if j == lh - 1:
                    c = _shade(c, -22)                                        # gallery cornice
                elif 1 <= j <= lh - 3 and i % 3 != 0 and 0 < lv < levels - 1:
                    c = (150, 144, 136)                                       # arcade shadow
                bk.px(xx, y - h, c)
    tx = x + levels * lh * lean
    pygame.draw.rect(s, MARBLE_D, (int(tx - 5), y - levels * lh - 3, 10, 3))   # belfry roof
    bk.px(tx, y - levels * lh - 3, (90, 90, 96))
    for k, c in enumerate((VERDE, BIANCO, ROSSO)):                            # a flag on top
        bk.px(tx + 1 + k, y - levels * lh - 5, c)
        bk.px(tx + 1 + k, y - levels * lh - 4, c)
    pygame.draw.line(s, (90, 90, 96), (int(tx), y - levels * lh - 6), (int(tx), y - levels * lh - 3))


def _lake(bk, x, y, rx, ry):
    """An ornamental lake: still blue water with a pale stone edge, ripples, a few lily pads,
    and a black gondola gliding across with a gondolier in a striped shirt at the stern."""
    s = bk.surf
    WATER, WATER_D, WATER_L = (64, 138, 176), (52, 118, 158), (150, 204, 226)
    pygame.draw.ellipse(s, (206, 200, 184), (x - rx - 1, y - ry - 1, 2 * rx + 2, 2 * ry + 2))   # stone rim
    pygame.draw.ellipse(s, WATER_D, (x - rx, y - ry, 2 * rx, 2 * ry))
    pygame.draw.ellipse(s, WATER, (x - rx + 2, y - ry + 2, 2 * rx - 3, 2 * ry - 3))
    rnd = bk.rnd
    for _ in range(int(rx * ry / 10)):                                     # ripples
        a, d = rnd.uniform(0, math.tau), math.sqrt(rnd.random()) * 0.8
        px_, py_ = x + math.cos(a) * rx * d, y + math.sin(a) * ry * d
        bk.px(px_, py_, WATER_L); bk.px(px_ + 1, py_, WATER_L)
    for lx, ly in ((-0.7, 0.3), (-0.6, 0.45), (0.65, -0.35)):              # lily pads
        cx, cy = x + lx * rx, y + ly * ry
        bk.px(cx, cy, (70, 140, 70)); bk.px(cx + 1, cy, (70, 140, 70)); bk.px(cx, cy + 1, (60, 124, 62))
    for gx, gy, flip in ((x - rx * 0.25, y + ry * 0.15, False), (x + rx * 0.45, y - ry * 0.4, True),
                         (x - rx * 0.55, y - ry * 0.45, True))[: 1 + int(rx > 24) * 2]:
        _gondola(bk, int(gx), int(gy), flip, WATER_L)


def _gondola(bk, gx, gy, flip, wake):
    """A gondola: long, black, curling up at both ends, a red cushion, a gondolier in a striped
    shirt and straw boater at the stern with his oar, a little wake behind. flip = heading west."""
    s = bk.surf
    f = -1 if flip else 1
    for i in range(-8, 9):
        lift = 1 if abs(i) > 6 else 0
        bk.px(gx + i, gy - lift, (24, 24, 28))
        if abs(i) < 7:
            bk.px(gx + i, gy + 1, (40, 40, 46))
    bk.px(gx + 9 * f, gy - 2, (24, 24, 28)); bk.px(gx + 9 * f, gy - 3, (220, 200, 120))  # ferro
    bk.px(gx - 9 * f, gy - 2, (24, 24, 28))
    pygame.draw.rect(s, (150, 40, 50), (gx - 1, gy - 1, 3, 1))                # red cushion
    sx = gx - 6 * f
    for j, c in enumerate(((20, 20, 24), BIANCO, (30, 40, 90), BIANCO, (30, 40, 90))):
        bk.px(sx, gy - 5 + j, c)
    for dx in (-1, 0, 1):
        bk.px(sx + dx, gy - 6, (230, 200, 90))                                # straw boater
    pygame.draw.line(s, (130, 96, 60), (sx + f, gy - 3), (sx + 4 * f, gy + 3))   # oar
    for k in range(10, 18, 2):                                                # wake
        bk.px(gx - k * f, gy + 1 + (k % 4 == 0), wake)


PAVE_D = (196, 178, 142)                                     # shadow on the piazza's travertine


def _gelato(bk, x, y):
    """A gelato stand, side-on: a little cart under a striped awning, tubs of pastel ice cream on
    the counter, a big cone sign on top, and tifosi queuing beside it."""
    s = bk.surf
    pygame.draw.rect(s, PAVE_D, (x - 6, y, 15, 1))                           # shadow
    pygame.draw.rect(s, BIANCO, (x - 6, y - 6, 12, 6))                       # cart
    pygame.draw.rect(s, (200, 200, 196), (x - 6, y - 2, 12, 2))
    for i, c in enumerate(((246, 190, 200), (250, 240, 200), (170, 220, 160), (140, 90, 60), (250, 160, 90))):
        pygame.draw.rect(s, c, (x - 5 + i * 2, y - 7, 2, 2))                # tubs of gelato
    for i in range(14):                                                      # striped awning
        for j in range(2):
            bk.px(x - 7 + i, y - 11 + j, ROSSO if (i // 2) % 2 else BIANCO)
    pygame.draw.line(s, (120, 120, 120), (x - 6, y - 9), (x - 6, y - 7))
    pygame.draw.line(s, (120, 120, 120), (x + 5, y - 9), (x + 5, y - 7))
    bk.px(x, y - 14, (246, 190, 200)); bk.px(x - 1, y - 13, (246, 190, 200)); bk.px(x + 1, y - 13, (250, 240, 200))
    bk.px(x, y - 12, (220, 170, 100)); bk.px(x, y - 13, (220, 170, 100))   # cone sign
    for k in range(5):                                                       # the queue
        qx = x + 8 + k * 2
        bk.px(qx, y - 1, TIFOSI[k * 3 % len(TIFOSI)]); bk.px(qx, y, (60, 60, 70))


def _pizza(bk, x, y):
    """A pizza stand, side-on: a brick wood-fired oven with a glowing mouth and a chimney
    smoking, a counter under a green awning with a pizza on a board, and a queue of tifosi."""
    s = bk.surf
    BRICK, BRICK_D = (176, 92, 64), (140, 70, 50)
    pygame.draw.rect(s, PAVE_D, (x - 9, y + 1, 19, 1))                       # shadow
    pygame.draw.ellipse(s, BRICK_D, (x - 8, y - 9, 10, 10))                  # the oven dome
    pygame.draw.ellipse(s, BRICK, (x - 8, y - 10, 9, 9))
    for bx, by in ((-6, -8), (-3, -9), (-5, -5), (-2, -6)):
        bk.px(x + bx, y + by, BRICK_D)                                       # brickwork
    pygame.draw.rect(s, (30, 20, 18), (x - 5, y - 4, 4, 3))                  # mouth
    bk.px(x - 4, y - 3, (255, 170, 40)); bk.px(x - 3, y - 2, (255, 110, 30)); bk.px(x - 4, y - 2, (255, 210, 80))
    pygame.draw.rect(s, (120, 70, 50), (x - 9, y - 1, 11, 2))                # oven base
    pygame.draw.line(s, (90, 90, 96), (x - 1, y - 10), (x - 1, y - 14))      # chimney
    for k, (dx, dy) in enumerate(((0, -16), (1, -17), (0, -18), (2, -19))):  # smoke
        bk.px(x - 1 + dx, y + dy, (200, 200, 204) if k % 2 else (226, 226, 230))
    pygame.draw.rect(s, BIANCO, (x + 2, y - 5, 8, 5))                        # counter
    pygame.draw.rect(s, (196, 160, 110), (x + 3, y - 6, 6, 1))               # board
    for i in range(4):                                                       # the pizza
        bk.px(x + 4 + i, y - 7, (230, 170, 90) if i in (0, 3) else (210, 60, 40))
    bk.px(x + 5, y - 7, (250, 240, 220)); bk.px(x + 6, y - 7, (60, 140, 60))
    for i in range(10):                                                      # green awning
        bk.px(x + 1 + i, y - 11, VERDE if (i // 2) % 2 else BIANCO)
        bk.px(x + 1 + i, y - 10, VERDE if (i // 2) % 2 else BIANCO)
    pygame.draw.line(s, (120, 120, 120), (x + 2, y - 9), (x + 2, y - 7))
    pygame.draw.line(s, (120, 120, 120), (x + 9, y - 9), (x + 9, y - 7))
    for k in range(4):                                                       # the queue
        qx = x + 12 + k * 2
        bk.px(qx, y - 1, TIFOSI[(k * 5 + 1) % len(TIFOSI)]); bk.px(qx, y, (60, 60, 70))


CITY = [(244, 226, 190), (170, 214, 220), (250, 200, 80), (236, 120, 110), (190, 220, 160), (244, 244, 240)]


def _carpark(bk, x0, y0, x1, y1):
    """Cars parked on the grass under the pines the way they are at a park race: loose, slightly
    wonky rows with gaps, mostly cute round city cars with red and wedge supercars among them,
    tracks worn in the grass between the rows."""
    rnd = bk.rnd
    for ry in range(y0 + 7, y1 + 1, 9):
        for xx in range(x0, x1):                                 # worn tracks in the grass
            if rnd.random() < 0.5:
                bk.px(xx, ry + 3, _shade(GRASS_DRY, -8))
        x = x0 + rnd.randint(0, 4)
        while x + 15 < x1:
            yy = ry + rnd.choice([-1, 0, 0, 1])
            r = rnd.random()
            if r < 0.15:
                x += rnd.randint(5, 9)                           # a gap
                continue
            if r < 0.55:
                _city_car(bk, x, yy, rnd.choice(CITY)); x += 9 + rnd.randint(0, 2)
            elif r < 0.8:
                _red_supercar(bk, x, yy); x += 16 + rnd.randint(0, 2)
            else:
                _wedge_supercar(bk, x, yy, rnd.choice([(170, 220, 40), (250, 150, 20), (250, 210, 30)]))
                x += 16 + rnd.randint(0, 2)


def _city_car(bk, x, y, body):
    """A tiny round city car, side-on, nose to the right: bubbly roof, cream roof panel,
    round lamps and little wheels. 7 px long."""
    dark = _shade(body, -60)
    for dx in range(7):
        bk.px(x + dx, y - 1, body)
        bk.px(x + dx, y - 2, body if 0 < dx < 6 else dark)
    for dx in range(1, 6):
        bk.px(x + dx, y - 3, (60, 80, 100) if dx in (2, 4) else body)
    for dx in range(2, 5):
        bk.px(x + dx, y - 4, (246, 240, 226))                   # cream canvas roof
    bk.px(x + 6, y - 2, (255, 250, 220)); bk.px(x, y - 2, (220, 50, 40))
    for wx in (x + 1, x + 5):
        bk.px(wx, y, (20, 20, 24))
    bk.px(x + 3, y, _shade(GRASS, -40))


def _wheels(bk, x, y, xs):
    for wx in xs:                                                         # 2x2 tyres, a silver hub
        for dx in (0, 1):
            bk.px(wx + dx, y, (16, 16, 20)); bk.px(wx + dx, y - 1, (16, 16, 20))
        bk.px(wx, y - 1, (150, 150, 156))


def _red_supercar(bk, x, y):
    """A long, low red mid-engined supercar, side-on, nose to the right, 14 px: a sleek body
    two pixels deep, a small glass cabin set well back, a black side intake, a ducktail and
    big wheels."""
    body, dark, hi = ROSSO, (140, 20, 30), (240, 100, 104)
    for dx in range(14):
        bk.px(x + dx, y - 1, dark)                                        # sill
        bk.px(x + dx, y - 2, body)
    for dx in range(1, 13):
        bk.px(x + dx, y - 3, hi if dx in (1, 2, 10, 11, 12) else body)    # shoulders catch the sun
    for dx in range(5, 9):
        bk.px(x + dx, y - 4, (30, 36, 46) if dx in (6, 7) else body)      # cabin
    bk.px(x + 4, y - 2, (20, 20, 24))                                     # side intake
    bk.px(x, y - 3, body)                                                 # ducktail
    bk.px(x + 13, y - 2, (255, 250, 220)); bk.px(x, y - 2, (255, 60, 40))
    _wheels(bk, x, y, (x + 2, x + 10))


def _wedge_supercar(bk, x, y, body):
    """An angular wedge supercar, side-on, nose to the right, 14 px: one straight line from a
    blade-sharp nose up to a low cabin and a hard-chopped tail, a rear wing on posts, big wheels.
    Lime, orange or yellow."""
    dark, hi = _shade(body, -80), _shade(body, 40)
    for dx in range(14):
        bk.px(x + dx, y - 1, dark)
        bk.px(x + dx, y - 2, body)
    for dx in range(0, 11):
        bk.px(x + dx, y - 3, hi if dx >= 8 else body)                     # the wedge line
    for dx in range(0, 8):
        bk.px(x + dx, y - 4, (26, 30, 36) if 3 <= dx <= 6 else body)      # low cabin
    for dx in range(0, 3):
        bk.px(x + dx, y - 6, dark)                                        # rear wing
    bk.px(x + 1, y - 5, dark)
    bk.px(x + 4, y - 2, dark)                                             # side scoop
    bk.px(x + 13, y - 2, (255, 250, 220))
    _wheels(bk, x, y, (x + 2, x + 10))


def _pine(bk, x, y):
    """An Italian stone pine (umbrella pine), side-on: a tall bare trunk leaning a little and a
    broad flat dark canopy like an open umbrella, lit on top from the west."""
    s = bk.surf
    lean = bk.rnd.choice([-1, 0, 0, 1])
    pygame.draw.line(s, (110, 80, 60), (x, y), (x + lean, y - 7))
    c = bk.rnd.choice([(52, 92, 50), (46, 84, 46), (58, 98, 54)])
    pygame.draw.ellipse(s, _shade(c, -18), (x + lean - 6, y - 11, 14, 5))
    pygame.draw.ellipse(s, c, (x + lean - 7, y - 12, 13, 4))
    pygame.draw.line(s, _shade(c, 26), (x + lean - 5, y - 12), (x + lean + 2, y - 12))


def _olive(bk, x, y):
    """A small olive tree: gnarled trunk, a soft silvery grey-green crown."""
    s = bk.surf
    pygame.draw.line(s, (100, 86, 66), (x, y), (x, y - 2))
    c = bk.rnd.choice([(128, 146, 104), (118, 138, 98), (140, 156, 116)])
    pygame.draw.circle(s, _shade(c, -20), (x + 1, y - 4), 3)
    pygame.draw.circle(s, c, (x, y - 4), 3)
    bk.px(x - 1, y - 5, _shade(c, 26))


def _path(bk, pts):
    """A pale gravel avenue, 4 px wide, with darker edges."""
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        L = math.hypot(bx - ax, by - ay)
        nx, ny = -(by - ay) / L, (bx - ax) / L
        for k in range(int(L * 2) + 1):
            t = k / (L * 2)
            for o in (-2, -1, 0, 1, 2):
                c = GRAVEL if abs(o) < 2 else _shade(GRAVEL, -26)
                bk.px(ax + (bx - ax) * t + nx * o, ay + (by - ay) * t + ny * o, c)


def _piazza(bk, x0, y0, x1, y1):
    """An oval piazza in warm travertine, its edge softened into the grass, with a faint ring of
    darker paving round the middle."""
    cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
    rnd = bk.rnd
    for yy in range(int(y0) - 1, int(y1) + 2):
        for xx in range(int(x0) - 1, int(x1) + 2):
            d = ((xx + 0.5 - cx) / rx) ** 2 + ((yy + 0.5 - cy) / ry) ** 2
            if d > 1.08 or (d > 0.94 and rnd.random() < (d - 0.94) * 7):
                continue                                         # a ragged, grassy edge
            c = (224, 210, 176)
            if 0.55 < d < 0.62:
                c = (206, 186, 150)                              # a ring of darker setts
            elif rnd.random() < 0.06:
                c = _shade(c, rnd.choice([-10, 8]))
            bk.px(xx, yy, c)