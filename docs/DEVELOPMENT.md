# Running, developing and tuning FormulaZero

To put it on a Raspberry Pi, start with the [README](../README.md). [SPEC.md](SPEC.md) is the original v1 plan;
the project has moved on since, so trust this page and the code where they differ.

## Running it without a Pi

Python 3.10+ and no dependencies for the sim:

```sh
python3 -m formulazero sim                      # Neon Strip, full distance, live tower at 20x real time
python3 -m formulazero sim --track grauwald-ring --laps 10 --seed 42 --speed 50
python3 -m formulazero sim --track harbour       # Moneyco GP: tight harbour street circuit
python3 -m formulazero sim --track boulevard     # Blaze Bay GP: long seafront straight, twisty old town
python3 -m formulazero sim --track airfield      # Drizzleton GP: fast old-airfield circuit
python3 -m formulazero sim --track hills         # Hanami Hills GP: figure-eight with a crossover bridge
python3 -m formulazero sim --track moon          # Moonaco GP: on the Moon, low gravity and thin air
python3 -m formulazero sim --track park          # Gran Premio Fulmine: temple of speed in a wooded royal park, chicanes, the old banked oval in the trees
python3 -m formulazero sim --track oval          # Liberty 400: superspeedway at dusk
python3 -m formulazero sim --track sleigh        # North Pole GP: reindeer and sleighs, a special event
python3 -m formulazero sim --fast --quiet       # just the results
python3 -m formulazero batch --races 20 --laps 15   # balancing: points/wins/podiums over many seeds
python3 -m formulazero season                   # championship standings so far
python3 -m formulazero season next              # race the next round headless and record it (run = all the rest)
python3 -m formulazero season reset             # start the championship again
python3 -m formulazero track check              # validate every track folder
python3 -m formulazero track info               # lengths, ideal lap times, car spread
```

### Tests

Some tests use pytest, so run them all with it (in the virtual environment from the next section):

```sh
.venv/bin/pip install pytest && .venv/bin/python -m pytest tests
```

### The race display

```sh
python3 -m venv .venv && .venv/bin/pip install pygame-ce numpy segno
.venv/bin/python -m formulazero display                     # Neon Strip in a window, real time
.venv/bin/python -m formulazero display --track grauwald-ring --laps 10 --speed 4 --fps
.venv/bin/python -m formulazero display --fullscreen --loop  # what the Pi runs: race after race
.venv/bin/python -m formulazero display --fullscreen --season  # the championship, round after round
```

Keys: SPACE pause, UP/DOWN double/halve the speed, M mute, R new race, N next screen (season), F fullscreen, Q quit.

