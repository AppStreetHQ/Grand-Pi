"""The circuit itself drawn at the screen's native resolution: tarmac, thin track-limit lines,
red/white kerbs, the chequered start/finish line, gantry and grid boxes.

The venue around it (scenery, grandstand, runoff) stays pixel art in the 480x270 background; this
layer sits on top of it, covering the pixel version of the track and its barrier with runoff of
the same colour, so the cars race on a crisp, wide circuit set in a pixel world.

Drawn once per track and screen scale (supersampled for smooth edges) and cached as a PNG: in
``tracks/<id>/`` for the shipped scales, otherwise under ~/.cache/formulazero.
"""
from __future__ import annotations

import hashlib
import math
import os
import time
from pathlib import Path

import pygame

from ..sim.track import Track, tracks_dir
from .sprites import hex_rgb
from .venue import TRACK_W, H, Projection, circuit_colours

SS = 2                       # supersampling factor
VERSION = "v4"

# widths outward from the centreline, in world (480x270) pixels, relative to the half-width
TARMAC = 0.9                 # tarmac runs this far past the half-width (uses the old border)
KERB_IN, KERB_OUT = 0.15, 1.6    # kerbs straddle the tarmac edge
COVER = 3.3                  # covers the pixel-art barrier underneath (venue draws it to hw+2, runoff to hw+3.5)
LIMIT_LINE = 0.14            # thin track-limit line at the tarmac edge
KERB_JOIN_M = 60            # kerbs closer than this join up into one (m)
KERB_MIN_M = 40             # shortest kerb drawn (m)
KERB_GAP_M = 90             # ...and bridge gaps up to this long within one bend (m)
KERB_CURV = 1 / 160          # kerbs where the bend is tighter than this (1/m)

def _style(track: Track) -> dict:
    """Colours for this track's style: runoff and tarmac come from the venue's circuit colours (so
    the layer blends into the pixel art); the racing line and limit lines are derived from them."""
    c = circuit_colours(track)
    asphalt = c["asphalt"]
    light = sum(c["runoff"]) > 150                      # pale runoff (grass, sand) or dark (city)
    return dict(asphalt=asphalt, asphalt_hi=_mix(asphalt, (255, 255, 255), 0.05),
                runoff=c["runoff"], limit=(168, 172, 184) if light else (150, 154, 172))


def _cache_path(track: Track, scale: float, part: str = "") -> list[Path]:
    src = (Path(tracks_dir()) / track.id / "track.json").read_bytes()
    key = hashlib.sha1(src + f"{VERSION}:{scale:.3f}".encode()).hexdigest()[:12]
    name = f"track_hd{part}_{scale:g}x_{key}.png"
    home = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "formulazero"
    return [Path(tracks_dir()) / track.id / name, home / f"{track.id}-{name}"]


def track_layer(track: Track, scale: float, deck: bool = False) -> pygame.Surface:
    """Transparent (TRACK_W x H) * scale surface with the circuit drawn on it.
    deck=True: only a figure-eight's bridge deck (drawn again over cars passing beneath it)."""
    paths = _cache_path(track, scale, "_deck" if deck else "")
    for p in paths:
        if p.exists():
            try:
                return pygame.image.load(str(p))
            except pygame.error:
                pass
    surf = _draw(track, scale, deck_only=deck)
    for p in paths[::-1]:          # user cache first; the repo copy is written by `bake --hd`
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            pygame.image.save(surf, str(p))
            break
        except OSError:
            continue
    return surf


def track_window(track: Track, scale: float, clip, deck: bool = False) -> pygame.Surface:
    """Just the (x, y, w, h) world-px window of the circuit at `scale` (for a zoomed replay)."""
    return _draw(track, scale, deck_only=deck, clip=clip)


def bake_shipped(track: Track, scale: float) -> Path:
    """Write the cached layer(s) into the track folder (to ship them with the repo)."""
    for deck in ((False, True) if track.bridge else (False,)):
        surf = _draw(track, scale, deck_only=deck)
        p = _cache_path(track, scale, "_deck" if deck else "")[0]
        pygame.image.save(surf, str(p))
    return _cache_path(track, scale)[0]


