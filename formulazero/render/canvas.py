"""Hi-res HUD drawing: layout stays in the 480x270 world units the rest of the display uses,
but each HUD piece is drawn sharp at screen resolution (k screen px per world px) with real
fonts, Inter for text and JetBrains Mono for numbers, close to the web pages' look.

A Canvas wraps one piece's surface; (ox, oy) is the piece's top-left in world units, so callers
keep using the same world coordinates they always did.
"""
from __future__ import annotations

from pathlib import Path

import pygame

FONTS = Path(__file__).resolve().parents[2] / "assets" / "fonts"

# (file, size in world px, extra letter spacing in world px). Sizes give a cap height of
# about 5 world px for the row text, the same as the old pixel font.
STYLES = {
    "small": ("Inter-SemiBold.ttf", 6.6, 0.0),
    "bold": ("Inter-ExtraBold.ttf", 6.9, 0.0),
    "code": ("Inter-ExtraBold.ttf", 7.0, 0.35),
    "big": ("Inter-ExtraBold.ttf", 12.0, 0.0),
    "mono": ("JetBrainsMono-Medium.ttf", 6.4, 0.0),
    "monob": ("JetBrainsMono-Bold.ttf", 6.4, 0.0),
}

_fonts: dict = {}
_glyphs: dict = {}           # words already drawn, the latest used last
_glyph_bytes = 0
KEEP_BYTES = 6_000_000       # most memory they may take. Times and gaps used to be kept too, each new
                             # one a picture of its own: 40-60 MB within a race, a lot on a Pi Zero


def reset() -> None:
    """Forget loaded fonts (they die with pygame.quit(); a fresh display loads them again)."""
    global _glyph_bytes
    _fonts.clear()
    _glyphs.clear()
    _glyph_bytes = 0


def font(style: str, k: float):
    key = (style, round(k, 3))
    f = _fonts.get(key)
    if f is None:
        name, size, track = STYLES[style]
        f = pygame.font.Font(str(FONTS / name), max(6, round(size * k)))
        cap = f.metrics("H")[0]
        # where the middle of the capitals sits below the top of a rendered line
        f_mid = f.get_ascent() - (cap[3] if cap else f.get_ascent() * 0.7) / 2
        f = _fonts[key] = (f, f_mid, track * k)
    return f


class Canvas:
    def __init__(self, surf: pygame.Surface, k: float, ox: float = 0.0, oy: float = 0.0):
        self.surf, self.k, self.ox, self.oy = surf, k, ox, oy

    def _p(self, x, y):
        return (x - self.ox) * self.k, (y - self.oy) * self.k

    def _r(self, rect):
        x, y, w, h = rect
        x0, y0 = self._p(x, y)
        return pygame.Rect(round(x0), round(y0), max(1, round(w * self.k)), max(1, round(h * self.k)))

    def fill(self, colour):
        self.surf.fill(colour)

    def rect(self, colour, rect, width: float = 0, radius: float = 0):
        w = 0 if not width else max(1, round(width * self.k * 0.75))
        pygame.draw.rect(self.surf, colour, self._r(rect), w, border_radius=round(radius * self.k))

    def line(self, colour, a, b, width: float = 1):
        pygame.draw.line(self.surf, colour, self._p(*a), self._p(*b), max(1, round(width * self.k * 0.5)))

    def circle(self, colour, centre, r, width: float = 0):
        pygame.draw.circle(self.surf, colour, self._p(*centre), r * self.k,
                           0 if not width else max(1, round(width * self.k * 0.5)))

    def polygon(self, colour, pts):
        pygame.draw.polygon(self.surf, colour, [self._p(x, y) for x, y in pts])

    def size(self, style: str, s: str) -> float:
        f, _, track = font(style, self.k)
        return (f.size(s)[0] + track * max(0, len(s) - 1)) / self.k

    def _img(self, style, s, colour):
        global _glyph_bytes
        key = (style, round(self.k, 3), s, colour)
        img = _glyphs.pop(key, None)
        if img is None:
            f, _, track = font(style, self.k)
            if track and len(s) > 1:
                parts = [f.render(ch, True, colour) for ch in s]
                w = sum(p.get_width() for p in parts) + round(track * (len(s) - 1))
                img = pygame.Surface((w, f.get_height()), pygame.SRCALPHA)
                x = 0
                for p in parts:
                    img.blit(p, (x, 0))
                    x += p.get_width() + round(track)
            else:
                img = f.render(s, True, colour)
            _glyph_bytes += img.get_width() * img.get_height() * 4
            while _glyph_bytes > KEEP_BYTES and _glyphs:           # let the longest unused go
                old = _glyphs.pop(next(iter(_glyphs)))
                _glyph_bytes -= old.get_width() * old.get_height() * 4
        _glyphs[key] = img
        return img

    def text(self, style: str, s: str, colour, pos, right: bool = False, mid: float | None = None) -> float:
        """Draw s with its capitals centred on world y = mid (default: where the old 8 px pixel
        font put them for a line at pos[1]). Returns the width in world px."""
        if not s:
            return 0.0
        f, f_mid, _ = font(style, self.k)
        # numbers (monospaced) are put together from their digits, which is the same picture:
        # a gap or a lap time is hardly ever seen twice, so there's no point keeping it
        parts = [self._img(style, ch, colour) for ch in (s if style in ("mono", "monob") else (s,))]
        width = sum([img.get_width() for img in parts])
        x, y = pos
        if mid is None:
            mid = y + (11.0 if style == "big" else 5.5)
        px, py = self._p(x, mid)
        if right:
            px -= width
        x, y = round(px), round(py - f_mid)
        for img in parts:
            self.surf.blit(img, (x, y))
            x += img.get_width()
        return width / self.k
