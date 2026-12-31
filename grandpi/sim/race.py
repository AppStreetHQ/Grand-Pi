"""Race engine: fixed-step (default 50 Hz) simulation of a full race.

Each car follows its own precomputed speed profile (car + driver + track), scaled per lap by
driver consistency, fuel load and tyre wear. Cars interact when they close up: dirty air costs
corner speed, the tow adds straight-line speed, and a slower car ahead holds you up.

Incidents and passes are emergent rather than rolled outright. At every braking zone (zones.py)
each driver commits to an entry speed: their ideal, minus a safety margin, plus a wobble whose size
comes from their consistency and composure and grows under pressure, in dirty air, on worn tyres
and when attacking or defending. Slightly hot gains time; too hot runs wide, goes off, or spins,
and a big spin at a quick corner can end in the barrier. An overtake is a braking duel: the
attacker's tow, how much later they brake than the defender, their craft against the defender's,
the gap, and whether the defender covers the inside decide if they get it done, and an attacker
who overcooks it can make contact. A car that goes off or spins is simply driven past.

Every car has its own random stream (derived from the race seed and car number), so changing one
driver only changes the races of the cars they actually interact with.

The engine is deterministic for a given seed and never looks at the renderer.
"""
from __future__ import annotations

import copy
import math
import random
import zlib
from dataclasses import dataclass, field

from .entities import Entry
from ..cache import cached
from .physics import G, RHO, TRACTION, speed_profile
from .track import DS, Track
from .control import GREEN, SC, SC_IN, VSC, RaceControl
from .zones import find_zones, reference_profile
from .footprint import Footprint
from .line import half_width_m, racing_line
from .weather import SLICKS, SLIDE, WET_WEAR, Forecast, Weather, grip_loss, speed_share

POINTS = [25, 18, 15, 12, 10, 8, 6, 4, 2, 1]
FL_POINT = 1          # bonus for the fastest lap, if that driver finishes in the points

FUEL_START_KG = 105.0
FUEL_PACE_PER_KG = 0.00030     # speed factor lost per kg of fuel
# tyres: wear builds up with the distance run on a set, faster for hard-charging drivers, in dirty
# air and while fighting, much slower behind the Safety Car. Pace lost = DEG x wear, plus a cliff
# once a set is past its life (wear 1.0). Teams watch it and call a driver in when fresh tyres
# would gain more over the laps left than the stop costs.
TYRE_LIFE_LAPS = 15.0          # laps an average driver gets out of a set before the cliff
TYRE_DEG = 0.060               # speed factor lost per unit of wear (0.020 until Dec 20, 0.045 until Dec 23: not stopping won too easily;
                               # 0.055 until Dec 29: a two-stop never paid in 20 laps; 0.070 for a day)
TYRE_CLIFF = 0.20              # x (wear - 1)^2 on top, past the set's life (0.12 for a while: stops did not pay)
PACE_GAP = 3.0                 # x how much quicker the follower is (car + driver, this lap): counted
                               # like a corner-speed deficit of the car ahead, so a clearly faster
                               # car that keeps getting thwarted makes a move stick a bit more often
TYRE_DEAD = 0.30               # most a set can lose, down to the canvas (a long race left on dead softs crawled)
TYRE_GRIP_GAP = 1.0            # x the tyre loss: counted as a corner-speed deficit when following (attacks)
TYRE_CLIFF_FEAR = 1.2          # the pit wall plans as if the cliff were this much steeper (nobody wants
                               # to find out how hard it drops), so they stop ahead of it
TYRE_STYLE = (0.86, 1.14)      # wear rate of the gentlest / most aggressive driver...
TYRE_SMOOTH = (1.04, 0.96)     # ...x least / most consistent (smooth hands)
TYRE_TEAM = (1.08, 0.92)       # ...x the car: least / most mechanical grip (less sliding); 1.03-0.97
                               # until Dec 24: with compounds to choose, a car kind to its tyres
                               # should show in its strategy
# Each circuit wears tyres its own way (Nige, Dec 24): every metre of track counts by what it is,
# a straight a little, a corner more by its type (the driver-skill classes: slow < 90 m radius,
# medium < 220, fast beyond), so long fast sweeps wear the most. A lap's total, against the average
# season circuit, scales the wear rate; within the lap the wear goes on where it is earned.
WEAR_STRAIGHT, WEAR_CORNER = 1.0, (3.0, 4.0, 5.0)   # per metre: straight; slow, medium, fast corner
WEAR_BEND_R = 600.0            # tighter than this (m radius) counts as a corner
WEAR_AVG_LAP = 13574.0         # the season's 8 circuits' average lap total (keeps the compounds balanced)
TYRE_DIRTY = 1.15              # x in dirty air (sliding behind another car)
TYRE_FIGHT = 1.6               # x while attacking or defending (late braking, off line)
TYRE_SLOW = 0.30               # x behind the Safety Car / under VSC
PIT_V = 22.2                   # pit lane speed limit (m/s, 80 km/h): a stop costs what it costs against
                               # the field's pace, so under a Safety Car it emerges cheaper
WARM_LAPS = 1.0                # fresh tyres take this many laps to come up to temperature...
COLD_GRIP = 0.05               # ...corner speed lost on stone-cold tyres, easing off as (1 - warm)^2
COLD_SIGMA = 0.30              # ...and a twitchier car: wobble added at the corners when cold
PIT_BOX_AT = 0.85              # the boxes are this far down the lane (which ends at the start line)
SC_FIELD_PACE = 0.65           # the pit wall's guess at the field's pace behind the SC (planning only)
TYRE_MARGIN_S = (0.5, 4.0)     # a team only stops if it gains at least this much (bold ... cautious)
UNDERCUT_GAP_S = 2.0           # within this of the car ahead (on old tyres too), try to jump it by stopping first...
SC_WINDOW = 0.45               # under the SC, a car with at least this much wear...
SC_EAGER_S = 6.0               # ...pits if the cheap stop is within this of its best plan
RAIN_HOLD_LAPS = 2             # with rain forecast close, the strategists put off a dry tyre stop for
                               # up to this many laps (wets may be next), unless the set is past its
                               # life (Nige, Dec 25: rivals threw a stop away just before the rain)
TYRE_STOP_S = (2.0, 2.6)       # stationary time for a clean tyre stop
STUCK_P = 0.15                 # chance a wheel nut sticks...
STUCK_S = (2.5, 6.5)           # ...and the time it costs
MIN_GAP_M = 12.0                # closest a car can follow without being alongside (m, at low speed)
MIN_GAP_S = 0.45               # ...and in time at speed
# ...and never closer than the car as the race view draws it (sim/footprint.py): drawn cars are far
# longer than real ones (53 m at Fulmine), so raced at real size they were drawn on top of each
# other (Nige, Dec 30: make them larger in the model). A car's width is kept the same way: cars
# alongside each other hold SIDE_SEP apart, and nobody drives into a gap that isn't there.
HELD_MAX_S = 12.0
CATCH_V, CATCH_SHARE = 18.0, 0.35  # ...the ground that costs is made up again once there's room (m/s
                               # extra, or this share of its speed)
SIDE_SEP = 0.95                # centre to centre of two cars alongside (half-widths; a car is 0.69-0.75)
SIDE_OK = 0.80                 # this far apart across the road, one can be alongside the other
LEVEL = 0.85                   # nearer than this share of a car's length, and off to one side: alongside
SIDE_SEEN = 0.35               # already this far apart: they're beside each other, not in line
OWED_S = 2.5                   # up to this much time still owed counts as being that much closer (for a move)
PASS_OWED = 1.0                # share of the ground a passed car gives up that it can make up again
GIVE_WAY = 0.5                 # a car dropping back to a car's length slows by no more than this share
LAUNCH_S, START_LENGTH = 6.0, 0.49   # the launch itself is left alone, bunched as the grid is
GIVE_WAY_START = 0.8           # ...or this off the grid, where the slots are closer than a drawn car
TOUCHING_S = 3.0               # cars that have just hit each other aren't kept apart for this long
DIRTY_AIR_S = 1.0              # following closer than this costs corner speed
DIRTY_AIR_LOSS = 0.008         # max corner speed lost in dirty air
# where cars sit across the track (drawn only): the racing line, plus a deviation for passing,
# defending, avoiding or looking for a way by; in track half-widths
LINE_RATE = 1.4                # how fast a car moves across, half-widths per second
PASS_SIDE = 0.95               # attacker pulls this far alongside the defender
PEEK_DEV, PEEK_S = 0.35, 0.25  # a car stuck close behind pulls out to look for a way by
PEEK_HOLD_S = 1.5
PULL_OUT_M = 180.0             # a follower in the tow pulls out this far before the braking point...
TUCK_S = 0.6                   # ...having sat tucked in right behind (closer than this) until then
TUCK_HOLD_S = 0.3              # (re-checked this often while tucked in)
BACK_SLOPE = 0.10              # a follower that has pulled out to look comes back at this slope (m across per m)
BACK_EARLY_M = 40.0            # ...in time to be on the line this far before the road turns
STAGGER_LINE = 0.5             # a follower pulled out to look sits this far off the racing line
HOLD_EXIT_M = 30.0             # a pass's held line lets go this far past the corner's apex
LAT_GAIN, LAT_ACC = 2.5, 0.6   # steering: 1/s towards the target, half-widths/s^2
WEAVE_DEV, WEAVE_HZ = 0.40, 0.5  # tyre-warming weave under SC/VSC: size, frequency
WEAVE_EVERY_S, WEAVE_FOR_S = 14.0, 6.0   # each car weaves for this long in every so often
WEAVE_CURV = 1 / 250           # only where the track is fairly straight
BEND_CURV = 1 / 150            # a bend, where a follower not making a move takes the racing line...
BEND_LEAD_M, BEND_EXIT_M = 40.0, 30.0   # ...from this far before it to this far after it
LANE_HOLD_MAX_S = 25.0         # race time by which everyone has left their grid lane
OFF_SLIDE = 0.35               # sideways metres per metre travelled for a car sliding off
SLIDE_MAX = 0.14               # sideways metres per metre travelled at most (~8 degrees)
PASS_INSIDE, PASS_OUTSIDE = 0.55, 0.50   # where the two cars run through a corner pass
# team orders: a driver stuck right behind a slower team-mate asks to be let by; the one ahead
# (or the pit wall) agrees some of the time, and then lets the team-mate through on the road
TEAM_ASK_S = 25.0             # race seconds stuck right behind before asking
TEAM_ASK_GAP_S = 0.9          # "right behind" = the very next car, this close
TEAM_ASK_EVERY_S = 360.0      # a driver asks again at most this often
TEAM_LET_BY = 0.30            # chance the request is granted...
TEAM_LET_BY_PODIUM = 0.05     # ...when the car ahead is P2/P3 (nobody gives up a podium lightly)
# and never from the lead
TEAM_LET_FOR_S = 45.0         # a granted swap lapses if it hasn't happened by then
# the switchback: a driver stuck right behind, with a straight coming after the next corner,
# stops diving at it: drops back a little, turns in later and gets on the power earlier, and
# carries that better exit down the straight (where the tow adds to it) into the next stop
HANG_AFTER_S = 12.0           # stuck right behind this long before trying it
HANG_RUN_M = 150.0            # only worth it onto a straight at least this long
HANG_GAP_S = 0.55             # drops back a touch (out of the worst of the dirty air) into it
HANG_EPS = 0.008              # turns in this much slower (entry speed)...
EXIT_GAIN = 0.035             # ...for this much more speed off the corner, fading down the straight
DRAG_PAST_V = 2.5             # a run this much quicker (m/s) on the straight pulls out and goes by
DRAG_COVER = 0.95             # x defending: chance the car ahead moves across in time to stop it
HANG_EVERY_S = 60.0           # a driver sets one up at most this often
INSIDE_YIELD = 0.20           # an uncovered attacker this close to winning the duel gets through
LAT_MAX = 0.95                 # furthest across a car drives on purpose (half-widths)
AVOID_DEV = 0.7                # swerve round a car spinning in front
PASS_TIME_S = 2.0              # window for a committed move (cars alongside)
PASS_MAX_S = 12.0              # ...with cars their drawn size: until it's clear ahead, or this long at most
PASS_CLOSE_S = 3.0             # it goes by at a rate that takes about this long, end to end...
PASS_RATE = 0.7                # ...but no quicker than this share of its speed; half is the attacker
                               # gaining, half the other car losing out
PASS_BOOST = 0.025             # attacker gain / defender loss while alongside
ATTEMPT = 0.30                 # chance per braking zone that a driver right behind has a look (x zone factor)
ATTEMPT_MOST = 1.1             # most a venue's own "attempt" (track.json) raises that: Neon Strip's 1.9 was for
                               # cars that could be driven through each other
ATTEMPT_ZONE_MIN = 0.25        # zone factor for attempts = MIN + (1 - MIN) * zone rating

# corner execution: entry speed error eps, as a fraction of the corner's apex speed
EXEC_SIGMA = (0.0140, 0.0100)  # wobble for the least / most consistent+composed driver
EXEC_MARGIN = 1.60             # drivers aim this many sigmas under the limit (less if racy)
EXEC_TOL = 0.020               # over the limit by up to this much (+ braking skill) still makes the corner
EXEC_GAIN = 0.4                # time gained/lost per unit eps, as a fraction of the zone's time
PRESSURE_SIGMA = 0.10          # x (choke - 1): wobble added when under pressure
DIRTY_SIGMA = 0.0             # wobble added in dirty air
TYRE_SIGMA = 0.25              # wobble added by end-of-race tyres
ATTACK_SIGMA, ATTACK_MARGIN = 0.20, 0.9    # attacking: bigger wobble, closer to the limit
DEFEND_SIGMA, DEFEND_MARGIN = 0.10, 0.4
LAPSE = (0.0032, 0.0018)       # chance per corner of a lapse of concentration, least / most composed
LAPSE_EPS = (0.010, 0.070)     # how much a lapse adds to the entry speed error (uniform)
WIDE_X, OFF_X = 0.012, 0.026   # overshoot bands: runs wide / goes off / spins
CRASH_BASE, CRASH_PER_X = 0.25, 8.0       # chance a spin ends in the barrier (x apex speed / 70 m/s)

# braking duel (overtake) score: positive = the move sticks
DUEL_TOW = 0.10                # per m/s of tow advantage, x how much straight there was to use it
DUEL_BRAKE = 0.55              # per 1% of entry speed braked later than the defender
DUEL_CRAFT = 1.0               # per unit of (overtaking - defending) / 100
DUEL_GAP = 0.7                 # penalty at the edge of attack range (scales with the gap)
DUEL_ZONE = 0.6                # bonus x zone rating (big stops leave room to get alongside)
DUEL_BIAS = -0.40
COVER = 0.45                   # defender covering the inside: penalty to the attacker...
DEFEND_LINE = 0.008           # a defender on the defensive line: tighter entry, compromised exit
COVER_COST = 0.012             # ...and the defender's slower exit (speed factor through the zone)
SQUEEZE = 0.05                 # x both drivers' raciness: a covering defender and a committed attacker touch
LUNGE, LUNGE_RANGE = 0.14, 0.25   # racy attackers who are nearly there may send it anyway
CONTACT_S = 0.65               # an attacker who overcooks it closer than this may hit the defender