_circuit: tuple | None = None      # (key, points, kerbed) of the last track asked for


def circuit(track: Track, step: int = 1) -> tuple[list, list]:
    """The centreline in world px, (x, y, heading, sample) every step samples, and whether there's
    a kerb at each sample. Kept for the last track: every replay window of a race needs them."""
    global _circuit
    key = (track.id, track.digest, step)
    if _circuit is None or _circuit[0] != key:
        at = Projection(track).at
        _circuit = (key, [at(i) + (i,) for i in range(0, track.n, step)], _kerbed(track))
    return _circuit[1:]


def _kerbed(track: Track) -> list[bool]:
    n = track.n
    curv = track.curvature
    kerbed = [abs(curv[i]) > KERB_CURV for i in range(n)]
    # one kerb all round a bend: bridge short gaps where it eases between two apexes
    # (a double-apex hairpin), as long as it keeps turning the same way
    i = 0
    while i < n:
        if kerbed[i] and not kerbed[(i + 1) % n]:
            j = 1
            while j <= KERB_GAP_M and not kerbed[(i + j) % n]:
                j += 1
            same_way = all(curv[(i + m) % n] * curv[i] > 0 for m in range(1, j))
            if j <= KERB_JOIN_M or (j <= KERB_GAP_M and same_way):
                for m in range(1, j):
                    kerbed[(i + m) % n] = True
            i += j
        else:
            i += 1

    # no stubby kerbs: any shorter than KERB_MIN_M is lengthened evenly both ways
    runs, i0 = [], next((i for i in range(n) if not kerbed[i]), None)
    if i0 is not None:
        start = None
        for m in range(1, n + 1):
            i = (i0 + m) % n
            if kerbed[i] and start is None:
                start = m
            elif not kerbed[i] and start is not None:
                runs.append((i0 + start, m - start))
                start = None
    for a, ln in runs:
        if ln < KERB_MIN_M:
            pad = (KERB_MIN_M - ln + 1) // 2
            for m in range(-pad, ln + pad):
                kerbed[(a + m) % n] = True
    return kerbed


def _breathe(todo, every: int, rest_s: float):
    """todo, with a short rest after every few: a replay's window is drawn while the race goes on,
    and Python runs one thread at a time, so without the rests the picture stutters."""
    for i, x in enumerate(todo):
        if i % every == every - 1:
            time.sleep(rest_s)
        yield x


