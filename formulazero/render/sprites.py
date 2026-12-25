"""Car sprites: a top-down single-seater silhouette, pre-rendered at N rotations per livery.

Pre-rendering means no rotation work per frame (important on the Pi Zero): each car is one blit.
"""
from __future__ import annotations

import math

import pygame

ANGLES = 32
SIZE = 17  # sprite canvas (px); the car is about 12x7
TYRE = (14, 14, 16)
COCKPIT = (18, 18, 22)


def hex_rgb(h: str) -> tuple[int, int, int]:
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def car_pixel(lx: float, ly: float, body, accent, helmet):
    """Colour of the car at car-local (lx forward, ly right) in pixels, or None."""
    ay = abs(ly)
    if 5.0 <= lx <= 6.2 and ay <= 3.2:
        return accent                                   # front wing
    if 2.2 <= lx <= 4.4 and 2.0 <= ay <= 3.3:
        return TYRE                                     # front tyres
    if 1.0 <= lx < 5.0 and ay <= 0.9:
        return body                                     # nose
    if -0.9 <= lx <= 1.3 and ay <= 1.0:
        return helmet if lx > -0.3 else COCKPIT         # helmet / cockpit rim
    if -2.4 <= lx <= -1.2 and ay <= 0.6:
        return helmet                                   # T-cam, matches helmet
    if -3.4 <= lx <= 1.0 and ay <= 1.9:
        return body                                     # sidepods / tub
    if -4.8 <= lx <= -2.2 and 2.0 <= ay <= 3.5:
        return TYRE                                     # rear tyres
    if -4.8 <= lx < -3.4 and ay <= 1.0:
        return body                                     # engine cover
    if -6.2 <= lx < -4.8 and ay <= 2.8:
        return tuple(v // 3 for v in body)              # rear wing
    return None


def make_car_sprites(body_hex: str, accent_hex: str, helmet_hex: str) -> list[pygame.Surface]:
    body, accent, helmet = hex_rgb(body_hex), hex_rgb(accent_hex), hex_rgb(helmet_hex)
    out = []
    c = SIZE / 2
    for k in range(ANGLES):
        ang = k * 2 * math.pi / ANGLES
        ca, sa = math.cos(ang), math.sin(ang)
        surf = pygame.Surface((SIZE, SIZE), pygame.SRCALPHA)
        for py in range(SIZE):
            for px in range(SIZE):
                dx, dy = px + 0.5 - c, py + 0.5 - c
                col = car_pixel(dx * ca + dy * sa, -dx * sa + dy * ca, body, accent, helmet)
                if col is not None:
                    surf.set_at((px, py), col)
        out.append(surf)
    return out


def sprite_for(sprites: list[pygame.Surface], heading: float) -> pygame.Surface:
    k = int(round(heading / (2 * math.pi) * ANGLES)) % ANGLES
    return sprites[k]


# ---------------------------------------------------------------- hi-res cars
CAR_LEN, CAR_WID = 13.0, 8.0     # canvas around the silhouette, in world pixels
SUBSAMPLES = 3                    # per axis, for smooth (anti-aliased) edges


def _rrect(lx, ly, x0, x1, y0, y1, r):
    """Inside an axis-aligned rectangle with rounded corners (radius r)?"""
    if not (x0 <= lx <= x1 and y0 <= ly <= y1):
        return False
    cx = min(max(lx, x0 + r), x1 - r)
    cy = min(max(ly, y0 + r), y1 - r)
    return (lx - cx) ** 2 + (ly - cy) ** 2 <= r * r


def _shade(c, d):
    return tuple(max(0, min(255, v + d)) for v in c)


def car_hires_pixel(lx: float, ly: float, body, accent, helmet):
    """A more detailed plan view of the same car for hi-res drawing (lx forward, ly right, in
    world pixels; same footprint as car_pixel): tapered nose, rounded tyres, suspension arms,
    coke-bottle sidepods, cockpit, helmet and T-cam."""
    ay = abs(ly)
    dark = tuple(v // 3 for v in body)
    # front wing with dark endplates
    if 5.0 <= lx <= 6.2 and ay <= 3.3:
        if ay >= 3.0 or lx >= 6.0:
            return (30, 30, 36)
        return accent
    # tyres
    if _rrect(lx, ay, 2.2, 4.3, 2.0, 3.25, 0.45) or _rrect(lx, ay, -4.9, -2.4, 2.0, 3.55, 0.5):
        return (58, 58, 64) if abs(ay - 2.6) < 0.12 else TYRE
    # suspension arms
    if ay <= 2.05 and (abs(lx - 3.0) < 0.12 or abs(lx - 3.6) < 0.12 or abs(lx + 3.3) < 0.12 or abs(lx + 3.9) < 0.12):
        return (40, 40, 46)
    # nose: tapers to a rounded tip
    if 1.0 <= lx <= 5.4:
        hw = 0.95 - (lx - 1.0) / 4.4 * 0.55
        if ay <= hw:
            return _shade(body, 40) if ay < 0.2 else body
    if 5.4 < lx <= 5.75 and (lx - 5.4) ** 2 + ly * ly <= 0.4 ** 2:
        return body
    # cockpit, helmet, halo
    if (lx - 0.25) ** 2 / 1.1 ** 2 + ly ** 2 / 0.72 ** 2 <= 1.0:
        if (lx - 0.05) ** 2 + ly ** 2 <= 0.5 ** 2:
            return _shade(helmet, 50) if lx > 0.25 and ly < -0.1 else helmet
        return COCKPIT
    # T-cam / airbox, in the helmet colour
    if -2.0 <= lx <= -1.2 and ay <= 0.38:
        return helmet
    # sidepods: coke-bottle shape
    if -3.7 <= lx <= 1.0:
        if lx > -0.6:
            hw = 1.0 + (1.0 - lx) / 1.6 * 0.9
        elif lx > -2.2:
            hw = 1.9
        else:
            hw = 1.9 - (-2.2 - lx) / 1.5 * 1.0
        if ay <= hw:
            if ay > hw - 0.25:
                return _shade(body, -35)
            return _shade(body, 25) if 0.9 < ay < 1.3 and lx < 0.2 else body
    # engine cover
    if -5.0 <= lx < -3.7 and ay <= 0.9 - (-3.7 - lx) / 1.3 * 0.35:
        return _shade(body, 30) if ay < 0.15 else body
    # rear wing with endplates
    if -6.2 <= lx < -5.0 and ay <= 2.9:
        return (30, 30, 36) if ay >= 2.65 else dark
    return None


def _sc_half_width(lx: float) -> float:
    """Plan-view half-width of the Safety Car body: round nose, front arches, a pinched waist,
    wide rear arches over the engine, rounded tail."""
    pts = ((-5.3, 1.7), (-5.1, 2.3), (-4.4, 2.6), (-3.0, 2.7), (-1.6, 2.5), (-0.4, 2.3),
           (1.2, 2.3), (2.6, 2.45), (3.6, 2.45), (4.6, 2.15), (5.1, 1.6), (5.3, 0.9))
    if lx < pts[0][0] or lx > pts[-1][0]:
        return -1.0
    for (x0, w0), (x1, w1) in zip(pts, pts[1:]):
        if lx <= x1:
            return w0 + (w1 - w0) * (lx - x0) / (x1 - x0)
    return -1.0


def sc_hires_pixel(lx: float, ly: float, body, accent, _unused=None):
    """The Safety Car: a classic rear-engined sports coupe from above (fictional, no badges):
    round headlights in sloping front wings, short bonnet, windscreen, roof with a light bar,
    a long fastback rear window over louvred engine cover, wide hips and a full-width tail light."""
    ay = abs(ly)
    hw = _sc_half_width(lx)
    if lx >= 0.9 and 1.15 <= lx <= 1.55 and 2.2 <= ay <= 2.75:       # door mirrors
        return _shade(body, -30)
    if hw < 0 or ay > hw:
        return None
    edge = hw - ay
    if edge < 0.18:
        return _shade(body, -55)                                     # outline / shadowed sides
    # round headlights set in the front wings
    if (lx - 4.15) ** 2 + (ay - 1.55) ** 2 <= 0.5 ** 2:
        return (255, 246, 214) if (lx - 4.25) ** 2 + (ay - 1.5) ** 2 <= 0.3 ** 2 else (150, 150, 160)
    # full-width tail light
    if -5.15 <= lx <= -4.85 and ay <= hw - 0.3:
        return (200, 26, 34)
    # windscreen, raked back
    if 0.9 <= lx <= 2.0 and ay <= 1.75 - (lx - 0.9) * 0.25:
        return (40, 52, 70) if ay > 0.25 or lx < 1.7 else (70, 86, 108)
    # roof, with the light bar across it
    if -1.1 <= lx < 0.9 and ay <= 1.65:
        if 0.0 <= lx <= 0.5 and ay <= 1.45:
            if lx < 0.07 or lx > 0.43 or ay > 1.36:
                return (36, 36, 42)
            other = (255, 196, 40) if accent[1] < 150 else (255, 122, 0)   # flashing pattern
            return accent if int((ly + 1.45) / 0.58) % 2 == 0 else other
        return _shade(body, 22) if ay < 0.9 else body
    # long sloping rear window
    if -2.7 <= lx < -1.1 and ay <= 1.45 - (-1.1 - lx) * 0.25:
        return (40, 52, 70)
    # louvred engine lid
    if -4.6 <= lx < -2.7 and ay <= 1.05:
        return _shade(body, -40) if (int((lx + 4.6) / 0.32) % 2 == 0 and lx < -3.2) else _shade(body, 10)
    # wheel-arch highlights on the hips and front wings
    if (-3.9 <= lx <= -2.1 or 2.6 <= lx <= 3.8) and edge < 0.6:
        return _shade(body, 30)
    # orange livery stripes down the sides
    if 0.25 < edge < 0.5 and -2.0 < lx < 2.4:
        return accent
    # front bonnet dips between the raised wings
    if 2.0 < lx < 4.9 and ay < 0.9:
        return _shade(body, -12)
    return _shade(body, 15) if ay < 0.35 else body


def buggy_hires_pixel(lx: float, ly: float, body, accent, helmet):
    """A race car as an open moon buggy (a venue can ask for these, see track.json render.cars),
    from above, in the same footprint: six wire-mesh wheels under gold fenders, an open
    tubular frame in the team colour with accent rails, the driver's helmet in the seat with a
    life-support backpack behind it in the helmet colour (so team-mates still tell apart), a
    dish antenna up front and a tool rack at the back."""
    ay = abs(ly)
    # wheels: wide wire-mesh tyres with a chevron tread, gold fenders over the outer half
    for wx in (3.7, 0.0, -3.7):
        if abs(lx - wx) <= 1.15 and 2.3 <= ay <= 3.9:
            if ay >= 3.55 and abs(lx - wx) <= 0.95:
                return (214, 168, 52)                               # fender
            if abs(lx - wx) > 0.95 and ay > 3.5:
                return None
            tread = int((lx - wx + 2) / 0.45 + (ay - 2.3) / 0.6) % 2
            return (64, 66, 72) if tread else (40, 40, 46)
    # front dish antenna on a short mast, off to the left
    if (lx - 5.0) ** 2 + (ly + 1.2) ** 2 <= 0.85 ** 2:
        return (246, 246, 250) if (lx - 5.15) ** 2 + (ly + 1.3) ** 2 > 0.2 else (190, 194, 204)
    if 4.4 <= lx <= 5.9 and 0.2 <= ly <= 1.6:                       # nose: accent bumper
        return accent if lx > 5.5 else _shade(body, 20)
    # the open frame
    if -4.9 <= lx <= 5.9 and ay <= 2.3:
        if ay >= 1.95 or lx >= 5.6 or lx <= -4.6:
            return accent                                           # side and end rails
        # driver: helmet in the seat, backpack behind in the helmet colour
        if (lx - 0.5) ** 2 + ly ** 2 <= 0.75 ** 2:
            return _shade(helmet, 50) if lx > 0.7 and ly < -0.15 else helmet
        if (lx - 1.15) ** 2 + ly ** 2 <= 0.95 ** 2 and lx > 1.0:
            return (210, 170, 50)                                   # gold visor
        if -1.4 <= lx <= -0.25 and ay <= 1.0:
            return _shade(helmet, -25) if ay > 0.8 else helmet
        if -0.8 <= lx <= 2.2 and ay <= 1.45:
            return (236, 236, 240) if ay > 0.95 else (200, 202, 210)  # white suit on the seat
        if -4.4 <= lx <= -2.4 and ay <= 1.6:                        # tool rack
            return (48, 48, 54) if int((lx + 4.4) / 0.5) % 2 else (90, 92, 100)
        # floor pan in the team colour, cross tubes darker
        if abs(lx - 3.0) < 0.15 or abs(lx + 2.0) < 0.15:
            return _shade(body, -50)
        return body if ay < 1.7 else _shade(body, -25)
    return None


def sb_hires_pixel(lx: float, ly: float, body, accent, _unused=None):
    """The Safety Buggy (Moon): the race buggy in silver with a flashing light bar across the
    frame behind the driver; ``accent`` is the bar's colour this frame."""
    if -2.1 <= lx <= -1.15 and abs(ly) <= 1.95:                      # light bar
        if lx < -2.0 or lx > -1.25 or abs(ly) > 1.85:
            return (36, 36, 42)
        other = (255, 196, 40) if accent[1] < 150 else (255, 122, 0)
        return accent if int((ly + 1.85) / 0.62) % 2 == 0 else other
    return buggy_hires_pixel(lx, ly, body, (255, 140, 30), (236, 236, 240))


SLEIGH_X, SLEIGH_SX, SLEIGH_SY = -3.2, 0.57, 0.75   # the sleigh fills the back half of the car's footprint
REINDEER_AHEAD = 3.25                              # ...its reindeer the front half: their sprite's centre (canvas px)


def _readable(body):
    """A team colour made to stand out at race size on snow and dark track: greys near the
    asphalt are lifted (Nige: team colours were hard to see zoomed out)."""
    r, g, b = body
    if max(r, g, b) - min(r, g, b) < 40 and 60 < (r + g + b) / 3 < 150:      # grey, close to the track
        return _shade(body, 60)
    return body


def sleigh_hires_pixel(lx: float, ly: float, body, accent, helmet):
    """A race car as a Santa-style sleigh (a venue can ask for these, see track.json render.cars),
    from above in the back half of the car's footprint: one big rounded tub in the team colour
    (Nige: the team must be obvious at race size), a thin outline (dark on light colours, light
    on dark ones) so it stands off the snow and the track, gold runner tips curling up at the
    front, and small: the driver's helmet (team-mates apart) and the sack of presents behind.
    Its reindeer (reindeer_hires_pixel) are a separate sprite ahead of it."""
    body = _readable(body)
    lum = 0.3 * body[0] + 0.59 * body[1] + 0.11 * body[2]
    edge = (28, 28, 38) if lum > 70 else (236, 238, 246)
    ay = abs(ly)
    # the runners (Nige: keep the skis): gold blades either side of the tub, curling up and in at the front
    if -6.1 <= lx <= -0.2 and 2.75 <= ay <= 3.3:
        return (250, 214, 110) if ay < 3.05 else (206, 160, 52)
    if -0.2 < lx <= 0.9 and 1.6 <= ay <= 3.3:
        d = math.hypot(lx + 0.2, ay - 2.3)
        if 0.55 <= d <= 1.0 and lx > -0.2:
            return (250, 214, 110) if d < 0.8 else (206, 160, 52)
    cx, hx, hy = -3.05, 3.1, 2.6
    v = ((lx - cx) / hx) ** 4 + (ly / hy) ** 4
    if v > 1.0:
        return None
    if v > 0.70:
        return edge                                                  # the outline
    if (lx + 1.45) ** 2 + ly ** 2 <= 0.85 ** 2:                       # the driver's helmet
        return _shade(helmet, 50) if lx > -1.3 and ly < -0.2 else helmet
    if (lx + 4.75) ** 2 + (ly * 1.1) ** 2 <= 0.75 ** 2:              # the sack of presents
        return (168, 120, 72) if abs(ly) > 0.15 else (200, 40, 48)
    if lx > -0.75:
        return accent                                                # a band of the team's second colour at the nose
    return body


def reindeer_hires_pixel(lx: float, ly: float, *_):
    """A sleigh's team from above, facing +x, centred REINDEER_AHEAD in front of the sleigh's car
    centre: two reindeer side by side, and the lead reindeer in front with a glowing red nose,
    in red and gold harness, traces running back to the sleigh."""
    fur, dark, belly = (128, 84, 52), (88, 56, 34), (176, 132, 92)
    antler = (246, 236, 206)

    def deer(dx, dy, lead=False):
        if (dx / 1.25) ** 2 + (dy / 0.62) ** 2 <= 1.0:                       # body
            if abs(dx - 0.15) < 0.16:
                return (200, 40, 48) if abs(dy) < 0.5 else (250, 214, 110)   # harness band
            return belly if dx < -0.9 else (fur if abs(dy) < 0.38 else dark)
        if (dx - 1.65) ** 2 / 0.5 ** 2 + dy ** 2 / 0.36 ** 2 <= 1.0:          # head
            return fur
        if 2.05 <= dx <= 2.45 and abs(dy) <= 0.2:                           # muzzle and nose
            if dx > 2.2:
                return (255, 40, 40) if lead else (40, 28, 22)
            return belly
        a = abs(dy)
        if 1.1 <= dx <= 1.9 and 0.3 <= a <= 1.05:                           # antlers
            if abs(a - 0.3 - (dx - 1.1) * 0.85) < 0.17 or (abs(dx - 1.6) < 0.14 and a < 0.9) \
                    or (abs(dx - 1.3) < 0.12 and a > 0.55):
                return antler
        for lxp, lyp in ((0.85, 0.55), (-0.85, 0.5)):                      # legs reaching out
            if abs(dx - lxp - (0.2 if dy > 0 else -0.2)) < 0.14 and lyp <= a <= lyp + 0.32:
                return dark
        return None

    if lx > 0.2:                                                        # the lead reindeer, red nose
        c = deer(lx - 1.5, ly, lead=True)
        if c:
            return c
    else:
        for side in (-0.85, 0.85):
            c = deer(lx + 1.35, ly - side)
            if c:
                return c
    # traces back to the sleigh
    if abs(abs(ly) - 0.3) < 0.08 and -0.15 < lx < 0.3:
        return (250, 214, 110)
    if abs(abs(ly) - 0.85) < 0.08 and -3.2 <= lx < -2.55:
        return (250, 214, 110)
    return None


def _sleigh_body(lx: float, ly: float, body, accent, helmet):
    """The sleigh itself, in its own unsquashed frame (lx -5.4..6.1), facing +x: two gold runners curling up and in at the
    front, a swooping tub in the team colour with an accent rim, the driver's helmet in the
    seat (so team-mates still tell apart) and a sack of presents with a wrapped box at the back."""
    ay = abs(ly)
    # runners: long gold blades either side, curling inward at the nose
    if 4.4 < lx <= 6.1:
        d = math.hypot(lx - 4.4, ay - 2.05)
        if 0.65 <= d <= 1.25 and ay >= 1.2:
            return (250, 214, 110) if d < 0.9 else (206, 160, 52)
    if -5.4 <= lx <= 4.4 and 2.55 <= ay <= 3.25:
        if lx < -5.0 and ay > 2.9:
            return None
        return (250, 214, 110) if ay < 2.8 else (206, 160, 52)
    # struts from the runners up to the tub
    if 2.05 <= ay < 2.55 and (abs(lx + 2.8) < 0.3 or abs(lx - 1.9) < 0.3):
        return (120, 92, 40)
    # the tub: square back, a rounded swoop at the front
    inside = -4.9 <= lx <= 2.4 and ay <= 2.1
    if 2.4 < lx <= 4.3:
        inside = ((lx - 2.4) / 1.9) ** 2 + (ay / 2.1) ** 2 <= 1.0
    if not inside:
        return None
    edge = ay >= 1.7 or lx <= -4.55 or (lx > 2.4 and ((lx - 2.4) / 1.55) ** 2 + (ay / 1.7) ** 2 > 1.0)
    if edge:
        return accent if lx > -4.55 else _shade(body, -45)       # rim (dark backrest)
    if (lx - 0.9) ** 2 + ly ** 2 <= 0.8 ** 2:                       # the driver's helmet
        return _shade(helmet, 50) if lx > 1.1 and ly < -0.15 else helmet
    if (lx - 1.6) ** 2 + ly ** 2 <= 0.9 ** 2 and lx > 1.45:
        return (30, 30, 36)                                         # visor
    if -2.0 <= lx <= 0.4 and ay <= 1.25:
        return (200, 40, 48) if ay < 1.0 else (246, 246, 246)       # a red coat with white trim
    # the sack of presents, and one wrapped box poking out of it
    if -2.9 <= lx <= -1.9 and -1.5 <= ly <= -0.3:
        return (250, 214, 110) if abs(lx + 2.4) < 0.15 or abs(ly + 0.9) < 0.15 else (40, 150, 70)
    if (lx + 3.2) ** 2 + (ly * 1.15) ** 2 <= 1.35 ** 2:
        return (168, 120, 72) if (lx + 3.4) ** 2 + (ly - 0.3) ** 2 > 0.35 else (196, 150, 96)
    if abs(lx - 3.1) < 0.12:
        return _shade(body, -40)                                    # dash seam
    return _shade(body, 18) if lx > 2.4 else body


def sr_hires_pixel(lx: float, ly: float, body, accent, _unused=None):
    """The Safety Reindeer's sleigh: the race sleigh in silver with a flashing light bar across
    the tub behind the driver; ``accent`` is the bar's colour this frame."""
    if -3.3 <= lx <= -2.45 and abs(ly) <= 1.95:
        if lx < -3.2 or lx > -2.55 or abs(ly) > 1.85:
            return (36, 36, 42)
        other = (255, 196, 40) if accent[1] < 150 else (255, 122, 0)
        return accent if int((ly + 1.85) / 0.62) % 2 == 0 else other
    return sleigh_hires_pixel(lx, ly, body, (200, 40, 48), (236, 236, 240))


def make_car_hires(body_hex: str, accent_hex: str, helmet_hex: str, scale: float,
                   pixel=car_hires_pixel) -> pygame.Surface:
    """The car drawn at output resolution (scale = screen px per world px), facing +x, with
    anti-aliased edges. The GPU rotates it each frame, so cars turn and move smoothly."""
    body, accent, helmet = hex_rgb(body_hex), hex_rgb(accent_hex), hex_rgb(helmet_hex)
    w, h = max(4, round(CAR_LEN * scale)), max(4, round(CAR_WID * scale))
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    n = SUBSAMPLES
    for py in range(h):
        for px in range(w):
            acc = [0, 0, 0]
            hits = 0
            for sy in range(n):
                for sx in range(n):
                    lx = (px + (sx + 0.5) / n) / scale - CAR_LEN / 2
                    ly = (py + (sy + 0.5) / n) / scale - CAR_WID / 2
                    col = pixel(lx, ly, body, accent, helmet)
                    if col is not None:
                        hits += 1
                        acc[0] += col[0]
                        acc[1] += col[1]
                        acc[2] += col[2]
            if hits:
                surf.set_at((px, py), (acc[0] // hits, acc[1] // hits, acc[2] // hits, 255 * hits // (n * n)))
    return surf
