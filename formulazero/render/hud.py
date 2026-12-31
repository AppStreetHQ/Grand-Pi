"""HUD: venue banner, timing tower, commentary ticker, start lights and results overlay."""
from __future__ import annotations

import logging
from pathlib import Path

import pygame

from ..sim.race import DNF, FINISHED, Race, fmt_gap, fmt_lap
from . import skyicon
from .radio import Radio
from .sprites import hex_rgb
from .venue import TRACK_W, W, H

log = logging.getLogger(__name__)

ASSETS = Path(__file__).resolve().parents[2] / "assets"

WHITE = (240, 240, 250)
DIMC = (110, 110, 130)
YELLOW = (255, 230, 90)
PURPLE = (150, 60, 230)
RED = (240, 80, 80)
ORANGE = (255, 150, 40)
GREEN = (60, 230, 120)
RAIN, WETC = (40, 110, 230), (50, 80, 140)            # weather label: raining / wet or drying
TYRE_WET, TYRE_INTER = (90, 160, 255), (60, 210, 120)
TYRE_METER = "side"            # "side": a small bar beside the letter drains; "fill": the letter itself drains
# Tower row columns, from the panel's left (Dec 25, Nige: even gaps, tyres clear of the sectors).
# Each item's left edge unless said: position (right edge), team stripe, driver code (at most
# CODE_MAX_W wide; helmet, damage and stop count follow the widest code), place-change arrow,
# FL badge, sector blocks (3.5 wide, 4.25 apart), tyre-life bar, tyre letter (centre). The gap or
# interval is right-aligned at pw - 5; the widest gap, +12.345, starts 2 px clear of a W.
COL_POS, COL_TEAM, COL_CODE, CODE_MAX_W = 13.0, 15.5, 19.5, 21.0
COL_ARROW, COL_FL, COL_SECTORS = 59.5, 65.5, 80.5
TYRE_BAR_X, TYRE_X = 95.0, 101.0     # (with the bar, the letter starts 1.2 after it)
PANEL_DARK = (40, 42, 62)
TYRE_MARK = {"soft": ("S", (235, 72, 77)), "medium": ("M", (242, 201, 76)), "hard": ("H", (235, 235, 240)),
             "inter": ("I", TYRE_INTER), "wet": ("W", TYRE_WET)}   # timing tower: the tyres each car is on
# a carrot-stop venue (North Pole GP): the reindeer's feed in place of the tyres, and the same
# meter for how much puff is left (Nige: sugar lumps, carrots or oats)
FEED_MARK = {"soft": ("S", (240, 120, 180)), "medium": ("C", (242, 140, 40)), "hard": ("O", (214, 186, 130))}
PANEL = (14, 15, 30)
STRIPE = (18, 19, 38)
HILITE = (20, 60, 50)

TICKER_MIN_S = 3.5      # each commentary line stays up at least this long (real seconds)
TICKER_MAX_S = 20.0     # commentary lines clear after this long (real seconds)
TICKER_STALE_S = 12.0   # skip lines older than this (race seconds) when catching up
ARROW_S = 6.0           # how long position-change arrows show (race seconds)
SECTOR_GREEN = (40, 220, 90)
TOGGLE_S = 60.0         # GAP <-> INT


class Fonts:
    def __init__(self):
        f = ASSETS / "fonts"
        self.small = pygame.font.Font(str(f / "Silkscreen-Regular.ttf"), 8)
        self.bold = pygame.font.Font(str(f / "Silkscreen-Bold.ttf"), 8)
        self.big = pygame.font.Font(str(f / "Silkscreen-Bold.ttf"), 16)


_GLYPHS: dict = {}


def text(surf, font, s, colour, pos, right=False):
    # rendering text is the HUD's main cost on the Pi Zero; most strings repeat, so keep them
    key = (id(font), s, colour)
    img = _GLYPHS.get(key)
    if img is None:
        if len(_GLYPHS) > 3000:
            _GLYPHS.clear()
        img = _GLYPHS[key] = font.render(s, False, colour)
    x, y = pos
    if right:
        x -= img.get_width()
    surf.blit(img, (x, y))
    return img.get_width()


TOWER_ROWS = 5          # rows of the tower drawn per frame (see Hud.tower_parts)


