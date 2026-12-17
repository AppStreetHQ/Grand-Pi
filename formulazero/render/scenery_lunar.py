"""Scenery for a circuit on the Moon (style "lunar"), seen from straight above in low sunlight
from the west: grey regolith with darker mare patches, craters of every size (lit on their
eastern inner wall, shadowed on the western), a moon base of white domes, habitat modules and
solar arrays joined by tunnels, a landing pad with a lander, six-wheeled rovers leaving tracks,
and a black monolith visited by astronauts. Original art, inspired by feel only.

Hints in track.json render.scenery (all in 480x270 map px):

``craters_px``   [[x, y, r], ...] big craters; smaller ones are scattered everywhere
``craters``      how many small craters to scatter (default 140)
``maria_px``     [[x, y, rx, ry], ...] darker, smoother mare plains
``base_px``      [x0, y0, x1, y1] the moon base: domes, modules, solar arrays, a dish
``pad_px``       [x, y, r] a landing pad with a lander parked on it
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
    pad = scn.get("pad_px")
    if pad:
        keep.append((pad[0] - pad[2] - 3, pad[1] - pad[2] - 3, pad[0] + pad[2] + 3, pad[1] + pad[2] + 3))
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
    if pad:
        _pad(bk, *pad)
    for x, y, hd in scn.get("rovers_px", []):
        _rover(bk, x, y, math.radians(hd))
    if mono:
        _monolith(bk, *mono)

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


def _pad(bk, x, y, r):
    """A landing pad: a scorched disc with a pale ring and four lights, a lander on it."""
    s = bk.surf
    pygame.draw.circle(s, (96, 96, 98), (x, y), r)
    pygame.draw.circle(s, (180, 180, 176), (x, y), r, 1)
    pygame.draw.circle(s, (120, 120, 120), (x, y), r - 3, 1)
    for k in range(4):
        a = k * math.pi / 2 + math.pi / 4
        bk.px(x + math.cos(a) * (r - 1), y + math.sin(a) * (r - 1), (250, 210, 80))
    # the lander, from above: gold-foil body, four splayed legs with pads, a grey ascent stage
    for a in (0.8, 2.35, 3.95, 5.5):
        ex, ey = x + math.cos(a) * 6, y + math.sin(a) * 6
        pygame.draw.line(s, (170, 170, 176), (x, y), (ex, ey))
        bk.px(ex, ey, (210, 210, 214))
    pygame.draw.rect(s, (200, 150, 40), (x - 3, y - 3, 7, 7))
    pygame.draw.rect(s, (236, 190, 70), (x - 3, y - 3, 4, 4))
    pygame.draw.rect(s, (176, 178, 186), (x - 1, y - 2, 3, 3))
    bk.px(x - 1, y - 2, (220, 222, 228))
    for k in range(5):                                        # its shadow to the east
        bk.px(x + 4, y - 2 + k, SHADOW)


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
