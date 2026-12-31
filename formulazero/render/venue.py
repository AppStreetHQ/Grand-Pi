"""Venue baking: draws the circuit and its pixel-art scenery once, into a 480x270 background.

The result is cached as ``tracks/<id>/background.png`` so the Pi only pays for it once. Hand-drawn
art can replace that file later; the renderer just loads whatever is there.
Scenery styles are procedural for now: ``neon-city`` (night street circuit), ``forest`` and
``airfield`` (scenery_airfield.py), ``royal-park`` (scenery_park.py), ``oval`` (scenery_oval.py), ``snow`` (scenery_snow.py), ``harbour-town`` / ``riviera`` / ``caspian`` (waterfront street circuits, in scenery_harbour.py).
"""
from __future__ import annotations

import math
import random
from pathlib import Path

import pygame

from ..sim.track import Track, tracks_dir
from .sprites import hex_rgb

W, H = 480, 270
TRACK_W = 340  # the track area; the timing tower panel sits to the right


# Circuit colours per scenery style. The hi-res track layer (trackhd.py) uses the same runoff and
# asphalt so it blends into the pixel venue. A track can override any of them in track.json with
# render.scenery.circuit = {"runoff": "#rrggbb", "asphalt": ..., "barrier": ..., "sheen": ...};
# a new style with no entry here falls back to DEFAULT_CIRCUIT.
CIRCUIT = {
    "neon-city": dict(runoff=(20, 22, 38), barrier=(150, 156, 176), asphalt=(52, 54, 66), sheen=(44, 45, 56)),
    "forest": dict(runoff=(70, 110, 60), barrier=(150, 156, 176), asphalt=(46, 50, 58), sheen=(60, 66, 78)),
    "harbour-town": dict(runoff=(138, 140, 148), barrier=(226, 228, 234), asphalt=(56, 58, 66), sheen=(64, 66, 76)),
    "riviera": dict(runoff=(138, 140, 148), barrier=(226, 228, 234), asphalt=(56, 58, 66), sheen=(64, 66, 76)),
    "caspian": dict(runoff=(138, 140, 148), barrier=(226, 228, 234), asphalt=(56, 58, 66), sheen=(64, 66, 76)),
    "airfield": dict(runoff=(150, 150, 146), barrier=(220, 222, 228), asphalt=(58, 60, 66), sheen=(66, 68, 74)),
    "hills": dict(runoff=(150, 152, 146), barrier=(220, 222, 228), asphalt=(58, 60, 68), sheen=(66, 68, 76)),
    "lunar": dict(runoff=(110, 108, 106), barrier=(214, 216, 222), asphalt=(50, 52, 60), sheen=(60, 62, 72)),
    "royal-park": dict(runoff=(150, 152, 140), barrier=(220, 222, 228), asphalt=(56, 58, 64), sheen=(64, 66, 72)),
    "snow": dict(runoff=(214, 222, 236), barrier=(236, 240, 248), asphalt=(70, 76, 94), sheen=(80, 86, 104)),
    "oval": dict(runoff=(96, 98, 108), barrier=(226, 228, 236), asphalt=(54, 56, 64), sheen=(62, 64, 74)),
}
DEFAULT_CIRCUIT = CIRCUIT["neon-city"]


def circuit_colours(track: Track) -> dict:
    scn = (track.render or {}).get("scenery", {})
    out = dict(CIRCUIT.get(scn.get("style", "neon-city"), DEFAULT_CIRCUIT))
    for k, v in scn.get("circuit", {}).items():
        if k in out:
            out[k] = hex_rgb(v) if isinstance(v, str) else tuple(v)
    return out


def flag_post_xy(proj: "Projection", s: int, side: int = 0) -> tuple[int, int]:
    """Screen spot of a flag post at lap sample s: beside the track, on the outside of the bend,
    or on the given side (+1 right, -1 left of the direction of travel)."""
    if side:
        x, y, _ = proj.at(s, side * 2.3)
        return round(x), round(y)
    n = proj.track.n
    ax, ay, _ = proj.at((s - 40) % n)
    bx, by, _ = proj.at((s + 40) % n)
    mx, my = (ax + bx) / 2, (ay + by) / 2           # chord midpoint lies inside the bend
    cands = [proj.at(s, side * 2.3) for side in (1, -1)]
    x, y, _ = max(cands, key=lambda p: (p[0] - mx) ** 2 + (p[1] - my) ** 2)
    return round(x), round(y)


# render.scenery.flag_posts_at = {"T1": lap metres, ...} moves a sector's post (picture only:
# the marshal sector itself, and so the race, is unchanged); [lap metres, side] also picks the
# side of the track (+1 right, -1 left of the direction of travel). Scenery keeps clear of moved posts.
def moved_flag_posts(proj: "Projection") -> dict[str, tuple[int, int]]:
    scn = (proj.track.render or {}).get("scenery", {})
    out = {}
    for name, s in scn.get("flag_posts_at", {}).items():
        s, side = (s if isinstance(s, list) else (s, 0))
        out[name] = flag_post_xy(proj, int(s) % proj.track.n, int(side))
    return out