# damage and pile-ups
DUEL_IMPACT_MAX = 0.75         # hardest hit from a lunge into a braking zone
DAMAGE_P = (0.55, 0.90)        # chance each car in a collision is damaged, gentle / hard impact
WING_SPEED = 0.06              # corner speed lost with a front wing fully gone
BODY_SPEED = (0.14, 0.015)     # corner / straight speed lost with floor+suspension damage at 1.0:
                               # a broken floor loses downforce, so mostly corner speed...
BODY_SLOW_CORNER = 0.55        # ...and in slow corners (mechanical grip) only this share of it
BODY_FAST_V = 60.0             # corners taken at this speed (m/s) or more feel all of it
ATTEMPT_SLOW = 40.0            # x the car ahead's corner-speed deficit: followers have a go more often
DUEL_SLOW = 12.0               # x that deficit: and the move is easier to make stick
DAMAGE_ENTRY = 0.03            # x damage (wing + body, up to 1): entry speed given up to understeer
DAMAGE_DEFEND = 1.5            # x damage: a damaged car can't place itself to cover / defend as well
WING_PIT = 0.25                # front wing damage at which the team calls the car in for a new nose
BODY_RETIRE = 0.80             # floor/suspension damage that ends the race on the spot
BODY_FAIL = 0.20               # x body^2: chance per lap that damage finishes the car later
PIT_LOSS_S = 12.0              # time lost driving through the pit lane at racing pace (track.json pit_lane.loss_s):
                               # sets the lane's length (20 until Dec 29: a three-stop could never pay)
COLD_PLAN_S = 2.0              # what the pit wall reckons the cold out-lap costs...
# ...and getting stuck in traffic after a stop: seconds by circuit, most where passing is hardest,
# measured over 183 races with stops handed out at random (Dec 31). Sleigh: as it was.
TRAFFIC_S = {"airfield": 4.0, "boulevard": 4.5, "grauwald-ring": 4.0, "harbour": 5.5, "hills": 7.0,
             "moon": 9.0, "neon-strip": 4.5, "oval": 3.0, "park": 4.0, "sleigh": 0.0}
TRAFFIC_ELSE_S = 4.5           # a circuit not in the list
PLAN_STOPS = 3                 # most stops a pit wall's sums look at, from the start
NOSE_S = (6.0, 10.0)           # stationary time for a nose change (fresh tyres fitted too)
HAZARD_S = 1.25                 # cars closer than this behind a spin or crash must avoid it
HAZARD_HIT = 0.45              # chance of hitting it from right behind (less with gap and composure)
ATTACK_S = 0.9                 # within this many seconds a follower can attempt a move
SLIP_S = 1.0                   # slipstream range (s)
SLIP_GAIN = 0.050              # max straight-line speed gain in the tow
GAP_BIN_M = 5.0
QUALI_NOISE = 0.0025             # std-dev of the 'qualifying' pace grid

RUNNING, FINISHED, DNF = "RUN", "FIN", "DNF"
TYRE_NAMES = {"soft": "SOFTS", "medium": "MEDIUMS", "hard": "HARDS", "inter": "INTERS", "wet": "WETS"}

# tyre compounds on a DRY track: (speed lost, wear x). Intermediates and wets are soft, grooved
# rubber: slower, and they overheat and wear away fast (a set of wets is gone in ~3 dry laps).
# In the rain they pay: see weather.py for what each compound does on a wet track.
# Three slicks (Nige, Dec 24): soft is quickest and reaches its cliff after ~7 laps, hard is ~2 s
# a lap slower and lasts ~19, medium in between. No mandatory stop and no two-compound rule: a
# whole race on hards runs close to a stop for softs, two stints on softs fall off the cliff twice.
# Dec 29 (Nige): paced to the race length. A set's life is in proportion to the race (the laps
# below are for REF_LAPS), and the pace lost to wear and to a harder compound by (REF_LAPS / laps)
# ** LENGTH_PACE: a short race is not just a 20-lapper cut short (where nobody would stop), and a
# long one is not one played out again and again. 10 laps: none or one stop; 20: mostly one, a
# two-stop at some tracks; 35: one or two. Hards can always go the distance (as at 20 laps).
# Dec 29 (Nige): at 20 laps hards with few or no stops, two stops on mediums and three on softs
# should all be ways to win: softs life 4.5, mediums 8.5 (+2% pace), hards 23 (+4.5%), a shorter
# pit lane, and LENGTH_PACE 0.3 (was 0.8) keeping 10-lap races to none or one stop.
# Dec 31 (Nige): the pit walls stopped too often (a stop costs more in traffic than they reckoned:
# TRAFFIC_S) and, with that put right, one stop won nearly everything. Mediums and hards slowed a
# little (2 -> 2.6%, 4.5 -> 5.5%) so that one, two and three stops are level again on the road,
# instead of a shorter pit lane: Nige likes the crawl.
REF_LAPS, LENGTH_PACE = 20, 0.3
SHORT_LAPS = 10                # races shorter than this wear tyres as a 10-lapper (a sprint's are fine)
COMPOUNDS = {"soft": (0.0, TYRE_LIFE_LAPS / 4.5), "medium": (0.026, TYRE_LIFE_LAPS / 8.5),
             "hard": (0.055, TYRE_LIFE_LAPS / 23.0), "inter": (0.055, 3.0), "wet": (0.085, 5.0)}
# (inters and wets are slower than any slick on a dry track: 0.03 / 0.06 until Dec 29)
CARROT_WEAR = 1.1             # a carrot-stop venue's wear (see wear_map): about one stop in 20 laps
TYRE_GUESS = (0.92, 1.08)      # each pit wall's read of how long each compound lasts, x the truth
TRACK_POS_S = 4.0              # what the pole sitter's strategists reckon a stop costs in track
                               # position (on top of the lane), down to nothing at the back
STYLE_STOP_S = 2.0             # x pit_style: early-stopping teams see a stop as this much cheaper
PLAN_NOISE_S = 2.0             # sd of each pit wall's sums for a plan, on the day
WET_SIGMA = 2.2                # wobble added at the corners on slicks on a soaked track (x SLIDE for
                               # the others): the slides, offs and spins come out of that
WET_SNAP = 0.65                # ...and how much sooner a slide there turns into a spin
RAIN_GUESS = (0.06, 0.22)      # how long each pit wall reckons a shower lasts (share of the race):
SOAK_GUESS = (0.2, 1.5)        # laps each car's pit wall reckons a track takes to get soaked...
DRY_GUESS = (0.2, 2.0)         # ...and to dry again: its own hunch, then what it sees happening
WET_READ = (0.4, 1.4)          # how wet each car's pit wall reckons the track is, x how wet it really is
RAIN_RADAR = 0.5               # ...its own hunch in that range, this much corrected by the radar
WET_REACH_M = 1100.0           # a car sliding on the water carries on this far x its overshoot (x SLIDE)
                               # and takes with it whoever is just ahead
WET_PUSH = 0.20                # on slicks in the wet a driver picks their poison: the raciest gives up
                               # this share less speed than the most careful...
WET_CARE = (0.6, 1.4)          # ...and slides about this much more (x the wobble, careful / racy)
RISK_S = (0.0, 13.0)          # seconds a lap a pit wall adds for sliding about on the wrong tyres, x
                               # slide: gamblers with a racy driver shrug it off (and think they will
                               # lose less than the sums say), cautious ones want wets on


def tyre_loss(wear: float, pace: float = 1.0) -> float:
    """Speed factor lost on a set this worn (1.0 = the end of its life, where the cliff starts);
    pace scales the steady loss for the race length (see LENGTH_PACE)."""
    over = wear - 1.0
    return min(TYRE_DEAD, TYRE_DEG * pace * wear + (TYRE_CLIFF * over * over if over > 0 else 0.0))


def tyre_dread(wear: float, pace: float = 1.0) -> float:
    """tyre_loss as the pit wall plans with it: the cliff feared more than it bites."""
    over = wear - 1.0
    return TYRE_DEG * pace * wear + (TYRE_CLIFF * TYRE_CLIFF_FEAR * over * over if over > 0 else 0.0)


def pit_style(team_id: str) -> float:
    """A team's strategy habit, -1 (patient: runs long, overcut) .. +1 (stops early, undercuts)."""
    return (zlib.crc32(("style:" + team_id).encode()) % 1001) / 500.0 - 1.0


def tyre_rate(e: Entry) -> float:
    """How hard this driver in this car is on a set, x the average (style, smoothness, car)."""
    d, t = e.driver, e.team
    lerp = lambda ab, r: ab[0] + (ab[1] - ab[0]) * max(0.0, min(100.0, r)) / 100.0
    return lerp(TYRE_STYLE, d.aggression) * lerp(TYRE_SMOOTH, d.consistency) * lerp(TYRE_TEAM, t.grip)


def wear_map(track: Track) -> tuple[float, list[float]]:
    """(this circuit's wear per lap x the average circuit's, wear per metre x this lap's mean)."""
    from .physics import corner_class
    w = [WEAR_STRAIGHT if abs(k) < 1.0 / WEAR_BEND_R else WEAR_CORNER[corner_class(1.0 / abs(k))]
         for k in track.curvature]
    total = sum(w) * DS
    mean = total / (len(w) * DS)
    return total / WEAR_AVG_LAP, [x / mean for x in w]


def hashed(key: str, lo: float, hi: float) -> float:
    """A value in lo..hi fixed by key (no draws from the race's random streams)."""
    return lo + (hi - lo) * (zlib.crc32(key.encode()) % 1000) / 999.0


def pit_margin(team_id: str) -> float:
    """Seconds a team's strategists want to see gained before they give up track position for
    tyres: each team its own (bold to cautious), the same every race."""
    u = (zlib.crc32(team_id.encode()) % 1000) / 999.0
    return TYRE_MARGIN_S[0] + (TYRE_MARGIN_S[1] - TYRE_MARGIN_S[0]) * u


@dataclass
class Event:
    t: float
    kind: str
    text: str
    cars: tuple = ()


PLAIN = frozenset((float, int, bool, str, type(None)))


def _copy_rng(rng: random.Random) -> random.Random:
    new = random.Random.__new__(random.Random)
    new.setstate(rng.getstate())
    return new


@dataclass
class CarState:
    entry: Entry
    profile: list[float]
    grid_pos: int
    s: float                       # total distance from the start/finish line (negative on the grid)
    v: float = 0.0
    status: str = RUNNING
    laps: int = 0                  # completed laps
    lap_start: float = 0.0
    last_lap: float | None = None
    best_lap: float | None = None
    sector: int = 0
    sector_start: float = 0.0
    cur_sectors: list = field(default_factory=lambda: [None, None, None])
    last_sectors: list = field(default_factory=lambda: [None, None, None])
    best_sectors: list = field(default_factory=lambda: [None, None, None])
    pace: float = 1.0              # this lap's consistency factor
    dirty: float = 0.0             # dirty-air loss applied next tick
    slid_at: float = -math.inf     # last time it slid into someone on a wet track
    error_until: float = 0.0
    error_factor: float = 0.55     # speed factor while recovering from a mistake
    off: bool = False              # off line (went off / spun): others drive past
    fail_at: float | None = None   # lap distance of a pending mechanical failure this lap
    manoeuvre: tuple | None = None  # (defender number, time the move must be done by)
    slip: float = 0.0
    pass_extra: float = 0.0
    pass_side: float = 1.0      # which side of the other car it's going by (+1 right)
    gift_m: float = 0.0         # metres gained this lap from committed-move closing speed
    zone: int = -1                 # braking zone the car is in (-1 = none)
    exec_zone: int = -1            # zone of the last corner execution, and its entry-speed error
    eps: float = 0.0
    zone_boost: float = 0.0        # speed factor change through the current zone
    ahead: tuple | None = None     # (car ahead, gap s, its speed) when within attack range
    behind_t: float = math.inf     # gap (s) to the car right behind
    rng: random.Random | None = field(default=None, repr=False)
    wing: float = 0.0              # front wing damage 0..1 (repairable in the pits)
    body: float = 0.0              # floor / suspension damage 0..1 (not repairable)
    pit_due: bool = False
    held: tuple | None = None      # (number of the car right ahead, race t since) for team orders
    asked_at: float = -math.inf    # last time this driver asked to be let past a team-mate
    let_by: tuple | None = None    # (team-mate number, until): told to let them through
    off_to: float = 0.0            # where across the track a car that went off slides to
    form: float = 1.0              # the driver's day (qualifying): a touch quicker or slower
    hang_at: float = -math.inf     # when it last set up a switchback
    hang_to: float = -math.inf     # dropping back until this distance (the apex) for a switchback
    exit_run: tuple | None = None  # (apex s, end s, gain): better exit carried down the straight
    pit_until: float | None = None  # in the pits until this time
    pits: int = 0
    pit_for: str = ""              # why it is coming in / in: "nose" or "tyres"
    pit_stop: tuple | None = None  # (stationary from, to, clean-stop length) during a stop
    pit_in: tuple = (0.0, 0.0)     # (distance, race t) it entered the pit lane
    stuck_said: bool = False
    tyre: float = 0.0              # wear on the current set (1.0 = its life)
    tyre_laps: int = 0             # laps on the current set
    warm: float = 1.0              # tyre temperature: 0 = cold off the pit stop, 1 = up to temperature
    tyre_rate: float = 1.0         # this driver's own wear rate (x the average)
    # the Team Principal's pit wall (web page per team); none of it is touched unless they use it
    compound: str = "medium"       # tyres on the car (the pit wall picks before the start)
    next_compound: str = "medium"  # tyres to fit at the next stop
    guess: dict = field(default_factory=dict)       # compound -> the pit wall's read of its wear (x)
    plan_lap: int | None = None    # come in at the end of this lap (None = the team's strategists decide)
    stop_laps: list = field(default_factory=list)   # (lap, compound fitted) of each stop made
    tyre_call: bool = False        # next_compound was picked by them (the strategists leave it alone)
    pit_now: bool = False          # this stop was the Team Principal's Pit now (radio: BOX! BOX! BOX!)
    managed: bool = False          # the Team Principal runs its stops (plan_lap None = no stop planned)
    rain_hold: int | None = None   # lap its pit wall started holding a dry stop for the rain forecast

    @property
    def in_pit(self) -> bool:
        return self.pit_until is not None

    @property
    def team_decides(self) -> bool:
        """Are the team's strategists calling this car's stops? Not once its Team Principal has set
        a lap or called it in, until they tick Team decides again: then everything is theirs, rain,
        the Safety Car, worn tyres and a broken wing included (Nige)."""
        return self.plan_lap is None and not self.managed
    finish_time: float | None = None
    dnf_reason: str = ""
    lateral: float = 0.0           # for the renderer: -1..1 across the track
    dev_target: float = 0.0        # wanted offset from the racing line, until dev_until
    dev_until: float = -1.0
    dev_abs: bool = False          # dev_target is a fixed lateral, not an offset from the line
    hold_line: bool = False        # ...or at least that far towards its side, else the racing line
    hold_to: float = math.inf      # lap distance (absolute) where a held passing line lets go
    held_s: float = 0.0            # time given up keeping a drawn car's length back, still to make up
    trailing: bool = False         # the offset is only following (tucked in / pulled out), no move on
    lane: float | None = None      # grid lane held off the start until there's room to merge
    dev_rate: float = 0.0          # how fast it is moving across (half-widths/s), for drawing
    started: bool = False
    number: int = field(init=False, default=0)    # the entry's car number (looked up all the time)

    def __post_init__(self):
        self.number = self.entry.number

    def __deepcopy__(self, memo):
        """For Race.snapshot: the plain values as they are, only the rest properly copied (many
        times quicker than the general way, and a copy is taken every few seconds of a race)."""
        new = object.__new__(CarState)
        memo[id(self)] = new
        d = dict(self.__dict__)
        for k, v in d.items():
            if type(v) not in PLAIN:
                d[k] = _copy_rng(v) if type(v) is random.Random else copy.deepcopy(v, memo)
        new.__dict__.update(d)
        return new

    @property
    def code(self) -> str:
        return self.entry.driver.code


