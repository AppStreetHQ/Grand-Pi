"""A circuit's character in a few words (Nige: on the waiting-for-start box, "long straights",
"tight street circuit", "changeable weather", that sort of thing), for Team Principals choosing a
strategy. Everything is read from the track's own data, the same numbers the race runs on, so a
new venue describes itself and a change to a track changes its words:

- the corners: the race's corner speeds (apex m/s), and the oval's flat-out bends
- straights: the longest stretch that's nearly straight
- tyres (or feed): the circuit's wear per lap against the average circuit (race.wear_map)
- weather: a chance of rain (tracks/<id>/weather.json); grip; the Moon's gravity
"""
from __future__ import annotations

LONG_STRAIGHT_M = 1300.0     # a nearly straight run this long reads as "long straights"
STRAIGHT_K = 1.0 / 300.0     # bends gentler than a 300 m radius count as straight
TIGHT_APEX, SLOW_APEX, FAST_APEX = 35.0, 45.0, 55.0     # mean apex speed, m/s
MIXED_APEX = 30.0            # fastest minus slowest apex: a mix of fast sweeps and slow corners
OVAL_APEX = 70.0             # every bend taken at least this fast, few of them: an oval
HARD_WEAR, EASY_WEAR = 1.2, 0.75


def longest_straight(track) -> float:
    ds = track.length / len(track.curvature)
    best = cur = 0.0
    for k in list(track.curvature) * 2:          # (twice round: a straight across the line counts)
        cur = cur + ds if abs(k) < STRAIGHT_K else 0.0
        best = max(best, cur)
    return min(best, track.length)


_CACHE: dict[str, tuple[str, ...]] = {}


def traits(race) -> list[str]:
    """Two to four short phrases, most telling first, for the race's circuit."""
    key = race.track.digest or race.track.id
    if key not in _CACHE:
        _CACHE[key] = _traits(race)
    return list(_CACHE[key])


def _traits(race) -> tuple[str, ...]:
    track = race.track
    apex = [z.v_apex for z in race.zones]
    mean = sum(apex) / len(apex) if apex else 0.0
    street = "street" in str((track.vibe or {}).get("theme", "")).lower()
    out = []
    if apex and min(apex) >= OVAL_APEX and len(apex) <= 6:
        out.append("Flat-out oval")
    elif mean < TIGHT_APEX:
        out.append("Tight street circuit" if street else "Tight and twisty")
    elif street:
        out.append("Street circuit")
    elif mean >= FAST_APEX:
        out.append("Fast, flowing corners")
    elif apex and max(apex) - min(apex) >= MIXED_APEX:
        out.append("Fast sweeps and slow corners")
    elif mean < SLOW_APEX:
        out.append("Slow corners")
    if track.bridge:
        out.append("Figure of eight")
    if track.rain > 0:
        out.append("Changeable weather")
    if track.grip < 0.9:
        out.append("Slippery snow" if track.render.get("snow") else "Low grip")
    if track.gravity < 1.0:
        out.append("Low gravity")
    if longest_straight(track) >= LONG_STRAIGHT_M:
        out.append("Long straights")
    wear = race.track_wear                        # wear per lap x the average circuit's
    if track.carrots:                             # feed, not tyres: the reindeer's appetite
        tyres = "Hungry reindeer" if wear >= HARD_WEAR else "Easy on the reindeer" if wear <= EASY_WEAR else "Steady on the reindeer"
    else:
        tyres = "Hard on tyres" if wear >= HARD_WEAR else "Easy on tyres" if wear <= EASY_WEAR else "Average tyre wear"
    if len(out) >= 4:
        out = out[:3]
    out.append(tyres)
    return tuple(out)
