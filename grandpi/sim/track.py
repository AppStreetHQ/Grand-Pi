"""Track model: a closed centreline in metres, resampled at 1 m, with curvature and sectors.

Tracks live in ``tracks/<id>/track.json``. The centreline is authored as closed Catmull-Rom
control points in metres (the first point is the start/finish line). The sim and the renderer
both derive everything from this one geometry, so they can never disagree.
"""
from __future__ import annotations

import hashlib
import json
import re
import math
from dataclasses import dataclass, field
from pathlib import Path

DS = 1.0  # sample spacing (m)
CORNER_R = 300.0     # a turn is tighter than this radius (m)
CORNER_JOIN_M = 100  # ...same-direction stretches closer than this are one turn
CORNER_KINK_R = 200.0  # ...and it must get tighter than this somewhere
SMOOTH_M = 8  # curvature smoothing half-window (m)


def _catmull_closed(pts: list[tuple[float, float]], sub: int = 200) -> list[tuple[float, float]]:
    out = []
    n = len(pts)
    for i in range(n):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[(i + 1) % n], pts[(i + 2) % n]
        for k in range(sub):
            t = k / sub
            t2, t3 = t * t, t * t * t
            out.append(tuple(
                0.5 * (2 * p1[j] + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2
                       + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3)
                for j in (0, 1)))
    return out


SHOW_LAPS = 20   # laps of a watched race (display, web, season) unless the track sets show_laps


def watched_laps(track, laps: int | None = None) -> int:
    """Laps for a race someone watches: an explicit choice wins, else the track's own show_laps
    (e.g. a short oval runs longer), else SHOW_LAPS. Batch tuning uses default_laps instead."""
    return laps or track.show_laps or SHOW_LAPS