### Sound
The race as heard from a seat in the grandstand at the start/finish line (`FZ_SOUND_SEAT=exit` moves it
beside a slow corner's exit, or give a lap distance in metres) (`formulazero/audio/`):
every car's engine is synthesised live (no samples), with its own 8-speed gearbox, Doppler shift
from its speed towards or away from the seat, stereo position, distance loss (far cars are a duller
hum) and a slap-back echo off the stand roof. Grid idle and throttle blips, revs held for the lights,
the launch. The Safety Car is a lower flat-six. On the Moon (no air) only a low ground-borne rumble as buggies pass, felt through the stand, and the spectator dome's faint hum.
It runs as its own process and plays through `aplay` (alsa-utils: HDMI on the
Pi), or pygame's mixer on a Mac. Needs numpy. `--no-sound` turns it off; `--sound-device` picks an ALSA
device. `python -m formulazero sound --wav race.wav --track neon-strip --seconds 60` writes what the
seat hears of a headless race to a file, for tuning by ear. The knobs are at the top of `audio/engine.py`;
the variation ones (`VARY`: team_timbre, team_ratios, shift_points, wander, lifts, lateral; 0 = off, the default; 1 = full)
can be set without editing: `FZ_SOUND_VARY="lifts=0,wander=0.5"` (display too) or `fz sound --vary ...`.

### Web pages
The display also serves web pages on the LAN on port 80 and 8080 (on the Pi: `http://<hostname>.local/`).
If port 80 isn't allowed (no `ip_unprivileged_port_start` sysctl, see the README, or a Mac) it logs that and
uses 8080 alone; `--port N` serves on N only:
- **Live timing**: the timing tower in the browser (gap/interval, last and best lap, sector blocks,
  fastest lap, race control messages), pushed about twice a second. Pause and speed buttons.
- **Championship**: Drivers' and Constructors' standings, calendar and each round's results, and a
  button to start the next round.
- **Start a race**: a one-off race at any venue (laps, seed, grid order). It never counts for the
  championship; the next round carries on when it's started from the web page (or `--season` at boot).

`--port N` changes the port and `--no-web` turns them off. `python -m formulazero web` serves the same
pages with races run headless (no screen or pygame needed), handy for working on the pages.
Standard library only (no web framework), to stay light on the Pi Zero 2 W.

The pages are served from inside the display process, so their work comes out of the TV's frame time. One
thread sends every live stream to every viewer (`web/cast.py`: each message packed once, slow viewers skip to
the newest), pictures are encoded without stopping the race (`web/png.py`), and answers read from files are kept
until a file changes. Places for outside viewers are set by `GUEST_LIMITS` in `web/server.py`.

### Championship
`data/seasons/season-1.json` holds the line-up and calendar (nine venues; North Pole GP is a special event outside it). Points are
25-18-15-12-10-8-6-4-2-1 plus 1 for the fastest lap if that driver finishes in the top ten; ties are
split on countback (most wins, then most 2nds...). Progress is saved after every round to
`~/.local/share/formulazero/seasons/<id>.json` (outside the repo, so updates never wipe it; `FZ_DATA`
overrides), with each round's seed so it can be replayed. In `--season` mode each round shows its
results for 30 s, then the Drivers' and Constructors' standings for 30 s, then the next venue; after
the last round the final standings and champions stay up. Pages and code can read it all with
`Championship.load("season-1").summary()` (formulazero/sim/championship.py).
Venue art is baked once to `tracks/<id>/background.png` (`python -m formulazero bake` to redo it);
drop in a hand-drawn PNG of the same size to replace it. The [README](../README.md) covers
starting the display at boot on a Pi.

Headless screenshots (for checking without a screen):
`python -m formulazero display --shots=-3,120,600 --out /tmp`

The live terminal tower toggles between GAP (to leader) and INT (to car ahead) every 60 s of race time,
and shows fastest lap (FL), retirements and the event feed that will drive the commentary ticker.

## Layout

```
formulazero/sim/track.py     track loading, 1 m resampling, curvature, sectors, validation
formulazero/sim/physics.py   point-mass car model -> per-metre speed profile
formulazero/sim/entities.py  library teams/drivers (0-100 ratings) -> physics/behaviour
formulazero/sim/race.py      race engine, timing, gaps, events, results
formulazero/cli.py           headless harness
data/library/                teams.json, drivers.json (fictional)
data/seasons/                season line-ups and calendars
tracks/<id>/track.json       one folder per venue (art layers to follow)
tracks/<id>/line.json        its racing line (tools/racing_lines.py: run it after changing a circuit's shape)
```

## Sim model in brief

- Tracks are closed centrelines in metres (Catmull-Rom control points, S/F line first), resampled
  every metre with smoothed curvature and three sectors.
- Each car+driver gets a speed profile: corner speed from grip and downforce, straights from
  power vs drag, braking zones from deceleration limits. Driver skill varies by corner speed
  class (slow/medium/fast) and braking.
- Rain (`sim/weather.py`): venues with a `weather.json` (`{"rain": chance per race}`) may get one
  shower, fixed by the seed. It sets how wet the track is; grip, slides, spins and the pit walls'
  tyre calls follow from that. It's drawn by `render/rain.py` (and by `view.html` on the web).
- Per-lap variation: driver consistency, fuel burn-off, tyre wear. Mistakes, crashes and
  mechanical failures come from driver composure and team reliability.
- Following cars lose grip in dirty air and gain in the tow. At each braking zone a close
  follower may have a look (more likely if racy, late in the race or fighting for the podium);
  the move sticks based on speed advantage and attacker overtaking vs defender defending.
  Failed moves can end in contact. Lapped cars yield to blue flags.
- Drivers: raw pace, slow/medium/fast corner strengths, braking, consistency, overtaking,
  defending, composure, pressure (choking when attacked or leading late), aggression
  (raciness: going for the win vs banking points) and starts.
- Grid: `--grid pace` (default, a noisy pace order standing in for qualifying) or `random`.
- Races default to 20 laps and a fresh random seed each time; the seed is printed and shown on
  the results screen. Pass `--seed N` to replay a race exactly (back-to-back testing).

Tuning constants live at the top of `formulazero/sim/race.py` and in the rating-to-physics
mappings in `formulazero/sim/entities.py`.
