"""Library entities (teams, drivers) and season line-ups.

Traits are stored as 0-100 ratings in the library (easy to edit in the admin) and mapped to
physical / behavioural parameters here. A season snapshot freezes the ratings it was started with.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .physics import CarPhysics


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
        return CarPhysics(
            mass=800.0,
            power=_lerp(735e3, 765e3, self.power),
            cda=_lerp(1.49, 1.39, self.aero_efficiency),
            cla=_lerp(3.75, 4.35, self.downforce),
            mu=_lerp(1.67, 1.75, self.grip),
            brake_mu=_lerp(1.58, 1.68, self.braking),
        )

    @property
    def failure_per_lap(self) -> float:
        """Probability of a mechanical DNF on any given lap."""
        return _lerp(0.0016, 0.0001, self.reliability)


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


def default_entries() -> list[Entry]:
    lib = Library.load(data_dir() / "library")
    season = Season.load(data_dir() / "seasons" / "season-1.json")
    return season.entries(lib)
