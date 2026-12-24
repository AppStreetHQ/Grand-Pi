"""FormulaZero command line.

    python -m formulazero sim   [--track neon-strip] [--laps N (20)] [--seed S (random)] [--speed X | --fast] [--every SEC]
    python -m formulazero batch [--track ID] [--races N] [--laps N] [--seed S]
    python -m formulazero season [status|next|run|reset] [--season season-1] [--laps N] [--seed S]
    python -m formulazero sound [--wav race.wav] [--track ID] [--seconds 60] [--skip SEC]   (grandstand sound, headless)
    python -m formulazero web   [--port N] [--track ID] [--speed X]   (web pages, races headless)
    python -m formulazero track check [ID ...]
    python -m formulazero track info  [ID ...]
"""
from __future__ import annotations

import argparse
import statistics
import sys
import time
from collections import defaultdict

from .sim.entities import default_entries
from .sim.physics import lap_time, speed_profile
from .sim.race import DNF, FINISHED, Race, fmt_gap, fmt_lap
from .sim.track import list_tracks, load_track, watched_laps

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
PURPLE = "\033[38;2;190;110;255m"
YELLOW = "\033[38;2;255;230;90m"
RED = "\033[38;2;240;80;80m"
GREEN = "\033[38;2;60;230;120m"


def _rgb(hexcol: str) -> str:
    r, g, b = (int(hexcol[i:i + 2], 16) for i in (1, 3, 5))
    return f"\033[38;2;{r};{g};{b}m"


def _colour_ok() -> bool:
    return sys.stdout.isatty()


def render_tower(race: Race, interval: bool, colour: bool, events: int = 6) -> str:
    c = (lambda code: code) if colour else (lambda code: "")
    out = []
    lap = race.leader_lap()
    mode = "INT" if interval else "GAP"
    flag = "CHEQUERED" if race.chequered else "GREEN"
    out.append(f"{c(BOLD)}{race.track.name.upper()}{c(RESET)}   LAP {c(YELLOW)}{lap}/{race.laps}{c(RESET)}"
               f"   {c(DIM)}t={race.t:7.1f}s  {flag}  {mode}{c(RESET)}")
    out.append(f"{'':>2}  {'':1} {'DRV':<4} {'TEAM':<20} {mode:>9}  {'LAST':>9}  {'BEST':>9}")
    for r in race.tower():
        out_txt = r["status"] == DNF
        team_bar = c(_rgb(r["colour"])) + "▌" + c(RESET)
        gap = fmt_gap(r, interval)
        fl = f" {c(PURPLE)}FL{c(RESET)}" if r["fastest"] else ""
        line = (f"{r['pos']:>2}  {team_bar} {c(DIM) if out_txt else c(BOLD)}{r['code']:<4}{c(RESET)} "
                f"{r['team'][:20]:<20} {c(RED) if out_txt else ''}{gap:>9}{c(RESET)}  "
                f"{fmt_lap(r['last_lap']):>9}  {fmt_lap(r['best_lap']):>9}{fl}")
        out.append(line)
    if race.fastest:
        ft, num, flap = race.fastest
        out.append(f"{c(PURPLE)}FL{c(RESET)} {race.car(num).code} {fmt_lap(ft)} (lap {flap})")
    out.append("")
    for ev in race.events[-events:]:
        m, s = divmod(int(ev.t), 60)
        out.append(f"{c(DIM)}{m:02d}:{s:02d}{c(RESET)} {ev.text}")
    return "\n".join(out)


def render_results(race: Race, colour: bool) -> str:
    c = (lambda code: code) if colour else (lambda code: "")
    out = [f"{c(BOLD)}RESULTS: {race.track.name.upper()} ({race.laps} laps, seed {race.seed}){c(RESET)}",
           f"{'POS':>3}  {'DRIVER':<18} {'TEAM':<20} {'LAPS':>4} {'TIME/GAP':>11} {'BEST':>9} {'PTS':>3}"]
    for r in race.results():
        if r["status"] == FINISHED and r["pos"] == 1:
            car = race.car(r["number"])
            m, s = divmod(car.finish_time, 60)
            tg = f"{int(m)}:{s:06.3f}"
        elif r["status"] == DNF:
            tg = "DNF"
        else:
            tg = fmt_gap(r)
        fl = f" {c(PURPLE)}FL{c(RESET)}" if r["fastest"] else ""
        note = f"  {c(DIM)}{r['dnf_reason']}{c(RESET)}" if r["dnf_reason"] else ""
        out.append(f"{r['pos']:>3}  {c(_rgb(r['colour']))}▌{c(RESET)}{r['name'][:17]:<17} {r['team'][:20]:<20} "
                   f"{r['laps']:>4} {tg:>11} {fmt_lap(r['best_lap']):>9} {r['points']:>3}{fl}{note}")
    return "\n".join(out)