class Ticker:
    """Turns sim events into a paced commentary line."""
    def __init__(self):
        self.seen = 0
        self.current = ""
        self.shown_at = -1e9

    def update(self, race: Race, now_real: float) -> str:
        if now_real - self.shown_at >= TICKER_MIN_S and self.seen < len(race.events):
            # take the next event that isn't stale
            while self.seen < len(race.events):
                ev = race.events[self.seen]
                self.seen += 1
                if ev.kind == "teamask":
                    continue           # heard on the team radio instead
                if race.t - ev.t <= TICKER_STALE_S or ev.kind in ("chequered", "result", "dnf", "stuck", "rain"):
                    self.current, self.shown_at = ev.text, now_real
                    break
        if self.current and now_real - self.shown_at > TICKER_MAX_S and not race.finished:
            self.current = ""      # old news: back to the lap / leader line
        return self.current


class Hud:
    def __init__(self, race: Race, round_no: int = 1, rounds: int = 1):
        self.race = race
        self.f = Fonts()
        scn = race.track.render.get("scenery", {})
        self.accent = hex_rgb(scn.get("accent", "#ff3cbe"))
        self.accent2 = hex_rgb(scn.get("accent2", "#3cdcff"))
        self.round_no, self.rounds = round_no, rounds
        self.ticker = Ticker()
        self.radio = Radio(race)
        self.radio_xy = self._radio_spot()
        self.prev_pos: dict[int, int] = {}
        self.moved: dict[int, tuple[int, float]] = {}   # number -> (+1 up / -1 down, race time)

    # ------------------------------------------------------------------ banner + ticker
    # Each piece draws on a hi-res Canvas (see canvas.py) in world coordinates; the display keeps
    # one texture per piece and redraws it only when what it shows changes.
    def banner_rect(self):
        return (0, 0, TRACK_W, 22)

    def banner(self, c):
        name = self.race.track.name.upper()
        w = c.size("code", name)
        c.rect((14, 14, 28), (4, 4, w + 10, 15))
        c.rect(self.accent, (4, 4, w + 10, 15), 1)
        c.text("code", name, (255, 255, 255), (9, 5), mid=11.5)

    def ticker_text(self, now_real) -> str:
        line = self.ticker.update(self.race, now_real)
        if not line:
            lead = self.race.order()[0]
            line = f"LAP {self.race.leader_lap()}/{self.race.laps}  {lead.code} LEADS"
        return line

    def ticker_rect(self):
        return (0, 248, TRACK_W, 22)

    def ticker_line(self, c, line):
        w = min(TRACK_W - 12, c.size("small", line) + 10)
        c.rect((14, 14, 28), (4, 252, w, 13))
        c.rect(self.accent2, (4, 252, w, 13), 1)
        c.text("small", line, (120, 240, 255), (9, 253), mid=258.5)

    RADIO_W, RADIO_H = 150, 24      # one line of message; two lines add 9 px
    def _radio_spot(self) -> tuple[int, int]:
        """Top-left of the radio box: the spot over the least circuit (ideally none), nearest the
        bottom-left, clear of the banner and the commentary ticker. Cached per track."""
        from ..cache import cached
        tr = self.race.track
        return cached("radio", (tr.id, tr.digest, self.RADIO_W, self.RADIO_H), self._find_radio_spot,
                      (__name__, "formulazero.render.venue", "formulazero.sim.track"))

    def _find_radio_spot(self) -> tuple[int, int]:
        from .venue import Projection
        tr = self.race.track
        proj = Projection(tr)
        pts = [proj.at(i)[:2] for i in range(0, tr.n, 8)]
        hw = proj.half_w + 2
        w, h = self.RADIO_W, self.RADIO_H + 9
        scn = tr.render.get("scenery", {})
        marks = []                      # landmarks the box must leave in view (x0, y0, x1, y1)
        if scn.get("chalet_px"):
            cx_, cy_ = scn["chalet_px"]
            marks.append((cx_ - 20, cy_ - 33, cx_ + 20, cy_ + 9))
        if scn.get("ferris_px"):
            fx_, fy_, fr_ = scn["ferris_px"]
            marks.append((fx_ - fr_ - 2, fy_ - fr_ - 2, fx_ + fr_ + 2, fy_ + fr_ + 6))
        if scn.get("funfair_px"):
            a_, b_, c_ = scn["funfair_px"]
            marks.append((a_ - 2, c_ - 10, b_ + 2, c_ + 3))
        if scn.get("base_px"):
            marks.append(tuple(scn["base_px"]))
        if scn.get("quarry_px"):
            marks.append(tuple(scn["quarry_px"]))
        if scn.get("villa_px"):
            vx0, vx1, vy = scn["villa_px"]
            marks.append((vx0 - 2, vy - 36, vx1 + 4, vy + 2))
        if scn.get("garden_px"):
            marks.append(tuple(scn["garden_px"]))
        if scn.get("colosseum_px"):
            cx_, cy_, crx_, cry_ = scn["colosseum_px"]
            marks.append((cx_ - crx_ - 2, cy_ - cry_ - 10, cx_ + crx_ + 4, cy_ + cry_ + 3))
        if scn.get("lake_px"):
            lx_, ly_, lrx_, lry_ = scn["lake_px"]
            marks.append((lx_ - lrx_ - 2, ly_ - lry_ - 2, lx_ + lrx_ + 2, ly_ + lry_ + 2))
        if scn.get("carpark_px"):
            marks.append(tuple(scn["carpark_px"]))
        if scn.get("pizza_px"):
            zx_, zy_ = scn["pizza_px"]
            marks.append((zx_ - 10, zy_ - 20, zx_ + 20, zy_ + 2))
        if scn.get("gelato_px"):
            gx_, gy_ = scn["gelato_px"]
            marks.append((gx_ - 8, gy_ - 15, gx_ + 18, gy_ + 2))
        if scn.get("tower_px"):
            tx_, ty_ = scn["tower_px"]
            marks.append((tx_ - 10, ty_ - 68, tx_ + 26, ty_ + 2))
        for mx0_, mx1_, my_ in scn.get("marquees_px", []):
            marks.append((mx0_ - 2, my_ - 22, mx1_ + 2, my_ + 2))
        if scn.get("oval_px"):
            ox0_, oy0_, ox1_, oy1_ = scn["oval_px"]
            marks.append((ox0_ - 2, oy0_ - 2, ox0_ + (oy1_ - oy0_) / 2 + 8, oy1_ + 2))
        if scn.get("banking_px"):
            from .scenery_park import banking_box
            marks.append(banking_box(scn["banking_px"]))
        if scn.get("monolith_px"):
            mx_, my_ = scn["monolith_px"]
            marks.append((mx_ - 12, my_ - 15, mx_ + 20, my_ + 8))
        if scn.get("rocket_px"):
            rx_, ry_ = scn["rocket_px"]
            marks.append((rx_ - 12, ry_ - 34, rx_ + 12, ry_ + 6))
        if scn.get("dish_px"):
            dx_, dy_ = scn["dish_px"]
            marks.append((dx_ - 12, dy_ - 28, dx_ + 18, dy_ + 4))
        best = None
        for y in range(24, 248 - h, 4):
            for x in range(4, TRACK_W - w - 4, 8):
                near = [(px, py) for px, py in pts if x - hw < px < x + w + hw and y - hw < py < y + h + hw]
                gs = tr.render.get("scenery", {}).get("grandstand_px")
                stand = bool(gs) and x < gs[1] + 2 and x + w > gs[0] - 2 and y < gs[2] + 4 and y + h > gs[2] - 12
                landmark = any(x < a1 and x + w > a0 and y < b1 and y + h > b0 for a0, b0, a1, b1 in marks)
                key = (len(near) + (50 if stand else 0) + (50 if landmark else 0), (x - 4) + (248 - h - y))
                if best is None or key < best[0]:
                    best = (key, (x, y))
        return best[1]

    def radio_msg(self, now_real):
        # the team radio is an extra: a fault in it is logged and skipped (the events it choked
        # on are passed over) rather than stopping the race on the TV
        try:
            return self.radio.update(now_real)
        except Exception:
            log.exception("team radio failed; skipping its pending events")
            self.radio.seen = len(self.race.events)
            self.radio.queue.clear()
            return None

    def radio_rect(self):
        x, y = self.radio_xy
        return (x - 1, y - 1, self.RADIO_W + 2, self.RADIO_H + 11)

    def radio_line(self, c, msg):
        """Team radio in its own box: a RADIO tag and the driver in team colours, then the line.
        A pit-wall message reads TEAM TO <driver>."""
        code, colour, line, team = msg
        col = hex_rgb(colour)
        x, y = self.radio_xy
        w, h = self.RADIO_W, self.RADIO_H
        # wrap the message onto (at most) two lines
        words, rows, cur = line.split(), [], ""
        for wd in words:
            t = (cur + " " + wd).strip()
            if c.size("small", t) > w - 8 and cur:
                rows.append(cur)
                cur = wd
            else:
                cur = t
        rows.append(cur)
        if len(rows) > 2:
            rows = [rows[0], " ".join(rows[1:])]
        h = h if len(rows) == 1 else h + 9
        c.rect((14, 14, 28), (x, y, w, h))
        c.rect(col, (x, y, w, h), 1)
        tag_w = c.size("bold", "RADIO") + 6
        c.rect((230, 230, 236), (x + 3, y + 3, tag_w, 9), radius=1)
        c.text("bold", "RADIO", (14, 14, 28), (x + 6, y), mid=y + 7.5)
        cx = x + 3 + tag_w + 4
        c.rect(col, (cx, y + 3.5, 1.5, 8))
        if team:
            cx += c.text("small", "TEAM TO", (170, 170, 200), (cx + 4, y), mid=y + 7.5) + 3
        c.text("code", code, (255, 255, 255), (cx + 4, y), mid=y + 7.5)
        for i, row in enumerate(rows):
            c.text("small", row, (255, 236, 160), (x + 4, y), mid=y + 17.5 + 9 * i)

    def replay_rect(self, pos, size):
        x, y = round(pos[0]), round(pos[1])
        return (x - 3, y - 3, size[0] + 6, size[1] + 6)

    def replay_frame(self, c, pos, size, flash: bool, why: str = ""):
        """Border and label for the replay inset, with a flashing R and what it's showing."""
        x, y = round(pos[0]), round(pos[1])
        w, h = size
        c.rect((14, 14, 28), (x - 2, y - 2, w + 4, h + 4), 2)
        c.rect(self.accent, (x - 1, y - 1, w + 2, h + 2), 1)
        label = why or "REPLAY"          # what it's showing: "FIO ^ TAN", "CONTACT MAI + TAN"...
        # driver codes get their team's colour bar in front (as in the tower), "^" is the tower's
        # green up-arrow for a pass
        team = {car.code: hex_rgb(car.entry.team.primary) for car in self.race.cars}
        gap, bar = 2.5, 3.0
        pieces = []                      # (kind, text, width)
        for tok in label.split(" "):
            if tok == "^":
                pieces.append(("arrow", tok, 4))
            elif tok in team:
                pieces.append(("code", tok, bar + c.size("bold", tok)))
            else:
                pieces.append(("text", tok, c.size("bold", tok)))
        lw = sum(p[2] for p in pieces) + gap * (len(pieces) - 1)
        c.rect((14, 14, 28), (x + 2, y + 2, 17 + lw, 11))
        if flash:
            c.rect((220, 30, 40), (x + 3, y + 3, 9, 9), radius=1)
            c.text("bold", "R", (255, 255, 255), (x + 7.5 - c.size("bold", "R") / 2, y), mid=y + 7.5)
        m, px = y + 7.5, x + 15
        for kind, tok, pw in pieces:
            if kind == "arrow":
                c.polygon(GREEN, [(px, m + 1.8), (px + 4, m + 1.8), (px + 2, m - 1.8)])
            elif kind == "code":
                c.rect(team[tok], (px, m - 3, 1.5, 6))
                c.text("bold", tok, (255, 255, 255), (px + bar, y), mid=m)
            else:
                c.text("bold", tok, (255, 255, 255), (px, y), mid=m)
            px += pw + gap

    # ------------------------------------------------------------------ tower
    def _track_moves(self, rows):
        t = self.race.t
        for r in rows:
            n, p = r["number"], r["pos"]
            old = self.prev_pos.get(n)
            if old is not None and old != p and r["status"] != DNF and t > 3:
                self.moved[n] = (1 if p < old else -1, t)
            self.prev_pos[n] = p

    def tower_rect(self):
        return (TRACK_W, 0, W - TRACK_W, H)

    def tower(self, c):
        for _ in self.tower_parts(c):
            pass

    def tower_parts(self, c):
        """Draws the tower a few rows at a time, pausing (yield) in between: all at once it takes
        the Pi the best part of a frame, four times a second, and the cars stutter."""
        race = self.race
        pw = W - TRACK_W
        X = TRACK_W
        c.fill(PANEL)
        c.line(self.accent, (X, 0), (X, H), 2)
        rows = race.tower()
        self._track_moves(rows)
        interval = int(race.t // TOGGLE_S) % 2 == 1 and not race.finished
        mode = "INT" if interval else "GAP"
        c.text("small", f"ROUND {self.round_no}/{self.rounds}", (150, 150, 190), (X + 6, 0), mid=5.5)
        c.text("bold", "LAP", WHITE, (X + 6, 0), mid=17)
        c.text("big", f"{race.leader_lap()}/{race.laps}", YELLOW, (X + 24, 0), mid=17)
        ctl = race.control
        yellow = ctl.neutralised or "Y" in ctl.flags()
        flag = (250, 250, 250) if race.chequered else ((255, 220, 0) if yellow else (40, 220, 90))
        c.rect(flag, (X + pw - 12, 4, 8, 8))
        if ctl.neutralised and not race.chequered:
            label = race.track.venue_text(
                {"VSC": "VSC", "VSC ENDING": "VSC END", "SC": "SC", "SC IN": "SC IN"}[ctl.mode])
            w = c.size("bold", label) + 6
            c.rect((255, 220, 0), (X + pw - 16 - w, 3.5, w, 9), radius=1)
            c.text("bold", label, (10, 10, 10), (X + pw - 13 - w, 0), mid=8)
        if race.chequered:
            for a in range(4):
                for b in range(4):
                    if (a + b) % 2:
                        c.rect((10, 10, 10), (X + pw - 12 + a * 2, 4 + b * 2, 2, 2))
        sky = race.sky                                    # the weather, while there is any
        if sky != "dry" and not race.finished:
            label = {"rain": "RAIN", "wet": "WET", "drying": "DRYING"}[sky]
            w = c.size("bold", label) + 6
            c.rect(RAIN if sky == "rain" else WETC, (X + pw - 4 - w, 14, w, 8.5), radius=1)
            c.text("bold", label, (255, 255, 255), (X + pw - 1 - w, 0), mid=18.2)
        if race.outlook and not race.finished:            # what the weather looks like doing
            skyicon.draw(c, race.outlook, X + 81, 13, PANEL, race.night)
        # gaps or intervals? The leader's row says (LEADER / INTERVAL), except while it's in the pits
        if rows and rows[0].get("pit"):
            c.text("small", mode, (150, 150, 190), (X + 58, 0), mid=5.5)
        c.line((50, 52, 80), (X + 4, 24), (X + pw - 4, 24))
        y0, rh = 27, 10
        # helmet dot and damage marker sit in fixed columns after the widest code in the field,
        # so they line up down the tower (capped so arrows/FL keep their own columns)
        hx = X + COL_CODE + min(CODE_MAX_W, max(c.size("code", car.code) for car in race.cars)) + 5.2
        for k, r in enumerate(rows):
            if k % TOWER_ROWS == 0:
                yield
            y = y0 + (r["pos"] - 1) * rh
            if y > H - 22:
                break
            n = r["number"]
            m = y + 6.5                                  # middle of the row
            mv = self.moved.get(n)
            fresh_up = mv and mv[0] > 0 and race.t - mv[1] < ARROW_S
            if fresh_up:
                c.rect(HILITE, (X + 2, y + 2, pw - 4, rh - 1))
            elif r["pos"] % 2 == 0:
                c.rect(STRIPE, (X + 2, y + 2, pw - 4, rh - 1))
            out = r["status"] == DNF
            fg = DIMC if out else WHITE
            c.text("monob", f"{r['pos']}", fg, (X + COL_POS, y), right=True, mid=m)
            c.rect(hex_rgb(r["colour"]), (X + COL_TEAM, y + 3.5, 1.5, 6))
            c.text("code", r["code"], fg, (X + COL_CODE, y), mid=m)
            car = race.car(n)
            c.circle(hex_rgb(car.entry.driver.helmet), (hx, m), 2.7)
            c.circle((0, 0, 0), (hx, m), 2.7, 1)
            if r.get("damaged"):
                c.rect((255, 150, 40), (hx + 4.4, y + 4, 1.5, 5))   # damage marker
            if r.get("pits"):                                       # pit stops made, in grey
                c.text("small", str(r["pits"]), (150, 150, 180), (hx + 7.6, y), mid=m)
            if mv and race.t - mv[1] < ARROW_S:
                ax = X + COL_ARROW
                if mv[0] > 0:
                    c.polygon(GREEN, [(ax, m + 1.8), (ax + 4, m + 1.8), (ax + 2, m - 1.8)])
                else:
                    c.polygon(RED, [(ax, m - 1.8), (ax + 4, m - 1.8), (ax + 2, m + 1.8)])
            if r["fastest"]:
                c.rect(PURPLE, (X + COL_FL, y + 2.5, 13, 8), radius=1.5)
                c.text("bold", "FL", (255, 255, 255), (X + COL_FL + 6.5 - c.size("bold", "FL") / 2, y), mid=m)
            if not out:
                self._sector_blocks(c, car, X + COL_SECTORS, y + 4)
                self._tyre_mark(c, car, X, m, FEED_MARK if race.track.carrots else TYRE_MARK)
            g = fmt_gap(r, interval)
            if g == "INTERVAL":
                g = "INT"                                # (the full word would run into the tyre column)
            col = RED if out else (ORANGE if r.get("pit") else YELLOW if r["pos"] == 1 else ((160, 160, 180) if r["laps_down"] else (200, 200, 220)))
            c.text("small" if g[:1].isalpha() else "mono", g, col, (X + pw - 5, y), right=True, mid=m)
        c.line((50, 52, 80), (X + 4, 250), (X + pw - 4, 250))
        if race.fastest:
            ft, num, _ = race.fastest
            c.rect(PURPLE, (X + 4, 257.5, 15, 8), radius=1.5)
            c.text("bold", "FL", (255, 255, 255), (X + 11.5 - c.size("bold", "FL") / 2, 0), mid=261.5)
            cw = c.text("code", race.car(num).code, (200, 200, 220), (X + 23, 0), mid=261.5)
            c.text("mono", fmt_lap(ft), (200, 200, 220), (X + 26 + cw, 0), mid=261.5)

    def _tyre_mark(self, c, car, X, m, marks=None):
        """The tyres a car is on, in the compound's colour, and how much life is left in them (Nige:
        like the reindeer's carrot meter): a thin bar beside the letter, full on a fresh set, empty
        at the cliff."""
        mark, col = (marks or TYRE_MARK).get(car.compound, ("", None))
        if not mark:
            return
        x = X + TYRE_X
        if TYRE_METER == "side":
            x = X + TYRE_BAR_X + 2.6 + c.size("bold", mark) / 2      # the letter just after its bar
        life = max(0.0, min(1.0, 1.0 - car.tyre))
        w = c.size("bold", mark)
        pos = (x - w / 2, 0)
        if TYRE_METER == "side":
            c.text("bold", mark, col, pos, mid=m)
            bx = X + TYRE_BAR_X
            c.rect(PANEL_DARK, (bx, m - 3.2, 1.4, 6.4))
            if life > 0.02:
                c.rect(col, (bx, m + 3.2 - 6.4 * life, 1.4, 6.4 * life))
            return
        dim = tuple(int(v * 0.32 + 22) for v in col)
        c.text("bold", mark, dim, pos, mid=m)
        if life > 0.02:
            top, bot = m - 3.4, m + 3.4                  # the capital's height
            y0 = bot - (bot - top) * life
            r = c._r((x - w, y0, 2 * w, bot - y0 + 1))
            old = c.surf.get_clip()
            c.surf.set_clip(r.clip(old) if old else r)
            c.text("bold", mark, col, pos, mid=m)
            c.surf.set_clip(old)

    def _sector_blocks(self, c, car, x, y):
        """Three small blocks, one per sector (as on a TV timing tower): white = done, green = the driver's
        personal best, purple = fastest of anyone; dark = not reached yet. The finished lap stays
        up until sector 1 of the next one is done, so its last sector can be seen."""
        best = self.race.best_sector_overall
        # until the first sector of the new lap is done, keep showing the lap just finished
        shown = car.last_sectors if car.cur_sectors[0] is None and any(car.last_sectors) else car.cur_sectors
        for k in range(3):
            t = shown[k]
            if t is None:
                col = (44, 46, 66)
            elif best[k] is not None and best[k][1] == car.number and t <= best[k][0] + 1e-9:
                col = PURPLE
            elif car.best_sectors[k] is not None and t <= car.best_sectors[k] + 1e-9:
                col = SECTOR_GREEN
            else:
                col = (235, 235, 240)
            c.rect(col, (x + k * 4.25, y + 0.5, 3.5, 4), radius=0.5)   # 4.25: whole pixels on the TV (x4), so even gaps

    # ------------------------------------------------------------------ overlays
    def lights_rect(self):
        bw, bh = 5 * 14 + 10, 22
        return ((TRACK_W - bw) // 2, 110, bw, bh)

    def start_lights(self, c, lit: int, out: bool):
        """Five red start lights over the track area. lit = 0..5."""
        x0, y0, bw, bh = self.lights_rect()
        c.rect((12, 12, 16), (x0, y0, bw, bh), radius=2)
        c.rect((90, 92, 110), (x0, y0, bw, bh), 1, radius=2)
        for k in range(5):
            on = (k < lit) and not out
            col = (240, 30, 30) if on else (50, 20, 24)
            c.circle(col, (x0 + 12 + k * 14, y0 + 11), 5)
            if on:
                c.circle((255, 150, 150), (x0 + 10.5 + k * 14, y0 + 9.5), 1.3)

    def results_rect(self):
        bw, bh = 220, 150
        return ((TRACK_W - bw) // 2, 50, bw, bh)

    def results(self, c):
        race = self.race
        x0, y0, bw, bh = self.results_rect()
        c.rect((12, 12, 24), (x0, y0, bw, bh), radius=2)
        c.rect(self.accent, (x0, y0, bw, bh), 1, radius=2)
        c.text("code", f"{race.track.name.upper()}  RESULT", (255, 255, 255), (x0 + 8, y0 + 5))
        c.text("small", f"RACE {race.code}" if race.code else f"SEED {race.seed}", DIMC, (x0 + bw - 8, y0 + 5), right=True)
        res = race.results()
        for k, r in enumerate(res[:10]):
            y = y0 + 20 + k * 11
            c.text("monob", f"{r['pos']}", WHITE, (x0 + 18, y), right=True)
            c.rect(hex_rgb(r["colour"]), (x0 + 22, y + 2.5, 1.5, 6))
            c.text("code", r["code"], WHITE, (x0 + 27, y))
            c.text("small", r["team"].upper()[:24], DIMC, (x0 + 52, y))
            if r["pos"] == 1:
                car = race.car(r["number"])
                m, sec = divmod(car.finish_time, 60)
                gtxt = f"{int(m)}:{sec:06.3f}"
            else:
                gtxt = fmt_gap(r)
            c.text("small" if gtxt[:1].isalpha() else "mono", gtxt, (200, 200, 220), (x0 + bw - 30, y), right=True)
            c.text("monob", f"{r['points']}", YELLOW, (x0 + bw - 8, y), right=True)
        if race.fastest:
            ft, num, _ = race.fastest
            y = y0 + bh - 14
            c.rect(PURPLE, (x0 + 8, y + 2, 15, 8), radius=1.5)
            c.text("bold", "FL", (255, 255, 255), (x0 + 15.5 - c.size("bold", "FL") / 2, y))
            cw = c.text("code", race.car(num).code, (200, 200, 220), (x0 + 28, y))
            c.text("mono", fmt_lap(ft), (200, 200, 220), (x0 + 31 + cw, y))
