"""Scenery for a circuit on the Moon (style "lunar"), seen from straight above in low sunlight
from the west: grey regolith with darker mare patches, craters of every size (lit on their
eastern inner wall, shadowed on the western), a moon base of white domes, habitat modules and
solar arrays joined by tunnels, a transmission dish on a lattice mast, six-wheeled rovers leaving tracks,
and a black monolith visited by astronauts. Original art, inspired by feel only.

Hints in track.json render.scenery (all in 480x270 map px):

``craters_px``   [[x, y, r], ...] big craters; smaller ones are scattered everywhere
``craters``      how many small craters to scatter (default 140)
``maria_px``     [[x, y, rx, ry], ...] darker, smoother mare plains
``base_px``      [x0, y0, x1, y1] the moon base: domes, modules, solar arrays, a dish
``dish_px``      [x, y] a big transmission dish on a lattice mast, side-on (base centre)
``quarry_px``    [x0, y0, x1, y1] a cheese quarry: terraced pit cut into a seam of cheese, a digger
                 cutting wedges, stacks of wedges and a loaded cart
``rocket_px``    [x, y] a retro rocket standing on its fins, side-on (base centre), on a launch pad
``buggies_px``   [[x, y, heading_deg], ...] open two-seater moon buggies with astronauts aboard
``rovers_px``    [[x, y, heading_deg], ...] rovers, each trailing tyre tracks behind it
``monolith_px``  [x, y] a black monolith (base centre) with astronauts round it
``stands_px``    extra grandstands as in the airfield style: [x0, x1, y] or [x, y0, y1, "v"]
"""
from __future__ import annotations

import math
import random

import pygame

DUST = (132, 130, 126)
DUST_L = (150, 148, 143)
DUST_D = (116, 114, 111)
MARE = (98, 98, 98)
SHADOW = (58, 58, 62)
SUIT = [(236, 236, 240), (226, 226, 232), (246, 246, 250)]
VISOR = [(220, 170, 40), (230, 120, 40), (90, 160, 255), (230, 60, 60), (60, 200, 120)]


def _shade(c, d):
    return tuple(max(0, min(255, v + d)) for v in c)


