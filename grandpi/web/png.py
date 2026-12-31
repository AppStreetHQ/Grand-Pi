"""PNG encoding that leaves the TV alone: pygame's own encoder keeps Python to itself until it is
done (about a second for a full track on a Pi Zero 2 W, and the race stands still on screen);
here the pixels are taken in thin strips and zlib does the work with the display free to run."""
from __future__ import annotations

import struct
import zlib

STRIP = 16      # rows at a time


def png_bytes(surf) -> bytes:
    import pygame
    w, h = surf.get_size()
    alpha = bool(surf.get_flags() & pygame.SRCALPHA)
    fmt, row = ("RGBA", w * 4) if alpha else ("RGB", w * 3)
    z = zlib.compressobj(6)
    out = []
    for y in range(0, h, STRIP):
        px = pygame.image.tobytes(surf.subsurface((0, y, w, min(STRIP, h - y))), fmt)
        out.append(z.compress(b"".join(b"\0" + px[i:i + row] for i in range(0, len(px), row))))
    out.append(z.flush())

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6 if alpha else 2, 0, 0, 0))
            + chunk(b"IDAT", b"".join(out)) + chunk(b"IEND", b""))
