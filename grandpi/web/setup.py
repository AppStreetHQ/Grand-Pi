"""Championship with friends: everyone picks a team on the web page and renames it and its drivers.

The names live in custom.json next to the championship progress (see sim.entities.custom_path),
never in the repo, so a `git pull` keeps them and "Reset to defaults" just deletes the file.
Only names change: ratings, colours and ids stay, so the racing is the same with new names.
"""
from __future__ import annotations

import re

from ..sim.entities import (Library, Season, data_dir, load_custom, random_ratings, reset_custom, save_custom,
                            season_ratings, with_ratings)
from ..sim.championship import season_path

# what the HDMI screens have room for (the standings screen cuts team names at 20 characters)
TEAM_MAX, DRIVER_MAX, OWNER_MAX, SEASON_MAX = 20, 20, 32, 24   # owner: room for "Alexandra Hill-Bridges" (Nige)
CODE = re.compile(r"[A-Z0-9]{3}")

# What the page shows as colour chips: (key, label, what it means). Levels 1-5 are relative to
# this season's field (1 = worst of them, 5 = best), so the colours always spread out.
TEAM_TRAITS = [
    ("power", "Power", "engine power: top speed on the straights"),
    ("aero_efficiency", "Aero", "low drag: speed on the straights"),
    ("downforce", "Downforce", "grip in fast corners"),
    ("grip", "Grip", "mechanical grip in slow corners"),
    ("reliability", "Reliability", "how rarely it breaks down by itself: nobody is fragile, damage is what takes cars out"),
]
DRIVER_TRAITS = [
    ("pace", "Pace", "raw speed"),
    ("consistency", "Consistency", "steady lap times"),
    ("overtaking", "Overtaking", "making a move stick"),
    ("defending", "Defending", "holding a place"),
    ("composure", "Composure", "red = makes more mistakes"),
    ("pressure", "Nerve", "red = likely to choke under pressure"),
    ("starts", "Starts", "getaway when the lights go out"),
    ("aggression", "Ambition", "blue scale: dark = settles for position, bright = goes for the win"),
]


def _value(obj, key: str) -> float:
    if key == "corners":
        return (obj.slow + obj.medium + obj.fast) / 3
    return getattr(obj, key)


def _levels(objs: list, traits: list) -> dict[str, dict[str, int]]:
    """Per object id, per trait: 1-5 by rank within the field (ties share a level); reliability 3-5."""
    out = {o.id: {} for o in objs}
    for key, _, _ in traits:
        vals = [_value(o, key) for o in objs]
        n = len(vals)
        for o, v in zip(objs, vals):
            if key == "reliability":            # never weak (Nige): average, strong or very strong
                out[o.id][key] = 3 if v < 89 else 4 if v < 93 else 5
                continue
            below = sum(x < v for x in vals) + 0.5 * (sum(x == v for x in vals) - 1)
            frac = below / (n - 1) if n > 1 else 0.5
            out[o.id][key] = 1 + min(4, int(frac * 5))
    return out


def current(season_id: str) -> dict:
    """The line-up as the setup page shows it: each team with its two drivers, current names and defaults."""
    season = Season.load(season_path(season_id))
    named, base = Library.load(data_dir() / "library"), Library.load(data_dir() / "library", custom=False)
    custom = load_custom()
    lib = with_ratings(named, custom.get("ratings"))      # next season's performance (what the page sets)
    team_lv = _levels([lib.teams[t] for t, _ in season.lineup], TEAM_TRAITS)
    drv_lv = _levels([lib.drivers[d] for _, ds in season.lineup for d in ds], DRIVER_TRAITS)
    from ..sim import boosts
    from ..sim.entities import season_boosts
    # the season under way, its pit walls' boosts included (pit wall pages show this)
    now = boosts.apply(with_ratings(named, season_ratings(season_id)), season, season_boosts(season_id))
    now_team = _levels([now.teams[t] for t, _ in season.lineup], TEAM_TRAITS)
    now_drv = _levels([now.drivers[d] for _, ds in season.lineup for d in ds], DRIVER_TRAITS)
    teams = []
    for team_id, driver_ids in season.lineup:
        t, t0 = lib.teams[team_id], base.teams[team_id]
        teams.append(dict(
            id=t.id, name=t.name, short=t.short, owner=t.owner, primary=t.primary, accent=t.accent,
            default=dict(name=t0.name, short=t0.short), traits=team_lv[team_id],
            drivers=[dict(id=d, name=lib.drivers[d].name, code=lib.drivers[d].code, helmet=lib.drivers[d].helmet,
                          default=dict(name=base.drivers[d].name, code=base.drivers[d].code), traits=drv_lv[d])
                     for d in driver_ids]))
    return dict(season=season.id, name=str(custom.get("season_name") or "").strip() or season.name,
                default_name=season.name, customised=bool(custom), teams=teams, circuits=circuits(season_id),
                randomised=bool(custom.get("ratings")),
                differs=(custom.get("ratings") or {}) != season_ratings(season_id),
                season_traits=dict(teams=now_team, drivers=now_drv),
                traits=dict(team=[dict(key=k, label=l, about=a) for k, l, a in TEAM_TRAITS],
                            driver=[dict(key=k, label=l, about=a) for k, l, a in DRIVER_TRAITS]))