class Projection:
    """Track metres -> screen pixels."""

    def __init__(self, track: Track):
        r = track.render
        self.ppm = r["px_per_m"]
        self.ox, self.oy = r.get("origin_px", [0, 0])
        self.half_w = r.get("track_width_px", 14) / 2
        self.track = track
        self._L, self._n = track.length, track.n

    def xy(self, x: float, y: float) -> tuple[float, float]:
        return x * self.ppm + self.ox, y * self.ppm + self.oy

    def at(self, s: float, lateral: float = 0.0) -> tuple[float, float, float]:
        """Pixel position and heading at lap distance s; lateral in track half-widths (+ = right)."""
        # Track.position, written out here: every car asks several times a frame
        tr, n = self.track, self._n
        f = s % self._L                           # (samples are 1 m apart: track.DS)
        i = int(f)
        t = f - i
        if i >= n:
            i = 0
        j = i + 1 if i + 1 < n else 0
        xs, ys, hs = tr.xs, tr.ys, tr.heading
        x, y, hd = xs[i], ys[i], hs[i]
        hd += ((hs[j] - hd + math.pi) % (2 * math.pi) - math.pi) * t
        off = lateral * self.half_w
        return ((x + (xs[j] - x) * t) * self.ppm + self.ox - math.sin(hd) * off,
                (y + (ys[j] - y) * t) * self.ppm + self.oy + math.cos(hd) * off, hd)


# Retirement bays: clear patches of runoff beside the track (no buildings or trees) where a car
# that stops is parked, so it stays easy to see. Placed automatically about every BAY_EVERY_M on
# the outside of a bend where there's room; a track can list its own in track.json as
# render.scenery.bays = [[lap metres, side], ...] (side +1 right / -1 left of the direction of travel).
BAY_EVERY_M = 450.0
BAY_R = 7.0               # radius of the clear patch (world px)
BAY_OFF = 6.5             # its centre, this far outside the track edge (world px)


def retirement_bays(track: Track) -> list[tuple[float, float, float, float]]:
    """(lap metres, x, y, heading) of each bay centre, in world px."""
    proj = Projection(track)
    hw = proj.half_w
    scn = (track.render or {}).get("scenery", {})

    def centre(sm, side):
        x, y, hd = proj.at(sm % track.length)
        d = hw + BAY_OFF
        return x - math.sin(hd) * d * side, y + math.cos(hd) * d * side, hd

    if "bays" in scn:
        return [(sm,) + centre(sm, side) for sm, side in scn["bays"]]
    pts = [proj.at(i)[:2] for i in range(0, track.n, 4)]
    gs = scn.get("grandstand_px")
    stands = ([(gs[0], gs[2] - 12, gs[1], gs[2])] if gs else []) + [
        (st[0], st[1], st[0] + 9, st[2]) if len(st) == 4 else (st[0], st[2] - 12, st[1], st[2])
        for st in scn.get("stands_px", [])]          # every grandstand's box (x0, y0, x1, y1)

    def ok(x, y):
        if not (BAY_R + 2 <= x <= TRACK_W - BAY_R - 2 and BAY_R + 22 <= y <= 230 - BAY_R):
            return False                    # on the map, clear of the banner and the ticker
        if any(x0 - BAY_R - 4 <= x <= x1 + BAY_R + 4 and y0 - BAY_R - 2 <= y <= y1 + BAY_R + 2
               for x0, y0, x1, y1 in stands):
            return False                    # never against a grandstand
        lim = (hw + BAY_OFF - 0.5) ** 2    # no nearer any part of the circuit than its own edge
        return all((px - x) ** 2 + (py - y) ** 2 >= lim for px, py in pts)

    bays, last = [], -1e9
    for sm in range(0, int(track.length), 25):
        if sm - last < BAY_EVERY_M or track.length - sm + (bays[0][0] if bays else 0) < BAY_EVERY_M * 0.6:
            continue
        outside = -1.0 if track.curvature[track.idx(sm)] > 0 else 1.0
        for side in (outside, -outside):
            x, y, hd = centre(sm, side)
            if ok(x, y):
                bays.append((float(sm), x, y, hd))
                last = sm
                break
    return bays


def turn_labels(track: Track, avoid: list[tuple[float, float]] = ()) -> pygame.Surface:
    """A transparent 480x270 layer with small turn numbers (T1, T2... as commentary uses) just off
    the track by each apex, inside the bend if there's room there, each on a small dark backing.
    Drawn over the hi-res track layer so nothing covers them; ``avoid`` = other markers drawn
    on top later (flag posts), which labels keep clear of. Spots are cached (slow on the Pi)."""
    from ..cache import cached
    from .hud import Fonts, text          # (hud imports this module)
    font = Fonts().small
    out = pygame.Surface((W, H), pygame.SRCALPHA)
    spots = cached("labels", (track.id, track.digest, tuple(avoid)), lambda: _label_spots(track, avoid, font),
                   (__name__, "formulazero.sim.track"))
    for name, cx, cy in spots:
        img_w, img_h = font.size(name)
        tx, ty = round(cx - img_w / 2), round(cy - img_h / 2) - 1
        # Silkscreen's ink sits 4-8 px below the text origin at size 8: back just that
        pygame.draw.rect(out, (14, 14, 24, 200), (tx - 2, ty + 3, img_w + 3, 7))
        text(out, font, name, (210, 214, 228), (tx, ty))
    return out


