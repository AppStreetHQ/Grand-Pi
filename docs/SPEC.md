# Grand Pi v1 spec (agreed 2026-12-16)

## Concept
Watch a fictional, grand prix style season play out on screen over HDMI. Teams, drivers, tracks, seasons and races are configured and started from a web admin page. Primary target: Raspberry Pi Zero 2 W. Development and testing on macOS first.

## Data model: library + seasons
- **Library**: teams, drivers and tracks exist independently and can be swapped in and out.
- **Season**: 11 teams × 2 drivers (22 cars), assigned per season from the library. The calendar is picked from library tracks. Traits are snapshotted at season start, so later library edits don't rewrite history.
- **Race**: uses the season line-up by default, with one-off swaps allowed. Races are seeded, so they are deterministic and replayable.
- **Championship**: Drivers' and Constructors' standings with points for the top ten.
- Everything is fictional, with a grand prix feel. The seed data is 11 teams, 22 drivers and 3 original venues.

## Track storage
- Each track is a folder in `tracks/<id>/`, and the folder is the source of truth. SQLite only indexes it.
- Files: `track.json`, `background.png` (480×270, drawn under the cars), an optional `foreground.png` (drawn over the cars), optional `anim/` sprite sheets, `pit.png` (v2) and `preview.png`.
- `track.json` (versioned schema): `id`, `name`, `schema`, `version`, `vibe` (time of day, palette).
- Geometry: a closed centreline in metres, authored as Catmull-Rom control points with the S/F line first and resampled every 1 m with smoothed curvature. Plus `direction` (cw/ccw), track width and grip. A segment-list form (straights and arcs) can be added later if hand-authoring needs it. The renderer projects the same centreline to pixels, so the sim and the picture always agree.
- Racing data: `sectors`, `start_finish_m`, `grid` (slots, spacing, stagger), `default_laps`, an optional `pit_lane`, and `render` (origin, rotation, px_per_m, scale override).
- `grandpi track check` validates closure, on-screen fit and minimum section spacing, then renders the preview. The admin can import a track as a zip.
- Season snapshots record track id, version and content hash.

## Sim (core model, the v1 focus)
- Decoupled from rendering: 50 Hz fixed step in real units (metres, seconds). Times are kept to the millisecond, with 3 sectors and personal-best and overall-best (purple) splits.
- Track: a metre-based centreline with curvature sampled every metre, and direction set per track (clockwise by default).
- **Pit-ready (no pits in v1):** the `track.json` schema has an optional `pit_lane` block (entry and exit distances, lane path, speed limit, garage slots) and the art pipeline leaves a pit layer. The car state machine has a pit state, so v2 pit stops slot in without schema or engine rework. v1 venues don't draw a pit lane.
- Point-mass speed profile: corner speed comes from grip, downforce and radius. Straight-line speed comes from power and drag. Braking zones come from deceleration limits.
- Car traits: power, drag, downforce, mechanical grip, braking, reliability.
- Driver traits: skill per corner type, braking, consistency, racecraft, error rate.
- Variation: lap-to-lap noise, fuel burn-off, tyre degradation, dirty air within about 1 s. Overtakes resolve at braking zones from the speed delta against the defender's racecraft. Incidents and DNFs come from reliability and error rate.
- The sim can run headless and faster than real time, for balancing.

## Screen (pixel art overview)
- 480×270 internal resolution, integer-scaled to 1080p, at 30 fps. pygame-ce on SDL2, using KMS/DRM on the Pi and a window on the Mac.
- Scale: cars are single-seater silhouettes about 12×7 px (front and rear wings, four exposed wheels, sidepods, helmet). Each driver has a helmet colour (a library driver attribute) shown on the helmet and the airbox T-cam, so team-mates can be told apart from above. The admin warns if team-mates or the livery clash and the track is about 14 px wide, chosen for readable liveries and visible battles on a TV across the room. Track layouts need enough spacing between sections for that width. Cars use pre-drawn rotation sprites (16–32 angles) rather than runtime rotation. The scale is a renderer setting and can be overridden per venue.
- The whole track is visible, with per-venue pixel-art scenery and a background baked once per race. The first venue is **Neon Strip GP**.
- Bold chequered start/finish line with a gantry and grid slots.
- Timing tower: position, team colour, code, and a timing column that toggles between GAP to leader and INTERVAL to the car ahead about every 60 s. It also shows position-change arrows, a purple **FL** tag for the fastest lap, and OUT for retirements.
- Ticker: templated **text commentary** driven by sim events.
- Screens: idle, grid, race, flag, results, standings.

## Admin
- FastAPI with Jinja and htmx, backed by SQLite. LAN-only, with no auth.
- Library management, season setup and calendar, race start/pause/abort, results and standings.
- **Live timing page** while a race runs: the timing tower (position, driver, team, gap/interval, last lap, best lap, sectors, FL) pushed by Server-Sent Events at about 2 Hz. It's text only, with no track view, so it's cheap on the Pi.

## Platform
- Python 3 and a single process: pygame on the main thread, uvicorn in a background thread. Deployed as a systemd unit.
- Budgets: 30 fps and under about 150 MB of memory. A debug overlay shows frame time and memory, and a throttled single-core mode on the Mac gives an early warning of anything that won't fit on the Zero.

## Later (v2+)
Car setup per track (downforce vs top speed), tyre and pit strategy, qualifying, spoken commentary (pre-generated clips over HDMI audio), optional LLM colour commentary, weather, a live web track view.

Mock-ups: `/mnt/project-files/mockups/`.