def _mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def draw(bk) -> None:
    from .venue import TRACK_W, H, circuit_colours, moved_flag_posts
    rnd, s, scn = bk.rnd, bk.surf, bk.scn
    hw = bk.half

    # ------------------------------------------------------------------ regolith and maria
    maria = scn.get("maria_px", [])
    for y in range(H):
        for x in range(TRACK_W):
            v = math.sin(x * 0.11 + y * 0.05) * 0.5 + math.sin(x * 0.031 - y * 0.083 + 2.1)
            c = DUST_L if v > 1.1 else DUST_D if v < -0.9 else DUST
            m = max((1 - ((x - mx) / rx) ** 2 - ((y - my) / ry) ** 2 for mx, my, rx, ry in maria),
                    default=-1)
            if m > 0:
                c = _mix(c, MARE, min(1.0, m * 3))
            s.set_at((x, y), c)
    for _ in range(9000):                                  # grainy dust
        x, y = rnd.randrange(TRACK_W), rnd.randrange(H)
        s.set_at((x, y), _shade(tuple(s.get_at((x, y)))[:3], rnd.choice([-10, -6, 6, 10])))

    # ------------------------------------------------------------------ keep-out boxes
    keep = []
    base = scn.get("base_px")
    if base:
        keep.append((base[0] - 3, base[1] - 3, base[2] + 3, base[3] + 3))
    dish = scn.get("dish_px")
    if dish:
        keep.append((dish[0] - 12, dish[1] - 22, dish[0] + 18, dish[1] + 6))
    quarry = scn.get("quarry_px")
    if quarry:
        keep.append((quarry[0] - 3, quarry[1] - 3, quarry[2] + 3, quarry[3] + 12))
    rocket = scn.get("rocket_px")
    if rocket:
        keep.append((rocket[0] - 12, rocket[1] - 36, rocket[0] + 24, rocket[1] + 8))
    mono = scn.get("monolith_px")
    if mono:
        keep.append((mono[0] - 14, mono[1] - 20, mono[0] + 24, mono[1] + 9))
    gs = scn.get("grandstand_px")
    if gs:
        keep.append((gs[0] - 3, gs[2] - 13, gs[1] + 3, gs[2] + 14))
    stands = scn.get("stands_px", [])
    for st in stands:
        if len(st) == 4:
            keep.append((st[0] - 3, st[1] - 3, st[0] + 12, st[2] + 3))
        else:
            keep.append((st[0] - 3, st[2] - 13, st[1] + 3, st[2] + 14))
    for fx, fy in moved_flag_posts(bk.proj).values():
        keep.append((fx - 6, fy - 8, fx + 6, fy + 5))

    def free(x, y, r):
        if bk.near(x, y, hw + 4.0 + r) or not (r <= x < TRACK_W - r and 12 + r <= y < H - r):
            return False
        return not any(a - r <= x <= c + r and b - r <= y <= d + r for a, b, c, d in keep)

    # ------------------------------------------------------------------ craters
    crnd = random.Random(7)                 # own stream: craters stay put when other things move
    for cx, cy, r in scn.get("craters_px", []):
        _crater(bk, cx, cy, r, crnd)
    big = [tuple(c) for c in scn.get("craters_px", [])]
    placed = 0
    for _ in range(scn.get("craters", 140) * 6):
        if placed >= scn.get("craters", 140):
            break
        r = min(9, int(1 + crnd.paretovariate(1.6)))
        x, y = crnd.uniform(4, TRACK_W - 4), crnd.uniform(14, H - 4)
        if not free(x, y, r + 1) or any(math.hypot(x - a, y - b) < c + r + 1 for a, b, c in big):
            continue
        _crater(bk, x, y, r, crnd)
        placed += 1
        if r >= 4:
            big.append((x, y, r))

    # ------------------------------------------------------------------ the circuit
    bk.circuit(**circuit_colours(bk.track))

    # ------------------------------------------------------------------ the base and its kit
    if base:
        _base(bk, *base)
    if quarry:
        _quarry(bk, *quarry)
    if dish:
        _dish(bk, *dish)
    for x, y, hd in scn.get("rovers_px", []):
        _rover(bk, x, y, math.radians(hd))
    for k, (x, y, hd) in enumerate(scn.get("buggies_px", [])):
        _buggy(bk, x, y, math.radians(hd), k)
    if mono:
        _monolith(bk, *mono)
    if rocket:
        _rocket(bk, *rocket)

    # ------------------------------------------------------------------ crowd and furniture
    # spectators in spacesuits: white specks, a few with a coloured visor or suit stripe
    bk.fans(colours=SUIT * 3 + VISOR, keep=keep)
    for st in stands:
        if len(st) == 4:
            bk.stand(st[0], st[1], st[2], (176, 182, 196), vertical=True)
        else:
            bk.stand(st[0], st[1], st[2], (176, 182, 196))
    bk.grandstand(roof=(176, 182, 196))
    bk.start_finish()


# ---------------------------------------------------------------------- sprites
def _crater(bk, cx, cy, r, rnd):
    """A bowl lit from the west: the western inner wall in shadow, the eastern one bright, a
    raised rim brighter on its sunward (western) outer side, and a little ejecta round it."""
    s = bk.surf
    rr = r + 1.2
    for y in range(int(cy - rr - 1), int(cy + rr + 2)):
        for x in range(int(cx - rr - 1), int(cx + rr + 2)):
            dx, dy = x + 0.5 - cx, y + 0.5 - cy
            d = math.hypot(dx, dy)
            if d > rr or not (0 <= x < s.get_width() and 0 <= y < s.get_height()):
                continue
            base = tuple(s.get_at((x, y)))[:3]
            if d <= r - 0.6:                                  # floor and inner walls
                t = dx / max(r, 1)                            # -1 west wall .. +1 east wall
                wall = (d / r) ** 2
                if t < 0:
                    c = _mix(_shade(base, -14), SHADOW, min(1.0, -t * wall * 1.6))
                else:
                    c = _mix(_shade(base, -10), (196, 194, 188), t * wall * 0.8)
            else:                                             # the rim
                c = _shade(base, 26 if dx < 0 else -8)
            s.set_at((x, y), c)
    if r >= 4:                                                # ejecta: pale flecks round big ones
        for _ in range(int(r * 4)):
            a, d = rnd.uniform(0, math.tau), r + 1.5 + rnd.random() * r * 0.8
            bk.px(cx + math.cos(a) * d, cy + math.sin(a) * d, (162, 160, 155))


