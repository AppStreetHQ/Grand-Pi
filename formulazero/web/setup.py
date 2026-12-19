"""Championship with friends: everyone picks a team on the web page and renames it and its drivers.

The names live in custom.json next to the championship progress (see sim.entities.custom_path),
never in the repo, so a `git pull` keeps them and "Reset to defaults" just deletes the file.
Only names change: ratings, colours and ids stay, so the racing is the same with new names.
"""
from __future__ import annotations

import re

from ..sim.entities import Library, Season, data_dir, load_custom, reset_custom, save_custom
from ..sim.championship import season_path

# what the HDMI screens have room for (the standings screen cuts team names at 20 characters)
TEAM_MAX, DRIVER_MAX, OWNER_MAX, SEASON_MAX = 20, 20, 16, 24
CODE = re.compile(r"[A-Z0-9]{3}")


def current(season_id: str) -> dict:
    """The line-up as the setup page shows it: each team with its two drivers, current names and defaults."""
    season = Season.load(season_path(season_id))
    lib, base = Library.load(data_dir() / "library"), Library.load(data_dir() / "library", custom=False)
    custom = load_custom()
    teams = []
    for team_id, driver_ids in season.lineup:
        t, t0 = lib.teams[team_id], base.teams[team_id]
        teams.append(dict(
            id=t.id, name=t.name, short=t.short, owner=t.owner, primary=t.primary, accent=t.accent,
            default=dict(name=t0.name, short=t0.short),
            drivers=[dict(id=d, name=lib.drivers[d].name, code=lib.drivers[d].code, helmet=lib.drivers[d].helmet,
                          default=dict(name=base.drivers[d].name, code=base.drivers[d].code))
                     for d in driver_ids]))
    return dict(season=season.id, name=str(custom.get("season_name") or "").strip() or season.name,
                default_name=season.name, customised=bool(custom), teams=teams)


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
    if out:
        save_custom(out)
    else:
        reset_custom()
    return current(season_id)


def reset(season_id: str) -> dict:
    reset_custom()
    return current(season_id)