def _label_spots(track: Track, avoid, font) -> list[tuple[str, float, float]]:
    """Where each turn label goes: (name, centre x, centre y) in map px."""
    proj = Projection(track)
    hw = proj.half_w
    clear = hw + 2.5                # past the kerbs (hw + 1.6) with a pixel of air
    pts = [proj.at(i)[:2] for i in range(0, track.n, 4)]
    bays = [(x, y) for _, x, y, _ in retirement_bays(track)]
    scn = (track.render or {}).get("scenery", {})
    landmarks = []                  # scenery features a label mustn't sit on (x0, y0, x1, y1)
    if scn.get("chalet_px"):
        chx, chy = scn["chalet_px"]
        landmarks.append((chx - 19, chy - 32, chx + 18, chy + 8))
    if scn.get("ferris_px"):
        fx, fy, fr = scn["ferris_px"]
        landmarks.append((fx - fr - 2, fy - fr - 2, fx + fr + 2, fy + fr + 6))
    if scn.get("funfair_px"):
        a_, b_, c_ = scn["funfair_px"]
        landmarks.append((a_ - 2, c_ - 10, b_ + 2, c_ + 3))
    if scn.get("base_px"):
        landmarks.append(tuple(scn["base_px"]))
    if scn.get("quarry_px"):
        landmarks.append(tuple(scn["quarry_px"]))
    if scn.get("villa_px"):
        vx0, vx1, vy = scn["villa_px"]
        landmarks.append((vx0 - 2, vy - 36, vx1 + 4, vy + 2))
    if scn.get("garden_px"):
        landmarks.append(tuple(scn["garden_px"]))
    if scn.get("colosseum_px"):
        cx_, cy_, crx_, cry_ = scn["colosseum_px"]
        landmarks.append((cx_ - crx_ - 2, cy_ - cry_ - 10, cx_ + crx_ + 4, cy_ + cry_ + 3))
    if scn.get("lake_px"):
        lx_, ly_, lrx_, lry_ = scn["lake_px"]
        landmarks.append((lx_ - lrx_ - 2, ly_ - lry_ - 2, lx_ + lrx_ + 2, ly_ + lry_ + 2))
    if scn.get("carpark_px"):
        landmarks.append(tuple(scn["carpark_px"]))
    if scn.get("pizza_px"):
        zx_, zy_ = scn["pizza_px"]
        landmarks.append((zx_ - 10, zy_ - 20, zx_ + 20, zy_ + 2))
    if scn.get("gelato_px"):
        gx_, gy_ = scn["gelato_px"]
        landmarks.append((gx_ - 8, gy_ - 15, gx_ + 18, gy_ + 2))
    if scn.get("tower_px"):
        tx_, ty_ = scn["tower_px"]
        landmarks.append((tx_ - 10, ty_ - 68, tx_ + 26, ty_ + 2))
    for mx0_, mx1_, my_ in scn.get("marquees_px", []):
        landmarks.append((mx0_ - 2, my_ - 22, mx1_ + 2, my_ + 2))
    if scn.get("oval_px"):
        ox0_, oy0_, ox1_, oy1_ = scn["oval_px"]
        landmarks.append((ox0_ - 2, oy0_ - 2, ox0_ + (oy1_ - oy0_) / 2 + 8, oy1_ + 2))
    if scn.get("banking_px"):
        from .scenery_park import banking_box
        landmarks.append(banking_box(scn["banking_px"]))
    for st in scn.get("stands_px", []) + ([scn["grandstand_px"]] if scn.get("grandstand_px") else []):
        if len(st) == 4:                                    # vertical stand: [x, y0, y1, "v"]
            landmarks.append((st[0] - 1, st[1] - 1, st[0] + 10, st[2] + 1))
        else:                                               # [x0, x1, base y], 10 px deep
            landmarks.append((st[0] - 1, st[2] - 11, st[1] + 1, st[2] + 1))
    if scn.get("dish_px"):
        dx_, dy_ = scn["dish_px"]
        landmarks.append((dx_ - 12, dy_ - 28, dx_ + 18, dy_ + 4))
    if scn.get("monolith_px"):
        mx_, my_ = scn["monolith_px"]
        landmarks.append((mx_ - 12, my_ - 15, mx_ + 20, my_ + 8))
    if scn.get("rocket_px"):
        rx_, ry_ = scn["rocket_px"]
        landmarks.append((rx_ - 12, ry_ - 34, rx_ + 12, ry_ + 6))
    placed: list[tuple[float, float]] = []
    spots = []
    for name, _, _, apex in track.corners():
        inside = 1.0 if track.curvature[apex] > 0 else -1.0
        if name in scn.get("labels_at", {}):            # a venue can pin a label: {"T9": [x, y]}
            cx, cy = scn["labels_at"][name]
            spots.append((name, cx, cy))
            placed.append((cx, cy))
            continue
        spaced = scn.get("labels_spaced", False)     # a venue can keep labels from sitting side by side
        if name in scn.get("labels_outside", ()):      # a venue can put a label outside the bend
            inside = -inside
        img_w, img_h = font.size(name)
        r = max(img_w, img_h) / 2 + 1
        x, y, hd = proj.at(apex)
        nx, ny = -math.sin(hd) * inside, math.cos(hd) * inside       # towards the inside
        tx_, ty_ = math.cos(hd), math.sin(hd)
        best = None
        # every label gets placed: score spots round the apex (inside first, then further out,
        # then the outside) and take the best, rather than giving up when the first few clash
        for dist in (6, 8, 10, 12, 15, 18, 21, 25, 29):
            for ang in range(0, 360, 20):
                a = math.radians(ang)
                ux, uy = nx * math.cos(a) + tx_ * math.sin(a), ny * math.cos(a) + ty_ * math.sin(a)
                cx, cy = x + ux * (hw + dist), y + uy * (hw + dist)
                top = 24 if cx < 110 else 10                 # the venue-name banner is top left
                if not (img_w / 2 + 3 <= cx <= TRACK_W - img_w / 2 - 3 and top + r <= cy <= 232 - r):
                    continue
                # the label's backing box must keep clear of the tarmac and kerbs (hw + 1.6) with a
                # little air: measure from each centreline point to the box, not to a circle
                bx_, by_ = img_w / 2 + 2, 4.5
                clash = sum(1 for px, py in pts
                            if max(abs(px - cx) - bx_, 0) ** 2 + max(abs(py - cy) - by_, 0) ** 2 < clear ** 2)
                clash += 3 * sum(1 for bx, by in bays if (bx - cx) ** 2 + (by - cy) ** 2 < (BAY_R + r) ** 2)
                clash += 20 * sum(1 for ax_, ay_ in avoid if abs(ax_ - cx) < img_w / 2 + 5 and abs(ay_ - cy) < 7)
                clash += 20 * sum(1 for a0, b0, a1, b1 in landmarks
                                  if cx + bx_ > a0 and cx - bx_ < a1 and cy + by_ > b0 and cy - by_ < b1)
                clash += 20 * sum(1 for bx, by in placed if (bx - cx) ** 2 + (by - cy) ** 2 < (2 * r) ** 2
                                  or (spaced and abs(bx - cx) < img_w + 4 and abs(by - cy) < 8))
                key = (clash, dist + min(ang, 360 - ang) / 30)
                if best is None or key < best[0]:
                    best = (key, cx, cy)
        if best is None:
            continue
        _, cx, cy = best
        spots.append((name, cx, cy))
        placed.append((cx, cy))
    return spots


