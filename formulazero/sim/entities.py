"""Library entities (teams, drivers) and season line-ups.

Traits are stored as 0-100 ratings in the library (easy to edit in the admin) and mapped to
physical / behavioural parameters here. A season snapshot freezes the ratings it was started with.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from .physics import CarPhysics


# Nobody is fragile as standard (Nige): a car's own breakdowns stay rare; damage is what takes cars out
RELIABILITY_FLOOR = 84.0


def _lerp(a: float, b: float, r: float) -> float:
    return a + (b - a) * max(0.0, min(100.0, r)) / 100.0


# corner-speed factor of the slowest and fastest driver (the spread makes the field's pace order)
PACE_LO, PACE_HI = 0.9895, 1.004

@dataclass(frozen=True)
class Team:
    id: str
    name: str
    short: str
    primary: str      # hex livery colour
    accent: str
    power: float      # ratings 0-100
    aero_efficiency: float
    downforce: float
    grip: float
    braking: float
    reliability: float
    owner: str = ""   # who picked this team (championship with friends); set in the custom names

    def physics(self) -> CarPhysics:
        return self._physics

    @cached_property                 # (worked out once: the ratings never change)
    def _physics(self) -> CarPhysics:
        return CarPhysics(
            mass=800.0,
            # Straight-line speed counts (Dec 29): wide power and drag spreads, mechanical grip for
            # the slow turns, a narrower downforce spread (it used to decide nearly every race)
            # (anchored so a car rated at the field's average is the same car as before)
            power=_lerp(710e3, 770e3, self.power),
            cda=_lerp(1.523, 1.383, self.aero_efficiency),
            cla=_lerp(3.956, 4.306, self.downforce),
            mu=_lerp(1.645, 1.755, self.grip),
            brake_mu=_lerp(1.58, 1.68, self.braking),
        )

    @property
    def failure_per_lap(self) -> float:
        """Probability of a mechanical DNF on any given lap."""
        return _lerp(0.0016, 0.0001, max(RELIABILITY_FLOOR, self.reliability))


@dataclass(frozen=True)
class Driver:
    id: str
    code: str
    name: str
    helmet: str       # hex
    pace: float       # ratings 0-100: raw speed, some drivers are just faster
    slow: float       # corner-type strengths on top of raw pace
    medium: float
    fast: float
    braking: float
    consistency: float  # lap-to-lap spread
    overtaking: float   # making a move stick
    defending: float    # holding a position
    composure: float    # base mistake rate
    pressure: float     # resistance to choking when under attack or leading late
    aggression: float   # raciness: goes for the win/position rather than banking points
    starts: float

    @property
    def corner_skill(self) -> tuple[float, float, float]:
        base = _lerp(PACE_LO, PACE_HI, self.pace)
        return tuple(base * _lerp(0.996, 1.002, r) for r in (self.slow, self.medium, self.fast))

    @property
    def brake_skill(self) -> float:
        return _lerp(0.96, 1.02, self.braking)

    @property
    def lap_sigma(self) -> float:
        """Std-dev of the per-lap pace factor."""
        return _lerp(0.0045, 0.0012, self.consistency)

    @property
    def error_per_lap(self) -> float:
        return _lerp(0.035, 0.004, self.composure)

    @property
    def reaction(self) -> float:
        return _lerp(0.38, 0.16, self.starts)

    @property
    def attack(self) -> float:
        return self.overtaking / 100.0

    @property
    def defence(self) -> float:
        return self.defending / 100.0

    @property
    def raciness(self) -> float:
        return self.aggression / 100.0

    @property
    def choke(self) -> float:
        """Multiplier on the mistake rate when under pressure (1 = unaffected)."""
        return 1.0 + 3.0 * (1.0 - self.pressure / 100.0)


@dataclass(frozen=True)
class Entry:
    """One car in a race: a driver in a team's car."""
    number: int
    team: Team
    driver: Driver


@dataclass
class Library:
    teams: dict[str, Team] = field(default_factory=dict)
    drivers: dict[str, Driver] = field(default_factory=dict)

    @classmethod
    def load(cls, root: str | Path, custom: bool = True) -> "Library":
        """The library, with the names chosen on the web page laid over it (custom=False: the
        defaults as shipped). Only names change: ids, ratings and colours stay as they are, so a
        championship in progress carries on under the new names."""
        root = Path(root)
        teams = [dict(t) for t in json.loads((root / "teams.json").read_text())]
        drivers = [dict(d) for d in json.loads((root / "drivers.json").read_text())]
        if custom and root.resolve() == (data_dir() / "library").resolve():
            names = load_custom()
            for t in teams:
                t.update({k: v for k, v in names.get("teams", {}).get(t["id"], {}).items()
                          if k in ("name", "short", "owner")})
            for d in drivers:
                d.update({k: v for k, v in names.get("drivers", {}).get(d["id"], {}).items()
                          if k in ("name", "code")})
        return cls({t["id"]: Team(**t) for t in teams}, {d["id"]: Driver(**d) for d in drivers})