def _profile(track, phys, mass, corner_skill, brake_skill) -> list[float]:
    """speed_profile, cached per track and car/driver (seconds each on the Pi)."""
    return cached("profile", (track.id, track.digest, phys, mass, tuple(corner_skill), brake_skill),
                  lambda: speed_profile(track, phys, mass, corner_skill, brake_skill),
                  ("grandpi.sim.physics", "grandpi.sim.track"))


class Race:
    def __init__(self, track: Track, entries: list[Entry], laps: int | None = None, seed: int | None = None,
                 grid: list[int] | str = "pace", hz: int = 50, push: float = 0.0,
                 weather: Weather | bool = True):
        self.track = track
        self.laps = laps or track.default_laps
        if seed is None:
            seed = new_seed()       # a different race every time, unless a seed is given
        self.seed = seed
        self.rng = random.Random(seed)
        self.dt = 1.0 / hz
        self.push = push         # qualifying: drivers aim this much closer to the limit, nervier
        self.t = 0.0
        self.events: list[Event] = []
        self.chequered = False
        self.finished = False
        self.fastest: tuple[float, int, int] | None = None   # (time, car number, lap)
        self.best_sector_overall = [None, None, None]
        L = track.length
        self._n = track.n
        by_num = {e.number: e for e in entries}
        mass = 800.0 + FUEL_START_KG / 2   # profiles at mid-race fuel; fuel effect applied as a factor
        profiles = {e.number: _profile(track, e.team.physics(), mass, e.driver.corner_skill,
                                       e.driver.brake_skill) for e in entries}
        self.quali: dict[int, float | None] | None = None   # flying lap per car, if qualified
        self.grid_mode = grid if isinstance(grid, str) else "custom"
        if grid == "quali":
            from .quali import qualify
            order, self.quali = qualify(track, entries, seed)
        elif grid == "random":
            order = self._random_grid(entries)
        elif grid == "pace":
            order = self._pace_grid(entries, profiles)
        else:
            order = list(grid)
        self.grid_order = order
        self.lap_cross: list[list[int]] = []   # lap chart: car numbers in the order they completed each lap
        g = track.grid
        self.cars: list[CarState] = []
        self.track_wear, self._wear_shape = wear_map(track)
        self._life_x = REF_LAPS / max(SHORT_LAPS, self.laps)      # slicks wear in proportion to the race...
        self._pace_x = self._life_x ** LENGTH_PACE                 # ...and lose pace by this much more
        # each compound's pace given away and wear rate on a dry track (see _off, _wx)
        self._off_by = {k: COMPOUNDS[k][0] * (self._pace_x if k in SLICKS else 1.0) for k in COMPOUNDS}
        self._wx_by = {k: COMPOUNDS[k][1] * (self._life_x if k in SLICKS else 1.0) for k in COMPOUNDS}
        if track.carrots:            # feed stops: reindeer tire as tyres do at a hard-wearing circuit,
            self.track_wear = max(self.track_wear, CARROT_WEAR)     # so about one stop is the norm
        for pos, num in enumerate(order):
            e = by_num[num]
            prof = profiles[num]
            s0 = -(g.get("first_slot_m", 6.0) + pos * g.get("spacing_m", 8.0))
            c = CarState(e, prof, pos + 1, s0)
            c.rng = random.Random(seed * 1_000_003 + e.number * 7919)
            c.lateral = c.lane = -0.5 if pos % 2 == 0 else 0.5
            c.tyre_rate = tyre_rate(e) * self.track_wear
            c.guess = {k: hashed(f"guess:{e.team.id}:{k}:{seed}", *TYRE_GUESS) for k in SLICKS}
            self.cars.append(c)
        self._pos: dict[int, int] = {}
        self._pit_log: dict[int, tuple] = {}     # number -> (race t, position) of its last stop
        self._samples: list[list[int]] = []
        self._next_sample = 1.0
        self._reported: set[tuple[int, int]] = set()
        self._first_arrival: list[float] = [math.inf] * int((self.laps + 1) * L / GAP_BIN_M + 10)
        self._by_num = {c.number: c for c in self.cars}
        ref = reference_profile(list(profiles.values()))
        from .physics import lap_time
        self._v_lap = L / lap_time(ref)                      # average racing speed round the lap
        self._raw = {e.number: lap_time(ref) / lap_time(profiles[e.number]) for e in entries}
        loss = (track.pit_lane or {}).get("loss_s", PIT_LOSS_S)
        self._lane_m = min(0.4 * L, loss / (1.0 / PIT_V - 1.0 / self._v_lap))   # pit lane, entry to exit
        # one shower at most, at venues where it rains (True = roll for it, False = dry)
        self.weather = Weather.roll(track.rain, f"{track.id}:{seed}", self.laps, L / self._v_lap) if weather is True else weather or None
        # how much of the slow-corner loss a whole lap here feels (for the pit walls' sums)
        self._wet_share = sum(speed_share(v) / max(v, 1.0) for v in ref) / sum(1.0 / max(v, 1.0) for v in ref)
        # the compounds the pit walls choose from: one hidden one at a carrot-stop venue
        self.slicks = SLICKS              # (at a carrot venue these are the feeds: sugar lumps, carrots, oats)
        self.forecast = Forecast(track.rain if weather is True else 0.0, self.weather, f"{track.id}:{seed}",
                                 self.laps, L / self._v_lap)
        self.wet = 0.0                                       # how wet the track is now, 0..1
        self._sky = "dry"
        self.zones, self._zmap = find_zones(ref)
        for z in self.zones:                     # name braking zones after the turn they lead into
            z.name = track.corner_at(z.apex_i) or z.name
        self._line = racing_line(track)
        ppm = (track.render or {}).get("px_per_m")
        self._overlap_m = 12.5 / ppm if ppm else 0.0    # a car's length on the map, in metres
        self.foot = Footprint(track, self._line) if ppm else None    # the room a drawn car takes up
        self._waiting: dict[int, float] = {}
        self._beside: dict[int, list] = {}      # car -> [(car alongside, which side of it to keep)]
        self._touched: dict[frozenset, float] = {}   # pairs that have hit each other -> until
        self._hw_m = half_width_m(track)
        n = track.n
        self._zone_time = [sum(1.0 / max(ref[i % n], 1.0) for i in range(z.brake_i, z.brake_i + (z.apex_i - z.brake_i) % n + 1))
                           for z in self.zones]
        self.zone_stats = [[0, 0] for _ in self.zones]
        self._attempt = ATTEMPT * min(ATTEMPT_MOST, track.racing.get("attempt", 1.0))
        # a venue whose machines are frailer than a car (sleighs: wooden runners, harnesses, tired
        # reindeer) scales how readily an off ends the race and how badly a knock damages them,
        # and how often something gives out. Crashes still only come from the racing itself.
        self._frail = track.racing.get("frail", 1.0)
        self._wear_out = track.racing.get("breakdowns", 1.0)
        self._brake_pts = sorted(z.brake_i * DS for z in self.zones)   # for followers' pull-out
        n = len(track.curvature)
        sharp = [abs(k) > BEND_CURV for k in track.curvature]
        lead, tail = int(BEND_LEAD_M / DS), int(BEND_EXIT_M / DS)
        self._bend = [False] * n               # in or just before/after a bend
        for i, b in enumerate(sharp):
            if b:
                for j in range(i - lead, i + tail + 1):
                    self._bend[j % n] = True
        # how far off the line a follower may be here and still be back on it by the next turn
        away, self._back_by = n if not any(sharp) else 0, [0.0] * n
        for i in range(2 * n - 1, -1, -1):
            away = 0 if sharp[i % n] else away + 1
            self._back_by[i % n] = max(0.0, away * DS - BACK_EARLY_M) * BACK_SLOPE / self._hw_m
        for z in self.zones:                   # ...and from each braking point on: a follower that
            j = z.brake_i                      # isn't having a go blends back while it brakes
            while j % n != z.apex_i % n:
                self._bend[j % n] = True
                j += 1   # per zone: [attempts, successful moves]
        # The step below runs 50 times a second for 22 cars, on a Pi Zero, so what it looks up for
        # every car every time is laid out flat here: one value per metre of the lap (DS is 1 m),
        # with the first repeated at the end so that a position rounded up to the full lap is safe.
        assert DS == 1.0
        self._line2 = self._line + self._line[:2]
        self._turning = [abs(k) > 0.004 for k in track.curvature] + [abs(track.curvature[0]) > 0.004]
        self._bend.append(self._bend[0])
        self._len2 = [*self.foot.length_m, self.foot.length_m[0]] if self.foot else [0.0] * (n + 1)
        self._accel = {e.number: self._accel_terms(e.team.physics()) for e in entries}
        self._drawn_line = [*self.foot._ln, self.foot._ln[0]] if self.foot else []     # the line, where a car here is drawn
        self._shared = [self._drawn_line, self._back_by, self._line2, self._turning, self._bend, self._len2, self._accel, self._off_by,
                        self._wx_by, self._wear_shape, self._brake_pts, self._raw, self.grid_order]
        self._move_zone: dict[tuple[int, int], int] = {}
        self.exec_stats: dict[str, int] = {}
        self.control = RaceControl(self)
        for c in self.cars:
            self._new_lap_rolls(c)
            c.compound = c.next_compound = self._start_tyres(c)
        self.emit("start", f"LIGHTS OUT AT {track.name.upper()}!")

    # ------------------------------------------------------------------ helpers
    def _accel_terms(self, phys) -> tuple:
        """CarPhysics.accel at racing weight on this track in the dry, worked out as far as it goes
        without the speed: (downforce, traction, drag, power) terms for step()."""
        rho = RHO * self.track.air
        return 0.5 * rho * phys.cla, TRACTION * phys.mu * self.track.grip, 0.5 * rho * phys.cda, phys.power

    def _pace_grid(self, entries: list[Entry], profiles: dict) -> list[int]:
        """Stand-in for qualifying: ideal lap time with a little noise for the driver's day."""
        from .physics import lap_time
        times = {}
        for e in entries:
            noise = self.rng.gauss(0.0, QUALI_NOISE + e.driver.lap_sigma)
            times[e.number] = lap_time(profiles[e.number]) * (1 + noise)
        return sorted(times, key=times.get)

    def _random_grid(self, entries: list[Entry]) -> list[int]:
        nums = [e.number for e in entries]
        self.rng.shuffle(nums)
        return nums

    def set_strategy(self, number: int, tyre: str | None = None, plan_lap: int | None | str = "keep",
                     pit_now: bool | None = None) -> None:
        """The Team Principal's calls from the web: next tyres (fitted now if still on the grid), the
        lap to stop on (None hands it back to the strategists) and Pit now (in at the end of this lap:
        before any plan). Damage stops stay the team's own call."""
        c = self._by_num.get(number)
        if c is None or c.status != RUNNING:
            return
        if tyre == "slick":
            tyre = "medium"                # (pit wall pages from before the dry compounds)
        if tyre in COMPOUNDS:
            c.next_compound = tyre
            if not c.started:
                c.compound = tyre
            else:
                c.tyre_call = True         # stands until the stop, or until the weather turns
        if plan_lap != "keep":
            # the race's last lap (the slider's far end) = no stop: run to the flag (Nige)
            c.plan_lap = None if plan_lap is None or int(plan_lap) >= self.laps else max(1, int(plan_lap))
            c.managed = plan_lap is not None
        if pit_now is True and not c.pit_due and not c.in_pit:
            c.pit_due, c.pit_for, c.pit_now = True, "tyres", True
            self.emit("box", f"{c.entry.team.short.upper()} PIT WALL: {c.code} BOX, BOX THIS LAP", (c.number,))
        elif pit_now is False and c.pit_due and c.pit_for == "tyres":
            c.pit_due = c.pit_now = False

    def take_grid_calls(self, held: "Race") -> None:
        """A held grid rebuilt (the season boosts changed before round 1): the Team Principals'
        tyres and plans set on the grid carry over to the new race."""
        for c in self.cars:
            h = held._by_num.get(c.number)
            if h is None:
                continue
            c.compound, c.next_compound, c.tyre_call = h.compound, h.next_compound, h.tyre_call
            c.plan_lap, c.managed = h.plan_lap, h.managed

    def keep_calls(self, now: "Race") -> None:
        """After a rewind (self = the earlier copy): the Team Principals' calls made since still
        stand (next tyres, planned stop, who runs the car); a stop that has already happened in
        the rewound time is not replayed as a plan."""
        for c in self.cars:
            n = now._by_num.get(c.number)
            if n is None or c.status != RUNNING:
                continue
            c.next_compound, c.tyre_call, c.managed = n.next_compound, n.tyre_call, n.managed
            if n.plan_lap is None or n.plan_lap > c.laps:
                c.plan_lap = n.plan_lap

    def emit(self, kind: str, text: str, cars: tuple = ()) -> None:
        self.events.append(Event(round(self.t, 3), kind, self.track.venue_text(text), cars))

    def car(self, number: int) -> CarState:
        return self._by_num[number]

    def _new_lap_rolls(self, c: CarState) -> None:
        d, L, rng = c.entry.driver, self.track.length, c.rng
        c.pace = 1.0 + rng.gauss(0.0, d.lap_sigma)
        fail = c.entry.team.failure_per_lap * self._wear_out + BODY_FAIL * c.body * c.body
        c.fail_at = rng.uniform(0, L) if rng.random() < fail else None

    def _target(self, c: CarState, lap_s: float) -> float:
        i = int(lap_s) % self._n
        base, ctl = c.profile[i], self.control
        v = base * c.pace * c.form
        fuel = max(0.0, FUEL_START_KG * (1 - c.laps / self.laps))
        v *= 1.0 - FUEL_PACE_PER_KG * (fuel - FUEL_START_KG / 2)
        green = ctl.mode == GREEN
        if self.weather and not green:
            v *= 1.0 - self._loss(c.tyre)       # Safety Car pace is the same wet or dry: well inside what
                                               # wets can do, and slicks are nursed along with the queue
        elif self.wet:
            v *= 1.0 - self._loss(c.tyre) - self._wet_loss(c) * speed_share(base)
        else:
            v *= 1.0 - self._loss(c.tyre) - self._off_by[c.compound]
        if self._turning[i]:
            floor = BODY_SPEED[0] * c.body
            if floor:
                floor *= BODY_SLOW_CORNER + (1 - BODY_SLOW_CORNER) * min(1.0, base / BODY_FAST_V)
            cold = COLD_GRIP * (1.0 - c.warm) ** 2 if c.warm < 1.0 else 0.0   # cold tyres: less grip in the turns
            v *= 1.0 - c.dirty - WING_SPEED * c.wing - floor - cold
        elif c.body:
            v *= 1.0 - BODY_SPEED[1] * c.body
        if c.zone_boost and self._zmap[i] == c.exec_zone:
            v *= 1.0 + c.zone_boost
        er = c.exit_run
        if er:
            if c.s >= er[1]:
                c.exit_run = None
            elif c.s >= er[0]:
                v *= 1.0 + er[2] * (1.0 - (c.s - er[0]) / (er[1] - er[0]))
        if self.t < c.error_until:
            v *= c.error_factor
        if green and self.t >= ctl.yellow_until[ctl._smap[i]]:
            return v                            # (what speed_factor says nearly all the time: 1)
        return v * ctl.speed_factor(c, i)

    def _grip_loss(self, compound: str) -> float:
        return grip_loss(compound, self.wet, COMPOUNDS[compound][0])

    def _wet_loss(self, c: CarState) -> float:
        """Speed given up on this wet a track: the grip, and how far the driver dares lean on it."""
        push = WET_PUSH * SLIDE[c.compound] * self.wet * (0.5 - c.entry.driver.raciness)
        return self._grip_loss(c.compound) * (1.0 + push)

    def _attempts(self, c: CarState, a: CarState, gap_t: float, rating: float = 1.0) -> bool:
        """Does the follower have a go? Racy drivers try more, especially late on or for the win."""
        d = c.entry.driver
        closeness = 1.0 - gap_t / ATTACK_S
        willing = 0.5 + d.raciness
        pos = self._pos.get(c.number, 22)
        late = c.laps >= 0.75 * self.laps
        if late or pos <= 3:
            willing *= 1.0 + d.raciness          # racers go for it
            if pos <= 10 and d.raciness < 0.6:
                willing *= 0.7                   # points collectors bank the result
        zone = ATTEMPT_ZONE_MIN + (1 - ATTEMPT_ZONE_MIN) * rating   # nobody fancies a move into a kink
        willing *= 1.0 + ATTEMPT_SLOW * self._slower(a, c)        # a wounded car ahead invites a move
        return c.rng.random() < self._attempt * closeness * willing * zone

    def _corner_factor(self, c: CarState) -> float:
        # a typical corner: between the slow- and fast-corner effect of floor damage, and the
        # grip the tyres have left (a car on fresh tyres, or softer ones, can follow through the
        # turns and attack)
        return (1.0 - WING_SPEED * c.wing - BODY_SPEED[0] * c.body * (1 + BODY_SLOW_CORNER) / 2
                - TYRE_GRIP_GAP * (self._loss(c.tyre) + (0.0 if self.wet else self._off(c.compound)))
                - (self._grip_loss(c.compound) if self.wet else 0.0))

    def _slower(self, a: CarState, c: CarState) -> float:
        """How much slower through the corners a is than c because of damage or worn tyres (0 = no worse)."""
        pace = PACE_GAP * max(0.0, self._raw[c.number] * c.pace * c.form - self._raw[a.number] * a.pace * a.form)
        return max(0.0, self._corner_factor(c) - self._corner_factor(a)) + pace

    def _under_pressure(self, c: CarState) -> bool:
        """Someone within a second behind, or fighting for the podium in the closing laps."""
        if c.behind_t < 1.0:
            return True
        pos = self._pos.get(c.number, 22)
        return pos <= 3 and c.laps >= self.laps - 10

    def _sigma(self, c: CarState, mode: str) -> tuple[float, float]:
        """(mean, std-dev) of the driver's entry-speed error at the next corner."""
        d = c.entry.driver
        skill = (d.consistency + d.composure) / 200.0
        sig = EXEC_SIGMA[0] + (EXEC_SIGMA[1] - EXEC_SIGMA[0]) * skill
        k = 1.0
        if c.laps > 0 and self._under_pressure(c):
            k += PRESSURE_SIGMA * (d.choke - 1.0)
        if c.dirty > 0:
            k += DIRTY_SIGMA
        k += TYRE_SIGMA * min(1.5, c.tyre) + COLD_SIGMA * (1.0 - c.warm)
        if self.wet:
            k += WET_SIGMA * SLIDE[c.compound] * self.wet * (WET_CARE[0] + (WET_CARE[1] - WET_CARE[0]) * d.raciness)      # sliding about on the water
        margin = EXEC_MARGIN * (1.2 - 0.4 * d.raciness) * (1.0 - self.push)
        if self.push:
            k += PRESSURE_SIGMA * (d.choke - 1.0)          # one lap, everything on it
        if mode == "attack":
            k += ATTACK_SIGMA
            margin -= ATTACK_MARGIN * (0.6 + 0.4 * d.raciness)
        elif mode == "defend":
            k += DEFEND_SIGMA
            margin -= DEFEND_MARGIN
        # margins are set against a typical driver's wobble, so a scrappy driver isn't also slower on
        # average (raw pace comes from the ratings); they just make more mistakes
        sig_mid = (EXEC_SIGMA[0] + EXEC_SIGMA[1]) / 2
        return -margin * sig_mid, sig * k

    def _execute(self, c: CarState, zi: int, mode: str = "normal", slower: float = 0.0) -> float:
        """Commit to an entry speed for braking zone zi and live with the result.
        Returns the overshoot beyond what the car can make (0 = made the corner)."""
        z, d = self.zones[zi], c.entry.driver
        mu, sig = self._sigma(c, mode)
        eps = c.rng.gauss(mu, sig) - slower
        lapse = LAPSE[0] + (LAPSE[1] - LAPSE[0]) * d.composure / 100.0
        if c.laps > 0 and self._under_pressure(c):
            lapse *= d.choke
        if c.rng.random() < lapse:
            eps += c.rng.uniform(*LAPSE_EPS)
        eps -= DAMAGE_ENTRY * min(1.0, c.wing + c.body)    # a damaged car can't brake as late
        c.exec_zone, c.eps = zi, eps
        tol = EXEC_TOL + 0.008 * d.braking / 100.0
        x = eps - tol
        self.exec_stats[mode] = self.exec_stats.get(mode, 0) + 1
        if x <= 0.0:
            tz = self._zone_time[zi]
            dt_gain = -eps * tz * EXEC_GAIN               # hotter entry = less time in the zone
            c.zone_boost = max(-0.2, min(0.1, tz / max(tz + dt_gain, 0.1 * tz) - 1.0))
            if mode == "defend":
                c.zone_boost -= DEFEND_LINE          # fighting costs time: a battle is slower
            return 0.0
        c.zone_boost = 0.0
        rng = c.rng
        if self.wet and self._slide_into(c, z, x):
            return x
        # on standing water there's no grip to gather a slide up with: it lets go much sooner
        hold = 1.0 - WET_SNAP * SLIDE[c.compound] * self.wet
        if x < WIDE_X * hold:
            c.error_until, c.error_factor, c.off = self.t + rng.uniform(0.6, 1.2), 0.80, False
            self.emit("error", f"{c.code} RUNS WIDE AT {z.name}", (c.number,))
        elif x < OFF_X * hold:
            c.error_until, c.error_factor, c.off = self.t + rng.uniform(1.5, 3.0), 0.50, True
            rng.random()                                    # (keeps the dice stream as it was)
            c.off_to = -1.3 * self._inside(zi)              # slides off on the outside of the turn
            self.emit("error", f"{c.code} GOES OFF AT {z.name}", (c.number,))
            self.control.incident(c, "off")
        else:
            crash = min(0.9, (CRASH_BASE + CRASH_PER_X * (x - OFF_X * hold)) * z.v_apex * (1.0 - (self._grip_loss(c.compound) if self.wet else 0.0)) / 70.0 * self._frail)
            if rng.random() < crash:
                self._retire(c, f"crashed at {z.name}")
                self.control.incident(c, "crash")
                self._hazard(c, z.name)
                return x
            c.error_until, c.error_factor, c.off = self.t + rng.uniform(4.0, 7.0), 0.12, True
            c.off_to = 1.4 if rng.random() < 0.5 else -1.4
            self.emit("spin", f"SPIN! {c.code} AT {z.name}", (c.number,))
            self.control.incident(c, "spin")
            self._hazard(c, z.name)
        return x

    def _slide_into(self, c: CarState, z, x: float) -> bool:
        """c has overcooked it on a wet track: the slide carries it on, the further the hotter it
        went in and the less its tyres bite. Anyone close enough ahead gets collected."""
        slip = SLIDE[c.compound] * self.wet
        reach = (x + 0.5 * WIDE_X) * WET_REACH_M * slip * c.rng.uniform(0.5, 1.5)
        L = self.track.length
        near = [((o.s - c.s) % L, o.number) for o in self.cars
                if o is not c and o.status == RUNNING and not o.in_pit and o.started]
        dist, num = min(near, default=(math.inf, 0))
        if dist >= reach:
            return False
        c.slid_at = self.t
        self._collide(c, self.car(num), z.name, impact=min(0.6, 0.15 + 0.35 * (reach - dist) / 25.0))
        return True

    def _corner(self, c: CarState, zi: int, lap_s: float) -> None:
        """c arrives at braking zone zi: attack the car ahead, defend, or just drive the corner."""
        if self.control.neutralised:
            c.exec_zone, c.eps, c.zone_boost = zi, 0.0, 0.0   # VSC / SC pace: nobody's on the limit
            return
        if c.manoeuvre and self.t < c.manoeuvre[1]:
            self._execute(c, zi, "attack")
            return
        ah = c.ahead
        if ah and ah[0].status == RUNNING and not (ah[0].manoeuvre and self.t < ah[0].manoeuvre[1]):
            a, gap_t, va = ah
            if self.control.can_overtake(c, a) and self._attempts(c, a, gap_t, self.zones[zi].rating):
                adv = self._target(c, lap_s) * (1 + SLIP_GAIN * self.track.air * max(0.0, 1 - gap_t / SLIP_S)) - va
                self._duel(c, a, zi, gap_t, adv)
                return
            if self._switchback(c, a, zi, lap_s):
                return
        self._execute(c, zi, "defend" if c.behind_t < ATTACK_S else "normal")

    def _switchback(self, c: CarState, a: CarState, zi: int, lap_s: float) -> bool:
        """Stuck behind a and not having a go here: if a decent straight follows this corner,
        drop back, turn in a touch slower and get the better exit instead."""
        if not (c.held and c.held[0] == a.number and self.t - c.held[1] >= HANG_AFTER_S):
            return False
        if not self.control.can_overtake(c, a):
            return False
        z, nz = self.zones[zi], self.zones[(zi + 1) % len(self.zones)]
        if nz.run_m < HANG_RUN_M or self.t - c.hang_at < HANG_EVERY_S:
            return False
        c.hang_at = self.t
        L = self.track.length
        apex = c.s + ((z.apex_i * DS - lap_s) % L)
        end = apex + ((nz.brake_i - z.apex_i) % self.track.n) * DS
        self._execute(c, zi, "hang", slower=HANG_EPS)
        if c.status != RUNNING:
            return True
        c.hang_to = apex
        c.exit_run = (apex, end, EXIT_GAIN)
        return True

    def _duel(self, c: CarState, a: CarState, zi: int, gap_t: float, adv: float) -> None:
        """c attacks a into braking zone zi."""
        z, dc, da = self.zones[zi], c.entry.driver, a.entry.driver
        self.zone_stats[zi][0] += 1
        if a.exec_zone != zi or a.zone != zi:   # defender hasn't committed to this corner yet: it does now
            self._execute(a, zi, "defend")
            if a.status != RUNNING:
                return
        x = self._execute(c, zi, "attack")
        if c.status != RUNNING:
            return
        if x > 0.0:
            if c.slid_at < self.t and gap_t < CONTACT_S and c.rng.random() < 0.25 + 0.5 * dc.raciness:
                # (capped: with straight-line speed counting, closing speeds got bigger, not the crashes)
                self._collide(c, a, z.name, impact=min(DUEL_IMPACT_MAX, 0.3 + max(0.0, adv) / 15.0))
            return
        if a.off and self.t < a.error_until:
            return                        # defender made a mistake: c simply drives past
        cover = 0.0
        hurt = max(0.0, 1.0 - DAMAGE_DEFEND * min(1.0, a.wing + a.body))   # damage blunts defending
        if a.rng.random() < da.defence * hurt * (0.4 + 0.4 * da.raciness):
            cover = COVER                 # defender covers the inside: harder to pass, slower exit
            a.zone_boost -= COVER_COST
            self._hold(a, self._inside(zi) * PASS_OUTSIDE, self.t + 1.5)
        tow = DUEL_TOW * max(0.0, adv) * min(1.0, 0.2 + z.run_m / 600.0)
        brake = DUEL_BRAKE * (c.eps - a.eps) * 100.0
        craft = DUEL_CRAFT * (dc.attack - da.defence * hurt)
        slow = DUEL_SLOW * self._slower(a, c)      # a damaged car can't hold its line through the turn
        score = DUEL_BIAS + tow + brake + craft + slow + DUEL_ZONE * z.rating - DUEL_GAP * gap_t / ATTACK_S - cover
        # not covered: the attacker gets its nose down the inside, and if it's nearly there the
        # car on the outside has to leave room rather than turn in on it
        if score > 0.0 or (not cover and score > -INSIDE_YIELD):
            if cover and c.rng.random() < SQUEEZE * (dc.raciness + da.raciness):
                # the defender shut the door on a car that was already committed down the inside
                self._collide(c, a, z.name, impact=0.25 + 0.3 * c.rng.random())
                return
            self.zone_stats[zi][1] += 1
            self._move_zone[(c.number, a.number)] = zi
            self._begin_pass(c, a, zi=zi, outside=bool(cover))
        elif score > -LUNGE_RANGE and c.rng.random() < dc.raciness * LUNGE:
            # a racer sends it anyway: it's on the defender to leave room, and not everyone does
            if a.rng.random() < 0.5 + 0.4 * da.raciness:
                self._collide(c, a, z.name, impact=0.3 + 0.4 * c.rng.random())

    def _team_orders(self, running: list) -> None:
        """A driver held up right behind a team-mate for a while, who is genuinely quicker (better
        driver, car no more damaged), asks to be let through; TEAM_LET_BY of the time the team-mate
        is told to, and does so on the road (no defending, it lifts once they're close)."""
        neutral = self.control.neutralised
        for c in running:
            if c.let_by and self.t >= c.let_by[1]:
                c.let_by = None
            ah = c.ahead
            if neutral or not ah or ah[1] >= TEAM_ASK_GAP_S or ah[0].status != RUNNING:
                c.held = None
                continue
            a = ah[0]
            if not c.held or c.held[0] != a.number:
                c.held = (a.number, self.t)
                continue
            if (self.t - c.held[1] < TEAM_ASK_S or self.t - c.asked_at < TEAM_ASK_EVERY_S
                    or self.t < 90.0 or a.let_by):
                continue
            mate = c.entry.team is a.entry.team or c.entry.team.name == a.entry.team.name
            if not mate or c.entry.driver.pace <= a.entry.driver.pace \
                    or c.wing + c.body > a.wing + a.body + 0.05:
                continue
            c.asked_at = self.t
            self.emit("teamask", f"{c.code} ASKS TO BE LET PAST {a.code}", (c.number, a.number))
            pos = self.order().index(a) + 1
            chance = 0.0 if pos == 1 else TEAM_LET_BY_PODIUM if pos <= 3 else TEAM_LET_BY
            if chance > 0.0 and a.rng.random() < chance:
                a.let_by = (c.number, self.t + TEAM_LET_FOR_S)
                self.emit("teamorder", f"TEAM ORDERS: {c.code} ASKED, {a.code} TOLD TO LET THEM THROUGH",
                          (a.number, c.number))

    def _collide(self, c: CarState, a: CarState, where: str, impact: float = 0.5) -> None:
        """c runs into a. Each car is probably damaged (wing, floor, suspension); bad damage ends
        the race there and then, a broken nose brings the car in, and both lose time."""
        self.emit("contact", f"CONTACT! {c.code} AND {a.code} AT {where}", (c.number, a.number))
        self._touched[frozenset((c.number, a.number))] = self.t + TOUCHING_S
        self.control.incident(a, "contact")
        self._damage(c, impact, hitter=True)
        self._damage(a, impact, hitter=False)
        for car, lat in ((c, 1.4), (a, -1.3)):
            if car.status != RUNNING or car.in_pit:
                continue
            spun = car.rng.random() < 0.3 + 0.5 * impact
            car.error_until = self.t + car.rng.uniform(*((3.0, 6.0) if spun else (1.0, 2.5)))
            car.error_factor, car.off = (0.12, True) if spun else (0.6, False)
            car.manoeuvre = None
            if spun:
                car.off_to = lat

    def _damage(self, c: CarState, impact: float, hitter: bool) -> None:
        if c.status != RUNNING:
            return
        rng = c.rng
        if rng.random() >= DAMAGE_P[0] + (DAMAGE_P[1] - DAMAGE_P[0]) * impact:
            return
        sev = min(1.0, impact * rng.uniform(0.4, 1.4) * self._frail)
        if rng.random() < (0.7 if hitter else 0.35):
            c.wing = min(1.0, c.wing + sev)
            if c.wing >= WING_PIT and (not c.pit_due or c.pit_for != "nose"):
                if c.team_decides:              # a Team Principal's car: theirs to call in (Nige)
                    c.pit_due, c.pit_for = True, "nose"
                self.emit("damage", f"{c.code} HAS FRONT WING DAMAGE", (c.number,))
        else:
            c.body = min(1.0, c.body + sev * rng.uniform(0.5, 1.2))
            if c.body >= BODY_RETIRE:
                self._retire(c, rng.choice(["suspension damage", "broken suspension", "accident damage"]))
                self.control.incident(c, "damage_out")
            elif c.body >= 0.2:
                self.emit("damage", f"{c.code} HAS FLOOR DAMAGE", (c.number,))

    def _hazard(self, h: CarState, where: str, depth: int = 0) -> None:
        """h has spun or crashed: the cars right behind must avoid it, or hit it (and maybe spin
        into the path of the next car)."""
        if depth > 3:
            return
        L = self.track.length
        behind = []
        for o in self.cars:
            if o is h or o.status != RUNNING or o.in_pit or not o.started:
                continue
            dist = (h.s - o.s) % L
            gap_t = dist / max(o.v, 10.0)
            if dist < L / 2 and gap_t < HAZARD_S:
                behind.append((gap_t, o))
        for gap_t, o in sorted(behind, key=lambda x: x[0]):
            d = o.entry.driver
            p = HAZARD_HIT * (1.0 - gap_t / HAZARD_S) ** 2 * (1.4 - d.composure / 100.0)
            if o.rng.random() < p:
                was_running = o.status == RUNNING
                self._collide(o, h, where, impact=min(1.0, 0.4 + o.v / 120.0))
                if was_running and o.off:
                    self._hazard(o, where, depth + 1)   # now o is in the road too
                return                                  # the next car is dealing with o, not h
            o.error_until = max(o.error_until, self.t + o.rng.uniform(0.4, 1.0))
            o.error_factor = 0.7                        # avoiding action costs a little time
            side = -1.0 if h.lateral > o.lateral else 1.0  # swerve away from where h ended up
            o.dev_target = max(-0.9, min(0.9, o.lateral + side * AVOID_DEV)) - self._line_at(o.s)
            o.dev_abs, o.trailing = False, False
            o.dev_until = self.t + 1.2

    def _inside(self, zi: int) -> float:
        """Which side (+1 right, -1 left) is the inside of corner zi."""
        return 1.0 if self.track.curvature[self.zones[zi].apex_i] > 0 else -1.0

    def _hold(self, c: CarState, lateral: float, until: float) -> None:
        """Until then, keep at least this far across towards that side of the track: on the
        racing line where that's further over (so a car on the inside still takes the apex
        and runs out wide on the exit, rather than holding one line round the corner)."""
        c.dev_target, c.dev_abs, c.dev_until = max(-LAT_MAX, min(LAT_MAX, lateral)), True, until
        c.hold_line, c.trailing = True, False

    def _begin_pass(self, c: CarState, a: CarState, dist: float | None = None,
                    zi: int | None = None, outside: bool = False) -> None:
        if dist is None:
            dist = (a.s - c.s) % self.track.length
        window = PASS_MAX_S if self.foot else PASS_TIME_S
        c.manoeuvre = (a.number, self.t + window)
        c.pass_extra = (dist + self._length(c)) / PASS_CLOSE_S if self.foot else (dist + MIN_GAP_M + 4.0) / PASS_TIME_S
        if zi is not None:
            # into a corner: the attacker has the inside, the defender is left on the outside
            # and holds that line round the corner, leaving room
            inside = self._inside(zi)
            # ...as far as just past the apex: then both blend back towards the racing line, so
            # through a chicane neither sits on the wrong side for the next turn
            L = self.track.length
            c.pass_side = -inside if outside else inside
            for car in (c, a):
                car.hold_to = car.s + (self.zones[zi].apex_i * DS - car.s % L) % L + HOLD_EXIT_M
            if outside:
                # the defender covered the inside: the move goes round the outside of it, and
                # the defender keeps the inside line it chose (nobody swaps sides mid-corner)
                self._hold(c, -inside * PASS_INSIDE, self.t + window)
                if not a.off:
                    self._hold(a, inside * PASS_OUTSIDE, self.t + window)
                return
            self._hold(c, inside * PASS_INSIDE, self.t + window)
            if not a.off:
                self._hold(a, -inside * PASS_OUTSIDE, self.t + window)
            return
        # elsewhere (lapping): the passing car pulls alongside on the side with more room
        side = c.pass_side = 1.0 if a.lateral <= 0 else -1.0
        want = max(-0.85, min(0.85, a.lateral + side * PASS_SIDE))
        c.dev_target, c.dev_abs, c.dev_until = want - self._line_at(c.s), False, self.t + window
        c.trailing = False
        if not a.off:
            a.dev_target, a.dev_abs, a.trailing = a.lateral - self._line_at(a.s) - side * 0.15, False, False
            a.dev_until = self.t + window

    def _length(self, c: CarState) -> float:
        """A car's length where c is, as the race view draws it (m; 0 = a track with no map)."""
        return self._len2[int(c.s % self.track.length)]

    def _keep_apart(self, seq: list, lens: list, new_s: dict, new_v: dict) -> None:
        """Cars take up the room they're drawn with. seq is the field in road order, front first
        (from the biggest gap), lens each one's length there. A car can't drive into the one ahead
        unless it has pulled out far enough to go alongside: it waits behind, and the time that
        costs is owed back to it. Cars that are beside each other are noted, so each leaves the
        other a car's width."""
        L, across, t = self.track.length, self.foot.across, self.t
        self._beside = beside = {}
        if t < LAUNCH_S:
            return
        neutral = self.control.mode == SC
        unlapping, touched = self.control.unlapping, self._touched
        nums = [c.number for c in seq]
        at = [new_s[n] for n in nums]
        where = {}
        for k in range(1, len(seq)):
            c = seq[k]
            if not c.started:
                continue
            length, here, cn = lens[k], at[k], nums[k]
            reach = 2.0 * length
            for j in range(k - 4 if k > 4 else 0, k):
                dist = (at[j] - here) % L
                if dist >= reach:
                    continue
                a, an = seq[j], nums[j]
                if touched and touched.get(frozenset((cn, an)), 0.0) > t:
                    continue
                if cn not in where:
                    where[cn] = across(here, c.lateral)
                if an not in where:
                    where[an] = across(at[j], a.lateral)
                apart = where[cn] - where[an]
                cm, am = c.manoeuvre, a.manoeuvre
                moving = (cm and cm[0] == an and t < cm[1]) or (am and am[0] == cn and t < am[1])
                unlap = bool(unlapping) and (cn in unlapping) != (an in unlapping)
                stricken = a.off or c.off
                if (moving or unlap or stricken) or (dist < LEVEL * length and abs(apart) >= SIDE_SEEN):
                    side = 1.0 if apart >= 0 else -1.0
                    if moving and abs(apart) < SIDE_SEEN:
                        side = c.pass_side if cm and cm[0] == an else -a.pass_side
                    beside.setdefault(cn, []).append((a, side))
                    beside.setdefault(an, []).append((c, -side))
                if dist >= length or abs(apart) >= SIDE_OK or unlap or stricken or neutral:
                    continue
                # in line and too close: wait behind (easing back, never stopping dead)
                give = GIVE_WAY if c.lane is None else GIVE_WAY_START
                slowest = c.s + give * min(new_v[cn], new_v[an]) * self.dt
                pulled = max(min(slowest, here), here - (length - dist))
                if not moving:
                    self._waiting[cn] = dist
                    new_v[cn] = min(new_v[cn], new_v[an])
                new_s[cn] = at[k] = here = pulled

    def _beside_room(self, c: CarState, s1: float, lat: float) -> float:
        """Where c may go across the road, wanting to be at lat: a car's width from any car it's
        beside. Each of the two gives, so at the edge of the road the other makes the room."""
        near = self._beside.get(c.number)
        if not near:
            return lat
        want = self.foot.across(s1, lat)
        lo, hi = -LAT_MAX, LAT_MAX
        for o, side in near:
            there = self.foot.across(o.s, o.lateral)
            if side > 0:
                lo = max(lo, min(LAT_MAX, there + SIDE_SEP))
            else:
                hi = min(hi, max(-LAT_MAX, there - SIDE_SEP))
        new = (lo + hi) / 2 if lo > hi else max(lo, min(hi, want))
        return lat if new == want else self.foot.sim_lateral(s1, new)

    def _to_brake(self, s: float) -> float:
        """Metres from lap distance s to the next braking point."""
        L = self.track.length
        x = s % L
        for b in self._brake_pts:
            if b >= x:
                return b - x
        return self._brake_pts[0] + L - x if self._brake_pts else L

    def line_at(self, s: float) -> float:
        """Racing line at lap distance s, in half-widths (for drawing)."""
        return self._line_at(s)

    def _line_at(self, s: float) -> float:
        # interpolated between the 1 m samples, so a car following it moves across smoothly
        f = s % self.track.length
        i = int(f)
        line = self._line2
        a = line[i]
        return a + (line[i + 1] - a) * (f - i)

    def _move_across(self, c: CarState, s0: float, s1: float) -> None:
        """Follow the racing line, leaving it while passing, defending, avoiding or peeking."""
        if not c.started:
            c.dev_rate = 0.0
            return                                    # on the grid
        if c.off and self.t < c.error_until:
            # off the road: slides across towards where it ends up (never a jump), then stays
            c.dev_rate = 0.0
            step = OFF_SLIDE * max(0.0, s1 - s0) / self._hw_m
            c.lateral += max(-step, min(step, c.off_to - c.lateral))
            return
        line0 = self._line_at(s0)
        dev = c.lateral - line0
        L, t = self.track.length, self.t
        bend = self._bend[int(s1 % L)]
        if c.dev_abs and t < c.dev_until and c.s >= c.hold_to:
            c.dev_until, c.hold_to = self.t, math.inf        # past the apex: let the held line go
        if bend and c.trailing:
            # into a bend with no move on: back onto the racing line behind the car ahead
            # (it queues behind on the map rather than running a parallel line round the apex)
            c.dev_until, c.trailing = self.t, False
        if not bend and t >= c.dev_until and c.ahead and (c.ahead[1] < PEEK_S or
                                                   c.ahead[1] * max(c.v, 1.0) < self._overlap_m):
            # right behind someone (or close enough that the cars would overlap on the map):
            # pull out alongside its gearbox, towards the inside of the next corner unless the
            # car ahead is already there, and hold it a while so it doesn't twitch
            a = c.ahead[0]
            if self._to_brake(s1) > PULL_OUT_M and c.ahead[1] < TUCK_S:
                # a long way to the next braking point: tucked in right behind, in the tow
                # (the picture drops it back a little so the two don't overlap on the map)
                # (at its drawn size there's no need to line up behind it: both keep to the line)
                c.dev_target = 0.0 if self.foot else a.lateral - line0
                c.dev_until, c.dev_abs, c.trailing = self.t + TUCK_HOLD_S, False, True
            else:
                # the braking point is coming (or it's a short run): pull out of the tow,
                # offset to the outside of the next corner (not a dive up the inside)
                side = -1.0 if self._line_at(s1 + 80.0) >= 0 else 1.0
                if (a.lateral - line0) * side > 0.15:
                    side = -side
                # a look past, off the racing line: measured from the line, not from the car
                # ahead, so a train doesn't fan out wider and wider car by car
                c.dev_target = side * STAGGER_LINE
                look = PEEK_HOLD_S
                if self.foot:                   # one clean move, held until it brakes
                    look = max(look, self._to_brake(s1) / max(c.v, 10.0))
                c.dev_until, c.dev_abs, c.trailing = self.t + look, False, True
        line1 = self._line_at(s1)
        target = c.dev_target if t < c.dev_until else 0.0
        if c.trailing and self.foot and target:
            # looking for a way past, but not from the wrong side of the road at the corner: it eases
            # back to be on the line, behind the car ahead, by the time the road turns
            most = self._back_by[int(s1 % L)]
            target = most if target > most else -most if target < -most else target
        if c.dev_abs and t < c.dev_until:
            lat = c.dev_target
            if c.hold_line:
                side = 1.0 if lat >= 0 else -1.0
                lat = side * max(side * line1, side * lat)
            target = lat - line1
        if c.lane is not None:
            # off the start: keep to the grid lane until no car is alongside or overlapping
            # (on the map), then merge into the gap
            busy = t < LANE_HOLD_MAX_S and any(
                o is not c and o.status == RUNNING and not o.in_pit
                and abs((o.s - c.s + L / 2) % L - L / 2) < self._overlap_m
                and o.lane is None for o in self.cars)   # someone already merging or merged
            if busy:
                target = c.lane - line0
            else:
                c.lane = None
        elif t >= c.dev_until and self.control.mode in (SC, SC_IN, VSC) \
                and abs(self.track.curvature[self.track.idx(s1 % L)]) < WEAVE_CURV:
            # behind the Safety Car / under VSC: now and then weave to keep the tyres warm
            ph = t + c.number * 3.7
            if ph % WEAVE_EVERY_S < WEAVE_FOR_S:
                target = WEAVE_DEV * math.sin(2 * math.pi * WEAVE_HZ * ph)
        lat = line1 + target
        if c.lane is None and self.foot:
            lat = LAT_MAX if lat > LAT_MAX else -LAT_MAX if lat < -LAT_MAX else lat
            if c.number in self._beside:
                lat = self._beside_room(c, s1, lat)
            target = lat - line1
        # stay on the tarmac
        lo, hi = -LAT_MAX - line1, LAT_MAX - line1
        target = hi if target > hi else lo if target < lo else target
        # steer smoothly: the sideways speed builds up and dies away (an S-shaped move across)
        rate = (c.v if c.v > 0.0 else 0.0) * SLIDE_MAX / self._hw_m   # turn, don't slide
        if rate > LINE_RATE:
            rate = LINE_RATE
        want = LAT_GAIN * (target - dev)
        change = (rate if want > rate else -rate if want < -rate else want) - c.dev_rate
        dv = LAT_ACC * self.dt
        c.dev_rate += dv if change > dv else -dv if change < -dv else change
        dev += c.dev_rate * self.dt
        if dev and self.foot and c.lane is None:
            # where the line swings over to the side the car's already on (after a pass round the
            # outside, say), the car waits at the edge for the line to come to it. Carried across with
            # the line it was still off the road a corner later (Nige: a car dipped inside the arc at
            # Grauwald T4). The same goes for the line where the race view draws the car, which is a
            # little further round. One that's been wider than that (a slide) goes no further out.
            here, there = self._drawn_line[int(s0 % L)], self._drawn_line[int(s1 % L)]
            was = c.lateral - line0
            if dev > 0.0:
                line, edge = max(line1, there), max(LAT_MAX, max(line0, here) + was)
                if line + dev > edge:
                    dev, c.dev_rate = max(0.0, edge - line), 0.0
            else:
                line, edge = min(line1, there), min(-LAT_MAX, min(line0, here) + was)
                if line + dev < edge:
                    dev, c.dev_rate = min(0.0, edge - line), 0.0
        c.lateral = line1 + dev

    # ------------------------------------------------------------------ main step
    def step(self) -> None:
        if self.finished:
            return
        dt, L, rng, tr = self.dt, self.track.length, self.rng, self.track
        t_prev = self.t
        self.t += dt
        if self.weather:
            self._weather_now()
        for c in self.cars:
            if not c.in_pit:
                continue
            t0, t1, clean = c.pit_stop
            # driving down the pit lane at the limit, stopped in the box, then out along the lane
            s_in, t_in = c.pit_in
            to_box = self._lane_m * PIT_BOX_AT
            s_new = s_in + min(to_box, PIT_V * (self.t - t_in)) + max(0.0, min(self._lane_m - to_box, PIT_V * (self.t - t1)))
            c.v = 0.0 if t0 <= self.t < t1 else PIT_V
            if s_new > c.s:
                s_old, c.s = c.s, s_new
                self._cross_lines(c, s_old, s_new, t_prev)       # sector times through the lane
            if not c.stuck_said and t1 - t0 > clean + 0.5 and self.t >= t0 + clean + 0.5:
                c.stuck_said = True             # the stop has gone long: everyone can see why
                self.emit("stuck", f"STUCK WHEEL! {c.code} IS STILL IN THE BOX", (c.number,))
            if self.t >= c.pit_until:
                c.pit_until = c.pit_stop = None
                c.v = PIT_V                     # out of the pit lane
                c.lateral = self._line_at(c.s)
                self.emit("pitout", f"{c.code} REJOINS IN P{self.order().index(c) + 1} AFTER A {t1 - t0:.1f} S STOP",
                          (c.number,))
        running = [c for c in self.cars if c.status == RUNNING and not c.in_pit]

        # 1. free motion
        t, foot, wet = self.t, self.foot, self.wet
        defenders = {m.manoeuvre[0] for m in running if m.manoeuvre and t < m.manoeuvre[1]}
        new_s: dict[int, float] = {}
        new_v: dict[int, float] = {}
        free_v: dict[int, float] = {}
        caught: dict[int, tuple] = {}       # ground made up this tick, and where that would put it
        self._waiting = {}                  # cars held up by the drawn length of the one ahead: gap (m)
        weight = 850.0 * G * tr.gravity
        for c in running:
            num, s0, v0 = c.number, c.s, c.v
            if not c.started:
                if t < c.entry.driver.reaction:
                    new_s[num], new_v[num], free_v[num] = s0, 0.0, 0.0
                    continue
                c.started = True
            target = self._target(c, s0 % L)
            if c.slip:
                target *= 1 + c.slip
            if num in defenders:
                target *= 1.0 - PASS_BOOST / 2
            v = target
            if target >= v0:
                if wet:
                    acc = c.entry.team.physics().accel(v0, 850.0, tr.grip * self._traction(c), tr.gravity, tr.air)
                    v = min(target, v0 + acc * dt)
                else:                       # the same sum with the parts that don't change done already
                    down, traction, drag, power = self._accel[num]
                    u = v0 if v0 > 1.0 else 1.0
                    acc, grip = power / (850.0 * u), traction * (weight + down * u * u) / 850.0
                    v = v0 + ((grip if grip < acc else acc) - drag * u * u / 850.0) * dt
                    if v > target:
                        v = target
            if foot or not (c.manoeuvre and t < c.manoeuvre[1]):
                v_move = v
            else:
                v_move = v + c.pass_extra   # extra closing speed to complete a committed move
                c.gift_m += c.pass_extra * dt
            free_v[num] = new_v[num] = v
            new_s[num] = s0 + v_move * dt
            if c.held_s > 0.0 and num not in defenders:
                # making up the time given away to keep a car's length back in a slow corner (in
                # time, not metres: held back 15 m at 20 m/s is ~50 m by the next straight)
                extra = min(c.held_s * max(v, 1.0), max(CATCH_V, CATCH_SHARE * v) * dt)
                new_s[num] += extra
                c.held_s -= extra / max(v, 1.0)
                caught[num] = (extra, new_s[num])

        if self.foot:
            for c in running:                  # moves in progress: one gains, the other loses out
                if not (c.manoeuvre and self.t < c.manoeuvre[1]):
                    continue
                a = self._by_num[c.manoeuvre[0]]
                if a.number not in new_s or a.in_pit or a.status != RUNNING:
                    c.manoeuvre = None
                    continue
                ahead = (new_s[c.number] - new_s[a.number] + L / 2) % L - L / 2
                if ahead >= self._length(a):
                    c.manoeuvre = None         # clear ahead: done
                    continue
                if ahead > -self._length(a) and abs(self.foot.across(c.s, c.lateral) - self.foot.across(a.s, a.lateral)) < SIDE_OK:
                    continue                   # still pulling out: not alongside yet
                gain = min(c.pass_extra, PASS_RATE * new_v[c.number]) * dt / 2
                new_s[c.number] += gain
                new_s[a.number] = max(a.s, new_s[a.number] - gain)
                c.gift_m += gain
                a.gift_m -= gain
                # dropping back a drawn length rather than a real one: the difference is owed back
                a.held_s = min(HELD_MAX_S, a.held_s + PASS_OWED * gain / max(new_v[a.number], 1.0))

        # 2. interactions, resolved front-to-back in physical (on-track) order
        for c in running:
            c.slip = c.dirty = 0.0
            c.ahead = None
            c.behind_t = math.inf
        lap_at = {n: x % L for n, x in new_s.items()}
        phys = sorted(running, key=lambda c: lap_at[c.number], reverse=True)
        if len(phys) > 1:
            # start at the car with the largest gap in front of it so its leader is already resolved
            at = [new_s[c.number] for c in phys]
            k0 = max([((at[k - 1] - x) % L, k) for k, x in enumerate(at)])[1]
            seq = phys[k0:] + phys[:k0]
            lens = [self._len2[int(c.s % L)] for c in seq]       # each car's length, as drawn there
            air, unlapping, mode = tr.air, self.control.unlapping, self.control.mode
            for k in range(1, len(seq)):
                a, c = seq[k - 1], seq[k]
                if not c.started:
                    continue
                num = c.number
                s_c = new_s[num]
                dist = (new_s[a.number] - s_c) % L
                vc = new_v[num]
                if vc < 1.0:
                    vc = 1.0
                # (max and min spelt out below: this is the busiest bit of the step)
                # the car's length kept back for the picture doesn't count against the follower:
                # for the tow, dirty air and having a go it's as close as it would otherwise be
                length = lens[k]
                launch = c.lane is not None or t < LAUNCH_S
                if launch:                      # off the grid, whose slots are closer than drawn cars
                    length = min(length, START_LENGTH * self._overlap_m)
                close = MIN_GAP_S * vc
                if close < MIN_GAP_M:
                    close = MIN_GAP_M
                spare = dist - MIN_GAP_M
                if length > close and spare > 0.0:
                    gap_t = (dist - (length - close if length - close < spare else spare)) / vc
                else:
                    gap_t = dist / vc
                if length:
                    least = MIN_GAP_M / vc
                    if least < MIN_GAP_S:
                        least = MIN_GAP_S
                    if least > gap_t:
                        least = gap_t
                    owed = c.held_s
                    gap_t -= OWED_S if owed > OWED_S else owed
                    if gap_t < least:
                        gap_t = least
                cornering = self._turning[int(s_c % L)]
                if dist < L / 2 and gap_t < a.behind_t:
                    a.behind_t = gap_t
                # dirty air in corners, slipstream on straights
                if gap_t < DIRTY_AIR_S:
                    c.dirty = DIRTY_AIR_LOSS * air * (1 - gap_t / DIRTY_AIR_S)
                if gap_t < SLIP_S and not cornering:
                    c.slip = SLIP_GAIN * air * (1 - gap_t / SLIP_S)
                man = c.manoeuvre
                if man and man[0] == a.number:
                    if t < man[1]:
                        continue  # alongside and committed: no blocking between this pair
                    c.manoeuvre = None
                if a.manoeuvre and a.manoeuvre[0] == num and t < a.manoeuvre[1]:
                    continue
                if a.off and t < a.error_until and dist < L / 2:
                    continue  # a is off line after a mistake: drive past
                if unlapping and num in unlapping and a.number not in unlapping:
                    continue  # waved past the Safety Car queue to unlap itself
                min_gap = close
                if c.s < c.hang_to:
                    min_gap = max(min_gap, HANG_GAP_S * vc)       # switchback: dropping back
                real_gap = min_gap
                min_gap = max(min_gap, length)
                if mode == SC and dist < L / 2 and num not in unlapping:
                    # Safety Car queue: keep a few car lengths back (so they don't overlap on screen);
                    # on the "in this lap" lap they close up again, ready for the restart
                    q = self.control.queue_m
                    if dist < q:
                        new_s[num] = max(c.s, s_c - min(q - dist, 0.5 * vc * dt))
                        new_v[num] = min(new_v[num], new_v[a.number])
                    continue
                if dist > L / 2 or gap_t > ATTACK_S:
                    continue
                lapping = c.s > a.s + L / 2      # c is a lap (or more) ahead of a: blue flags
                lb = a.let_by
                if (not lapping and lb and lb[0] == c.number and self.t < lb[1]
                        and dist < min_gap * 1.5 and self.control.can_overtake(c, a)):
                    a.let_by = None              # team orders: a lifts and lets its team-mate by
                    self._begin_pass(c, a, dist)
                    continue
                if lapping:
                    if dist < min_gap * 1.5 and self.control.can_overtake(c, a) and a.rng.random() < 0.25:
                        self._begin_pass(c, a, dist)
                        continue
                else:
                    c.ahead = (a, gap_t, new_v[a.number])
                    if (c.exit_run and c.s >= c.exit_run[0] and not cornering and dist < min_gap * 1.5
                            and free_v[c.number] - new_v[a.number] > DRAG_PAST_V
                            and self.control.can_overtake(c, a)):
                        c.exit_run = None                          # the better exit: pull out...
                        da = a.entry.driver
                        hurt = max(0.0, 1.0 - DAMAGE_DEFEND * min(1.0, a.wing + a.body))
                        if a.rng.random() >= da.defence * hurt * DRAG_COVER:
                            self.exec_stats["drag"] = self.exec_stats.get("drag", 0) + 1
                            self._begin_pass(c, a, dist)           # ...and go by
                            continue
                        # ...but the defender moves across in time: back into the tow
                if dist >= min_gap:
                    continue
                # blocked: hold station behind
                if dist < min_gap:   # use the on-track distance: a may be on a different lap
                    slowest = c.s
                    if length and not launch:       # easing back, never stopping dead
                        slowest = min(new_s[c.number], c.s + GIVE_WAY * min(new_v[c.number], new_v[a.number]) * dt)
                    pulled = max(slowest, new_s[c.number] - (min_gap - dist))
                    if dist > real_gap:             # held up only by the drawn car's length
                        self._waiting[c.number] = dist
                    new_s[c.number] = pulled
                new_v[c.number] = min(new_v[c.number], new_v[a.number])

        if self.foot and len(phys) > 1:
            self._keep_apart(seq, lens, new_s, new_v)
            # Time a car is behind only because the cars are drawn long is owed back, so a queue
            # through a slow corner closes up again after it, as real cars would. It's the time gap
            # the car's length makes, here and now, beyond the closest a real car would follow.
            for c in running:
                if c.number in caught:              # couldn't use it, stuck behind: still owed
                    extra, there = caught[c.number]
                    c.held_s += max(0.0, min(extra, there - new_s[c.number])) / max(new_v[c.number], 1.0)
                dist = self._waiting.get(c.number)
                if dist is None or c.lane is not None:
                    continue
                now = max(new_v[c.number], 1.0)
                c.held_s = min(HELD_MAX_S, max(0.0, dist - max(MIN_GAP_M, MIN_GAP_S * now)) / now)

        # 3. commit motion, timing lines, incidents
        n, ctl = self._n, self.control
        for c in running:
            if c.status != RUNNING:
                continue   # retired in an incident this tick
            s0, s1 = c.s, new_s[c.number]
            c.v = new_v[c.number]
            c.s = s1
            self._move_across(c, s0, s1)
            if s1 <= s0:
                continue
            if s1 > 0:
                wear = c.tyre_rate / TYRE_LIFE_LAPS * self._wear_x(c.compound, self.wet) * self._wear_shape[int(s1) % n]
                if ctl.mode != GREEN:
                    wear *= TYRE_SLOW
                else:
                    if c.dirty > 0:
                        wear *= TYRE_DIRTY
                    if (c.manoeuvre and t < c.manoeuvre[1]) or c.number in defenders:
                        wear *= TYRE_FIGHT
                c.tyre += (s1 - max(s0, 0.0)) / L * wear
                if c.warm < 1.0:                    # fresh tyres come up to temperature over the out-lap
                    c.warm = min(1.0, c.warm + (s1 - max(s0, 0.0)) / (WARM_LAPS * L) * (TYRE_SLOW if ctl.mode != GREEN else 1.0))
            self._cross_lines(c, s0, s1, t_prev)
            if c.status != RUNNING:
                continue
            if self._pit_entry(c, s0, s1, t_prev):
                continue                                    # turned into the pit lane
            lap_s0, lap_s1 = s0 % L, s1 % L
            if self.t >= c.error_until:
                c.off = False
            zi = self._zmap[int(lap_s1) % n]
            if zi != c.zone:
                c.zone = zi
                if c.exec_zone >= 0 and zi != c.exec_zone:
                    c.zone_boost = 0.0
                if zi >= 0 and c.s > 0 and self.t >= c.error_until:
                    self._corner(c, zi, lap_s1)
                    if c.status != RUNNING:
                        continue
            if c.fail_at is not None and lap_s0 <= c.fail_at < lap_s1 and c.laps >= 0 and c.s > 0:
                c.fail_at = None
                self._retire(c, c.rng.choice(["engine failure", "gearbox failure", "hydraulics", "power unit"]))
                self.control.incident(c, "stopped")

        # 4. gaps bookkeeping (first car to reach each distance bin)
        fa = self._first_arrival
        for c in running:
            if c.status == RUNNING and c.s > 0:
                b = int(c.s / GAP_BIN_M)
                while b >= 0 and fa[b] == math.inf:
                    fa[b] = self.t
                    b -= 1

        self.control.update()
        self._team_orders(running)

        # 5. overtakes = race-order swaps among running cars
        if self.t >= self._next_sample:
            self._pos = {c.number: i + 1 for i, c in enumerate(self.order())}
        self._update_order()
        if all(c.status != RUNNING for c in self.cars):
            self._finish_race()

    def _cross_lines(self, c: CarState, s0: float, s1: float, t_prev: float) -> None:
        L = self.track.length
        starts = self.track.sector_starts
        k0, k1 = math.floor(s0 / L), math.floor(s1 / L)
        if k0 == k1:
            for off in starts:                    # nearly always there's no line in this step
                if s0 < k0 * L + off <= s1:
                    break
            else:
                return
        for k in range(k0, k1 + 1):
            for si, off in enumerate(starts):
                b = k * L + off
                if not (s0 < b <= s1):
                    continue
                tc = t_prev + self.dt * (b - s0) / (s1 - s0)
                if b <= 0:
                    continue  # leaving the grid / crossing the line at the start
                prev = (si - 1) % 3
                sec_t = tc - c.sector_start
                c.sector_start = tc
                c.cur_sectors[prev] = sec_t
                if c.laps >= 1 or prev > 0 or k >= 1:
                    self._sector_done(c, prev, sec_t)
                if si == 2 and c.team_decides and self._weather_on(c):
                    self._weather_call(c)            # wets or slicks? In at the end of this lap if so
                if si == 0:
                    self._lap_done(c, tc)
                    if c.status != RUNNING:
                        return

    def _sector_done(self, c: CarState, si: int, sec_t: float) -> None:
        if c.laps == 0:
            return  # lap 1 from a standing start isn't representative
        if c.best_sectors[si] is None or sec_t < c.best_sectors[si]:
            c.best_sectors[si] = sec_t
        if self.best_sector_overall[si] is None or sec_t < self.best_sector_overall[si][0]:
            self.best_sector_overall[si] = (sec_t, c.number)

    def _pit(self, c: CarState, tc: float) -> None:
        """In for a new nose (and tyres with it) or just tyres: half the pit lane, the stop (now
        and then a wheel nut sticks), the other half."""
        pit = self.track.pit_lane or {}
        nose = c.pit_for == "nose" or c.wing >= WING_PIT    # (a Team Principal's stop mends the wing too)
        clean = c.rng.uniform(*(NOSE_S if nose else TYRE_STOP_S))
        stuck = c.rng.uniform(*STUCK_S) if c.rng.random() < STUCK_P else 0.0
        to_box = self._lane_m * PIT_BOX_AT / PIT_V      # seconds down the lane to the box...
        out = self._lane_m * (1 - PIT_BOX_AT) / PIT_V   # ...and from it to the exit at the start line
        c.pit_in = (c.s, tc)
        t0 = tc + to_box
        # double-stacked: a team-mate already in the box, so this car queues behind until it's away
        mate = max((m.pit_stop[1] for m in self.cars if m is not c and m.in_pit and m.pit_stop
                    and m.entry.team.id == c.entry.team.id and m.pit_stop[1] > t0), default=None)
        if mate is not None:
            t0 = mate + 0.6
            self.emit("stack", f"DOUBLE STACK! {c.code} QUEUES BEHIND THEIR TEAM-MATE", (c.number,))
        c.pit_stop = (t0, t0 + clean + stuck, clean)
        self._pit_log[c.number] = (tc, self._pos.get(c.number, 0))
        c.pit_until = t0 + clean + stuck + out
        if nose:
            c.wing = 0.0
        c.tyre, c.tyre_laps, c.stuck_said, c.warm = 0.0, 0, False, 0.0
        if c.pit_now or (c.plan_lap is not None and c.plan_lap <= c.laps + 2):
            c.managed = True                          # their stop: the car stays theirs, no stop planned
        c.pit_due, c.pit_now, c.pits = False, False, c.pits + 1
        c.compound, c.tyre_call = c.next_compound, False
        c.stop_laps.append((c.laps + 1, c.compound))   # (in at the end of the lap it is on)
        if c.plan_lap is not None and c.plan_lap <= c.laps + 2:
            c.plan_lap = None                         # that planned stop is done (or overtaken by this one)
        c.v, c.manoeuvre, c.error_until, c.off = PIT_V, None, 0.0, False
        name = TYRE_NAMES[c.compound]
        self.emit("pit", f"{c.code} PITS FOR A NEW NOSE AND {name}" if nose else f"{c.code} PITS FOR {name}",
                  (c.number,))

    def _pit_entry(self, c: CarState, s0: float, s1: float, t_prev: float) -> bool:
        """Passing the pit entry (the lane runs from there, out of sight, to the start line): in if
        the car is due, or if the pit wall takes a cheap stop under the Safety Car."""
        L, lane = self.track.length, self._lane_m
        k = math.floor((s1 + lane) / L)
        b = k * L - lane                               # this lap's pit entry
        if not (s0 < b <= s1) or k < 1 or self.chequered or c.laps + 1 >= self.laps:
            return False
        if c.plan_lap is not None and c.laps + 1 >= c.plan_lap and not c.pit_due:
            c.pit_due, c.pit_for = True, "tyres"         # the Team Principal's planned stop: in now
        if not c.pit_due and c.team_decides and self._weather_on(c):
            self._weather_call(c)                        # last look at the sky: straight in, if it's worth it
        if c.pit_due and c.pit_for == "tyres" and not c.pit_now and c.team_decides \
                and not self._weather_on(c) and self._rain_hold(c):
            c.pit_due = False                            # called in before the forecast turned: stay out
            return False
        if not c.pit_due:
            if not (self.control.neutralised and c.team_decides and not self._weather_on(c)
                    and self._wants_tyres(c, entry=True)):
                return False
            c.pit_for = "tyres"
        tc = t_prev + self.dt * (b - s0) / (s1 - s0)
        c.s = b
        self._pit(c, tc)
        return True

    def _tyre_table(self, c: CarState, n: int, lap_t: float, stop: float, more: int = PLAN_STOPS - 1) -> tuple[list, list]:
        """The pit wall's sums for the last m laps of the race (m = 0..n) starting on a fresh set,
        with at most `more` stops after it: (cost in s, compound to fit) for each m. Costs are the
        time lost to tyre wear and to the compound's own pace, as this pit wall reads them."""
        dry = self.slicks
        S = {}
        for k in dry:
            r = c.tyre_rate / TYRE_LIFE_LAPS * self._wx(k) * c.guess.get(k, 1.0) * 1.05
            row, acc = [0.0], 0.0
            for a in range(n):
                acc += lap_t * (self._off(k) + self._dread((a + 0.5) * r))
                row.append(acc)
            S[k] = row
        best = [min((S[k][m], k) for k in dry) for m in range(n + 1)]      # no more stops
        for _ in range(more):                                               # ...then one more each time
            prev, best = best, list(best)
            for m in range(2, n + 1):
                for k in dry:
                    row = S[k]
                    for i in range(1, m):
                        v = row[i] + stop + prev[m - i][0]
                        if v < best[m][0]:
                            best[m] = (v, k)
        return [v for v, _ in best], [k for _, k in best]

    def _stop_cost(self) -> float:
        return (self.track.pit_lane or {}).get("loss_s", PIT_LOSS_S) + sum(TYRE_STOP_S) / 2 + STUCK_P * sum(STUCK_S) / 2 \
            + COLD_PLAN_S + TRAFFIC_S.get(self.track.id, TRAFFIC_ELSE_S)

    def _rain_hold(self, c: CarState) -> bool:
        """With rain forecast close, does this car's pit wall put off its dry stop (for at most
        RAIN_HOLD_LAPS laps, and not once the tyres are past their life)? Only the strategists'
        calls: a Team Principal's planned stop or Pit now goes ahead."""
        if self.outlook != "close" or c.tyre >= 1.0:
            c.rain_hold = None
            return False
        if c.rain_hold is None:
            c.rain_hold = c.laps
            self.emit("hold", f"{c.entry.team.short.upper()} KEEP {c.code} OUT: RAIN IS CLOSE", (c.number,))
        return c.laps - c.rain_hold < RAIN_HOLD_LAPS

    def _start_tyres(self, c: CarState) -> str:
        """Before the start each pit wall costs the sensible races, from each slick: its sums for
        tyre wear (driver, car, its own slightly-off read of each compound) and the pit lane, plus
        what a stop costs in places from up the grid, the team's appetite for stopping and a bit
        of noise on the day. The field ends up on a mix."""
        n, team = self.laps, c.entry.team.id
        lap_t = self.track.length / self._v_lap
        front = 1.0 - (c.grid_pos - 1) / max(1, len(self.cars) - 1)
        stop = self._stop_cost() + TRACK_POS_S * front - STYLE_STOP_S * pit_style(team)
        cost, fit = self._tyre_table(c, n, lap_t, stop)
        best, pick = math.inf, "medium"
        for k in self.slicks:
            r = c.tyre_rate / TYRE_LIFE_LAPS * self._wx(k) * c.guess.get(k, 1.0) * 1.05
            run = [0.0]
            for a in range(n):
                run.append(run[-1] + lap_t * (self._off(k) + self._dread((a + 0.5) * r)))
            total = min([run[n]] + [run[j] + stop + cost[n - j] for j in range(1, n)])
            total += random.Random(f"plan:{c.number}:{k}:{self.seed}").gauss(0.0, PLAN_NOISE_S)
            if total < best:
                best, pick = total, k
        return pick

    def _wants_tyres(self, c: CarState, entry: bool = False) -> bool:
        """The pit wall's call as the car comes past: is a stop for fresh tyres worth it, and is
        now the time, and for which compound? Projected over the laps left: stay out to the end,
        against stopping now (under a Safety Car, cheaply, straight away) or after one or more
        laps, onto the best set for what is left (with one more stop after, if that pays)."""
        n = self.laps - c.laps                       # laps still to run
        if n < 2:
            return False
        lap_t = c.best_lap or c.last_lap or 90.0
        green = self._stop_cost()
        r = c.tyre_rate / TYRE_LIFE_LAPS * self._wx(c.compound) * c.guess.get(c.compound, 1.0) * 1.05
        if c.tyre_laps >= 2:
            r = max(c.tyre / c.tyre_laps, r * 0.5)   # what this set is actually doing
        w, off = c.tyre, self._off(c.compound)
        dry_stops = sum(k in SLICKS for _, k in c.stop_laps)
        rest, fit = self._tyre_table(c, n, lap_t, green, max(0, PLAN_STOPS - 1 - dry_stops))

        def run(w0: float, rate: float, laps: int) -> float:
            return sum(off + self._dread(w0 + (a + 0.5) * rate) for a in range(laps)) * lap_t

        stay = run(w, r, n)
        # j = laps before the stop: 0 = in now (only if the field is neutralised: the call comes as
        # it nears the pit entry), 1 = box at the end of the next lap, ...
        plans = {j: run(w, r, j) + green + rest[n - j] for j in range(1, n)}
        if entry and self.control.neutralised and c.tyre >= SC_WINDOW:
            # the lane at the limit against a field crawling behind the SC: the pit wall's estimate
            sc_lane = self._lane_m * (1.0 / PIT_V - 1.0 / (self._v_lap * SC_FIELD_PACE))
            plans[0] = green - (self.track.pit_lane or {}).get("loss_s", PIT_LOSS_S) + sc_lane + rest[n]
        j_best = min(plans, key=plans.get)
        if not c.tyre_call and c.team_decides:
            c.next_compound = fit[n - j_best]         # the set for the rest of the race (a new nose too)
        if 0 in plans and plans[0] < stay \
                and plans[0] <= min(plans[k] for k in plans if k) + SC_EAGER_S:
            return True                               # a cheap stop under the Safety Car: take it
        j = min(plans, key=plans.get)
        why, lead = "", 1                             # box now if the best stop is within `lead` laps
        if j >= 1 and not self.control.neutralised:
            # tactics: each team's habit, and the cars around this one
            style = pit_style(c.entry.team.id)
            if style > 0.4:
                lead += 1                             # an early-stopping team
            order = self.order()
            i = order.index(c)
            a = order[i - 1] if i > 0 else None
            gap = None
            if a is not None and a.status == RUNNING and not a.in_pit:
                ga, gc = self.gap_to_leader(a)[0], self.gap_to_leader(c)[0]
                gap = gc - ga if ga is not None and gc is not None else None
            if gap is not None and gap < UNDERCUT_GAP_S and a.tyre >= 0.8 * c.tyre and style > -0.4:
                lead += 1 + (style > 0.4)
                why = f" TO UNDERCUT {a.code}"
            for num, (t_in, pos) in self._pit_log.items():
                if not why and pos == self._pos.get(c.number, 0) + 1 and self.t - t_in < lap_t:
                    lead += 2
                    why = f" TO COVER {self.car(num).code}"
            if not why and style < -0.4 and (gap is None or gap > 3.0) and c.tyre < 1.0:
                lead -= 1                             # a patient team in clean air runs long: the overcut
        if j > lead or stay - plans[j] < pit_margin(c.entry.team.id):
            return False
        if j == 0:
            return True                               # straight in under the Safety Car
        if self._rain_hold(c):
            return False                              # rain close: wets may be the next stop
        c.pit_due, c.pit_for = True, "tyres"
        self.emit("box", f"{c.entry.team.short.upper()} CALL {c.code} IN FOR {TYRE_NAMES.get(c.next_compound, 'TYRES')}{why}", (c.number,))
        return False

    # ------------------------------------------------------------------ weather
    def _weather_now(self) -> None:
        """The sky and the track, this step; says so when it turns."""
        w = self.weather
        self.wet = w.wetness(self.t)
        sky = w.state(self.t)
        if sky == self._sky:
            return
        was, self._sky = self._sky, sky
        if sky == "rain":
            self.emit("rain", "RAIN! THE TRACK IS GETTING WET")
        elif was == "rain":
            self.emit("rain", "THE RAIN HAS STOPPED: THE TRACK WILL START TO DRY")
        elif sky == "dry":
            self.emit("rain", "THE TRACK IS DRY AGAIN")
        for c in self.cars:
            if not c.team_decides:
                continue                           # a Team Principal's car: tyres are theirs to pick (Nige)
            if sky == "rain" or was == "rain":
                c.tyre_call = False                # tyres picked before it turned no longer stand
            if sky in ("rain", "dry") and not c.tyre_call:
                c.next_compound = "wet" if sky == "rain" else self._dry_tyres(c)

    @property
    def sky(self) -> str:
        """'dry', 'rain', 'wet' (rain over, still soaked) or 'drying'."""
        return self._sky

    @property
    def outlook(self) -> str | None:
        """The forecast symbol to show (see weather.Forecast), or None where there's no weather to
        speak of (the Moon). A snowy venue (render.snow, the North Pole GP) always shows snow: its
        snowfall is for looks only, so this symbol is never "close" or "rain" there and no pit wall
        acts on it (Nige)."""
        if self.track.gravity < 1.0:
            return None
        if (self.track.render or {}).get("snow"):
            return "snow"
        return self.forecast.at(self.t)

    @property
    def night(self) -> bool:
        return self.track.vibe.get("time_of_day") == "night"

    def _loss(self, wear: float) -> float:
        if wear <= 1.0:                          # tyre_loss, short of the cliff
            return min(TYRE_DEAD, TYRE_DEG * self._pace_x * wear + 0.0)
        return tyre_loss(wear, self._pace_x)

    def _dread(self, wear: float) -> float:
        return tyre_dread(wear, self._pace_x)

    def _off(self, k: str) -> float:
        """Pace a compound gives away on a dry track (slicks: x the race-length pace)."""
        return self._off_by[k]

    def _wx(self, k: str) -> float:
        """A compound's wear rate on a dry track, x an average set's (slicks: paced to the race)."""
        return self._wx_by[k]

    def _dry_tyres(self, c: CarState) -> str:
        """The slick to go back to on a drying track: the best single run to the flag."""
        if c.tyre_call and c.next_compound in self.slicks:
            return c.next_compound
        n = max(1, self.laps - c.laps - 1)
        _, fit = self._tyre_table(c, n, self.track.length / self._v_lap, self._stop_cost())
        return fit[n]

    def _wear_x(self, compound: str, wet: float) -> float:
        dry = self._wx_by[compound]
        return dry + (WET_WEAR[compound] - dry) * wet if wet else dry

    def _traction(self, c: CarState) -> float:
        return (1.0 - self._grip_loss(c.compound)) ** 2 if self.wet and not self.control.neutralised else 1.0

    def _weather_on(self, c: CarState) -> bool:
        """Is this car's next stop about the weather (rather than plain tyre wear)?"""
        return self.weather is not None and (self._sky != "dry" or (c.compound not in SLICKS and self.t > self.weather.start))

    def _weather_call(self, c: CarState) -> None:
        """The pit wall's sums in the last sector, with the track wet or the wrong tyres on: over the
        laps left, is it quicker to come in at the end of this lap (and for what), a lap or more
        later, or not at all? Each lap is costed from the wetness they expect by then: the grip of
        the tyres on it, their wear, and the risk of sliding off."""
        n = self.laps - c.laps - 1                       # laps left after this one
        if n < 1 or c.in_pit or self.chequered:
            return
        W, team = self.weather, c.entry.team.id
        lap_t = self.track.length / self._v_lap
        lo, hi = (max(1.5, g * self.laps) for g in RAIN_GUESS)
        hunch = lo + (hi - lo) * (zlib.crc32(f"rain:{team}:{self.seed}".encode()) % 1000) / 999.0
        left = max(0.0, W.stop - self.t)
        guess = RAIN_RADAR * left + (1.0 - RAIN_RADAR) * max(0.3 * lap_t, hunch * lap_t - (self.t - W.start))
        def hunch_of(what: str, lo: float, hi: float) -> float:     # this car's pit wall's, on the day
            return lo + (hi - lo) * (zlib.crc32(f"{what}:{c.number}:{self.seed}".encode()) % 1000) / 999.0

        soak, dry, read = hunch_of("soak", *SOAK_GUESS) * lap_t, hunch_of("dry", *DRY_GUESS) * lap_t, hunch_of("read", *WET_READ)
        # halfway round each lap to come, from here
        wets = [min(1.0, read * W.expect(self.t, self.t + (0.8 + a) * lap_t, guess, soak, dry)) for a in range(n)]
        rate = c.tyre_rate / TYRE_LIFE_LAPS
        # nerve: this team's on the day, and how racy the driver is
        nerve = 0.65 * hunch_of("nerve", 0.0, 1.0) + 0.35 * c.entry.driver.raciness
        risk = RISK_S[1] + (RISK_S[0] - RISK_S[1]) * nerve

        def lap_cost(k: str, w: float, tyre: float) -> float:
            loss = grip_loss(k, w, COMPOUNDS[k][0]) * self._wet_share + self._dread(tyre)
            return lap_t * loss / (1.0 - min(0.6, loss)) + risk * SLIDE[k] * w

        stop = (self.track.pit_lane or {}).get("loss_s", PIT_LOSS_S) + sum(TYRE_STOP_S) / 2 + STUCK_P * sum(STUCK_S) / 2
        # best[a] = (cost of the laps from a on, starting with a stop just before lap a; tyres fitted)
        slick = self._dry_tyres(c)
        best: list[tuple[float, str]] = [(0.0, slick)] * (n + 1)
        for a in range(n - 1, -1, -1):
            best[a] = (math.inf, slick)
            for k in (slick, "wet"):
                cost, tyre = stop, 0.0
                for b in range(a, n):
                    r = rate * self._wear_x(k, wets[b])
                    cost += lap_cost(k, wets[b], tyre + r / 2)
                    tyre += r
                    total = cost + (best[b + 1][0] if b + 1 < n else 0.0)
                    if total < best[a][0]:
                        best[a] = (total, k)
        now, fit = best[0]
        if W.raining(self.t) and fit in SLICKS:
            # Never slicks while it is still coming down (Nige, Dec 31): a wall that misread the water or
            # reckoned the shower was nearly over lost four places on average. The gamble starts once
            # the rain has stopped. (A new nose in the rain comes with wets, too.)
            if c.team_decides and not c.tyre_call:
                c.next_compound = "wet"
            return
        if self.control.neutralised:                     # the lane is cheap while the field crawls
            now += self._lane_m * (1.0 / PIT_V - 1.0 / (self._v_lap * SC_FIELD_PACE)) - (stop - sum(TYRE_STOP_S) / 2 - STUCK_P * sum(STUCK_S) / 2)
        later, tyre = math.inf, c.tyre                   # carrying on: stop after 1, 2, ... laps, or never
        cost = 0.0
        for a in range(n):
            r = rate * self._wear_x(c.compound, wets[a])
            cost += lap_cost(c.compound, wets[a], tyre + r / 2)
            tyre += r
            later = min(later, cost + (best[a + 1][0] if a + 1 < n else 0.0))
        if not c.team_decides:
            return                                       # a Team Principal's car: all theirs (Nige)
        if not c.tyre_call:
            c.next_compound = fit                        # (what a new nose comes with, too)
        elif (c.next_compound in SLICKS) != (fit in SLICKS):
            return                                       # the Team Principal wants other tyres: theirs to call
        if c.pit_due or not c.team_decides:
            return
        if later - now < 0.5 * pit_margin(team):
            return
        c.pit_due, c.pit_for = True, "tyres"
        name = TYRE_NAMES[c.next_compound]
        self.emit("box", f"{c.entry.team.short.upper()} CALL {c.code} IN FOR {name}", (c.number,))

    def _lap_done(self, c: CarState, tc: float) -> None:
        lap_t = tc - c.lap_start
        c.lap_start = tc
        # Lap times are the car's own pace: the extra closing speed that completes a pass is a
        # race device, not speed, so the metres it gave are timed at the lap's average speed.
        if c.gift_m and lap_t > 0.0:
            lap_t *= 1.0 + c.gift_m / self.track.length
        c.gift_m = 0.0
        c.laps += 1
        while len(self.lap_cross) < c.laps:
            self.lap_cross.append([])
        self.lap_cross[c.laps - 1].append(c.number)
        c.last_lap = lap_t
        c.last_sectors = c.cur_sectors[:]
        c.cur_sectors = [None, None, None]
        if c.laps >= 2:  # ignore the standing-start lap for records
            if c.best_lap is None or lap_t < c.best_lap:
                c.best_lap = lap_t
            if self.fastest is None or lap_t < self.fastest[0]:
                had = self.fastest is not None
                self.fastest = (lap_t, c.number, c.laps)
                if had:
                    self.emit("fastest", f"FASTEST LAP: {c.code} {fmt_lap(lap_t)}", (c.number,))
        leader = self.order()[0]
        if not self.chequered and c.laps >= self.laps:
            self.chequered = True
            self.emit("chequered", f"CHEQUERED FLAG! {c.code} WINS THE {self.track.name.upper()}", (c.number,))
        if self.chequered:
            c.status = FINISHED
            c.finish_time = tc
            return
        c.tyre_laps += 1
        if not c.in_pit and not c.pit_due and c.team_decides and not self._weather_on(c):
            self._wants_tyres(c)                     # the pit wall's call: box next time by (see _pit_entry)
        if c is leader:
            self.control.leader_line()
            if c.laps == self.laps - 1:
                self.emit("lastlap", f"FINAL LAP! {c.code} LEADS", (c.number,))
            elif c.laps % 10 == 0:
                self.emit("leader", f"LAP {c.laps + 1}/{self.laps}: {c.code} LEADS", (c.number,))
        self._new_lap_rolls(c)

    def _retire(self, c: CarState, reason: str) -> None:
        c.status = DNF
        c.dnf_reason = reason = self.track.venue_text(reason)      # (a sleigh's engine is its reindeer)
        c.v = 0.0
        where = "" if reason.startswith("crashed") else f" {self.track.where(c.s)}"   # a crash names its turn
        self.emit("dnf", f"{c.code} IS OUT{where}: {reason.upper()}", (c.number,))

    def _update_order(self) -> None:
        """Report overtakes from order samples taken once a second, confirmed over two samples,
        so side-by-side moments and failed moves don't spam the feed."""
        if self.t < self._next_sample:
            return
        self._next_sample += 1.0
        sample = [c.number for c in self.order() if c.status == RUNNING and not c.in_pit]   # pit stops aren't overtakes
        hist = self._samples
        hist.append(sample)
        if len(hist) > 3:
            hist.pop(0)
        if len(hist) < 3 or self.t < 4.0:
            return
        p0 = {n: i for i, n in enumerate(hist[0])}
        p1 = {n: i for i, n in enumerate(hist[1])}
        p2 = {n: i for i, n in enumerate(hist[2])}
        for n in hist[2]:
            if n not in p0 or n not in p1:
                continue
            for m in hist[2]:
                if m == n or m not in p0 or m not in p1:
                    continue
                if p0[m] < p0[n] and p1[n] < p1[m] and p2[n] < p2[m] and \
                        not (len(hist[0]) > 0 and p0[m] < p0[n] and p0.get(n, 0) - p0.get(m, 0) > 3):
                    if (n, m) in self._reported:
                        continue
                    self._reported.add((n, m))
                    self._reported.discard((m, n))
                    c, o = self._by_num[n], self._by_num[m]
                    pos = self.order().index(c) + 1
                    z = self._move_zone.pop((n, m), None)
                    where = f" INTO {self.zones[z].name}" if z is not None else ""
                    self.emit("overtake", f"OVERTAKE! {c.code} PASSES {o.code} FOR P{pos}{where}", (n, m))

    def _finish_race(self) -> None:
        self.finished = True
        res = self.results()
        if res and res[0]["status"] == FINISHED:
            self.emit("result", f"{res[0]['code']} WINS, {res[1]['code']} P2, {res[2]['code']} P3")

    # ------------------------------------------------------------------ queries
    def order(self) -> list[CarState]:
        """Live race order: finished cars by laps then time, running by distance, DNFs last."""
        L = self.track.length

        def key(c: CarState):
            if c.status == FINISHED:
                return (0, -c.laps, c.finish_time)
            if c.status == RUNNING:
                return (0, -(c.s / L), 0.0) if not self.chequered else (0, -c.laps - (c.s % L) / L, 1e12)
            return (1, -c.s, 0.0)
        return sorted(self.cars, key=key)

    def gap_to_leader(self, c: CarState, lead: CarState | None = None) -> tuple[float | None, int]:
        """(seconds behind leader, laps behind). Laps > 0 means show '+N LAP'."""
        lead = lead or self.order()[0]
        L = self.track.length
        if c is lead:
            return (0.0, 0)
        if c.status == FINISHED and lead.status == FINISHED:
            if c.laps < lead.laps:
                return (None, lead.laps - c.laps)
            return (c.finish_time - lead.finish_time, 0)
        laps_down = int((lead.s - c.s) // L) if c.status == RUNNING else 0
        if laps_down >= 1:
            return (None, laps_down)
        if c.s <= 0:
            return (None, 0)
        b = int(c.s / GAP_BIN_M)
        fa = self._first_arrival[b] if b < len(self._first_arrival) else math.inf
        if fa == math.inf:
            return (0.0, 0)
        now = c.finish_time if c.status == FINISHED else self.t
        return (max(0.0, now - fa), 0)

    def tower(self) -> list[dict]:
        """Rows for the timing tower / live timing page."""
        rows = []
        prev_gap = 0.0
        order = self.order()
        for pos, c in enumerate(order, start=1):
            gap, laps_down = self.gap_to_leader(c, order[0])
            interval = None
            if gap is not None and prev_gap is not None:
                interval = max(0.0, gap - prev_gap)
            rows.append(dict(
                pos=pos, number=c.number, code=c.code, name=c.entry.driver.name, team=c.entry.team.name,
                colour=c.entry.team.primary, status=c.status, laps=c.laps, gap=gap, laps_down=laps_down,
                interval=interval if pos > 1 else None, last_lap=c.last_lap, best_lap=c.best_lap,
                fastest=self.fastest is not None and self.fastest[1] == c.number,
                dnf_reason=c.dnf_reason, pit=c.in_pit, pits=c.pits,
                damaged=c.status == RUNNING and (c.wing > 0.0 or c.body >= 0.2)))
            prev_gap = gap
        return rows

    def results(self) -> list[dict]:
        rows = self.tower()
        for i, r in enumerate(rows):
            r["points"] = POINTS[i] if i < len(POINTS) and r["status"] == FINISHED else 0
            if r["fastest"] and r["points"]:
                r["points"] += FL_POINT
        return rows

    @property
    def code(self) -> str | None:
        """The race code (one number: circuit, laps, grid, seed) that replays this race; racecode.py."""
        from .racecode import make
        return make(self.track.id, self.laps, self.seed, self.grid_mode)

    def lap_chart(self) -> dict:
        """Position at the end of every lap, by driver code (the order cars crossed the line on that
        lap), from the grid (lap 0). Only whole laps: a lap is shown once every car still running has
        completed it or been lapped, so the chart grows one lap at a time."""
        code = {c.number: c.code for c in self.cars}
        lead = max((c.laps for c in self.cars), default=0)
        done = len(self.lap_cross)
        for c in self.cars:
            if c.status == RUNNING and c.laps < lead:      # still to complete lap c.laps + 1
                done = min(done, max(c.laps, lead - 1))
        if self.finished:
            done = len(self.lap_cross)
        return dict(grid=[code[n] for n in self.grid_order],
                    laps=[[code[n] for n in lap] for lap in self.lap_cross[:done]],
                    out={c.code: c.laps for c in self.cars if c.status == DNF})

    def leader_lap(self) -> int:
        return min(self.laps, self.order()[0].laps + 1)

    def snapshot(self) -> "Race":
        """A full copy of the race state (dice streams included) that can carry on from here.
        Track, profiles, entries and the precomputed lap data are shared, not copied."""
        shared = [self.track, self.zones, self._zmap, self._line, self._zone_time,
                  self.control.sectors, self.control._smap]
        for c in self.cars:
            shared += [c.entry, c.profile]
        shared += self._shared
        memo = {id(x): x for x in shared}
        # big lists of immutable things: a shallow copy is a full copy (and far quicker)
        for lst in (self._first_arrival, self.events, self._samples):
            memo[id(lst)] = lst[:]
        for rng in (self.rng, self.control.rng):
            memo[id(rng)] = _copy_rng(rng)
        return copy.deepcopy(self, memo)

    def run(self, until: float | None = None) -> None:
        while not self.finished and (until is None or self.t < until):
            self.step()


def new_seed() -> int:
    """A fresh race seed (from the OS), short enough to read off the screen and type back in."""
    return random.SystemRandom().randrange(1, 1_000_000)


def fmt_lap(t: float | None) -> str:
    if t is None:
        return "-"
    m, s = divmod(t, 60)
    return f"{int(m)}:{s:06.3f}"


def fmt_gap(r: dict, interval: bool = False) -> str:
    if r["status"] == DNF:
        return "OUT"
    if r.get("pit"):
        return "PIT"
    if r["pos"] == 1:
        return "INTERVAL" if interval else "LEADER"
    if r["laps_down"]:
        return f"+{r['laps_down']} LAP" + ("S" if r["laps_down"] > 1 else "")
    v = r["interval"] if interval else r["gap"]
    return "-" if v is None else f"+{v:.3f}"