@dataclass
class Track:
    id: str
    name: str
    version: str
    direction: str
    width_m: float
    grip: float
    control_points: list[tuple[float, float]]
    sector_fracs: list[float]
    grid: dict
    default_laps: int        # full race distance (batch tuning)
    render: dict
    vibe: dict = field(default_factory=dict)
    pit_lane: dict | None = None
    show_laps: int | None = None   # laps when watched (display, web, season); None = SHOW_LAPS
    # a figure-eight's crossover: lap-metre spans of the strand on the bridge ("over") and the one
    # running beneath it ("under"); the two may cross there and nowhere else
    bridge: dict | None = None
    # venue physics, as multiples of Earth's: gravity scales grip and braking (weight on the
    # tyres), air scales drag, downforce, the tow and dirty air (a Moon round runs on both)
    gravity: float = 1.0
    air: float = 1.0
    # the venue's own words in commentary, radio and HUD, e.g. the Moon's
    # {"SAFETY CAR": "SAFETY BUGGY", "CAR": "BUGGY", "CARS": "BUGGIES", "SC": "SB", "VSC": "VSB"}
    words: dict = field(default_factory=dict)
    # ...and whole team radio lines of its own, by kind (render/radio.py LINES), where a word swap
    # can't do it (a sleigh has no front wing to break)
    radio: dict = field(default_factory=dict)
    # carrot stops instead of tyre grades (the North Pole GP, Nige: "keep it simple for fun"): one
    # hidden compound, its wear read as the reindeer tiring, a pit stop = a carrot stop
    carrots: bool = False
    # per-venue racing tune: {"gap": no longer used (cars always keep a drawn car's length),
    # "attempt": x how often followers have a go} (so each venue keeps its overtaking)
    racing: dict = field(default_factory=dict)
    # chance of a shower in a race, from weather.json beside track.json (a file of its own, so the
    # caches and shipped pictures keyed on track.json stay good); no file = always dry
    rain: float = 0.0
    # the racing line, from line.json beside track.json (tools/racing_lines.py writes it)
    line: dict = field(default_factory=dict, repr=False)
    # derived
    xs: list[float] = field(default_factory=list, repr=False)
    ys: list[float] = field(default_factory=list, repr=False)
    heading: list[float] = field(default_factory=list, repr=False)
    curvature: list[float] = field(default_factory=list, repr=False)
    length: float = 0.0
    digest: str = ""         # hash of the track file: keys cached per-track results

    # ------------------------------------------------------------------ naming
    def venue_text(self, text: str) -> str:
        """Commentary, radio or HUD text in the venue's own words (whole words, longest first,
        keeping the case: CAR -> BUGGY, Car -> Buggy, car -> buggy)."""
        if not self.words:
            return text
        keys = sorted(self.words, key=len, reverse=True)
        pat = re.compile(r"\b(" + "|".join(re.escape(k) for k in keys) + r")\b", re.IGNORECASE)
        lookup = {k.upper(): v for k, v in self.words.items()}

        def sub(m):
            w, new = m.group(0), lookup[m.group(0).upper()]
            return new.upper() if w.isupper() else new.capitalize() if w[0].isupper() else new.lower()
        return pat.sub(sub, text)

    # ------------------------------------------------------------------ loading
    @classmethod
    def load(cls, path: str | Path) -> "Track":
        path = Path(path)
        if path.is_dir():
            path = path / "track.json"
        raw = path.read_bytes()
        d = json.loads(raw)
        if d.get("schema") != 1:
            raise ValueError(f"{path}: unsupported track schema {d.get('schema')}")
        g = d["geometry"]
        t = cls(
            id=d["id"], name=d["name"], version=d["version"], direction=g.get("direction", "cw"),
            width_m=g["width_m"], grip=g.get("grip", 1.0),
            control_points=[tuple(p) for p in g["centreline_m"]],
            sector_fracs=d.get("sectors", [0.0, 1 / 3, 2 / 3]), grid=d["grid"],
            default_laps=d.get("default_laps", 50), render=d.get("render", {}),
            vibe=d.get("vibe", {}), pit_lane=d.get("pit_lane"), bridge=g.get("bridge"),
            gravity=g.get("gravity", 1.0), air=g.get("air", 1.0), words=d.get("words", {}), radio=d.get("radio", {}), carrots=bool(d.get("carrots")),
            racing=d.get("racing", {}), show_laps=d.get("show_laps"),
        )
        weather = path.parent / "weather.json"
        if weather.exists():
            t.rain = float(json.loads(weather.read_text()).get("rain", 0.0))
        line = path.parent / "line.json"
        if line.exists():
            t.line = json.loads(line.read_text())
        t.digest = hashlib.sha1(raw).hexdigest()[:16]
        t._build()
        return t

    # ------------------------------------------------------------------ geometry
    def _build(self) -> None:
        dense = _catmull_closed(self.control_points)
        dense.append(dense[0])
        cum = [0.0]
        for (x0, y0), (x1, y1) in zip(dense, dense[1:]):
            cum.append(cum[-1] + math.hypot(x1 - x0, y1 - y0))
        total = cum[-1]
        n = int(total // DS)
        self.length = n * DS  # quantise so lap length is a whole number of samples
        scale = total / self.length
        xs, ys = [], []
        j = 0
        for i in range(n):
            s = i * DS * scale
            while cum[j + 1] < s:
                j += 1
            f = (s - cum[j]) / (cum[j + 1] - cum[j] or 1)
            xs.append(dense[j][0] + (dense[j + 1][0] - dense[j][0]) * f)
            ys.append(dense[j][1] + (dense[j + 1][1] - dense[j][1]) * f)
        self.xs, self.ys = xs, ys
        hd = [math.atan2(ys[(i + 1) % n] - ys[i - 1], xs[(i + 1) % n] - xs[i - 1]) for i in range(n)]
        self.heading = hd
        raw = []
        for i in range(n):
            da = (hd[(i + 1) % n] - hd[i - 1] + math.pi) % (2 * math.pi) - math.pi
            raw.append(da / (2 * DS))
        w = SMOOTH_M
        acc = sum(raw[i % n] for i in range(-w, w + 1))
        curv = []
        for i in range(n):
            curv.append(acc / (2 * w + 1))
            acc += raw[(i + w + 1) % n] - raw[(i - w) % n]
        self.curvature = curv

    @property
    def n(self) -> int:
        return len(self.xs)

    def corners(self) -> list[tuple[str, int, int, int]]:
        """The circuit's turns as a fan would count them, in lap order from the line:
        (name "T1"..., start index, end index, apex index). A turn is a stretch tighter than
        CORNER_R metres radius; same-direction stretches less than CORNER_JOIN_M apart count as
        one turn, and kinks never tighter than CORNER_KINK_R don't count."""
        if getattr(self, "_corners", None) is not None:
            return self._corners
        n, segs, cur = self.n, [], None
        for i in range(n):
            k = self.curvature[i]
            sg = 0 if abs(k) < 1 / CORNER_R else (1 if k > 0 else -1)
            if not sg:
                continue
            if cur is None or cur[0] != sg or i - cur[2] > CORNER_JOIN_M:
                if cur:
                    segs.append(cur)
                cur = [sg, i, i, abs(k), i]
            else:
                cur[2] = i
                if abs(k) > cur[3]:
                    cur[3], cur[4] = abs(k), i
        if cur:
            segs.append(cur)
        # a turn running through the start/finish line is one turn, counted at the end of the lap
        if len(segs) > 1 and segs[0][1] < CORNER_JOIN_M and n - segs[-1][2] < CORNER_JOIN_M \
                and segs[0][0] == segs[-1][0]:
            first = segs.pop(0)
            if first[3] > segs[-1][3]:
                segs[-1][3], segs[-1][4] = first[3], first[4]
        segs = [g for g in segs if g[2] - g[1] >= 15 and 1 / g[3] <= CORNER_KINK_R]
        self._corners = [(f"T{k + 1}", g[1], g[2], g[4]) for k, g in enumerate(segs)]
        return self._corners

    def corner_at(self, i: int) -> str:
        """Name of the turn at (or nearest to) sample index i."""
        best = None
        for name, a, b, apex in self.corners():
            d = 0 if a <= i <= b else min(abs(i - a), abs(i - b), self.n - abs(i - a), self.n - abs(i - b))
            if best is None or d < best[0]:
                best = (d, name)
        return best[1] if best else ""

    def where(self, s: float) -> str:
        """Where on the lap s is, by the turn numbers on screen: "AT TURN 6" in (or just
        around) a turn, else "AFTER TURN 6" on the run from it to the next."""
        i, cs = self.idx(s % self.length), self.corners()
        if not cs:
            return ""
        pad = int(25 / DS)
        for name, a, b, _ in cs:
            if (i - (a - pad)) % self.n <= (b - a) + 2 * pad:
                return f"AT TURN {name[1:]}"
        prev = max(cs, key=lambda c: -((i - c[2]) % self.n))   # the turn most recently passed
        return f"AFTER TURN {prev[0][1:]}"

    def on_bridge(self, s: float) -> bool:
        """Is lap position s on the bridge deck (the strand that crosses over)?"""
        return self._in_span(s, "over")

    def under_bridge(self, s: float) -> bool:
        """Is lap position s on the strand that runs under the bridge?"""
        return self._in_span(s, "under")

    def _in_span(self, s: float, which: str) -> bool:
        if not self.bridge:
            return False
        a, b = self.bridge[which]
        s, a, b = s % self.length, a % self.length, b % self.length
        return a <= s <= b if a <= b else (s >= a or s <= b)

    def idx(self, s: float) -> int:
        return int(s // DS) % self.n

    def position(self, s: float) -> tuple[float, float, float]:
        """World position (m) and heading (rad) at lap distance ``s`` (any real, wraps)."""
        f = (s % self.length) / DS
        i = int(f) % self.n
        j = (i + 1) % self.n
        t = f - int(f)
        h0 = self.heading[i]
        dh = (self.heading[j] - h0 + math.pi) % (2 * math.pi) - math.pi
        return (self.xs[i] + (self.xs[j] - self.xs[i]) * t,
                self.ys[i] + (self.ys[j] - self.ys[i]) * t,
                h0 + dh * t)                  # interpolated too: no steps in a car's drawn heading

    @property
    def sector_starts(self) -> list[float]:
        return [f * self.length for f in self.sector_fracs]

    def radius_at(self, i: int) -> float:
        k = abs(self.curvature[i])
        return 1 / k if k > 1e-6 else float("inf")

    # ------------------------------------------------------------------ validation
    def check(self, screen_px: tuple[int, int] = (340, 270)) -> list[str]:
        """Return a list of problems (empty = OK)."""
        issues = []
        if len(self.sector_fracs) != 3 or self.sector_fracs[0] != 0.0 or sorted(self.sector_fracs) != self.sector_fracs:
            issues.append("sectors must be 3 ascending fractions starting at 0.0")
        if self.grid.get("slots", 0) < 22:
            issues.append("grid has fewer than 22 slots")
        min_r = min(self.radius_at(i) for i in range(self.n))
        if min_r < 12:
            issues.append(f"tightest radius {min_r:.0f} m is below 12 m")
        # minimum spacing between non-adjacent sections (track must not overlap itself)
        step = 10
        pts = [(i, self.xs[i], self.ys[i]) for i in range(0, self.n, step)]
        need = self.width_m * 2.2
        worst = (float("inf"), 0, 0)
        for a in range(len(pts)):
            ia, xa, ya = pts[a]
            for b in range(a + 1, len(pts)):
                ib, xb, yb = pts[b]
                arc = min(ib - ia, self.n - (ib - ia))
                if arc < 150:
                    continue
                if (self.on_bridge(ia * DS) and self.under_bridge(ib * DS)) or \
                        (self.under_bridge(ia * DS) and self.on_bridge(ib * DS)):
                    continue                  # the crossover: one strand passes over the other
                dd = math.hypot(xa - xb, ya - yb)
                if dd < worst[0]:
                    worst = (dd, ia, ib)
        if worst[0] < need:
            issues.append(f"sections too close: {worst[0]:.0f} m apart at s={worst[1]} m and s={worst[2]} m (need {need:.0f} m)")
        ppm = self.render.get("px_per_m")
        if ppm:
            # the drawn track is wider than the real one: a bend tighter than its drawn half-width
            # folds the inner edge and kerb over itself, and the racing line / car headings loop
            need_r = (self.render.get("track_width_px", 14) / 2 + 1) / ppm
            if min_r < need_r:
                i = min(range(self.n), key=self.radius_at)
                issues.append(f"radius {min_r:.0f} m at s={i} m is tighter than the drawn track allows ({need_r:.0f} m)")
            ox, oy = self.render.get("origin_px", [0, 0])
            margin = self.render.get("track_width_px", 14) / 2 + 2
            px = [x * ppm + ox for x in self.xs]
            py = [y * ppm + oy for y in self.ys]
            if min(px) < margin or min(py) < margin or max(px) > screen_px[0] - margin or max(py) > screen_px[1] - margin:
                issues.append(f"layout does not fit on screen: x {min(px):.0f}..{max(px):.0f}, y {min(py):.0f}..{max(py):.0f} px")
        return issues


def tracks_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "tracks"


def load_track(track_id: str) -> Track:
    return Track.load(tracks_dir() / track_id)


def list_tracks() -> list[str]:
    return sorted(p.name for p in tracks_dir().iterdir() if (p / "track.json").exists())