DEFAULT_LAPS = 20    # sim; display/web/season use the track's show_laps (else 20); batch the full distance


def cmd_sim(args) -> int:
    track = load_track(args.track)
    race = Race(track, default_entries(), laps=args.laps, seed=args.seed, hz=args.hz, grid=args.grid)
    colour = _colour_ok() and not args.no_colour
    live = not args.quiet
    next_show = 0.0
    wall0 = time.monotonic()
    while not race.finished:
        race.step()
        if args.speed and not args.fast:
            ahead = race.t / args.speed - (time.monotonic() - wall0)
            if ahead > 0.02:
                time.sleep(ahead)
        if live and race.t >= next_show:
            next_show += args.every
            interval = int(race.t // 60) % 2 == 1      # tower toggles GAP / INT every 60 s
            frame = render_tower(race, interval, colour)
            sys.stdout.write(("\033[H\033[2J" if colour else "\n") + frame + "\n")
            sys.stdout.flush()
    if live:
        sys.stdout.write(("\033[H\033[2J" if colour else "\n") + render_tower(race, False, colour, events=10) + "\n\n")
    print(render_results(race, colour))
    print(f"\n{race.t:.1f} s of racing simulated in {time.monotonic() - wall0:.1f} s")
    return 0


def cmd_batch(args) -> int:
    track = load_track(args.track)
    entries = default_entries()
    fin = defaultdict(list)
    wins, podiums, dnfs, pts, best = defaultdict(int), defaultdict(int), defaultdict(int), defaultdict(int), defaultdict(list)
    overtakes, lapped1, lapped2, spread, winner_gap = [], [], [], [], []
    zone_tot: dict[str, list] = {}
    zone_info = []
    t0 = time.monotonic()
    for k in range(args.races):
        race = Race(track, entries, laps=args.laps, seed=args.seed + k, hz=args.hz, grid=args.grid)
        race.run()
        overtakes.append(sum(1 for e in race.events if e.kind == "overtake"))
        zone_info = race.zones
        for z, (att, ok) in zip(race.zones, race.zone_stats):
            t = zone_tot.setdefault(z.name, [0, 0])
            t[0] += att
            t[1] += ok
        res = race.results()
        lapped1.append(sum(1 for r in res if r["status"] == FINISHED and r["laps_down"] == 1))
        lapped2.append(sum(1 for r in res if r["status"] == FINISHED and r["laps_down"] >= 2))
        fin_gaps = [r["gap"] for r in res if r["status"] == FINISHED and not r["laps_down"] and r["gap"] is not None]
        spread.append(max(fin_gaps) if fin_gaps else 0.0)
        winner_gap.append(fin_gaps[1] if len(fin_gaps) > 1 else 0.0)
        for r in race.results():
            code = r["code"]
            fin[code].append(r["pos"])
            pts[code] += r["points"]
            wins[code] += r["pos"] == 1
            podiums[code] += r["pos"] <= 3
            dnfs[code] += r["status"] == DNF
            if r["best_lap"]:
                best[code].append(r["best_lap"])
        sys.stderr.write(f"\rrace {k + 1}/{args.races}")
    sys.stderr.write("\n")
    team = {e.driver.code: e.team.name for e in entries}
    rows = sorted(fin, key=lambda c: (-pts[c], statistics.mean(fin[c])))
    print(f"BATCH: {track.name} x{args.races} races, {args.laps or track.default_laps} laps "
          f"({time.monotonic() - t0:.0f} s), grid: {args.grid}")
    print(f"per race: overtakes {statistics.mean(overtakes):.0f}, lapped once {statistics.mean(lapped1):.1f}, "
          f"lapped 2+ {statistics.mean(lapped2):.2f}, winning margin {statistics.mean(winner_gap):.1f} s, "
          f"last car on lead lap {statistics.mean(spread):.1f} s")
    print("overtaking zones (per race):")
    print(f"  {'ZONE':<4} {'SPEED KM/H':>11} {'RUN-UP':>7} {'RATING':>6} {'TRIES':>6} {'PASSES':>6} {'SUCCESS':>7}")
    for z in zone_info:
        att, ok = zone_tot[z.name]
        print(f"  {z.name:<4} {z.v_entry * 3.6:>4.0f}->{z.v_apex * 3.6:<4.0f}  {z.run_m:>5.0f} m {z.rating:>6.2f} "
              f"{att / args.races:>6.1f} {ok / args.races:>6.1f} {(ok / att * 100 if att else 0):>6.0f}%")
    print(f"{'DRV':<4} {'TEAM':<20} {'PTS':>5} {'AVG':>5} {'WIN':>4} {'POD':>4} {'DNF':>4} {'BEST LAP':>9}")
    for code in rows:
        bl = min(best[code]) if best[code] else None
        print(f"{code:<4} {team[code][:20]:<20} {pts[code]:>5} {statistics.mean(fin[code]):>5.1f} "
              f"{wins[code]:>4} {podiums[code]:>4} {dnfs[code]:>4} {fmt_lap(bl):>9}")
    return 0


def render_standings(champ, colour: bool) -> str:
    c = (lambda code: code) if colour else (lambda code: "")
    nxt = champ.next_round()
    head = (f"after round {champ.done}/{champ.total}" if champ.done else "no rounds raced yet")
    out = [f"{c(BOLD)}{champ.season.name.upper()} STANDINGS{c(RESET)}  {c(DIM)}{head}{c(RESET)}"]
    if champ.rounds:
        out.append(c(DIM) + "  ".join(f"R{r['round']} {r['name']} (seed {r['seed']})" for r in champ.rounds) + c(RESET))
    out.append("")
    out.append(f"{'POS':>3}  {'DRIVER':<18} {'TEAM':<20} {'PTS':>4} {'WINS':>4}  "
               + " ".join(f"R{i + 1:<2}" for i in range(champ.done)))
    for s in champ.drivers():
        res = " ".join(f"{(str(p) if p else 'DNF'):>3}" for p in s.results)
        arrow = f" {GREEN}▲{s.moved}{RESET}" if s.moved > 0 and colour else (f" {RED}▼{-s.moved}{RESET}" if s.moved < 0 and colour else "")
        out.append(f"{s.pos:>3}  {c(_rgb(s.colour))}▌{c(RESET)}{s.name[:17]:<17} {s.team[:20]:<20} "
                   f"{c(YELLOW)}{s.points:>4}{c(RESET)} {s.wins:>4}  {res}{arrow}")
    out.append("")
    out.append(f"{'POS':>3}  {'CONSTRUCTOR':<39} {'PTS':>4} {'WINS':>4}")
    for s in champ.constructors():
        out.append(f"{s.pos:>3}  {c(_rgb(s.colour))}▌{c(RESET)}{s.name[:38]:<38} {c(YELLOW)}{s.points:>4}{c(RESET)} {s.wins:>4}")
    out.append("")
    if nxt:
        out.append(f"next: round {nxt[0]}, {load_track(nxt[1]).name}")
    elif champ.rounds:
        d, t = champ.drivers()[0], champ.constructors()[0]
        out.append(f"{c(BOLD)}CHAMPIONS: {d.name} ({d.points} pts) and {t.name} ({t.points} pts){c(RESET)}")
    return "\n".join(out)


def cmd_season(args) -> int:
    from .sim.championship import Championship
    champ = Championship.load(args.season)
    colour = _colour_ok() and not args.no_colour
    if args.action == "reset":
        champ.reset()
        print(f"{champ.season.name}: progress cleared ({champ.path})")
        return 0
    if args.action in ("next", "run"):
        todo = 1 if args.action == "next" else champ.total - champ.done
        for k in range(todo):
            nxt = champ.next_round()
            if nxt is None:
                print("The season is over (fz season reset to start again).")
                break
            rnd, tid = nxt
            t = load_track(tid)
            race = Race(t, champ.entries(), laps=watched_laps(t, args.laps),
                        seed=args.seed if (args.seed is not None and k == 0) else None, hz=args.hz)
            sys.stderr.write(f"round {rnd}/{champ.total}: {race.track.name}, {race.laps} laps, seed {race.seed}...")
            sys.stderr.flush()
            race.run()
            sys.stderr.write("\n")
            champ.record(race)
            print(render_results(race, colour))
            print()
    print(render_standings(champ, colour))
    return 0


def cmd_track(args) -> int:
    ids = args.ids or list_tracks()
    entries = default_entries()
    rc = 0
    for tid in ids:
        t = load_track(tid)
        issues = t.check()
        min_r = min(t.radius_at(i) for i in range(t.n))
        print(f"{t.id}: {t.name} v{t.version}  {t.length / 1000:.3f} km  {t.direction}  "
              f"tightest radius {min_r:.0f} m  laps {t.default_laps}")
        if args.action == "info":
            laps = sorted((lap_time(speed_profile(t, e.team.physics(), 852.5, e.driver.corner_skill,
                                                  e.driver.brake_skill)), e.driver.code) for e in entries)
            print(f"  ideal lap (mid fuel): fastest {laps[0][1]} {fmt_lap(laps[0][0])}, "
                  f"slowest {laps[-1][1]} {fmt_lap(laps[-1][0])}  spread {(laps[-1][0] / laps[0][0] - 1) * 100:.2f}%")
            from .sim.zones import find_zones, reference_profile
            zones, _ = find_zones(reference_profile([speed_profile(t, e.team.physics(), 852.5, e.driver.corner_skill,
                                                                   e.driver.brake_skill) for e in entries]))
            for z in zones:
                print(f"  {z.name}: {z.v_entry * 3.6:.0f} -> {z.v_apex * 3.6:.0f} km/h after {z.run_m:.0f} m run-up, "
                      f"overtaking rating {z.rating:.2f}")
        for msg in issues:
            print(f"  ! {msg}")
            rc = 1
        if not issues:
            print("  ok")
    return rc


def cmd_display(args) -> int:
    try:
        from .render import app
    except ImportError as e:  # pragma: no cover
        print(f"The display needs pygame-ce: pip install pygame-ce ({e})")
        return 1
    if args.shots:
        times = [float(x) for x in args.shots.split(",")]
        for p in app.screenshots(args.track, times, args.out, laps=args.laps, seed=args.seed, grid=args.grid):
            print(p)
        return 0
    return app.run(args.track, laps=args.laps, seed=args.seed, speed=args.speed, fullscreen=args.fullscreen,
                   loop=args.loop, grid=args.grid, show_fps=args.fps, max_fps=args.max_fps,
                   season=args.season, web_port=None if args.no_web else (args.port or 0),
                   sound=not args.no_sound, sound_device=args.sound_device,
                   sound_workers=args.sound_workers)


def cmd_sound(args) -> int:
    from .audio import engine, player
    engine.set_vary(args.vary)
    player.render_race(args.wav, args.track, args.seconds, args.seed, args.skip, args.laps)
    return 0


def cmd_web(args) -> int:
    from .web import headless
    return headless.run(port=args.port, track=args.track, laps=args.laps, seed=args.seed, speed=args.speed,
                        season=args.season)


def cmd_bake(args) -> int:
    import os
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    import pygame
    from .render.venue import background
    pygame.display.init()
    pygame.font.init()
    for tid in args.ids or list_tracks():
        background(load_track(tid), rebake=True)
        print(f"baked tracks/{tid}/background.png")
        if args.hd:
            from .render.trackhd import bake_shipped
            for scale in args.hd:
                print(f"baked {bake_shipped(load_track(tid), scale)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="formulazero", description="FormulaZero race simulator")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("sim", help="run one race headless with a live terminal leaderboard")
    s.add_argument("--track", default="neon-strip")
    s.add_argument("--laps", type=int, default=DEFAULT_LAPS)
    s.add_argument("--seed", type=int, default=None, help="default: a new random race each time")
    s.add_argument("--hz", type=int, default=50)
    s.add_argument("--grid", default="quali", choices=["quali", "pace", "random"], help="grid order (default: quali, a one-lap shootout per car; pace = ideal lap + noise)")
    s.add_argument("--speed", type=float, default=20.0, help="times real time (default 20x)")
    s.add_argument("--fast", action="store_true", help="as fast as possible")
    s.add_argument("--every", type=float, default=2.0, help="refresh the tower every N sim seconds")
    s.add_argument("--quiet", action="store_true", help="no live tower, results only")
    s.add_argument("--no-colour", action="store_true")
    s.set_defaults(func=cmd_sim)

    b = sub.add_parser("batch", help="run many races and summarise (for balancing)")
    b.add_argument("--track", default="neon-strip")
    b.add_argument("--races", type=int, default=20)
    b.add_argument("--laps", type=int, default=None, help="default: full race distance")
    b.add_argument("--seed", type=int, default=1)
    b.add_argument("--hz", type=int, default=25)
    b.add_argument("--grid", default="pace", choices=["quali", "pace", "random"])
    b.set_defaults(func=cmd_batch)

    se = sub.add_parser("season", help="championship: standings, race the next round(s) headless, reset")
    se.add_argument("action", nargs="?", default="status", choices=["status", "next", "run", "reset"])
    se.add_argument("--season", default="season-1")
    se.add_argument("--laps", type=int, default=None, help="default: the track's show_laps, else 20")
    se.add_argument("--seed", type=int, default=None, help="seed for the next round (default random)")
    se.add_argument("--hz", type=int, default=50)
    se.add_argument("--no-colour", action="store_true")
    se.set_defaults(func=cmd_season)

    t = sub.add_parser("track", help="validate or describe tracks")
    t.add_argument("action", choices=["check", "info"])
    t.add_argument("ids", nargs="*")
    t.set_defaults(func=cmd_track)

    dsp = sub.add_parser("display", help="show the race on screen (pygame-ce)")
    dsp.add_argument("--track", default="neon-strip")
    dsp.add_argument("--laps", type=int, default=None, help="default: the track's show_laps, else 20")
    dsp.add_argument("--seed", type=int, default=None,
                     help="default: a new random race each time; give one to replay a race")
    dsp.add_argument("--max-fps", type=int, default=30, help="frame rate cap (try 60 on a 60 Hz screen)")
    dsp.add_argument("--speed", type=float, default=1.0, help="times real time (UP/DOWN keys change it)")
    dsp.add_argument("--grid", default="quali", choices=["quali", "pace", "random"])
    dsp.add_argument("--fullscreen", action="store_true")
    dsp.add_argument("--loop", action="store_true", help="start another race after the results")
    dsp.add_argument("--fps", action="store_true", help="show frame rate")
    dsp.add_argument("--season", nargs="?", const="season-1", default=None,
                     help="championship mode: race the season's rounds in order with standings (default season-1)")
    dsp.add_argument("--shots", default="", help="headless: comma-separated race times to screenshot")
    dsp.add_argument("--out", default=".", help="screenshot folder")
    dsp.add_argument("--port", type=int, default=None,
                     help="web pages port (default: 80 and 8080, or 8080 alone if 80 isn't allowed)")
    dsp.add_argument("--no-web", action="store_true", help="don't serve the web pages")
    dsp.add_argument("--no-sound", action="store_true", help="no engine sound (M key mutes it while running)")
    dsp.add_argument("--sound-device", default=None, help="ALSA device for the sound (aplay -L lists them); default: HDMI on the Pi")
    dsp.add_argument("--sound-workers", type=int, default=None,
                     help="extra processes sharing the engine sound's synthesis (default: 2 on the Pi's 4 cores, 0 on a Mac)")
    dsp.set_defaults(func=cmd_display)

    snd = sub.add_parser("sound", help="headless: write what the grandstand hears of a race to a WAV file")
    snd.add_argument("--wav", default="race.wav")
    snd.add_argument("--track", default="neon-strip")
    snd.add_argument("--seconds", type=float, default=60.0)
    snd.add_argument("--seed", type=int, default=1)
    snd.add_argument("--skip", type=float, default=0.0, help="start this many race seconds in (no grid)")
    snd.add_argument("--laps", type=int, default=None)
    snd.add_argument("--vary", default=None, help='variation knobs, e.g. "lifts=0,wander=0.5" (see audio/engine.py VARY)')
    snd.set_defaults(func=cmd_sound)

    wb = sub.add_parser("web", help="the web pages with races run headless (no screen needed)")
    wb.add_argument("--port", type=int, default=None, help="default: 80 and 8080, or 8080 alone")
    wb.add_argument("--track", default=None, help="start a race on this track straight away")
    wb.add_argument("--laps", type=int, default=None, help="default: the track's show_laps, else 20")
    wb.add_argument("--seed", type=int, default=None)
    wb.add_argument("--speed", type=float, default=1.0, help="times real time")
    wb.add_argument("--season", default="season-1", help="the championship the pages show")
    wb.set_defaults(func=cmd_web)

    bk = sub.add_parser("bake", help="(re)bake venue backgrounds to tracks/<id>/background.png")
    bk.add_argument("ids", nargs="*")
    bk.add_argument("--hd", type=float, nargs="*", default=[4.0],
                    help="also bake the hi-res track surface at these screen scales (default 4 = 1080p)")
    bk.set_defaults(func=cmd_bake)

    args = p.parse_args(argv)
    return args.func(args)
