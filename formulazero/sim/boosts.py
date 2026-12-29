"""Season boosts (Nige): before round 1 each team's pit wall may raise one rating of its car to the
best in the field, and one characteristic of each of its drivers. A team that never picks gets
nothing, which is what sets the Team Principals' teams apart from the computer-run ones. A
driver's weakest characteristic can't be picked, so every driver keeps an Achilles' heel; nor can
a rating that is already the field's best. Picks lock once round 1 starts; a new season clears them.

Stored in the season's progress file as {"team id": {"car": rating, "drivers": {"driver id": rating}}}.
"""
from __future__ import annotations

from dataclasses import replace

CAR = ("power", "aero_efficiency", "downforce", "grip")
DRIVER = ("pace", "consistency", "overtaking", "defending", "composure", "pressure", "starts")


def _field(lib, season):
    teams = [lib.teams[t] for t, _ in season.lineup]
    drivers = [lib.drivers[d] for _, ds in season.lineup for d in ds]
    return teams, drivers


def peaks(lib, season) -> tuple[dict, dict]:
    """The field's best value of each car rating and driver characteristic."""
    teams, drivers = _field(lib, season)
    return ({k: max(getattr(t, k) for t in teams) for k in CAR},
            {k: max(getattr(d, k) for d in drivers) for k in DRIVER})


def weakest(lib, season, driver_id: str) -> set[str]:
    """The characteristic(s) where this driver ranks lowest against the field (ties: all of them)."""
    _, drivers = _field(lib, season)
    me = lib.drivers[driver_id]
    n = len(drivers)
    frac = {k: sum(getattr(d, k) < getattr(me, k) for d in drivers) / max(1, n - 1) for k in DRIVER}
    low = min(frac.values())
    return {k for k, f in frac.items() if f == low}


def options(lib, season, team_id: str) -> dict:
    """What this team's pit wall may pick: car ratings not already at the peak; per driver, the
    characteristics that are neither at the peak nor their weakest."""
    car_peak, drv_peak = peaks(lib, season)
    t = lib.teams[team_id]
    drivers = dict(season.lineup)[team_id]
    return dict(car=[k for k in CAR if getattr(t, k) < car_peak[k]],
                drivers={d: [k for k in DRIVER if getattr(lib.drivers[d], k) < drv_peak[k]
                             and k not in weakest(lib, season, d)] for d in drivers})


def check(lib, season, team_id: str, pick: dict) -> dict:
    """A team's pick, tidied ({"car": key or None, "drivers": {id: key}}); ValueError if not allowed."""
    if team_id not in dict(season.lineup):
        raise ValueError("no such team")
    ok = options(lib, season, team_id)
    car = pick.get("car") or None
    if car is not None and car not in ok["car"]:
        raise ValueError("that rating can't be boosted (it's already the best in the field)")
    drivers = {}
    for d, k in (pick.get("drivers") or {}).items():
        if not k:
            continue
        if d not in ok["drivers"]:
            raise ValueError("that driver isn't in this team")
        if k not in ok["drivers"][d]:
            raise ValueError("that can't be boosted: it's already the best in the field, or the driver's weakest")
        drivers[d] = k
    return dict(car=car, drivers=drivers)


def apply(lib, season, boosts: dict | None):
    """lib with each team's picks raised to the field's best (peaks from the unboosted field)."""
    if not boosts:
        return lib
    car_peak, drv_peak = peaks(lib, season)
    teams, drivers = dict(lib.teams), dict(lib.drivers)
    lineup = dict(season.lineup)
    for team_id, pick in boosts.items():
        if team_id not in lineup or not isinstance(pick, dict):
            continue
        car = pick.get("car")
        if car in CAR:
            teams[team_id] = replace(teams[team_id], **{car: float(car_peak[car])})
        for d, k in (pick.get("drivers") or {}).items():
            if d in lineup[team_id] and k in DRIVER:
                drivers[d] = replace(drivers[d], **{k: float(drv_peak[k])})
    return type(lib)(teams, drivers)