def _dome(bk, x, y, r):
    """A white pressure dome from above: shaded towards the east, a ring of windows."""
    s = bk.surf
    for yy in range(y - r, y + r + 1):
        for xx in range(x - r, x + r + 1):
            dx, dy = xx - x, yy - y
            d = math.hypot(dx, dy)
            if d <= r:
                lit = 1 - ((dx + r * 0.4) ** 2 + (dy + r * 0.3) ** 2) / (2.2 * r * r)
                bk.px(xx, yy, _mix((150, 154, 166), (250, 250, 252), max(0.0, min(1.0, lit))))
    for k in range(8):
        a = k * math.pi / 4
        bk.px(x + math.cos(a) * r * 0.62, y + math.sin(a) * r * 0.62, (90, 130, 180))
    for k in range(r + 2):                                    # shadow cast to the east
        bk.px(x + r + 1, y - r // 2 + k, SHADOW)


def _base(bk, x0, y0, x1, y1):
    """Domes, long habitat modules and solar arrays joined by tunnels, plus a radio dish."""
    s = bk.surf
    w, h = x1 - x0, y1 - y0
    tunnel = (184, 186, 192)
    big = (x0 + w * 0.35, y0 + h * 0.45)
    domes = [(int(big[0]), int(big[1]), 9), (int(x0 + w * 0.78), int(y0 + h * 0.3), 6),
             (int(x0 + w * 0.2), int(y0 + h * 0.85), 5)]
    mods = [(int(x0 + w * 0.55), int(y0 + h * 0.72), 16, 5), (int(x0 + w * 0.05), int(y0 + h * 0.12), 14, 5)]
    for (ax, ay, _), (bx, by, _) in zip(domes, domes[1:]):    # tunnels first, buildings on top
        pygame.draw.line(s, tunnel, (ax, ay), (bx, ay), 3)
        pygame.draw.line(s, tunnel, (bx, ay), (bx, by), 3)
    for mx, my, mw, mh in mods:
        pygame.draw.line(s, tunnel, (domes[0][0], domes[0][1]), (mx + mw // 2, my + mh // 2), 3)
    for mx, my, mw, mh in mods:
        pygame.draw.rect(s, SHADOW, (mx + 1, my + 1, mw, mh))
        pygame.draw.rect(s, (228, 230, 236), (mx, my, mw, mh))
        pygame.draw.line(s, (250, 250, 252), (mx, my), (mx + mw - 1, my))
        for k in range(2, mw - 1, 3):
            bk.px(mx + k, my + 2, (90, 130, 180))             # portholes
        bk.px(mx + mw - 2, my + 1, (230, 60, 60))             # beacon
    for dx, dy, r in domes:
        _dome(bk, dx, dy, r)
    # solar arrays: dark blue panels in a row along the bottom-right
    for k in range(4):
        px_, py_ = int(x0 + w * 0.62) + k * 7, int(y1 - 6)
        if px_ + 5 > x1:
            break
        pygame.draw.rect(s, SHADOW, (px_ + 1, py_ + 1, 5, 6))
        pygame.draw.rect(s, (36, 52, 110), (px_, py_, 5, 6))
        for yy in range(py_, py_ + 6, 2):
            pygame.draw.line(s, (70, 96, 170), (px_, yy), (px_ + 4, yy))
    # radio dish, top right, tipped towards Earth
    dx_, dy_ = int(x1 - 6), int(y0 + h * 0.72)
    pygame.draw.circle(s, SHADOW, (dx_ + 2, dy_ + 1), 5)
    pygame.draw.circle(s, (214, 216, 222), (dx_, dy_), 5)
    pygame.draw.circle(s, (240, 240, 244), (dx_ - 1, dy_ - 1), 3)
    bk.px(dx_, dy_, (120, 122, 130))
    # a few astronauts out and about
    for k in range(5):
        ax, ay = x0 + 4 + (k * 37) % max(1, w - 8), y0 + h * 0.98 - (k % 2) * 3
        bk.px(ax, ay, SUIT[0])
        bk.px(ax + 1, ay, (220, 170, 40))


def _dish(bk, x, y):
    """A big transmission dish seen side-on: a lattice mast on a concrete plinth carrying a white
    parabolic dish tipped up at the sky, with its feed horn on three struts, shadow thrown east."""
    s = bk.surf
    for k in range(14):                                       # long shadow east, low sun
        for j in range(2):
            bk.px(x + 4 + k, y - j, _mix(_shade(DUST, -40), DUST_D, k / 18))
    pygame.draw.rect(s, (150, 150, 152), (x - 4, y - 1, 9, 2))            # plinth
    pygame.draw.line(s, (196, 198, 204), (x - 3, y - 1), (x - 1, y - 9))  # lattice legs
    pygame.draw.line(s, (196, 198, 204), (x + 3, y - 1), (x + 1, y - 9))
    for k, (a, b) in enumerate(((-2, -3), (2, -3), (-1, -6), (1, -6))):  # cross bracing
        bk.px(x + a, y + b, (120, 122, 130))
    bk.px(x, y - 2, (120, 122, 130)); bk.px(x, y - 5, (120, 122, 130))
    pygame.draw.rect(s, (90, 92, 100), (x - 1, y - 11, 3, 3))            # pivot head
    d = pygame.Surface((22, 22), pygame.SRCALPHA)
    pygame.draw.ellipse(d, (236, 238, 242), (1, 9, 20, 7))                # dish face
    pygame.draw.ellipse(d, (196, 198, 206), (3, 12, 16, 4))               # its shaded bowl
    pygame.draw.ellipse(d, (250, 250, 252), (1, 9, 20, 7), 1)             # bright rim
    for ex in (3, 19):                                                    # feed struts
        pygame.draw.line(d, (150, 152, 160), (ex, 12), (11, 3))
    pygame.draw.line(d, (150, 152, 160), (11, 12), (11, 3))
    pygame.draw.rect(d, (60, 62, 70), (10, 2, 3, 2))                      # feed horn
    d = pygame.transform.rotate(d, 28)                                    # tipped up to the west
    s.blit(d, d.get_rect(center=(x - 1, y - 17)))


def _tracks(bk, x, y, cx, cy, nx, ny, gauge, length, wob_amp=2.0):
    s = bk.surf
    for k in range(6, length):                                # tyre tracks, wobbling a little
        if k % 2:
            continue
        wob = math.sin(k * 0.12) * wob_amp
        for side in (-gauge, gauge):
            tx, ty = x - cx * k + nx * (side + wob), y - cy * k + ny * (side + wob)
            if not (0 <= int(tx) < s.get_width() and 0 <= int(ty) < s.get_height()):
                continue
            if bk.near(tx, ty, bk.half + 3):
                continue
            bk.px(tx, ty, _shade(tuple(s.get_at((int(tx), int(ty))))[:3], -22))


def _buggy(bk, x, y, hd, k):
    """An open two-seat moon buggy from above: six wire wheels, a silver frame, two seats
    with a suited crew, a mesh dish on a mast at the front, and its tracks curving behind."""
    cx, cy = math.cos(hd), math.sin(hd)
    nx, ny = -cy, cx
    _tracks(bk, x, y, cx, cy, nx, ny, 4.5, 50, 3.0)

    def P(a, b):
        return x + cx * a + nx * b, y + cy * a + ny * b
    for a in range(-5, 6):                                    # chassis frame and deck
        for b in range(-3, 4):
            edge = abs(b) == 3 or abs(a) == 5
            bk.px(*P(a, b), (214, 216, 222) if edge else (128, 130, 140))
    for a, b in ((-4, -4.5), (-4, 4.5), (0, -4.5), (0, 4.5), (4, -4.5), (4, 4.5)):  # six wheels
        for da in (-1, 0, 1):
            for db in (-0.5, 0.5):
                bk.px(*P(a + da, b + db), (30, 30, 34))
        bk.px(*P(a, b + (-1.6 if b < 0 else 1.6)), (220, 170, 50))
    visor = VISOR[k % len(VISOR)]
    for b in (-1.5, 1.5):                                     # crew: white suits, coloured visors
        bk.px(*P(-1, b), SUIT[0]); bk.px(*P(0, b), SUIT[1]); bk.px(*P(1, b), visor)
    for a in (5, 6, 7):                                       # mesh dish on its mast, up front
        bk.px(*P(a, 0), (240, 240, 244))
    bk.px(*P(6, -1), (240, 240, 244)); bk.px(*P(6, 1), (240, 240, 244))
    for j in range(-2, 4):                                    # shadow east
        bk.px(x + 7, y + j, SHADOW)


def _rover(bk, x, y, hd):
    """A six-wheeled rover from above, with two lines of tyre tracks trailing behind it."""
    s = bk.surf
    cx, cy = math.cos(hd), math.sin(hd)
    nx, ny = -cy, cx
    for k in range(6, 60):                                    # tracks, wobbling a little
        wob = math.sin(k * 0.12) * 2.0
        for side in (-2.2, 2.2):
            tx = x - cx * k + nx * (side + wob)
            ty = y - cy * k + ny * (side + wob)
            if k % 2 == 0:
                if not (0 <= int(tx) < s.get_width() and 0 <= int(ty) < s.get_height()):
                    continue
                if bk.near(tx, ty, bk.half + 3):
                    continue
                bk.px(tx, ty, _shade(tuple(s.get_at((int(tx), int(ty))))[:3], -16))
    for a in (-3, 0, 3):                                      # wheels
        for side in (-2.5, 2.5):
            bk.px(x + cx * a + nx * side, y + cy * a + ny * side, (40, 40, 44))
    for a in range(-3, 4):                                    # body
        for side in (-1, 0, 1):
            bk.px(x + cx * a + nx * side, y + cy * a + ny * side, (214, 216, 222) if a < 2 else (200, 150, 40))
    bk.px(x + cx * 2, y + cy * 2, (90, 130, 180))             # cab glass
    bk.px(x - cx * 2 + nx, y - cy * 2 + ny, (230, 60, 60))    # mast light
    for k in range(1, 4):                                     # shadow east
        bk.px(x + 4, y - 2 + k, SHADOW)


def _monolith(bk, x, y):
    """A tall black slab standing on the regolith (side-on, like the venues' other tall things),
    its long shadow thrown east, astronauts gathered round and footprints leading to it."""
    s = bk.surf
    for k in range(20):                                       # the long shadow, low sun
        for j in range(3):
            bk.px(x + 3 + k, y - j, _mix(_shade(DUST, -40), DUST_D, k / 26))
    pygame.draw.rect(s, (14, 14, 16), (x - 2, y - 17, 5, 18))
    pygame.draw.line(s, (60, 60, 68), (x - 2, y - 17), (x - 2, y))        # a glint on its west edge
    pygame.draw.line(s, (36, 36, 42), (x - 2, y - 17), (x + 2, y - 17))   # its top edge
    rnd = random.Random(2001)
    for k in range(70):                                       # footprints wandering in
        t = k / 70
        fx = x - 12 + math.sin(t * 7) * 3 - 0 * t
        fy = y + 8 - t * 6
        if k % 2 == 0:
            bk.px(fx - 6 * (1 - t), fy, _shade(DUST, -18))
    for ax, ay, v in ((-7, 3, 0), (-5, 6, 1), (6, 4, 2), (8, 1, 3), (-9, -1, 4)):
        bk.px(x + ax, y + ay, SUIT[rnd.randrange(3)])
        bk.px(x + ax + 1, y + ay, VISOR[v])
        bk.px(x + ax, y + ay + 1, SHADOW)


def _rocket(bk, x, y):
    """A 1950s-style rocket standing on three fins, seen side-on: a cream body with a red nose
    and red fins, a porthole, rivet bands and a nozzle, on a scorched pad, its shadow thrown east."""
    s = bk.surf
    pygame.draw.ellipse(s, (92, 92, 94), (x - 11, y - 3, 23, 7))           # scorched launch pad
    pygame.draw.ellipse(s, (172, 172, 168), (x - 11, y - 3, 23, 7), 1)
    for k in range(26):                                                   # long shadow, low sun
        w = 3 if k < 18 else 2 if k < 24 else 1
        for j in range(w):
            bk.px(x + 5 + k, y + 1 - j, _mix(_shade(DUST, -48), DUST_D, k / 34))
    cream, cream_l, cream_d = (238, 230, 206), (252, 248, 232), (196, 186, 160)
    red, red_l, red_d = (210, 40, 46), (238, 84, 80), (150, 24, 32)
    top, base = y - 33, y - 6                                             # the body's extent
    for yy in range(top, base + 1):                                       # pointed nose, fat body
        r = yy - top
        if r < 11:
            half = 0.4 + 3.4 * (r / 11) ** 0.55                           # ogive nose cone
        else:
            t = (r - 11) / (base - top - 11)
            half = 3.8 + 0.5 * math.sin(math.pi * t * 0.8) - 1.2 * max(0.0, t - 0.8) / 0.2
        for xx in range(int(round(x - half)), int(round(x + half)) + 1):
            u = (xx - (x - half)) / (2 * half + 1e-6)                     # 0 west .. 1 east
            nose = r < 11
            c = (red_l if u < 0.3 else red if u < 0.75 else red_d) if nose else \
                (cream_l if u < 0.3 else cream if u < 0.75 else cream_d)
            bk.px(xx, yy, c)
    for yy in (top + 11, base - 3):                                       # rivet bands
        pygame.draw.line(s, (150, 150, 158), (x - 3, yy), (x + 3, yy))
    bk.px(x, top - 1, (180, 180, 190))                                    # tip
    pygame.draw.circle(s, (120, 124, 136), (x, top + 16), 2)              # porthole
    bk.px(x, top + 16, (110, 170, 230)); bk.px(x - 1, top + 15, (200, 230, 250))
    for side in (-1, 1):                                                  # swept side fins to the ground
        pts = [(x + side * 3, base - 11), (x + side * 9, base + 1), (x + side * 9, base + 5),
               (x + side * 3, base)]
        pygame.draw.polygon(s, red if side < 0 else red_d, pts)
        pygame.draw.line(s, red_l if side < 0 else red, pts[0], pts[1])
    pygame.draw.line(s, red_d, (x, base - 7), (x, base + 5))              # centre fin, edge-on
    pygame.draw.polygon(s, (110, 112, 120), [(x - 2, base + 1), (x + 2, base + 1), (x + 3, base + 4),
                                              (x - 3, base + 4)])         # nozzle
    for k in range(3):                                                    # a little ladder and a visitor
        bk.px(x - 6, base - 1 - k * 2, (176, 178, 186))
    bk.px(x - 10, y, SUIT[0]); bk.px(x - 9, y, VISOR[0]); bk.px(x - 10, y + 1, SHADOW)


CHEESE, CHEESE_L, CHEESE_D, CHEESE_RIND = (246, 204, 70), (255, 228, 120), (210, 164, 40), (196, 120, 30)


def _wedge(bk, x, y, w=6, h=4, flip=False):
    """A wedge of cheese, side-on, sitting on its base at (x, y): pale cut face, a slope of rind
    along the top edge and a couple of holes."""
    for j in range(h):
        span = max(1, int(round(w * (j + 1) / h)))
        for i in range(span):
            xx = x + (w - 1 - i if flip else i)
            yy = y - h + 1 + j
            c = CHEESE_RIND if i == span - 1 else CHEESE_L if j < h // 2 else CHEESE
            bk.px(xx, yy, c)
    if w >= 5:
        bk.px(x + (w - 3 if flip else 2), y - 1, CHEESE_D)                # holes
    if w >= 7:
        bk.px(x + (w - 5 if flip else 4), y - 2, CHEESE_D)


def _quarry(bk, x0, y0, x1, y1):
    """A cheese quarry: an open pit stepping down in oval terraces, each bench's cut face a band
    of cheese pocked with holes, a yellow digger biting wedges out of the face, a haul ramp up to
    the rim, a cart of wedges and neat stacks of wedges waiting by the pit. Lit from the west."""
    s = bk.surf
    rnd = random.Random(1969)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    rx, ry = (x1 - x0) / 2, (y1 - y0) / 2
    levels = 4
    for k in range(levels):                                            # outer rim to pit floor
        t = k / levels
        ex, ey = rx * (1 - t * 0.78), ry * (1 - t * 0.78)
        ox, oy = cx, cy + ry * t * 0.18                                  # floor sits a bit south
        for yy in range(int(oy - ey), int(oy + ey) + 1):
            for xx in range(int(ox - ex), int(ox + ex) + 1):
                d = ((xx + 0.5 - ox) / ex) ** 2 + ((yy + 0.5 - oy) / ey) ** 2
                if d > 1:
                    continue
                c = _shade(DUST, -10 - 9 * k)
                # the bench's cut face: a band along the northern rim of each level, seen face-on
                top = oy - ey * math.sqrt(max(0.0, 1 - ((xx + 0.5 - ox) / ex) ** 2))
                if yy + 0.5 - top < 2.2 and k > 0:
                    c = CHEESE_L if yy + 0.5 - top < 1 else CHEESE
                    if rnd.random() < 0.18:
                        c = CHEESE_D
                elif (xx - ox) < -ex * 0.75:
                    c = _shade(c, -14)                                    # west wall in shadow
                bk.px(xx, yy, c)
    for _ in range(int(rx * ry / 16)):                                   # crumbs on the pit floor
        a, d = rnd.uniform(0, math.tau), math.sqrt(rnd.random()) * 0.3
        bk.px(cx + math.cos(a) * rx * d, cy + ry * 0.15 + math.sin(a) * ry * d,
              rnd.choice([CHEESE, CHEESE_D, CHEESE_L]))
    # haul ramp from the floor up the east side to the rim
    for k in range(int(rx * 0.9)):
        xx = cx + 2 + k
        yy = cy + ry * 0.35 - k * (ry * 0.6) / (rx * 0.9)
        bk.px(xx, yy, _shade(DUST, 16)); bk.px(xx, yy + 1, _shade(DUST, 6))
    # a scoop buggy parked at the pit's south rim, a wedge in its raised scoop
    _scoop_buggy(bk, int(x0 + 12), int(y1 + 8))   # clear of the track (Nige)
    # classic wedges lined up on a pallet by the east rim, ready for collection
    px_, py_ = int(x1 - 6), int(cy + ry * 0.75)
    pygame.draw.rect(s, (150, 110, 60), (px_ - 1, py_ + 1, 50, 2))            # pallet
    pygame.draw.line(s, (110, 80, 44), (px_ - 1, py_ + 2), (px_ + 48, py_ + 2))
    for k in range(3):
        _classic_wedge(bk, px_ + k * 16, py_)
    for mx, my, v in ((cx - 2, cy + ry * 0.2, 0), (x1 + 2, cy + ry * 0.55 - 9, 1)):   # two miners
        bk.px(mx, my, SUIT[0]); bk.px(mx + 1, my, VISOR[v]); bk.px(mx, my + 1, SHADOW)


def _classic_wedge(bk, x, y, flip=False):
    """A classic wedge of cheese in three-quarter view, base front corner at (x, y): a pale
    triangular cut face full of holes, the sloping top cut face going back in warmer yellow, and
    the thick end wrapped in orange rind in shade, outlined so it reads as a solid block."""
    w, h, dx, dy = 11, 8, 4, -3                       # front triangle, then depth back and up
    d = pygame.Surface((w + dx + 2, h - dy + 2), pygame.SRCALPHA)
    ox, oy = 0, h - dy                                 # front-left bottom corner in d
    A, B, C = (ox, oy), (ox + w, oy), (ox + w, oy - h)                 # front face corners
    A2, B2, C2 = ((px + dx, py + dy) for px, py in (A, B, C))
    top, rind, face = _shade(CHEESE, -6), _shade(CHEESE_RIND, -30), _shade(CHEESE_L, 12)
    pygame.draw.polygon(d, top, [A, C, C2, A2])                        # sloping top cut face
    pygame.draw.polygon(d, rind, [B, C, C2, B2])                       # rind on the thick end
    pygame.draw.polygon(d, face, [A, B, C])                            # front cut face
    edge = _shade(CHEESE_RIND, -70)
    pygame.draw.lines(d, edge, False, [A, A2, C2, B2, B])              # silhouette
    pygame.draw.line(d, _shade(CHEESE_D, -20), A, B)
    pygame.draw.line(d, (255, 240, 170), (A[0] + 1, A[1] - 1), (C[0] - 1, C[1] + 1))  # lit ridge
    pygame.draw.line(d, _shade(CHEESE_RIND, 15), C, C2)                # rind lip catching light
    for hx, hy in ((5, 2), (8, 2), (8, 5), (6, 3)):                    # holes in the front face
        d.set_at((ox + hx, oy - hy), CHEESE_D)
        d.set_at((ox + hx, oy - hy + 1), _shade(CHEESE_D, -25))
    for hx, hy in ((5, 6), (9, 9)):                                    # and in the top face
        d.set_at((ox + hx, oy - hy), _shade(CHEESE_D, -10))
    if flip:
        d = pygame.transform.flip(d, True, False)
    for i in range(w + dx + 2):                                        # shadow east
        bk.px(x + 2 + i, y + 1, SHADOW)
    bk.surf.blit(d, (x, y - oy))


def _scoop_buggy(bk, x, y):
    """A cheese-scoop buggy, side-on, facing right (x, y = ground under its middle): a white
    work body with an orange stripe, three big wheels, an astronaut at the controls, a lamp on a
    mast and a big front scoop held up with a wedge in it."""
    s = bk.surf
    for i in range(24):                                                   # shadow east
        bk.px(x - 8 + i, y + 2, SHADOW)
    pygame.draw.rect(s, (232, 234, 240), (x - 9, y - 7, 17, 5))          # body
    pygame.draw.rect(s, (255, 130, 30), (x - 9, y - 5, 17, 1))           # stripe
    pygame.draw.rect(s, (176, 178, 188), (x - 9, y - 3, 17, 1))
    for wx in (-6, 0, 6):                                                 # wheels
        pygame.draw.circle(s, (30, 30, 34), (x + wx, y - 1), 3)
        pygame.draw.circle(s, (110, 110, 118), (x + wx, y - 1), 1)
    pygame.draw.rect(s, SUIT[0], (x - 5, y - 10, 3, 3))                  # driver
    bk.px(x - 3, y - 9, VISOR[0])
    pygame.draw.line(s, (120, 122, 130), (x - 8, y - 7), (x - 8, y - 12))  # lamp mast
    bk.px(x - 8, y - 13, (255, 140, 40))
    pygame.draw.line(s, (80, 82, 90), (x + 7, y - 6), (x + 11, y - 11), 2)   # scoop arm
    pygame.draw.polygon(s, (150, 152, 162), [(x + 10, y - 15), (x + 18, y - 15), (x + 17, y - 10), (x + 11, y - 10)])
    pygame.draw.line(s, (196, 198, 206), (x + 10, y - 15), (x + 18, y - 15))
    for j, span in enumerate((2, 4, 6)):                                  # wedge in the scoop
        for i in range(span):
            bk.px(x + 11 + i, y - 18 + j, CHEESE_RIND if i == span - 1 else CHEESE)