def _shade(c, d):
    return tuple(max(0, min(255, v + d)) for v in c)


class _Baker:
    def __init__(self, track: Track, seed: int = 7):
        self.track = track
        self.proj = Projection(track)
        self.scn = track.render.get("scenery", {})
        self.rnd = random.Random(seed)
        self.surf = pygame.Surface((W, H))
        n = track.n
        step = max(1, int(1 / self.proj.ppm / 2))  # ~2 samples per pixel
        self.pts = [self.proj.xy(track.xs[i], track.ys[i]) + (i,) for i in range(0, n, step)]
        self.coarse = self.pts[::4]
        self.half = self.proj.half_w
        self.bays = [(x, y) for _, x, y, _ in retirement_bays(track)]

    def near(self, x: float, y: float, r: float) -> bool:
        """Is (x, y) within r of the circuit, or inside a retirement bay (keep scenery off both)?"""
        for bx, by in self.bays:
            if (bx - x) ** 2 + (by - y) ** 2 < (BAY_R + 2) ** 2:
                return True
        r2 = r * r
        for px, py, _ in self.coarse:
            if (px - x) ** 2 + (py - y) ** 2 < r2:
                return True
        return False

    def px(self, x, y, c):
        x, y = int(x), int(y)
        if 0 <= x < TRACK_W and 0 <= y < H:
            self.surf.set_at((x, y), c)

    # ------------------------------------------------------------------ circuit
    def circuit(self, runoff, barrier, asphalt, sheen):
        d = pygame.draw
        hw = self.half
        layers = [(hw + 3.5, runoff), (hw + 2.0, barrier)]
        for r, col in layers:
            for x, y, _ in self.pts:
                d.circle(self.surf, col, (x, y), r)
        kerb_r = hw + 1.0
        for x, y, i in self.pts:
            if abs(self.track.curvature[i]) > 1 / 160:
                col = (220, 40, 50) if (i // 30) % 2 else (240, 240, 240)
                d.circle(self.surf, col, (x, y), kerb_r)
        for x, y, _ in self.pts:
            d.circle(self.surf, asphalt, (x, y), hw)
        for x, y, _ in self.pts[::3]:
            self.px(x, y, sheen)
        self.snap = self.surf.copy()                 # open ground as it is with the circuit laid

    FANS = [(230, 60, 60), (240, 240, 240), (40, 40, 50), (60, 110, 200), (240, 200, 60),
            (250, 140, 40), (60, 170, 90)]

    def fans(self, colours=None, ok=None, keep=(), infield_thin=0.5):
        """Spectators lining the circuit: specks of colour just past the barrier in loose groups,
        thinner on the infield side. By default a speck only lands on open ground (a pixel nothing
        has been drawn on since the circuit, and not water); ``ok(x, y)`` overrides that test.
        Never in a retirement bay, on the grandstand or inside a ``keep`` box (x0, y0, x1, y1)."""
        rnd, tr, hw = self.rnd, self.track, self.half
        colours = colours or self.FANS
        snap = getattr(self, "snap", None)
        gs = self.scn.get("grandstand_px")
        keep = list(keep) + ([(gs[0] - 3, gs[2] - 13, gs[1] + 3, gs[2] + 3)] if gs else [])
        poly = [self.proj.xy(tr.xs[i], tr.ys[i]) for i in range(0, tr.n, 10)]

        def inside(x, y):
            c = False
            for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
                if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
                    c = not c
            return c

        def open_ground(x, y):
            if snap is None:
                return True
            c = tuple(self.surf.get_at((x, y)))[:3]
            return c == tuple(snap.get_at((x, y)))[:3] and c[2] < c[0] + 40   # untouched, not water

        ok = ok or open_ground
        for i in range(0, tr.n, 3):
            if (i // 90) % 3 == 2 or rnd.random() < 0.35:
                continue                                  # gaps between groups
            x, y, hd = self.proj.at(i)
            for side in (-1, 1):
                d = hw + rnd.uniform(4.2, 6.5)
                fx, fy = x - math.sin(hd) * d * side, y + math.cos(hd) * d * side
                ix, iy = int(fx), int(fy)
                if not (0 <= ix < TRACK_W and 0 <= iy < H) or self.near(fx, fy, hw + 4.0):
                    continue
                if infield_thin and rnd.random() < infield_thin and inside(fx, fy):
                    continue
                if any(k[0] <= fx <= k[2] and k[1] <= fy <= k[3] for k in keep) or not ok(ix, iy):
                    continue
                self.surf.set_at((ix, iy), rnd.choice(colours))

    def start_finish(self):
        tr, proj = self.track, self.proj
        x, y, hd = proj.at(0.0)
        nx, ny = -math.sin(hd), math.cos(hd)
        tx, ty = math.cos(hd), math.sin(hd)
        kw = int(self.half) - 1

        def P(k, j):
            return x + nx * k + tx * j, y + ny * k + ty * j
        for k in range(-kw, kw + 1):
            for j in range(-1, 3):
                self.px(*P(k, j), (250, 250, 250) if (k + j) % 2 else (8, 8, 8))
        gw = int(self.half) + 5
        for k in range(-gw, gw + 1):
            self.px(*P(k, -3), (170, 175, 195))
            self.px(*P(k, -4), (90, 92, 110))
        for k in (-gw, gw):
            for j in (-5, -4, -3, -2):
                self.px(*P(k, j), (200, 205, 220))
        # grid slot markings behind the line
        g = tr.grid
        first, spacing = g.get("first_slot_m", 6.0), g.get("spacing_m", 8.0)
        for slot in range(0, 22):
            s = -(first + slot * spacing)
            for side in ((-0.5,) if slot % 2 == 0 else (0.5,)):
                gx, gy, ghd = proj.at(s, side)
                nx2, ny2 = -math.sin(ghd), math.cos(ghd)
                for dk in (-1, 0, 1):
                    self.px(gx + nx2 * dk, gy + ny2 * dk, (210, 210, 220))

    def grandstand(self, roof):
        gs = self.scn.get("grandstand_px")
        if not gs:
            return
        self.stand(gs[0], gs[1], gs[2], roof)

    def _track_dist(self, x: float, y: float) -> float:
        return min(math.hypot(px - x, py - y) for px, py, _ in self.coarse)

    def stand(self, x0, x1, gy, roof, vertical=False):
        """A grandstand of seated crowd under a roof strip, its seats facing the nearer side of the
        track (the roof is the back). Horizontal: spans x0..x1, base at gy, 10 px deep.
        vertical=True: x0 is its left edge, (x1, gy) its top and bottom, 9 px wide."""
        crowd = [(230, 60, 60), (240, 200, 60), (90, 160, 255), (240, 240, 240), (60, 200, 120), (40, 40, 50)]
        s = self.surf
        if not vertical:
            cx = (x0 + x1) / 2
            faces_down = self._track_dist(cx, gy + 8) < self._track_dist(cx, gy - 18)
            pygame.draw.rect(s, (60, 62, 80), (x0, gy - 10, x1 - x0, 10))
            seats = range(gy - 8, gy) if faces_down else range(gy - 10, gy - 2)
            for x in range(x0 + 1, x1):
                for y in seats:
                    if (x + y) % 2 == 0:
                        s.set_at((x, y), self.rnd.choice(crowd))
            # roof at the back, a pale front rail on the track side
            if faces_down:
                pygame.draw.rect(s, roof, (x0, gy - 10, x1 - x0, 2))
                pygame.draw.line(s, (200, 204, 214), (x0, gy - 1), (x1 - 1, gy - 1))
            else:
                pygame.draw.rect(s, roof, (x0, gy - 2, x1 - x0, 2))
                pygame.draw.line(s, (200, 204, 214), (x0, gy - 10), (x1 - 1, gy - 10))
        else:
            x, y0, y1 = x0, x1, gy
            cy = (y0 + y1) / 2
            faces_right = self._track_dist(x + 16, cy) < self._track_dist(x - 8, cy)
            pygame.draw.rect(s, (60, 62, 80), (x, y0, 9, y1 - y0))
            for yy in range(y0 + 1, y1 - 1):
                for xx in (range(x + 2, x + 8) if faces_right else range(x, x + 6)):
                    if (xx + yy) % 2 == 0:
                        s.set_at((xx, yy), self.rnd.choice(crowd))
            if faces_right:
                pygame.draw.rect(s, roof, (x, y0, 2, y1 - y0))
                pygame.draw.line(s, (200, 204, 214), (x + 8, y0), (x + 8, y1 - 1))
            else:
                pygame.draw.rect(s, roof, (x + 7, y0, 2, y1 - y0))
                pygame.draw.line(s, (200, 204, 214), (x, y0), (x, y1 - 1))

    def posts(self, every_m, light, pole):
        """Lamp posts along the circuit: small side-on street lamps set back past the runoff,
        each arm reaching out over the track side. Night venues get a soft glow round the light."""
        tr, hw = self.track, self.half
        night = self.track.vibe.get("time_of_day") == "night"
        gs = self.scn.get("grandstand_px")
        dark = _shade(pole, -30)
        placed: list[tuple[float, float]] = []
        for s in range(0, int(tr.length), every_m):
            best = None
            for side in (1, -1):                 # either side of the track, whichever is clear
                x, y, hd = self.proj.at(s, 0.0)
                nx, ny = -math.sin(hd) * side, math.cos(hd) * side
                bx, by = round(x + nx * (hw + 6)), round(y + ny * (hw + 6))
                arm = 1 if nx < 0 else -1       # the head leans back towards the track
                cells = [(bx, by - k) for k in range(9)] + [(bx + arm, by - 8), (bx + 2 * arm, by - 8),
                                                            (bx + 2 * arm, by - 7)]
                if any(self.near(cx, cy, hw + 4.2) for cx, cy in cells):
                    continue
                if not all(2 <= cx < TRACK_W - 2 and 22 <= cy < 240 for cx, cy in cells):
                    continue
                if gs and gs[0] - 4 <= bx <= gs[1] + 4 and gs[2] - 14 <= by <= gs[2] + 12:
                    continue
                if any(abs(bx - px) < 6 and abs(by - py) < 10 for px, py in placed):
                    continue
                best = (bx, by, arm)
                break
            if best is None:
                continue
            bx, by, arm = best
            placed.append((bx, by))
            hx, hy = bx + 2 * arm, by - 7
            if night:                            # a little pool of light round the lamp head
                for dx in range(-2, 3):
                    for dy in range(-2, 3):
                        d2 = dx * dx + dy * dy
                        if 0 < d2 <= 5:
                            x_, y_ = hx + dx, hy + dy
                            if 0 <= x_ < TRACK_W and 0 <= y_ < H:
                                under = self.surf.get_at((x_, y_))
                                self.px(x_, y_, tuple(int(u + (l - u) * (0.45 if d2 <= 2 else 0.22))
                                                      for u, l in zip(under[:3], light)))
            self.px(bx - 1, by, dark)            # foot
            self.px(bx + 1, by, dark)
            for k in range(9):                   # pole
                self.px(bx, by - k, pole)
            self.px(bx + arm, by - 8, pole)      # arm
            self.px(bx + 2 * arm, by - 8, pole)
            self.px(hx, hy, light)               # lamp
            self.px(bx - arm, by - 8, _shade(pole, 25))

    # ------------------------------------------------------------------ styles
    def neon_city(self):
        rnd, s = self.rnd, self.surf
        s.fill((10, 12, 26))
        for y in range(244, H):
            for x in range(TRACK_W):
                s.set_at((x, y), (8, 20, 40) if (x // 3 + y) % 7 else (14, 32, 60))
        for _ in range(40):
            x, y = rnd.randrange(0, TRACK_W - 6), rnd.randrange(248, H - 1)
            c = rnd.choice([(255, 80, 200), (60, 220, 255), (255, 210, 90)])
            pygame.draw.line(s, tuple(v // 2 for v in c), (x, y), (x + rnd.randint(2, 5), y))
        pygame.draw.line(s, (50, 56, 80), (0, 243), (TRACK_W, 243))
        boxes = []
        clear = self.half + 6
        for _ in range(900):
            w, h = rnd.randint(8, 22), rnd.randint(8, 20)
            x, y = rnd.randint(0, TRACK_W - w), rnd.randint(0, 240 - h)
            b = (x, y, x + w, y + h)
            if any(not (b[2] + 2 < o[0] or b[0] > o[2] + 2 or b[3] + 2 < o[1] or b[1] > o[3] + 2) for o in boxes):
                continue
            if any(self.near(cx, cy, clear) for cx in (x, x + w) for cy in (y, y + h)) or \
                    self.near(x + w / 2, y + h / 2, clear + 2):
                continue
            boxes.append(b)
        for x0, y0, x1, y1 in boxes:
            base = rnd.choice([(26, 28, 52), (32, 30, 60), (22, 34, 56)])
            pygame.draw.rect(s, base, (x0, y0, x1 - x0 + 1, y1 - y0 + 1))
            pygame.draw.line(s, _shade(base, 18), (x0, y0), (x1, y0))
            for wy in range(y0 + 2, y1 - 1, 3):
                for wx in range(x0 + 2, x1 - 1, 3):
                    r = rnd.random()
                    if r < 0.35:
                        s.set_at((wx, wy), (250, 214, 120))
                    elif r < 0.42:
                        s.set_at((wx, wy), (120, 200, 255))
            if rnd.random() < 0.3:
                c = rnd.choice([(255, 60, 190), (40, 230, 255), (180, 90, 255), (255, 150, 40)])
                sw = min(x1 - x0 - 2, rnd.randint(5, 12))
                pygame.draw.rect(s, c, (x0 + 1, y0 - 1, sw + 1, 2))
        self.circuit(**circuit_colours(self.track))
        self.posts(330, (255, 236, 160), (110, 112, 128))
        self.fans([(255, 90, 200), (90, 230, 255), (255, 220, 110), (240, 240, 250), (170, 120, 255),
                   (255, 140, 60)], ok=lambda x, y: tuple(self.surf.get_at((x, y)))[:3] == (10, 12, 26))
        self.grandstand(roof=hex_rgb(self.scn.get("accent", "#ff3cbe")))
        self.start_finish()

    def forest(self):
        rnd, s = self.rnd, self.surf
        s.fill((70, 116, 56))
        for _ in range(5000):
            s.set_at((rnd.randrange(TRACK_W), rnd.randrange(H)),
                     rnd.choice([(62, 106, 50), (78, 124, 60), (66, 110, 52)]))
        stream = []
        sp = self.scn.get("stream_px", [])
        for (x0, y0), (x1, y1) in zip(sp, sp[1:]):
            for k in range(12):
                t = k / 12
                stream.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t + math.sin((x0 + t) * 0.3) * 2))
        for x, y in stream:
            pygame.draw.circle(s, (46, 92, 120), (x, y), 2.5)
        for x, y in stream[::3]:
            self.px(x, y, (120, 170, 200))
        self.circuit(**circuit_colours(self.track))
        # side-on fir trees, painter-sorted by base y
        clearings = [(rnd.uniform(20, 320), rnd.uniform(20, 240), rnd.uniform(10, 22)) for _ in range(7)]
        gs = self.scn.get("grandstand_px", [0, 0, -100])
        ch = self.scn.get("chalet_px")
        if ch:                                   # the chalet sits in its own little clearing
            clearings.append((ch[0], ch[1] - 10, 24))
        trees = []
        clear = self.half + 4
        for _ in range(4000):
            x, y = rnd.uniform(2, TRACK_W - 2), rnd.uniform(6, H + 8)
            h = rnd.choice([12, 14, 15, 16, 18, 20])
            w = h * 0.32
            if self.near(x, y, clear) or self.near(x, y - h / 2, clear + w) or self.near(x, y - h, clear):
                continue
            if any((x - cx) ** 2 + (y - cy) ** 2 < cr ** 2 for cx, cy, cr in clearings):
                continue
            if gs[0] - 10 <= x <= gs[1] + 10 and gs[2] - 21 <= y <= gs[2] + 11:
                continue
            if any((x - px) ** 2 + (yy - py) ** 2 < 36 for px, py in stream[::2] for yy in (y, y - h / 2, y - h)):
                continue
            if any(abs(x - tx) < 5.5 and abs(y - ty) < 4.5 for tx, ty, _ in trees):
                continue
            trees.append((x, y, h))
        trees.sort(key=lambda t: t[1])
        for x, y, h in trees:
            self.fir(int(x), int(y), h, rnd.choice([(28, 78, 44), (34, 88, 48), (24, 70, 42), (40, 96, 52)]))
        if ch:
            self.chalet(*ch)
        self.posts(330, (255, 236, 170), (88, 90, 96))
        self.fans()
        self.grandstand(roof=(120, 80, 50))
        self.start_finish()

    def chalet(self, x, y):
        """A big Ardennes-style hillside chalet (base centre x, y), original pixel art: two storeys
        of white render and dark timber under a steep slate roof with dormers, and a long wooden
        balcony packed with fans, plus a beer terrace on the grass in front."""
        s, rnd = self.surf, self.rnd
        wall, wall_d = (232, 228, 214), (196, 190, 174)
        beam, beam_l = (88, 58, 38), (126, 88, 56)
        slate, slate_d, slate_l = (70, 74, 84), (50, 52, 60), (96, 100, 112)
        crowd = [(230, 60, 60), (240, 240, 240), (60, 110, 200), (240, 200, 60), (60, 170, 90), (40, 40, 50)]
        beer = (240, 180, 40)
        w = 26
        x0, x1 = x - w // 2, x + w // 2
        pygame.draw.ellipse(s, (92, 138, 70), (x0 - 6, y - 4, w + 12, 12))          # mown terrace
        # walls: two storeys, timber corner posts and a floor beam
        pygame.draw.rect(s, wall, (x0, y - 13, w, 13))
        pygame.draw.line(s, wall_d, (x1 - 1, y - 13), (x1 - 1, y - 1))
        for bx in (x0, x0 + 9, x0 + 17, x1 - 1):
            pygame.draw.line(s, beam, (bx, y - 13), (bx, y - 1))
        pygame.draw.line(s, beam, (x0, y - 7), (x1 - 1, y - 7))
        for wx in (x0 + 3, x0 + 12, x0 + 20):                                       # windows
            pygame.draw.rect(s, (250, 220, 140), (wx, y - 12, 3, 3))
            pygame.draw.rect(s, (60, 70, 90), (wx, y - 5, 3, 3))
        pygame.draw.rect(s, beam, (x - 1, y - 4, 3, 4))                              # door
        # steep slate roof, eaves overhanging, two dormers and a chimney
        k = 0
        while True:                                  # rows narrow to a single peak at the ridge
            a, b = round(x0 - 2 + k * 1.15), round(x1 + 1 - k * 1.15)
            if a > b:
                break
            pygame.draw.line(s, slate if k % 2 else slate_d, (a, y - 14 - k), (b, y - 14 - k))
            self.px(a, y - 14 - k, slate_l)          # light verge up the left slope
            k += 1
        pygame.draw.line(s, slate_l, (x0 - 2, y - 14), (x1 + 1, y - 14))
        for dx in (x0 + 6, x1 - 9):
            pygame.draw.rect(s, wall, (dx, y - 19, 3, 3))
            pygame.draw.line(s, slate_d, (dx - 1, y - 20), (dx + 3, y - 20))
            self.px(dx + 1, y - 18, (250, 220, 140))
        pygame.draw.rect(s, (120, 112, 104), (x1 - 9, y - 24, 2, 6))            # chimney
        # long balcony along the first floor, crowded with fans watching the track
        pygame.draw.line(s, beam_l, (x0 - 2, y - 7), (x1 + 1, y - 7))
        pygame.draw.line(s, beam, (x0 - 2, y - 6), (x1 + 1, y - 6))
        for bx in range(x0 - 1, x1 + 1):
            if rnd.random() < 0.75:
                self.px(bx, y - 8, rnd.choice(crowd))
            if rnd.random() < 0.15:
                self.px(bx, y - 9, beer)                                           # glass raised
        # beer terrace: trestle tables with drinkers either side, glasses on the tables
        for tx in (x0 - 4, x0 + 9, x1 - 2):
            pygame.draw.line(s, beam_l, (tx, y + 3), (tx + 6, y + 3))
            for k in range(0, 7, 2):
                self.px(tx + k, y + 2, rnd.choice(crowd))
                self.px(tx + k + 1, y + 4, rnd.choice(crowd))
            for k in (1, 4):
                self.px(tx + k, y + 3, beer)
        for _ in range(6):
            fx, fy = x + rnd.randint(-17, 16), y + rnd.randint(5, 7)
            self.px(fx, fy, rnd.choice(crowd))
            self.px(fx + 1, fy, beer)

    def fir(self, bx, by, h, shade):
        dark, light = _shade(shade, -14), _shade(shade, 26)
        pygame.draw.ellipse(self.surf, (52, 92, 44), (bx - h * 0.25, by - 1, h * 0.7, 3))
        pygame.draw.line(self.surf, (70, 46, 30), (bx, by), (bx, by - 2))
        top = by - h
        tiers = max(2, h // 4)
        for row in range(by - 2, top - 1, -1):
            t = (row - top) / max(1, (by - 2 - top))
            tier_t = (t * tiers) % 1.0
            half = (0.3 + 0.7 * t) * (h * 0.32) * (0.55 + 0.45 * tier_t)
            x0, x1 = int(round(bx - half)), int(round(bx + half))
            for x in range(x0, x1 + 1):
                c = dark if x > bx else shade
                if x == x1:
                    c = (16, 40, 26)
                elif x == x0 or (x < bx and tier_t > 0.85):
                    c = light
                self.px(x, row, c)
        self.px(bx, top, light)

    def bake(self) -> pygame.Surface:
        style = self.scn.get("style", "neon-city")
        from . import scenery_airfield, scenery_harbour, scenery_hills, scenery_lunar, scenery_oval, scenery_park, scenery_snow
        styles = {"neon-city": self.neon_city, "forest": self.forest,
                  "harbour-town": lambda: scenery_harbour.draw(self, "harbour-town"),
                  "riviera": lambda: scenery_harbour.draw(self, "riviera"),
                  "caspian": lambda: scenery_harbour.draw(self, "caspian"),
                  "airfield": lambda: scenery_airfield.draw(self),
                  "hills": lambda: scenery_hills.draw(self),
                  "lunar": lambda: scenery_lunar.draw(self),
                  "royal-park": lambda: scenery_park.draw(self),
                  "oval": lambda: scenery_oval.draw(self),
                  "snow": lambda: scenery_snow.draw(self)}
        styles.get(style, self.neon_city)()
        return self.surf


def background(track: Track, rebake: bool = False) -> pygame.Surface:
    path = Path(tracks_dir()) / track.id / "background.png"
    if path.exists() and not rebake:
        return pygame.image.load(str(path))
    surf = _Baker(track).bake()
    pygame.image.save(surf, str(path))
    return surf