def _text(v, limit: int, what: str, allow_empty: bool = False) -> str:
    s = " ".join(str(v or "").split())
    if not s and not allow_empty:
        raise ValueError(f"{what} can't be empty")
    if len(s) > limit:
        raise ValueError(f"{what} is too long (at most {limit} characters): {s}")
    return s


def save(season_id: str, body: dict) -> dict:
    """Check and store the names from the setup page. Only what differs from the defaults is kept."""
    season = Season.load(season_path(season_id))
    base = Library.load(data_dir() / "library", custom=False)
    given = {t.get("id"): t for t in body.get("teams") or [] if isinstance(t, dict)}
    out: dict = {"teams": {}, "drivers": {}}
    name = _text(body.get("name"), SEASON_MAX, "The championship name", allow_empty=True)
    if name and name != season.name:
        out["season_name"] = name
    shorts, codes = {}, {}
    for team_id, driver_ids in season.lineup:
        t0, t = base.teams[team_id], given.get(team_id, {})
        tname = _text(t.get("name", t0.name), TEAM_MAX, "A team name")
        short = _text(t.get("short", t0.short), 3, f"{tname}'s short name").upper()
        if not CODE.fullmatch(short):
            raise ValueError(f"{tname}'s short name must be 3 letters or digits")
        if short in shorts:
            raise ValueError(f"{tname} and {shorts[short]} both use {short}")
        shorts[short] = tname
        owner = _text(t.get("owner"), OWNER_MAX, f"{tname}'s player name", allow_empty=True)
        diff = {k: v for k, v in (("name", tname), ("short", short)) if v != getattr(t0, k)}
        if owner:
            diff["owner"] = owner
        if diff:
            out["teams"][team_id] = diff
        drivers = {d.get("id"): d for d in t.get("drivers") or [] if isinstance(d, dict)}
        for did in driver_ids:
            d0, d = base.drivers[did], drivers.get(did, {})
            dname = _text(d.get("name", d0.name), DRIVER_MAX, "A driver name")
            code = _text(d.get("code", d0.code), 3, f"{dname}'s code").upper()
            if not CODE.fullmatch(code):
                raise ValueError(f"{dname}'s code must be 3 letters or digits")
            if code in codes:
                raise ValueError(f"{dname} and {codes[code]} both use {code}")
            codes[code] = dname
            diff = {k: v for k, v in (("name", dname), ("code", code)) if v != getattr(d0, k)}
            if diff:
                out["drivers"][did] = diff
    out = {k: v for k, v in out.items() if v}
    if load_custom().get("ratings"):
        out["ratings"] = load_custom()["ratings"]     # names saved: the shuffled performance stays
    if out:
        save_custom(out)
    else:
        reset_custom()
    return current(season_id)


def reset(season_id: str) -> dict:
    reset_custom()
    return current(season_id)


def circuits(season_id: str) -> dict:
    """The circuits on offer for the next season, which are ticked, and the 'surprise me' count."""
    from ..sim.championship import Championship, load_circuits
    champ = Championship.load(season_id)
    n = load_circuits().get("random")
    return dict(all=champ.calendar_all, special=champ.specials, chosen=champ.next_calendar(),
                random=int(n) if n else None)


def save_circuits(season_id: str, body: dict) -> dict:
    from ..sim.championship import Championship, save_circuits as store
    champ = Championship.load(season_id)
    offered = champ.calendar_all + champ.specials
    tracks = [t for t in offered if t in (body.get("tracks") or [])]
    if not tracks:
        raise ValueError("Pick at least one circuit")
    n = body.get("random")
    n = int(n) if n not in (None, "", False) else None
    if n is not None and not 1 <= n <= len(tracks):
        raise ValueError(f"Surprise me picks 1 to {len(tracks)} circuits")
    store(tracks, n)
    return circuits(season_id)


def randomise(season_id: str) -> dict:
    """Randomise performance: every team and driver gets strengths and weaknesses (from the next season)."""
    season = Season.load(season_path(season_id))
    data = load_custom()
    data["ratings"] = random_ratings(season, Library.load(data_dir() / "library", custom=False))
    save_custom(data)
    return current(season_id)
