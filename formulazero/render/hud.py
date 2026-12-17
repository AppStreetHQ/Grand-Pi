"""HUD: venue banner, timing tower, commentary ticker, start lights and results overlay."""
from __future__ import annotations

from pathlib import Path

import pygame

from ..sim.race import DNF, FINISHED, Race, fmt_gap, fmt_lap
from .radio import Radio
from .sprites import hex_rgb
from .venue import TRACK_W, W, H

ASSETS = Path(__file__).resolve().parents[2] / "assets"

WHITE = (240, 240, 250)
DIMC = (110, 110, 130)
YELLOW = (255, 230, 90)
PURPLE = (150, 60, 230)
RED = (240, 80, 80)
ORANGE = (255, 150, 40)
GREEN = (60, 230, 120)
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
                if race.t - ev.t <= TICKER_STALE_S or ev.kind in ("chequered", "result", "dnf"):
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
        self.tower_surf = None
        self.tower_at = -1.0

    # ------------------------------------------------------------------ banner + ticker
    def banner(self, surf):
        name = self.race.track.name.upper()
        w = self.f.bold.size(name)[0]
        pygame.draw.rect(surf, (14, 14, 28), (4, 4, w + 9, 15))
        pygame.draw.rect(surf, self.accent, (4, 4, w + 9, 15), 1)
        text(surf, self.f.bold, name, (255, 255, 255), (8, 5))

    def ticker_line(self, surf, now_real):
        line = self.ticker.update(self.race, now_real)
        if not line:
            lead = self.race.order()[0]
            line = f"LAP {self.race.leader_lap()}/{self.race.laps}  {lead.code} LEADS"
        w = min(TRACK_W - 12, self.f.small.size(line)[0] + 9)
        pygame.draw.rect(surf, (14, 14, 28), (4, 252, w, 13))
        pygame.draw.rect(surf, self.accent2, (4, 252, w, 13), 1)
        text(surf, self.f.small, line, (120, 240, 255), (8, 253))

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
        best = None
        for y in range(24, 248 - h, 4):
            for x in range(4, TRACK_W - w - 4, 8):
                near = [(px, py) for px, py in pts if x - hw < px < x + w + hw and y - hw < py < y + h + hw]
                gs = tr.render.get("scenery", {}).get("grandstand_px")
                stand = bool(gs) and x < gs[1] + 2 and x + w > gs[0] - 2 and y < gs[2] + 4 and y + h > gs[2] - 12
                key = (len(near) + (50 if stand else 0), (x - 4) + (248 - h - y))
                if best is None or key < best[0]:
                    best = (key, (x, y))
        return best[1]

    def radio_line(self, surf, now_real):
        """Team radio in its own box: a RADIO tag and the driver in team colours, then the line."""
        msg = self.radio.update(now_real)
        if not msg:
            return
        code, colour, line = msg
        col = hex_rgb(colour)
        x, y = self.radio_xy
        w, h = self.RADIO_W, self.RADIO_H
        # wrap the message onto (at most) two lines
        words, rows, cur = line.split(), [], ""
        for wd in words:
            t = (cur + " " + wd).strip()
            if self.f.small.size(t)[0] > w - 8 and cur:
                rows.append(cur)
                cur = wd
            else:
                cur = t
        rows.append(cur)
        if len(rows) > 2:
            rows = [rows[0], " ".join(rows[1:])]
        pygame.draw.rect(surf, (14, 14, 28), (x, y, w, h))
        pygame.draw.rect(surf, col, (x, y, w, h), 1)
        tag_w = self.f.bold.size("RADIO")[0] + 6
        pygame.draw.rect(surf, (230, 230, 236), (x + 2, y + 2, tag_w, 9))
        text(surf, self.f.bold, "RADIO", (14, 14, 28), (x + 5, y + 1))
        cx = x + 2 + tag_w + 4
        pygame.draw.rect(surf, col, (cx, y + 3, 2, 7))
        text(surf, self.f.bold, code, (255, 255, 255), (cx + 4, y + 1))
        if len(rows) == 1:
            text(surf, self.f.small, rows[0], (255, 236, 160), (x + 4, y + 12))
        else:
            # first line beside the name if it fits, else both below
            text(surf, self.f.small, rows[0], (255, 236, 160), (x + 4, y + 12))
            pygame.draw.rect(surf, (14, 14, 28), (x + 1, y + h - 1, w - 2, 10))
            pygame.draw.rect(surf, col, (x, y, w, h + 9), 1)
            text(surf, self.f.small, rows[1], (255, 236, 160), (x + 4, y + 21))

    def replay_frame(self, surf, pos, size, now_real):
        """Border and label for the replay inset, with a flashing R."""
        x, y = round(pos[0]), round(pos[1])
        w, h = size
        pygame.draw.rect(surf, (14, 14, 28), (x - 2, y - 2, w + 4, h + 4), 2)
        pygame.draw.rect(surf, self.accent, (x - 1, y - 1, w + 2, h + 2), 1)
        pygame.draw.rect(surf, (14, 14, 28), (x + 2, y + 2, 46, 11))
        if int(now_real * 2.5) % 2 == 0:
            pygame.draw.rect(surf, (220, 30, 40), (x + 3, y + 3, 9, 9))
            text(surf, self.f.bold, "R", (255, 255, 255), (x + 5, y + 3))
        text(surf, self.f.small, "REPLAY", (255, 255, 255), (x + 15, y + 3))

    # ------------------------------------------------------------------ tower
    def _track_moves(self, rows):
        t = self.race.t
        for r in rows:
            n, p = r["number"], r["pos"]
            old = self.prev_pos.get(n)
            if old is not None and old != p and r["status"] != DNF and t > 3:
                self.moved[n] = (1 if p < old else -1, t)
            self.prev_pos[n] = p

    def tower(self, surf):
        race = self.race
        # the tower only changes a few times a second: cache it
        if self.tower_surf is None or race.t - self.tower_at >= 0.25 or race.finished:
            self.tower_surf = self._draw_tower()
            self.tower_at = race.t
        surf.blit(self.tower_surf, (TRACK_W, 0))

    def _draw_tower(self) -> pygame.Surface:
        race, f = self.race, self.f
        pw = W - TRACK_W
        s = pygame.Surface((pw, H))
        s.fill(PANEL)
        pygame.draw.line(s, self.accent, (0, 0), (0, H))
        rows = race.tower()
        self._track_moves(rows)
        interval = int(race.t // TOGGLE_S) % 2 == 1 and not race.finished
        mode = "INT" if interval else "GAP"
        text(s, f.small, f"RND {self.round_no} / {self.rounds}", (150, 150, 190), (6, 2))
        text(s, f.bold, "LAP", WHITE, (6, 10))
        text(s, f.big, f"{race.leader_lap()}/{race.laps}", YELLOW, (30, 5))
        ctl = race.control
        yellow = ctl.neutralised or "Y" in ctl.flags()
        flag = (250, 250, 250) if race.chequered else ((255, 220, 0) if yellow else (40, 220, 90))
        pygame.draw.rect(s, flag, (pw - 12, 4, 8, 8))
        if ctl.neutralised and not race.chequered:
            label = {"VSC": "VSC", "VSC ENDING": "VSC END", "SC": "SC", "SC IN": "SC IN"}[ctl.mode]
            w = 6 * len(label) + 6
            pygame.draw.rect(s, (255, 220, 0), (pw - 16 - w, 4, w, 9))
            text(s, f.bold, label, (10, 10, 10), (pw - 13 - w, 2))
        if race.chequered:
            for k in range(4):
                for j in range(4):
                    if (k + j) % 2:
                        s.set_at((pw - 12 + k * 2, 4 + j * 2), (10, 10, 10))
        text(s, f.small, mode, (150, 150, 190), (pw - 6, 14), right=True)
        pygame.draw.line(s, (50, 52, 80), (4, 24), (pw - 4, 24))
        y0, rh = 27, 10
        last = None
        for r in rows:
            y = y0 + (r["pos"] - 1) * rh
            if y > H - 22:
                break
            n = r["number"]
            mv = self.moved.get(n)
            fresh_up = mv and mv[0] > 0 and race.t - mv[1] < ARROW_S
            if fresh_up:
                pygame.draw.rect(s, HILITE, (2, y + 2, pw - 4, rh - 1))
            elif r["pos"] % 2 == 0:
                pygame.draw.rect(s, STRIPE, (2, y + 2, pw - 4, rh - 1))
            out = r["status"] == DNF
            fg = DIMC if out else WHITE
            text(s, f.small, f"{r['pos']:>2}", fg, (4, y))
            pygame.draw.rect(s, hex_rgb(r["colour"]), (19, y + 3, 2, 7))
            text(s, f.bold, r["code"], fg, (24, y))
            if r.get("damaged"):
                pygame.draw.rect(s, (255, 150, 40), (51, y + 4, 2, 5))   # damage marker, clear of the code
            if mv and race.t - mv[1] < ARROW_S:
                text(s, f.bold if mv[0] > 0 else f.small, "^" if mv[0] > 0 else "v",
                     GREEN if mv[0] > 0 else RED, (54, y))
            if r["fastest"]:
                pygame.draw.rect(s, PURPLE, (60, y + 2, 16, 9))
                text(s, f.bold, "FL", (255, 255, 255), (62, y))
            if not out:
                self._sector_blocks(s, race.car(n), 78, y + 4)
            g = fmt_gap(r, interval)
            col = RED if out else (ORANGE if r.get("pit") else YELLOW if r["pos"] == 1 else ((160, 160, 180) if r["laps_down"] else (200, 200, 220)))
            text(s, f.small, g, col, (pw - 6, y), right=True)
            last = y
        pygame.draw.line(s, (50, 52, 80), (4, 250), (pw - 4, 250))
        if race.fastest:
            ft, num, _ = race.fastest
            pygame.draw.rect(s, PURPLE, (4, 256 + 2, 16, 9))
            text(s, f.bold, "FL", (255, 255, 255), (6, 256))
            text(s, f.small, f"{race.car(num).code} {fmt_lap(ft)}", (200, 200, 220), (24, 256))
        return s

    def _sector_blocks(self, s, c, x, y):
        """Three small blocks, one per sector (F1 style): white = done, green = the driver's
        personal best, purple = fastest of anyone; dark = not reached yet. The finished lap stays
        up until sector 1 of the next one is done, so its last sector can be seen."""
        best = self.race.best_sector_overall
        # until the first sector of the new lap is done, keep showing the lap just finished
        shown = c.last_sectors if c.cur_sectors[0] is None and any(c.last_sectors) else c.cur_sectors
        for k in range(3):
            t = shown[k]
            if t is None:
                col = (44, 46, 66)
            elif best[k] is not None and best[k][1] == c.number and t <= best[k][0] + 1e-9:
                col = PURPLE
            elif c.best_sectors[k] is not None and t <= c.best_sectors[k] + 1e-9:
                col = SECTOR_GREEN
            else:
                col = (235, 235, 240)
            pygame.draw.rect(s, col, (x + k * 4, y, 3, 5))

    # ------------------------------------------------------------------ overlays
    def start_lights(self, surf, lit: int, out: bool):
        """Five red start lights over the track area. lit = 0..5."""
        bw, bh = 5 * 14 + 10, 22
        x0, y0 = (TRACK_W - bw) // 2, 110
        pygame.draw.rect(surf, (12, 12, 16), (x0, y0, bw, bh))
        pygame.draw.rect(surf, (90, 92, 110), (x0, y0, bw, bh), 1)
        for k in range(5):
            on = (k < lit) and not out
            c = (240, 30, 30) if on else (50, 20, 24)
            pygame.draw.circle(surf, c, (x0 + 12 + k * 14, y0 + 11), 5)
            if on:
                pygame.draw.circle(surf, (255, 150, 150), (x0 + 11 + k * 14, y0 + 10), 1)

    def results(self, surf):
        race, f = self.race, self.f
        bw, bh = 220, 150
        x0, y0 = (TRACK_W - bw) // 2, 50
        pygame.draw.rect(surf, (12, 12, 24), (x0, y0, bw, bh))
        pygame.draw.rect(surf, self.accent, (x0, y0, bw, bh), 1)
        text(surf, f.bold, f"{race.track.name.upper()}  RESULT", (255, 255, 255), (x0 + 8, y0 + 5))
        text(surf, f.small, f"SEED {race.seed}", DIMC, (x0 + bw - 8, y0 + 5), right=True)
        res = race.results()
        for k, r in enumerate(res[:10]):
            y = y0 + 20 + k * 11
            text(surf, f.small, f"{r['pos']:>2}", WHITE, (x0 + 8, y))
            pygame.draw.rect(surf, hex_rgb(r["colour"]), (x0 + 22, y + 3, 2, 7))
            text(surf, f.bold, r["code"], WHITE, (x0 + 27, y))
            text(surf, f.small, r["team"].upper()[:14], DIMC, (x0 + 52, y))
            if r["pos"] == 1:
                car = race.car(r["number"])
                m, sec = divmod(car.finish_time, 60)
                gtxt = f"{int(m)}:{sec:06.3f}"
            else:
                gtxt = fmt_gap(r)
            text(surf, f.small, gtxt, (200, 200, 220), (x0 + bw - 30, y), right=True)
            text(surf, f.bold, f"{r['points']}", YELLOW, (x0 + bw - 8, y), right=True)
        if race.fastest:
            ft, num, _ = race.fastest
            y = y0 + bh - 14
            pygame.draw.rect(surf, PURPLE, (x0 + 8, y + 2, 16, 9))
            text(surf, f.bold, "FL", (255, 255, 255), (x0 + 10, y))
            text(surf, f.small, f"{race.car(num).code} {fmt_lap(ft)}", (200, 200, 220), (x0 + 28, y))
