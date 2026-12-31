"""Race codes: one number that identifies a race, so it can be quoted and replayed.

    CC LLL SSSSSS   (11 digits, e.g. 14020073120 = Drizzleton, 20 laps, qualifying grid, seed 73120)

CC      the circuit's fixed number (CIRCUITS below: never reuse or reorder; new circuits get the next one)
LLL     laps, plus 200 for a pace-ordered grid or 400 for a random grid (qualifying is the default)
SSSSSS  the seed, unchanged, so a code replays exactly the same race (same sim version, and
        without any pit wall calls people made)

Plain seeds are at most 6 digits, so an 11-digit number is always a code and old seeds still work.
"""
from __future__ import annotations

from .track import list_tracks, load_track

CIRCUITS = {            # circuit number -> track id. Append only.
    10: "neon-strip", 11: "grauwald-ring", 12: "harbour", 13: "boulevard", 14: "airfield",
    15: "hills", 16: "moon", 17: "park", 18: "oval", 19: "sleigh",
}
NUMBER = {t: n for n, t in CIRCUITS.items()}
GRIDS = ("quali", "pace", "random")
LENGTH = 11


def make(track_id: str, laps: int, seed: int, grid: str = "quali") -> str | None:
    """The race's code, or None if it can't have one (a circuit without a number yet, a seed over
    6 digits, more than 200 laps or a hand-made grid order)."""
    n = NUMBER.get(track_id)
    if n is None or grid not in GRIDS or not 1 <= laps <= 200 or not 0 < seed < 1_000_000:
        return None
    return f"{n:02d}{GRIDS.index(grid) * 200 + laps:03d}{seed:06d}"


def is_code(text: str) -> bool:
    digits = "".join(str(text).split())
    return digits.isdigit() and len(digits) == LENGTH


def parse(text: str) -> dict:
    """{track, name, laps, seed, grid} from a code; ValueError with a readable message if it isn't one."""
    digits = "".join(str(text).split())
    if not digits.isdigit() or len(digits) != LENGTH:
        raise ValueError(f"A race code is {LENGTH} digits (a seed is up to 6).")
    n, ll, seed = int(digits[:2]), int(digits[2:5]), int(digits[5:])
    track = CIRCUITS.get(n)
    if track is None or track not in list_tracks():
        raise ValueError(f"No circuit number {n} here: check the code.")
    grid, laps = divmod(ll - 1, 200)
    if grid >= len(GRIDS) or seed < 1:
        raise ValueError("That code's laps or seed don't make sense: check the code.")
    return dict(track=track, name=load_track(track).name, laps=laps + 1, seed=seed, grid=GRIDS[grid])
