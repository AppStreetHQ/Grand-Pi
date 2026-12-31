"""How much road a car takes up as the race view draws it.

On the race view a car is drawn far larger than life (about 9 px, 35 to 65 m of a circuit), on a
road drawn wider than life to match. Raced at their real size, cars nose to tail or side by side
could only be drawn on top of each other (Nige: people don't like that), so the sim gives each
car the room it's drawn with: a car's length to the one ahead, a car's width to one alongside.

Worked out once per track, all on the drawn map but in the sim's units:
``stations``   sim lap distance -> where along the drawn road a car there is shown
``bend``       how tightly the drawn road bends, for right- and left-handers (drawn_lateral)
``length_m``   for each metre, how far ahead (m) the next car must be for the two not to touch
"""
from __future__ import annotations

import math
from array import array

from .track import Track

CAR_HALF = (4.2, 2.4)  # a drawn car's body as a rectangle: half length, half width (world px)
CLEAR_PX = 1.4         # daylight left between a car's nose and the gearbox ahead (world px)
SAMPLE_M = 6           # the car lengths are worked out this often round the lap (m)
INSIDE_MIN = 0.7       # the drawn inside lane of a bend is at least this much of the centreline
SQUEEZE_CAP = 1.0 - INSIDE_MIN
BEND_LEAD_M = 40.0     # the inside squeeze starts this far before a bend (and ends as far after)
BEND_SMOOTH_M = 30.0   # then is averaged over this much track either side


def rects_overlap(x1, y1, h1, x2, y2, h2, half=None) -> bool:
    """Do two cars' body rectangles (centre, heading) overlap? Separating-axis test."""
    hl, hw = half or CAR_HALF
    dx, dy = x2 - x1, y2 - y1
    if dx * dx + dy * dy > 4 * (hl * hl + hw * hw):
        return False
    axes = [(math.cos(h1), math.sin(h1)), (-math.sin(h1), math.cos(h1)),
            (math.cos(h2), math.sin(h2)), (-math.sin(h2), math.cos(h2))]
    u1, v1, u2, v2 = axes
    for ax, ay in axes:
        r1 = hl * abs(u1[0] * ax + u1[1] * ay) + hw * abs(v1[0] * ax + v1[1] * ay)
        r2 = hl * abs(u2[0] * ax + u2[1] * ay) + hw * abs(v2[0] * ax + v2[1] * ay)
        if abs(dx * ax + dy * ay) > r1 + r2:
            return False
    return True


