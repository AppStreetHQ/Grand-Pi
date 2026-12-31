"""Pixel-art rain over the circuit: slanted stripes, a world pixel wide, falling across the map.

Cheap enough for the Pi Zero 2 W: one small texture (a pair of stripes) drawn a few dozen times,
batched by the GPU, so only the stripes themselves cost fill rate (a full-screen sheet of rain
would blend the whole picture every frame). Where each pair is depends only on the clock: nothing
is kept between frames. view.html draws the same thing from the same numbers.
"""
from __future__ import annotations

import random

import pygame

from .venue import TRACK_W, H

PAIRS = 110                # pairs of stripes in the heaviest rain
SPR_W, SPR_H = 9, 12       # the sprite, world px
FALL = (190.0, 270.0)      # world px per second
SLANT = 0.34               # px blown left per px fallen
# (x, y) of each stripe's pixels: two stripes, slanted the way they fall
STRIPES = [(8, 0), (8, 1), (7, 2), (7, 3), (7, 4), (6, 5), (6, 6),
           (3, 6), (3, 7), (2, 8), (2, 9), (2, 10), (1, 11)]
COLOUR = (196, 220, 255)
ALPHA = 215


def _drops() -> list[tuple[float, float, float]]:
    rng = random.Random(7)
    return [(rng.uniform(0, TRACK_W), rng.uniform(0, H), rng.uniform(*FALL)) for _ in range(PAIRS)]


DROPS = _drops()


def sprite() -> pygame.Surface:
    s = pygame.Surface((SPR_W, SPR_H), pygame.SRCALPHA)
    s.fill((*COLOUR, 0))
    for x, y in STRIPES:
        s.set_at((x, y), (*COLOUR, ALPHA))
    return s


# snow (a venue with render.snow): the same machinery, a few scattered flakes per sprite,
# drifting down slowly and a little sideways; it falls all race and doesn't touch the sim
FLAKES = [(1, 0), (0, 1), (1, 1), (2, 1), (1, 2), (6, 4), (4, 8), (8, 10)]
SNOW_FALL = (18.0, 34.0)
SNOW_SLANT = -0.18
SNOW_COLOUR = (244, 248, 255)
SNOW_DROPS = [(x, y, v * (SNOW_FALL[0] + (SNOW_FALL[1] - SNOW_FALL[0]) * (v - FALL[0]) / (FALL[1] - FALL[0])) / v)
              for x, y, v in DROPS]
SNOW_STRENGTH = 0.7


def snow_sprite() -> pygame.Surface:
    s = pygame.Surface((SPR_W, SPR_H), pygame.SRCALPHA)
    s.fill((*SNOW_COLOUR, 0))
    for x, y in FLAKES:
        s.set_at((x, y), (*SNOW_COLOUR, 230))
    return s


def places(t: float, strength: float, snow: bool = False):
    """Top-left of each pair of stripes (or flakes) at time t (s), in whole world px."""
    span_y, span_x = H + SPR_H, TRACK_W - SPR_W
    drops, slant = (SNOW_DROPS, SNOW_SLANT) if snow else (DROPS, SLANT)
    for x0, y0, v in drops[:round(PAIRS * min(1.0, strength))]:
        fall = y0 + v * t
        yield int((x0 - slant * fall) % span_x), int(fall % span_y) - SPR_H


def web_config(snow: bool = False) -> dict:
    """What the browser needs to draw the same rain (or snow)."""
    if snow:
        return dict(drops=[[round(v, 2) for v in d] for d in SNOW_DROPS], stripes=FLAKES, slant=SNOW_SLANT,
                    size=[SPR_W, SPR_H], colour="rgba(%d,%d,%d,0.9)" % SNOW_COLOUR)
    return dict(drops=[[round(v, 2) for v in d] for d in DROPS], stripes=STRIPES, slant=SLANT,
                size=[SPR_W, SPR_H], colour="rgba(%d,%d,%d,%.2f)" % (*COLOUR, ALPHA / 255))
