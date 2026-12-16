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