class Footprint:
    """The drawn road and the cars' size on it, for a track with a map (render.px_per_m)."""

    def __init__(self, track: Track, line: list[float]):
        from ..cache import cached
        r = track.render
        self.track, self.line = track, line
        self.ppm, self.half_w = r["px_per_m"], r.get("track_width_px", 14) / 2
        self.stations, self.bend, self.length_m, self._per_metre = cached(
            "footprint", (track.id, track.digest, track.n, track.line), self._solve,
            (__name__, "formulazero.sim.line", "formulazero.sim.track"))

        # looked up for every pair of cars close on the road, every tick: one value per metre, for
        # the drawn station there: the line, the squeeze either side, and the squeezed line
        self._ln, self._right, self._left, self._base = self._per_metre
        self._L, self._n = track.length, track.n
        # the same per-metre tables with the first two values repeated at the end (see place)
        self._st2, self._line2, *self._bend2 = [
            [*v, *v[:2]] for v in (self.stations, line, *self.bend)]

    def __deepcopy__(self, memo):
        return self                       # never changes: a rewind's copy of the race shares it

    def _solve(self):
        self.stations, self.bend = self._station_table(), self._bend_table()
        at = [self.station(i * self.track.length / self.track.n) for i in range(self.track.n)]
        ln = [self._at_line(s) for s in at]
        per_metre = tuple(array("d", v) for v in (
            ln, [self._k(s, 1.0) for s in at], [self._k(s, -1.0) for s in at],
            [self.drawn_lateral(s, x) for s, x in zip(at, ln)]))
        return array("d", self.stations), tuple(array("d", b) for b in self.bend), array("d", self._lengths()), per_metre

    def at(self, s: float, lateral: float) -> tuple[float, float, float]:
        """Map position (px) and heading at drawn station s."""
        x, y, hd = self.track.position(s)
        off = lateral * self.half_w
        return x * self.ppm - math.sin(hd) * off, y * self.ppm + math.cos(hd) * off, hd

    def _at_line(self, s: float) -> float:
        n = self.track.n
        f = (s % self.track.length) / self.track.length * n
        i = int(f) % n
        a, b = self.line[i], self.line[(i + 1) % n]
        return a + (b - a) * (f - int(f))

    def _station_table(self) -> list[float]:
        """For each sim sample: the drawn station that puts a car on the racing line the same share
        of the way round the drawn line (by length on screen) as it is round the lap."""
        n, L = self.track.n, self.track.length
        pts = [self.at(i * L / n, self._at_line(i * L / n))[:2] for i in range(n)]
        cum = [0.0]
        for i in range(n):
            (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % n]
            cum.append(cum[-1] + math.hypot(x1 - x0, y1 - y0))
        total, out, i = cum[-1], [], 0
        for j in range(n):
            a = j / n * total
            while cum[i + 1] < a:
                i += 1
            seg = cum[i + 1] - cum[i]
            out.append((i + ((a - cum[i]) / seg if seg > 0 else 0.0)) * L / n)
        return out

    def _bend_table(self) -> tuple[list[float], list[float]]:
        """Per track sample, for right- and left-handers: the drawn bend's curvature times the drawn
        half-width (1 = the inner edge folds to a point)."""
        track = self.track
        out, n, ds = [], track.n, 6.0
        for i in range(n):
            s = i * track.length / n
            d = (track.position(s + ds)[2] - track.position(s - ds)[2] + math.pi) % (2 * math.pi) - math.pi
            out.append(d / (2 * ds * self.ppm) * self.half_w)
        # Each side's bend is spread to BEND_LEAD_M either way (the strongest nearby) and then
        # smoothed: a car holding the inside eases out well before the bend and back after it,
        # instead of being pushed out at the bend itself and diving back in (Moneyco's corners).
        step = track.length / n
        lead, w = max(1, round(BEND_LEAD_M / step)), max(1, round(BEND_SMOOTH_M / step))

        def spread(vals):
            top = [max(vals[(i + j) % n] for j in range(-lead, lead + 1)) for i in range(n)]
            acc = [0.0]
            for j in range(-w, n + w + 1):
                acc.append(acc[-1] + top[j % n])
            return [(acc[i + 2 * w + 1] - acc[i]) / (2 * w + 1) for i in range(n)]

        return spread([max(k, 0.0) for k in out]), spread([max(-k, 0.0) for k in out])

    def _lengths(self) -> list[float]:
        """For each metre: how far ahead the next car on the racing line must be for the two drawn
        cars not to touch. A bit more round a hairpin, where the corners of the cars swing in."""
        L, m = self.track.length, max(1, int(self.track.length / SAMPLE_M))
        pts = []
        for i in range(m):
            s2 = self.station(i * L / m)
            pts.append(self.at(s2, self._at_line(s2)))
        head = []                                          # which way the drawn line itself points
        for i in range(m):
            (x0, y0, _), (x1, y1, _) = pts[i - 1], pts[(i + 1) % m]
            head.append(math.atan2(y1 - y0, x1 - x0))
        half = (CAR_HALF[0] + CLEAR_PX / 2, CAR_HALF[1])
        need = []
        for i in range(m):
            k = 1
            while k < m // 4 and rects_overlap(*pts[i][:2], head[i], *pts[(i + k) % m][:2], head[(i + k) % m], half):
                k += 1
            need.append(k * L / m)
        # eased along the lap, so a queue breathes in and out rather than jerking at each bend
        w = max(1, round(30.0 / (L / m)))
        top = [max(need[(i + j) % m] for j in range(-w, w + 1)) for i in range(m)]
        ease = [sum(top[(i + j) % m] for j in range(-w, w + 1)) / (2 * w + 1) for i in range(m)]
        return [ease[int(i * m / self.track.n) % m] for i in range(self.track.n)]

    def station(self, s: float) -> float:
        """Where along the drawn road a car at sim lap distance s is shown (m)."""
        st, n, L = self.stations, self.track.n, self.track.length
        f = s % L / L * n
        i = int(f)
        a, b = st[i % n], st[(i + 1) % n]
        if b < a:
            b += L
        return (a + (b - a) * (f - i)) % L

    def place(self, s: float, dev: float) -> tuple[float, float]:
        """Where a car at sim lap distance s, dev half-widths off the racing line, is drawn:
        (drawn station, lateral there). The same as station(), the line at that station, and
        drawn_lateral() for the move off it, in one go: it's asked for some 90 times a frame."""
        L, n = self._L, self._n
        st, line = self._st2, self._line2
        f = s % L / L * n
        i = int(f)
        a, b = st[i], st[i + 1]
        if b < a:
            b += L
        s2 = (a + (b - a) * (f - i)) % L
        i = int(s2)
        a = line[i]
        ln = a + (line[i + 1] - a) * (s2 - i)
        if dev == 0.0:
            return s2, ln
        f = s2 % L / L * n
        i = int(f)
        f -= i
        out = []
        for lat in (ln + dev, ln):
            table = self._bend2[0] if lat > 0 else self._bend2[1]
            k0 = table[i]
            k = k0 + (table[i + 1] - k0) * f
            x = abs(lat) * k
            out.append(lat if x <= 0.0 else math.copysign(math.tanh(x / SQUEEZE_CAP) * SQUEEZE_CAP / k, lat))
        return s2, ln + out[0] - out[1]

    def _k(self, s: float, side: float) -> float:
        n = self.track.n
        f = s % self.track.length / self.track.length * n
        i = int(f)
        table = self.bend[0] if side > 0 else self.bend[1]           # right- / left-hander's inside
        k0, k1 = table[i % n], table[(i + 1) % n]
        return k0 + (k1 - k0) * (f - i)

    def drawn_lateral(self, s: float, lateral: float) -> float:
        """Where across the drawn track a car at `lateral` (half-widths) is shown. The map's track
        is drawn far wider than a real one, so on the inside of a bend the drawn lane is much
        shorter than the centreline the sim measures: a car hugging the apex would crawl round
        it and the cars behind pile up and twist. Inside offsets are squeezed (smoothly) so the
        drawn inside lane is never shorter than INSIDE_MIN of the centreline."""
        k = self._k(s, lateral)
        x = abs(lateral) * k
        if x <= 0.0:
            return lateral
        return math.copysign(math.tanh(x / SQUEEZE_CAP) * SQUEEZE_CAP / k, lateral)

    def across(self, s: float, lateral: float) -> float:
        """The same for a car at sim lap distance s: its place across the road as the race view
        shows it, where a car on the racing line is on the line and moves off it are squeezed."""
        L, n = self._L, self._n
        i = int(s % L / L * n) % n
        ln = self._ln[i]
        x = ln + lateral - self.line[i]
        k = self._right[i] if x > 0 else self._left[i]
        y = abs(x) * k
        if y > 0.0:
            x = math.copysign(math.tanh(y / SQUEEZE_CAP) * SQUEEZE_CAP / k, x)
        return ln + x - self._base[i]

    def sim_lateral(self, s: float, drawn: float) -> float:
        """The other way: the sim lateral that's shown at `drawn`."""
        i = int(s % self.track.length / self.track.length * self.track.n) % self.track.n
        ln = self._ln[i]
        want = drawn - ln + self._base[i]
        k = self._right[i] if want > 0 else self._left[i]
        x = abs(want) * k / SQUEEZE_CAP
        if x > 0.0:
            want = math.copysign(math.atanh(min(x, 0.98)) * SQUEEZE_CAP / k, want)
        return want - ln + self.line[i]