@dataclass
class Season:
    id: str
    name: str
    lineup: list[tuple[str, list[str]]]   # (team id, [driver id, driver id])
    calendar: list[str]                   # track ids

    @classmethod
    def load(cls, path: str | Path) -> "Season":
        d = json.loads(Path(path).read_text())
        return cls(d["id"], d["name"], [(x["team"], x["drivers"]) for x in d["lineup"]], d["calendar"])

    def entries(self, lib: Library) -> list[Entry]:
        out = []
        n = 1
        for team_id, driver_ids in self.lineup:
            for did in driver_ids:
                out.append(Entry(n, lib.teams[team_id], lib.drivers[did]))
                n += 1
        return out


def data_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "data"


def user_data_dir() -> Path:
    """Where things that must survive a repo update live (FZ_DATA overrides, XDG_DATA_HOME respected)."""
    if os.environ.get("FZ_DATA"):
        return Path(os.environ["FZ_DATA"])
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "formulazero"


def custom_path() -> Path:
    """Team/driver names and the championship name picked on the web page (deleted = defaults)."""
    return user_data_dir() / "custom.json"


def load_custom() -> dict:
    """{"season_name": str, "teams": {id: {name, short, owner}}, "drivers": {id: {name, code}}}"""
    try:
        data = json.loads(custom_path().read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_custom(data: dict) -> None:
    p = custom_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    tmp.replace(p)


def reset_custom() -> None:
    custom_path().unlink(missing_ok=True)


def load_settings() -> dict:
    """Settings from the web page that outlive a restart: {"autorun": bool} (rounds start by themselves)."""
    try:
        data = json.loads((user_data_dir() / "settings.json").read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_settings(**changes) -> dict:
    data = {**load_settings(), **changes}
    p = user_data_dir() / "settings.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data))
    return data


# Performance the web page can shuffle ("Randomise performance"): only ratings that really change a
# race. Car braking and the driver's corner-type/braking ratings move a lap by hundredths at most,
# so they keep their library values (and the page shows no chip for them).
RANDOM_TEAM = ("power", "aero_efficiency", "downforce", "grip", "reliability")
RANDOM_DRIVER = ("pace", "consistency", "overtaking", "defending", "composure", "pressure", "starts", "aggression")


def season_ratings(season_id: str = "season-1") -> dict:
    """The performance a season started with (shuffled on the web page), {} = the library's own."""
    try:
        data = json.loads((user_data_dir() / "seasons" / f"{season_id}.json").read_text())
    except (OSError, ValueError):
        return {}
    r = data.get("ratings") if isinstance(data, dict) else None
    return r if isinstance(r, dict) else {}


def with_ratings(lib: "Library", ratings: dict | None) -> "Library":
    """lib with ratings {"teams": {id: {trait: value}}, "drivers": {...}} laid over it."""
    if not ratings:
        return lib
    from dataclasses import replace
    pick = lambda d, keys: {k: float(v) for k, v in (d or {}).items() if k in keys}
    teams = {i: replace(t, **pick(ratings.get("teams", {}).get(i), RANDOM_TEAM)) for i, t in lib.teams.items()}
    drivers = {i: replace(d, **pick(ratings.get("drivers", {}).get(i), RANDOM_DRIVER)) for i, d in lib.drivers.items()}
    return Library(teams, drivers)


# Cars come out as cornering cars (downforce + grip) or straight-line cars (power + low drag), with
# variations (Nige): each pair's ranks stay within this fraction of the field of each other. Power
# goes its own way more, so power and cornering together happens too.
TEAM_PAIRS = (("downforce", "grip", 0.35), ("power", "aero_efficiency", 0.7))
TEAM_WEIGHTS = {"power": 0.17, "aero_efficiency": 0.20, "downforce": 0.27, "grip": 0.22}   # (the 4 car ratings)
# The sim rewards cornering cars more than their lap times suggest (traffic, passing), so the
# shuffle makes up for it with the drivers: the more a car leans to straight-line speed, the
# quicker the pair it gets (jittered by this much of the field, so it isn't a fixed order).
DRIVER_JITTER = 0.25


def random_ratings(season: "Season", lib: "Library", rng=None) -> dict:
    """Shuffle the field's performance: for each rating the same set of values as the library (so the
    balance the sim was tuned on holds), dealt out so that every team and driver has clear strengths
    AND clear weaknesses, and none is much better or worse than the rest overall."""
    import random
    rng = rng or random.Random()

    def deal(ids, objs, keys, scored, pairs=(), weights=None, tol=0.12):
        n = len(ids)
        w = {k: (weights or {}).get(k, 1.0) for k in scored}
        vals = {k: sorted(getattr(o, k) for o in objs) for k in keys}
        for _ in range(20):                    # a fresh deal now and then, should one get stuck
            perm = {k: rng.sample(range(n), n) for k in keys}      # perm[k][i] = rank index of entity i
            if settle(perm, n, w, pairs, tol, keys, scored):
                break
        return {ids[i]: {k: vals[k][perm[k][i]] for k in keys} for i in range(n)}

    def settle(perm, n, w, pairs, tol, keys, scored):

        def bad(i):
            fr = [perm[k][i] / (n - 1) for k in scored]
            mean = sum(w[k] * perm[k][i] / (n - 1) for k in scored) / sum(w.values())
            apart = sum(max(0.0, abs(perm[a][i] - perm[b][i]) / (n - 1) - gap) for a, b, gap in pairs)
            return max(0.0, 0.7 - max(fr)) + max(0.0, min(fr) - 0.3) + max(0.0, abs(mean - 0.5) - tol) + apart

        worst = [0]
        for _ in range(20000):
            worst = [i for i in range(n) if bad(i) > 1e-9]
            if not worst:
                break
            i = rng.choice(worst)
            j, k = rng.randrange(n), rng.choice(keys)
            before = bad(i) + bad(j)
            perm[k][i], perm[k][j] = perm[k][j], perm[k][i]
            if bad(i) + bad(j) > before + 1e-12:         # worse: swap back (level moves are kept)
                perm[k][i], perm[k][j] = perm[k][j], perm[k][i]
        return not worst

    def deal_teams(ids, objs):
        """Cars by kind: each team a lean from cornering (-1) to straight-line (+1), its downforce and
        grip ranked from the corner end, power and drag from the other, with some noise; straight-line
        then swaps mend any car without a clear
        strength and weakness, keeping each pair together (TEAM_PAIRS). Reliability is dealt at random."""
        n = len(ids)
        vals = {k: sorted(getattr(o, k) for o in objs) for k in RANDOM_TEAM}
        for _ in range(20):
            leans = [-1 + 2 * i / (n - 1) for i in range(n)]
            leans = [(1 if L > 0 or (L == 0 and rng.random() < 0.5) else -1) * (0.35 + 0.65 * abs(L)) for L in leans]
            rng.shuffle(leans)
            free = rng.random()
            aim = {}
            for k in RANDOM_TEAM:
                side = {"downforce": -1, "grip": -1, "power": 1, "aero_efficiency": 1}.get(k, 0)
                spread = 0.0 if not side else 0.42 if k != "power" else 0.42 - 0.25 * free   # power: freer
                aim[k] = [side * spread * L + rng.gauss(0, 0.12 if side else 1)
                          for L in leans]
            perm = {k: [0] * n for k in RANDOM_TEAM}
            for k in RANDOM_TEAM:
                for rank, i in enumerate(sorted(range(n), key=lambda i: aim[k][i])):
                    perm[k][i] = rank
            k4 = list(TEAM_WEIGHTS)                    # then mend any car without a clear strength/weakness
            if settle(perm, n, {k: 1.0 for k in k4}, TEAM_PAIRS, 1.0, k4, k4):
                break
        return {ids[i]: {k: vals[k][perm[k][i]] for k in RANDOM_TEAM} for i in range(n)}

    team_ids = [t for t, _ in season.lineup]
    drv_ids = [d for _, ds in season.lineup for d in ds]
    teams = deal_teams(team_ids, [lib.teams[t] for t in team_ids])
    drivers = deal(drv_ids, [lib.drivers[d] for d in drv_ids], RANDOM_DRIVER,
                   [k for k in RANDOM_DRIVER if k != "aggression"])      # ambition is neither good nor bad
    # straight-line cars get the quicker drivers (each driver keeps their own strengths and weaknesses)
    n = len(team_ids)
    rank = lambda k: {t: sum(teams[x][k] < teams[t][k] for x in team_ids) / (n - 1) for t in team_ids}
    rp, ra, rd, rg = (rank(k) for k in ("power", "aero_efficiency", "downforce", "grip"))
    lean = {t: (rp[t] + ra[t] - rd[t] - rg[t]) / 2 + rng.uniform(-DRIVER_JITTER, DRIVER_JITTER) for t in team_ids}
    sets = sorted(drivers.values(), key=lambda d: d["pace"] + 0.3 * d["consistency"], reverse=True)
    seats = [d for t in sorted(team_ids, key=lean.get, reverse=True) for d in dict(season.lineup)[t]]
    return dict(teams=teams, drivers=dict(zip(seats, sets)))


def season_boosts(season_id: str = "season-1") -> dict:
    """The pit walls' season boosts (sim/boosts.py), {} = none."""
    try:
        data = json.loads((user_data_dir() / "seasons" / f"{season_id}.json").read_text())
    except (OSError, ValueError):
        return {}
    b = data.get("boosts") if isinstance(data, dict) else None
    return b if isinstance(b, dict) else {}


def default_entries() -> list[Entry]:
    from . import boosts
    lib = with_ratings(Library.load(data_dir() / "library"), season_ratings())
    season = Season.load(data_dir() / "seasons" / "season-1.json")
    return season.entries(boosts.apply(lib, season, season_boosts()))
