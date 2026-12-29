"""Championship: a season's rounds played one after another, with Drivers' and Constructors' standings.

The season file (data/seasons/<id>.json) says who races and where (line-up + calendar). What has
happened so far lives in a separate progress file, so pulling a new version of the repo never wipes
a championship in progress:

    ~/.local/share/formulazero/seasons/<id>.json     (XDG_DATA_HOME respected, FZ_DATA overrides)

Each finished round is stored with its seed, so any round can be replayed exactly with --seed.
Standings are worked out from the stored rounds every time (nothing to get out of step).
Ties are split on countback: most wins, then most 2nd places, and so on.
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .entities import Entry, Library, Season, data_dir, load_custom, user_data_dir, with_ratings
from .race import FINISHED, Race


def circuits_path() -> Path:
    """The circuits picked for the next season on the web page: {"tracks": [ids], "random": n or null}."""
    return user_data_dir() / "circuits.json"


def load_circuits() -> dict:
    try:
        data = json.loads(circuits_path().read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_circuits(tracks: list[str], random_n: int | None) -> None:
    p = circuits_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"tracks": tracks, "random": random_n}))


def progress_dir() -> Path:
    return user_data_dir() / "seasons"


def season_path(season_id: str) -> Path:
    return data_dir() / "seasons" / f"{season_id}.json"


@dataclass
class Standing:
    pos: int
    id: str
    code: str               # driver code or team short name
    name: str
    team: str               # team name (same as name for constructors)
    colour: str
    points: int
    results: list[int | None]    # finishing position per round played (None = DNF / not entered)
    wins: int
    gained: int = 0              # points scored in the latest round
    moved: int = 0               # places gained (+) or lost (-) in the latest round


@dataclass
class Championship:
    season: Season
    lib: Library
    rounds: list[dict] = field(default_factory=list)   # finished rounds, in order
    path: Path | None = None
    calendar_all: list[str] = field(default_factory=list)   # the season file's venues (next season's)
    ratings: dict = field(default_factory=dict)   # performance this season started with ({} = library's)
    boosts: dict = field(default_factory=dict)    # the pit walls' season boosts (boosts.py)
    base: Library | None = None                   # lib before the boosts (what they're measured against)

    # ------------------------------------------------------------------ loading / saving
    @classmethod
    def load(cls, season_id: str = "season-1") -> "Championship":
        season = Season.load(season_path(season_id))
        custom_name = str(load_custom().get("season_name") or "").strip()
        if custom_name:
            season.name = custom_name
        lib = Library.load(data_dir() / "library")
        path = progress_dir() / f"{season_id}.json"
        rounds, order, ratings, boosts = [], None, {}, {}
        if path.exists():
            try:
                saved = json.loads(path.read_text())
                rounds, order, ratings = saved.get("rounds", []), saved.get("order"), saved.get("ratings") or {}
                boosts = saved.get("boosts") or {}
            except (OSError, ValueError):
                rounds = []
        lib = with_ratings(lib, ratings)       # a season keeps the performance it started with
        full = list(season.calendar)
        from .track import list_tracks
        known = set(full) | set(list_tracks())          # special events (e.g. North Pole GP) can be rounds too
        if order:
            # a season under way keeps the venues and order it started with: a venue added to the
            # calendar since joins from the next season (reset), one dropped since is skipped
            season.calendar = [t for t in order if t in known]
        # a finished championship is frozen: races run after it (once a bug let them count) are dropped
        from . import boosts as B
        return cls(season, B.apply(lib, season, boosts), rounds[:len(season.calendar)], path, full, ratings,
                   boosts, lib)

    def save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"season": self.season.id, "order": self.season.calendar,
                                   "ratings": self.ratings, "boosts": self.boosts, "rounds": self.rounds}, indent=1))
        tmp.replace(self.path)

    def reset(self, shuffle: bool = False) -> None:
        """Clear the standings; shuffle=True also deals the venues out in a new random order (a new season)."""
        import random
        self.rounds = []
        # ...and the performance chosen on the web page (Randomise performance), or the library's own
        self.ratings = load_custom().get("ratings") or {}
        self.lib = self.base = with_ratings(Library.load(data_dir() / "library"), self.ratings)
        self.boosts = {}                         # a new season: every pit wall may pick again
        if self.calendar_all:                    # a new season takes up the calendar as it is now...
            self.season.calendar = self.next_calendar()
            if (load_circuits().get("random") or 0) and len(self.season.calendar) > int(load_circuits()["random"]):
                self.season.calendar = random.sample(self.season.calendar, int(load_circuits()["random"]))
        if shuffle:
            random.shuffle(self.season.calendar)
        self.save()

    def next_calendar(self) -> list[str]:
        """...limited to the circuits picked on the web page (all of them if none were picked)."""
        offered = self.calendar_all + self.specials
        picked = [t for t in load_circuits().get("tracks") or [] if t in offered]
        return [t for t in offered if t in picked] if picked else list(self.calendar_all)

    @property
    def specials(self) -> list[str]:
        """Special events: venues not on the season calendar (one-offs such as North Pole GP), which
        can still be ticked as rounds of the next season."""
        from .track import list_tracks
        return [t for t in list_tracks() if t not in self.calendar_all]

    def archive(self) -> Path | None:
        """Keep a copy of the progress so far (before a new championship wipes it); None if nothing raced."""
        if self.path is None or not self.rounds:
            return None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        out = self.path.with_name(f"{self.season.id}-{time.strftime('%Y%m%d-%H%M%S')}.json")
        out.write_text(json.dumps({"season": self.season.id, "name": self.season.name,
                                   "ratings": self.ratings, "boosts": self.boosts, "rounds": self.rounds}, indent=1))
        return out

    # ------------------------------------------------------------------ calendar
    @property
    def total(self) -> int:
        return len(self.season.calendar)

    @property
    def done(self) -> int:
        return len(self.rounds)

    @property
    def complete(self) -> bool:
        return self.done >= self.total

    def next_round(self) -> tuple[int, str] | None:
        """(round number from 1, track id) of the next round to race, or None when the season is over."""
        if self.complete:
            return None
        return self.done + 1, self.season.calendar[self.done]

    def entries(self) -> list[Entry]:
        return self.season.entries(self.lib)

    def set_boost(self, team_id: str, pick: dict) -> dict:
        """A pit wall's season boost (before round 1; the caller checks the lock). ValueError if not allowed."""
        from . import boosts as B
        base = self.base or self.lib
        tidy = B.check(base, self.season, team_id, pick)
        if tidy["car"] or tidy["drivers"]:
            self.boosts[team_id] = tidy
        else:
            self.boosts.pop(team_id, None)
        self.lib = B.apply(base, self.season, self.boosts)
        self.save()
        return tidy

    # ------------------------------------------------------------------ results
    def record(self, race: Race, round_no: int | None = None) -> dict | None:
        """Store a finished race as the next round (or replace round_no if given). A complete
        championship stays frozen until it is restarted: nothing more is stored (None)."""
        assert race.finished, "only finished races count"
        if round_no is None and self.complete:
            return None
        by_number = {c.number: c.entry for c in race.cars}
        rows = []
        for r in race.results():
            e = by_number[r["number"]]
            rows.append(dict(pos=r["pos"], driver=e.driver.id, team=e.team.id, code=e.driver.code,
                             status=r["status"], laps=r["laps"], points=r["points"], fastest=r["fastest"],
                             best_lap=r["best_lap"], dnf_reason=r["dnf_reason"]))
        rec = dict(round=round_no or self.done + 1, track=race.track.id, name=race.track.name,
                   laps=race.laps, seed=race.seed, at=time.strftime("%Y-%m-%d %H:%M"), results=rows,
                   chart=race.lap_chart(), grid=race.grid_mode, code=race.code)
        if round_no is not None and round_no <= self.done:
            self.rounds[round_no - 1] = rec
        else:
            self.rounds.append(rec)
        self.save()
        return rec

    # ------------------------------------------------------------------ standings
    def _driver_table(self, rounds: list[dict]) -> list[Standing]:
        teams_of = {}
        for team_id, driver_ids in self.season.lineup:
            for d in driver_ids:
                teams_of[d] = team_id
        rows: dict[str, Standing] = {}
        for d, t in teams_of.items():
            drv, team = self.lib.drivers[d], self.lib.teams[t]
            rows[d] = Standing(0, d, drv.code, drv.name, team.name, team.primary, 0, [], 0)
        for k, rnd in enumerate(rounds):
            seen = set()
            for r in rnd["results"]:
                st = rows.get(r["driver"])
                if st is None:               # a one-off stand-in driver: still scores
                    drv, team = self.lib.drivers.get(r["driver"]), self.lib.teams.get(r["team"])
                    st = rows[r["driver"]] = Standing(
                        0, r["driver"], r["code"], drv.name if drv else r["code"],
                        team.name if team else r["team"], team.primary if team else "#888888",
                        0, [None] * k, 0)
                st.points += r["points"]
                st.results.append(r["pos"] if r["status"] == FINISHED else None)
                st.wins += r["pos"] == 1 and r["status"] == FINISHED
                seen.add(r["driver"])
            for d, st in rows.items():
                if d not in seen:
                    st.results.append(None)
        return _rank(list(rows.values()))

    def _team_table(self, rounds: list[dict]) -> list[Standing]:
        rows: dict[str, Standing] = {}
        for team_id, _ in self.season.lineup:
            t = self.lib.teams[team_id]
            rows[team_id] = Standing(0, team_id, t.short, t.name, t.name, t.primary, 0, [], 0)
        for rnd in rounds:
            for r in rnd["results"]:
                st = rows.get(r["team"])
                if st is None:
                    continue
                st.points += r["points"]
                if r["status"] == FINISHED:
                    st.wins += r["pos"] == 1
                    st.results.append(r["pos"])      # both cars count on countback
        return _rank(list(rows.values()))

    def drivers(self) -> list[Standing]:
        return self._with_changes(self._driver_table)

    def constructors(self) -> list[Standing]:
        return self._with_changes(self._team_table)

    def summary(self) -> dict:
        """Everything a page needs, JSON-ready: calendar (with each raced round's results),
        Drivers' and Constructors' standings, the next round and, once the season is over, the champions."""
        cal = []
        for k, tid in enumerate(self.season.calendar):
            rnd = self.rounds[k] if k < self.done else None
            cal.append(dict(round=k + 1, track=tid, raced=rnd is not None,
                            name=rnd["name"] if rnd else None, result=rnd))
        drivers, teams = self.drivers(), self.constructors()
        nxt = self.next_round()
        return dict(season=self.season.id, name=self.season.name, rounds=self.total, done=self.done,
                    complete=self.complete, calendar=cal,
                    next=dict(round=nxt[0], track=nxt[1]) if nxt else None,
                    drivers=[asdict(s) for s in drivers], constructors=[asdict(s) for s in teams],
                    champions=dict(driver=asdict(drivers[0]), constructor=asdict(teams[0]))
                    if self.complete and self.rounds else None)

    def _with_changes(self, table) -> list[Standing]:
        now = table(self.rounds)
        if not self.rounds:
            return now
        before = {s.id: s for s in table(self.rounds[:-1])}
        for s in now:
            b = before.get(s.id)
            s.gained = s.points - (b.points if b else 0)
            s.moved = (b.pos - s.pos) if (b and len(self.rounds) > 1) else 0
        return now


def _rank(rows: list[Standing]) -> list[Standing]:
    def countback(s: Standing):
        counts = [0] * 30
        for p in s.results:
            if p is not None and p <= 30:
                counts[p - 1] += 1
        return [-c for c in counts]
    rows.sort(key=lambda s: (-s.points, countback(s), s.code))
    for i, s in enumerate(rows, start=1):
        s.pos = i
    return rows