def _draw(track: Track, scale: float, deck_only: bool = False, clip=None) -> pygame.Surface:
    proj = Projection(track)
    k = scale * SS
    if clip is None:
        ox = oy = 0.0
        w, h = int(round(TRACK_W * scale)) * SS, int(round(H * scale)) * SS
    else:                                   # just this (x, y, w, h) world-px window
        ox, oy = clip[0] * k, clip[1] * k
        w, h = int(round(clip[2] * scale)) * SS, int(round(clip[3] * scale)) * SS
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    style = _style(track)
    hw = proj.half_w
    n = track.n
    step = max(1, int(0.6 / (proj.ppm * k)))      # ~0.6 output px between samples
    line, kerbed = circuit(track, step)
    pts = [(x * k - ox, y * k - oy, hd, i) for x, y, hd, i in line]

    if clip is not None:                      # only the stretch near the window
        m = (hw + COVER + 2) * k
        near = [p for p in pts if -m < p[0] < w + m and -m < p[1] < h + m]
        keep = {p[3] for p in near}
        pts = [p for j, p in enumerate(pts) if p[3] in keep or pts[(j + 1) % len(pts)][3] in keep
               or pts[j - 1][3] in keep]

    def ring(radius, colour, where=None):
        r = radius * k
        for x, y, hd, i in pts if clip is None else _breathe(pts, 12, 0.004):
            if where is None or where(i):
                pygame.draw.circle(s, colour, (x, y), r)

    def side_quads(r0, r1, colour_at, every=1):
        """Bands either side of the centreline between offsets r0 and r1 (world px)."""
        for a, b in zip(pts[::every], pts[every::every] + pts[:1]):
            col = colour_at(a[3])
            if col is None or (b[3] - a[3]) % n > 3 * step * every:   # culled gap (a window)
                continue
            for side in (-1, 1):
                q = []
                for (x, y, hd, _), rr in ((a, r0), (a, r1), (b, r1), (b, r0)):
                    nx, ny = -math.sin(hd) * side, math.cos(hd) * side
                    q.append((x + nx * rr * k, y + ny * rr * k))
                pygame.draw.polygon(s, col, q)

    if deck_only:
        _deck(s, track, pts, k, hw, style, ring, side_quads)
        return pygame.transform.smoothscale(s, (w // SS, h // SS))

    # runoff (hides the pixel barrier), tarmac, racing line, then kerbs and edge lines on top
    ring(hw + COVER, style["runoff"])
    edge = hw + TARMAC
    ring(edge, style["asphalt"])
    ring(hw * 0.35, style["asphalt_hi"])            # a lighter, rubbered-in racing line
    ring(hw * 0.22, _mix(style["asphalt_hi"], style["asphalt"], 0.5))
    side_quads(edge - LIMIT_LINE, edge, lambda i: None if kerbed[i] else style["limit"])
    kerb_m = 5.0                                     # kerb blocks, in metres along the track
    # a venue can paint its kerbs: render.scenery.kerbs = ["#rrggbb", ...] cycled block by block
    kerb_cols = [hex_rgb(c) if isinstance(c, str) else tuple(c)
                 for c in (track.render or {}).get("scenery", {}).get("kerbs", [])] or [(250, 250, 252), (228, 30, 40)]
    side_quads(hw + KERB_IN, hw + KERB_OUT,
               lambda i: kerb_cols[int(i / kerb_m) % len(kerb_cols)] if kerbed[i] else None)

    _start_finish(s, track, proj, k, hw, ox, oy)
    _grid(s, track, proj, k, ox, oy)
    if track.bridge:
        _deck(s, track, pts, k, hw, style, ring, side_quads)
    out = pygame.transform.smoothscale(s, (w // SS, h // SS))
    return out


PARAPET, PARAPET_D = (206, 204, 196), (120, 118, 112)


def _deck(s, track, pts, k, hw, style, ring, side_quads):
    """A figure-eight's crossover: the strand on the bridge drawn again on top, as a deck with
    concrete parapets along both sides, casting a soft shadow across the road below."""
    a, b = track.bridge["over"]
    mid_lo, mid_hi = a + (b - a) * 0.12, b - (b - a) * 0.12       # where it's actually over the road
    on = lambda i: track.on_bridge(i)                              # noqa: E731 (samples are 1 m)
    mid = lambda i: mid_lo <= i <= mid_hi or mid_lo <= i + track.length <= mid_hi   # noqa: E731
    edge = hw + TARMAC
    shadow = pygame.Surface(s.get_size(), pygame.SRCALPHA)
    sw = edge + 1.2
    for p0, p1 in zip(pts, pts[1:]):                 # one band, offset a little down-right
        if mid(p0[3]) and mid(p1[3]) and p1[3] - p0[3] < 8:
            q = []
            for (x, y, hd, _), side in ((p0, -1), (p0, 1), (p1, 1), (p1, -1)):
                q.append((x - math.sin(hd) * sw * side * k + 1.2 * k, y + math.cos(hd) * sw * side * k + 2.0 * k))
            pygame.draw.polygon(shadow, (0, 0, 0, 90), q)
    s.blit(shadow, (0, 0))
    # bands, not discs, so the deck's ends meet the road without a visible cap
    side_quads(0, edge, lambda i: style["asphalt"] if on(i) else None)
    side_quads(0, hw * 0.35, lambda i: style["asphalt_hi"] if on(i) else None)
    side_quads(0, hw * 0.22, lambda i: _mix(style["asphalt_hi"], style["asphalt"], 0.5) if on(i) else None)
    side_quads(edge - LIMIT_LINE, edge, lambda i: style["limit"] if on(i) else None)
    side_quads(edge, edge + 1.3, lambda i: PARAPET_D if mid(i) else None)
    side_quads(edge, edge + 0.9, lambda i: PARAPET if mid(i) else None)


def _mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def _start_finish(s, track, proj, k, hw, ox=0.0, oy=0.0):
    x, y, hd = proj.at(0.0)
    tx, ty = math.cos(hd), math.sin(hd)
    nx, ny = -math.sin(hd), math.cos(hd)

    def P(across, along):
        return ((x + nx * across + tx * along) * k - ox, (y + ny * across + ty * along) * k - oy)

    # chequered band: 2 rows deep across the track
    cells = 8
    half = hw + TARMAC
    cw = 2 * half / cells
    for row in range(2):
        for c in range(cells):
            a0 = -half + c * cw
            col = (246, 246, 250) if (c + row) % 2 else (12, 12, 16)
            pygame.draw.polygon(s, col, [P(a0, row * cw), P(a0 + cw, row * cw),
                                         P(a0 + cw, (row + 1) * cw), P(a0, (row + 1) * cw)])
    if track.render.get("scenery", {}).get("bricks"):
        _bricks(s, P, half, k)
    # gantry: a beam across, on two posts outside the barrier, with start lights
    g = hw + COVER + 0.6
    beam = [P(-g, -2.6), P(g, -2.6), P(g, -3.6), P(-g, -3.6)]
    pygame.draw.polygon(s, (84, 88, 108), beam)
    pygame.draw.polygon(s, (170, 176, 196), [P(-g, -2.6), P(g, -2.6), P(g, -2.9), P(-g, -2.9)])
    for side in (-1, 1):
        cx, cy = P(side * g, -3.1)
        pygame.draw.circle(s, (200, 205, 220), (cx, cy), 0.9 * k)
        pygame.draw.circle(s, (90, 92, 110), (cx, cy), 0.55 * k)
    for j in range(5):
        cx, cy = P(-1.6 + j * 0.8, -3.1)
        pygame.draw.circle(s, (40, 10, 14), (cx, cy), 0.28 * k)


def _bricks(s, P, half, k):
    """A strip of old red bricks laid across the track just before the line (render.scenery
    bricks: true), in staggered courses, each brick a slightly different weathered shade."""
    import random
    rnd = random.Random(1909)
    depth, courses = 3.2, 6
    pygame.draw.polygon(s, (92, 70, 62), [P(-half, -depth), P(half, -depth), P(half, 0), P(-half, 0)])
    bl, ch = 1.1, depth / courses
    for row in range(courses):
        a = -half - (bl / 2 if row % 2 else 0)
        while a < half:
            a0, a1 = max(a, -half), min(a + bl, half)
            g = 0.06
            c = rnd.choice([(150, 66, 48), (162, 76, 54), (138, 60, 46), (170, 88, 62), (128, 56, 44)])
            pygame.draw.polygon(s, c, [P(a0 + g, -depth + row * ch + g), P(a1 - g, -depth + row * ch + g),
                                       P(a1 - g, -depth + (row + 1) * ch - g), P(a0 + g, -depth + (row + 1) * ch - g)])
            a += bl


def _grid(s, track, proj, k, ox=0.0, oy=0.0):
    g = track.grid
    first, spacing = g.get("first_slot_m", 6.0), g.get("spacing_m", 8.0)
    for slot in range(22):
        sm = -(first + slot * spacing)
        side = -0.5 if slot % 2 == 0 else 0.5
        gx, gy, hd = proj.at(sm, side)
        tx, ty = math.cos(hd), math.sin(hd)
        nx, ny = -math.sin(hd), math.cos(hd)
        half = proj.half_w * 0.42
        lw = 0.22

        def P(across, along):
            return ((gx + nx * across + tx * along) * k - ox, (gy + ny * across + ty * along) * k - oy)
        col = (220, 222, 232)
        # a bracket: line across in front of the car, short legs back along each side
        pygame.draw.polygon(s, col, [P(-half, 3.2), P(half, 3.2), P(half, 3.2 - lw), P(-half, 3.2 - lw)])
        for a in (-half, half - lw):
            pygame.draw.polygon(s, col, [P(a, 3.2), P(a + lw, 3.2), P(a + lw, 1.6), P(a, 1.6)])
