"""The LAN web server (standard library only, so nothing extra to install on the Pi).

    /              -> live timing
    /live          live timing tower, pushed by Server-Sent Events about twice a second
    /championship  Drivers' and Constructors' standings, calendar and round results
    /race          start a one-off race (any venue, laps, seed) or the next championship round
    /setup         championship with friends: rename teams and drivers, reset names, start a new championship
    /settings      settings (/wifi goes here too). Wi-Fi: what it's on, networks in range, add / connect / forget a network

JSON: /api/live, /api/live/stream (SSE), /api/championship, /api/tracks;
POST /api/race {track, laps, seed, grid} and /api/control {action}.
GET/POST /api/setup (names), POST /api/setup/reset, POST /api/championship/start {name, teams}.
GET /api/wifi, /api/wifi/scan; POST /api/wifi {ssid, password, hidden, connect}, /api/wifi/connect {name},
/api/wifi/forget {name}.
"""
from __future__ import annotations

import errno
import hashlib
import ipaddress
import json
import mimetypes
import re
import socket
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..cache import cached
from ..sim.track import list_tracks, load_track, tracks_dir, watched_laps
from . import setup, wifi
from .hub import Hub

STATIC = Path(__file__).parent / "static"
PAGES = {"/": "live.html", "/live": "live.html", "/championship": "championship.html", "/race": "race.html",
         "/setup": "setup.html", "/settings": "settings.html", "/wifi": "settings.html", "/view": "view.html"}
# Visitors from outside the home network (port forward, tunnel) only watch. These GETs are all they get;
# every other page and POST (start a race, teams, settings, Wi-Fi) is refused, except a pit wall call
# carrying that team's key (teamkeys.py).
GUEST_GETS = {"/", "/live", "/championship", "/view", "/api/live", "/api/live/stream", "/api/view",
              "/api/view/stream", "/api/view/audio", "/api/tracks", "/api/championship", "/api/whoami",
              "/api/setup", "/api/boost"}
GUEST_GET_RE = re.compile(r"/team/[\w-]+|/static/[\w.-]+|/api/view/\w+/\w+\.png|/tracks/[\w-]+/preview\.png")
# Headers a reverse proxy or tunnel adds (Cloudflare Tunnel connects from the Pi itself, so its
# requests look local): any of them means the visitor came in from outside.
PROXY_HEADERS = ("X-Forwarded-For", "Forwarded", "X-Real-IP", "CF-Connecting-IP", "CF-Ray", "True-Client-IP",
                 "X-Forwarded-Host", "Via")
# Outside viewers at once, per stream, so the TV can't be slowed down (home viewers aren't counted).
GUEST_LIMITS = {"live": 40, "view": 20, "audio": 12}


_gw_cache: tuple[float, set[str]] = (0.0, set())


def gateways() -> set[str]:
    """The router's address(es) on this network. A router that rewrites port-forwarded visitors to its own
    address would make them look local, so requests from the router count as outside."""
    global _gw_cache
    now = time.monotonic()
    if now - _gw_cache[0] < 60:
        return _gw_cache[1]
    gws = set()
    try:
        for line in Path("/proc/net/route").read_text().splitlines()[1:]:
            f = line.split()
            if len(f) > 2 and f[2] != "00000000":
                gws.add(socket.inet_ntoa(int(f[2], 16).to_bytes(4, "little")))
    except (OSError, ValueError):
        pass
    _gw_cache = (now, gws)
    return gws


PUBLIC_HOST_RE = re.compile(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


def public_address(headers) -> str | None:
    """The address friends reach us on (e.g. https://race.example.com), from a request that came in
    through the internet-facing listener (Caddy passes the visitor's Host on): a real domain name,
    not an IP, localhost or a .local name. None if it doesn't look like one."""
    host = (headers.get("X-Forwarded-Host") or headers.get("Host") or "").split(",")[0].strip().lower()
    host = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
    if not PUBLIC_HOST_RE.fullmatch(host) or host.endswith((".local", ".lan", ".home", ".internal")):
        return None
    proto = (headers.get("X-Forwarded-Proto") or "https").split(",")[0].strip().lower()
    return f"{'http' if proto == 'http' else 'https'}://{host}"


def is_home(client_ip: str, headers) -> bool:
    """A visitor on the home network: a private LAN address, not the router itself, and no proxy/tunnel
    headers. Loopback counts as outside (a proxy or tunnel on the Pi arrives from there), and so does
    anything unsure."""
    if any(headers.get(h) for h in PROXY_HEADERS):
        return False
    try:
        ip = ipaddress.ip_address(client_ip)
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return (ip.is_private or ip.is_link_local) and not ip.is_loopback and str(ip) not in gateways()


class _Slots:
    def __init__(self):
        self.lock = threading.Lock()
        self.used = {k: 0 for k in GUEST_LIMITS}

    def take(self, kind: str) -> bool:
        with self.lock:
            if self.used[kind] >= GUEST_LIMITS[kind]:
                return False
            self.used[kind] += 1
            return True

    def give(self, kind: str) -> None:
        with self.lock:
            self.used[kind] -= 1


ACTIONS = {"pause", "resume", "faster", "slower", "rewind", "next_round", "skip", "restart", "go"}

_track_cache: dict[str, dict] = {}


class _Answers:
    """Answers worked out from the season, library and name files, kept until one of those files changes.
    Each takes the Pi about half a second, out of the TV's time, and every guest's page asks for them."""

    def __init__(self):
        self._kept: dict = {}
        self._lock = threading.Lock()

    @staticmethod
    def _stamp() -> tuple:
        from ..sim.entities import data_dir, user_data_dir
        files = [tracks_dir()]
        for d in (data_dir() / "library", data_dir() / "seasons", user_data_dir(), user_data_dir() / "seasons"):
            files += sorted(d.glob("*.json"))
        out = []
        for f in files:
            try:
                st = f.stat()
                out.append((str(f), st.st_mtime_ns, st.st_size, st.st_ino))
            except OSError:
                pass
        return tuple(out)

    def get(self, key, make) -> bytes:
        with self._lock:                 # guests arriving together: one works it out, the rest get the same
            stamp = self._stamp()
            kept = self._kept.get(key)
            if kept is None or kept[0] != stamp:
                kept = self._kept[key] = (stamp, json.dumps(make(), separators=(",", ":")).encode())
            return kept[1]


_answers = _Answers()


def _venue_card(tid: str) -> dict:
    t = load_track(tid)
    return dict(id=t.id, name=t.name, length_km=round(t.length / 1000, 3), default_laps=t.default_laps,
                laps=watched_laps(t), direction=t.direction, corners=len(t.corners()))


def track_list() -> list[dict]:
    """Every venue; special = not on the season calendar (one-off events such as North Pole GP)."""
    from ..sim.championship import season_path
    from ..sim.entities import Season
    try:
        calendar = set(Season.load(season_path("season-1")).calendar)
    except (OSError, ValueError, KeyError):
        calendar = set()
    out = []
    for tid in list_tracks():
        if tid not in _track_cache:
            # measuring all the circuits takes the Pi many seconds, so what the page needs is kept on disk
            raw = (tracks_dir() / tid / "track.json").read_bytes()
            _track_cache[tid] = cached("venue-cards", hashlib.sha1(raw).hexdigest(), lambda: _venue_card(tid),
                                       ("grandpi.sim.track", __name__))
        out.append(dict(_track_cache[tid], special=tid not in calendar))
    return out


def championship(season_id: str) -> dict:
    from ..sim.championship import Championship
    champ = Championship.load(season_id)
    s = champ.summary()
    names = {t["id"]: t["name"] for t in track_list()}
    for rnd in s["calendar"]:
        rnd["name"] = rnd["name"] or names.get(rnd["track"], rnd["track"])
    if s["next"]:
        s["next"]["name"] = names.get(s["next"]["track"], s["next"]["track"])
    s["owners"] = {t.id: t.owner for t in champ.lib.teams.values() if t.owner}
    return s


PUBLIC_PORT = 8090    # localhost only: for an https proxy on the Pi (deploy/Caddyfile); always "outside"
_slots = _Slots()


def make_handler(hub: Hub, public: bool = False):
    learnt: list = []                    # the public address is known (stop looking)
    slots = _slots          # one count across every listener

    class Handler(BaseHTTPRequestHandler):
        server_version = "GrandPi"

        def log_message(self, fmt, *args):     # quiet: the Pi's journal doesn't need every GET
            pass

        # ---------------------------------------------------------------- helpers
        def _send(self, code: int, body: bytes, ctype: str, cache: bool = False):
            packed = len(body) > 1000 and not ctype.startswith("image/") and self._gzip_ok()
            if packed:
                body = zlib.compress(body, 6, 31)          # 31: gzip
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            if packed:
                self.send_header("Content-Encoding", "gzip")
            if not ctype.startswith("image/"):
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Cache-Control", "max-age=3600" if cache else "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _gzip_ok(self) -> bool:
            return "gzip" in (self.headers.get("Accept-Encoding") or "")

        def _json(self, obj, code: int = 200):
            self._send(code, json.dumps(obj, separators=(",", ":")).encode(), "application/json")

        def _file(self, path: Path, cache: bool = False):
            if not path.is_file():
                return self._json({"error": "not found"}, 404)
            ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            self._send(200, path.read_bytes(), ctype, cache)

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if not n:
                return {}
            try:
                data = json.loads(self.rfile.read(min(n, 65536)))
            except ValueError:
                return {}
            return data if isinstance(data, dict) else {}

        # ---------------------------------------------------------------- routes
        def do_HEAD(self):
            self.do_GET()

        def _seen(self):
            if hub.visitor is not None:
                hub.visitor(self.client_address[0])
            if public:
                self._learn_address()

        def _learn_address(self):
            """Pit wall links use the address friends come in on, learnt from the first visit through
            the internet-facing listener (Settings can change it), so nobody has to type it."""
            if learnt:
                return
            from ..sim.entities import load_settings, save_settings
            if load_settings().get("public_address"):
                learnt.append(True)
                return
            addr = public_address(self.headers)
            if addr:
                save_settings(public_address=addr)
                learnt.append(True)

        def _home(self) -> bool:
            if public:                           # the internet-facing listener: never home
                return False
            return hub.trust_loopback and self.client_address[0] in ("127.0.0.1", "::1") \
                or is_home(self.client_address[0], self.headers)

        def _refuse(self):
            return self._json({"error": "view only from outside the home network"}, 403)

        def _limited(self, kind: str, fn, *args):
            """Run a long-lived stream; outside visitors share a fixed number of places."""
            if self._home():
                return fn(*args)
            if not slots.take(kind):
                return self._json({"error": "too many viewers right now, try again shortly"}, 503)
            try:
                return fn(*args)
            finally:
                slots.give(kind)

        def do_GET(self):
            self._seen()
            path = self.path.split("?", 1)[0]
            if not self._home() and path not in GUEST_GETS and not GUEST_GET_RE.fullmatch(path):
                return self._refuse()
            try:
                if path == "/api/racecode":             # home only: what a pasted code means
                    from urllib.parse import parse_qs, urlsplit
                    from ..sim import racecode
                    try:
                        return self._json(racecode.parse(parse_qs(urlsplit(self.path).query).get("code", [""])[0]))
                    except ValueError as e:
                        return self._json({"error": str(e)}, 400)
                if path == "/api/boost":                # a pit wall's season boost: what it may pick
                    from urllib.parse import parse_qs, urlsplit
                    team = parse_qs(urlsplit(self.path).query).get("team", [""])[0]
                    return self._json(self._boost_info(team))
                if path == "/api/whoami":
                    return self._json({"home": self._home()})
                if path == "/api/teamkeys":             # home only (not in GUEST_GETS)
                    from . import teamkeys
                    teams = setup.current(hub.season)["teams"]
                    keys = teamkeys.all_keys([t["id"] for t in teams])
                    return self._json([dict(id=t["id"], name=t["name"], owner=t.get("owner"), primary=t.get("primary"),
                                            key=keys[t["id"]]) for t in teams])
                if re.fullmatch(r"/team(/[\w-]+)?", path):
                    return self._file(STATIC / "team.html")
                if path in PAGES:
                    return self._file(STATIC / PAGES[path])
                if path.startswith("/static/") and re.fullmatch(r"/static/[\w.-]+", path):
                    return self._file(STATIC / path[len("/static/"):])
                if path == "/api/live":
                    return self._send(200, hub.latest()[1].encode(), "application/json")
                if path == "/api/live/stream":
                    return self._limited("live", self._stream, hub.live)
                if path == "/api/view/stream":
                    return self._limited("view", self._stream, hub.view)
                if path == "/api/view/audio":
                    return self._limited("audio", self._audio)
                if path == "/api/view":
                    a = hub.view_assets
                    return self._json(a.meta() if a else {"key": None})
                m = re.fullmatch(r"/api/view/(\w+)/(\w+)\.png", path)
                if m:
                    a = hub.view_assets
                    data = a.png(m.group(2)) if a is not None and a.key == m.group(1) else None
                    if data is None:
                        return self._json({"error": "not found"}, 404)
                    return self._send(200, data, "image/png", cache=True)
                if path == "/api/tracks":
                    return self._send(200, _answers.get("tracks", track_list), "application/json")
                if path == "/api/championship":
                    return self._send(200, _answers.get(("championship", hub.season), lambda: championship(hub.season)),
                                      "application/json")
                if path == "/api/setup":
                    return self._send(200, _answers.get(("setup", hub.season), lambda: setup.current(hub.season)),
                                      "application/json")
                if path == "/api/settings":
                    from ..sim.entities import load_settings
                    s = load_settings()
                    return self._json(dict(autorun=bool(s.get("autorun")), public_address=s.get("public_address") or ""))
                if path == "/api/wifi":
                    return self._wifi(wifi.status)
                if path == "/api/wifi/scan":
                    return self._wifi(wifi.scan)
                m = re.fullmatch(r"/tracks/([\w-]+)/preview\.png", path)
                if m and m.group(1) in list_tracks():
                    return self._file(tracks_dir() / m.group(1) / "background.png", cache=True)
                return self._json({"error": "not found"}, 404)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _visitor(self) -> str:
            fwd = self.headers.get("CF-Connecting-IP") or (self.headers.get("X-Forwarded-For") or "").split(",")[0]
            return fwd.strip() or self.client_address[0]

        def _car_team(self, number: int) -> str | None:
            try:
                rows = json.loads(hub.latest()[1]).get("rows") or []
            except ValueError:
                return None
            return next((r.get("team_id") for r in rows if r.get("number") == number), None)

        def _boost_locked(self) -> bool:
            """Season boosts lock once round 1 starts (or any round has been raced)."""
            from ..sim.championship import Championship
            if Championship.load(hub.season).done > 0:
                return True
            try:
                snap = json.loads(hub.latest()[1])
            except ValueError:
                return False
            mode = snap.get("mode") or {}
            return mode.get("kind") == "season" and mode.get("round") == 1 and not snap.get("waiting") \
                and snap.get("phase") not in (None, "idle")

        def _boost_info(self, team: str) -> dict:
            from ..sim import boosts as B
            from ..sim.championship import Championship
            champ = Championship.load(hub.season)
            if team not in dict(champ.season.lineup):
                return {"error": "no such team"}
            base = champ.base or champ.lib
            ok = B.options(base, champ.season, team)
            pick = champ.boosts.get(team) or {}
            return dict(locked=self._boost_locked(), car=pick.get("car"), drivers=pick.get("drivers") or {},
                        car_options=ok["car"], driver_options=ok["drivers"],
                        weakest={d: sorted(B.weakest(base, champ.season, d)) for d in ok["drivers"]})

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            home = self._home()
            if not home and path not in ("/api/strategy", "/api/boost"):
                return self._refuse()
            self._seen()
            body = self._body()
            if path == "/api/race":
                seed_txt = str(body.get("seed") or "").strip()
                from ..sim import racecode
                if seed_txt and (racecode.is_code(seed_txt) or not seed_txt.isdigit()):
                    try:                                         # a race code: it decides circuit, laps and grid
                        body = dict(body, **racecode.parse(seed_txt))
                    except ValueError as e:
                        return self._json({"error": str(e)}, 400)
                track = body.get("track")
                if track not in list_tracks():
                    return self._json({"error": "unknown track"}, 400)
                try:
                    laps = int(body.get("laps") or 0) or None
                    seed = int(body["seed"]) if str(body.get("seed") or "").strip() else None
                except (TypeError, ValueError):
                    return self._json({"error": "laps and seed must be whole numbers"}, 400)
                if laps is not None and not 1 <= laps <= 200:
                    return self._json({"error": "laps must be 1 to 200"}, 400)
                grid = body.get("grid") if body.get("grid") in ("quali", "pace", "random") else "quali"
                hub.send(dict(cmd="start", track=track, laps=laps, seed=seed, grid=grid))
                return self._json({"ok": True})
            if path == "/api/settings" and "public_address" in body:      # Settings > Pit wall links
                from ..sim.entities import save_settings
                addr = str(body.get("public_address") or "").strip().rstrip("/")
                if addr and not re.fullmatch(r"https?://[\w.-]+(:\d+)?", addr):
                    return self._json({"error": "the address should look like https://race.example.com"}, 400)
                return self._json(dict(public_address=save_settings(public_address=addr)["public_address"]))
            if path == "/api/settings":
                from ..sim.entities import save_settings
                if not isinstance(body.get("autorun"), bool):
                    return self._json({"error": "autorun must be true or false"}, 400)
                return self._json(dict(autorun=save_settings(autorun=body["autorun"])["autorun"]))
            if path == "/api/circuits":
                try:
                    return self._json(setup.save_circuits(hub.season, body))
                except (TypeError, ValueError) as e:
                    return self._json({"error": str(e) or "bad circuits"}, 400)
            if path == "/api/setup":
                try:
                    return self._json(setup.save(hub.season, body))
                except ValueError as e:
                    return self._json({"error": str(e)}, 400)
            if path == "/api/setup/randomise":
                return self._json(setup.randomise(hub.season))
            if path == "/api/setup/reset":
                return self._json(setup.reset(hub.season))
            if path == "/api/championship/start":
                # a new championship: names as on the page, standings cleared (old ones kept as a copy), round 1 now
                from ..sim.championship import Championship
                try:
                    if body.get("teams") is not None:
                        setup.save(hub.season, body)
                except ValueError as e:
                    return self._json({"error": str(e)}, 400)
                champ = Championship.load(hub.season)
                kept = champ.archive()
                champ.reset(shuffle=True)          # each new season runs the venues in a new order
                hub.send(dict(cmd="next_round"))
                return self._json({"ok": True, "archived": kept.name if kept else None})
            if path == "/api/wifi":
                return self._wifi(lambda: wifi.add(str(body.get("ssid") or ""), str(body.get("password") or ""),
                                                   bool(body.get("hidden")), bool(body.get("connect"))))
            if path == "/api/wifi/connect":
                return self._wifi(lambda: wifi.connect(str(body.get("name") or "")))
            if path == "/api/wifi/forget":
                return self._wifi(lambda: wifi.forget(str(body.get("name") or "")))
            if path == "/api/boost":
                # a pit wall's season boost (before round 1): one car rating, one per driver
                from ..sim.championship import Championship
                team = str(body.get("team") or "")
                if not home:
                    from . import teamkeys
                    if teamkeys.blocked(self._visitor()):
                        return self._json({"error": "too many wrong team links, try again later"}, 429)
                    if not teamkeys.check(team, str(body.get("key") or ""), self._visitor()):
                        return self._json({"error": "this pit wall link isn't valid for that team (ask for your team's link)"}, 403)
                if self._boost_locked():
                    return self._json({"error": "boosts are locked: round 1 has started"}, 409)
                try:
                    Championship.load(hub.season).set_boost(team, dict(car=body.get("car"), drivers=body.get("drivers") or {}))
                except ValueError as e:
                    return self._json({"error": str(e)}, 400)
                return self._json(self._boost_info(team))
            if path == "/api/strategy":
                # a Team Principal's call for one car: tyre, planned stop lap (null = team decides), pit now
                try:
                    cmd = dict(cmd="strategy", number=int(body["number"]))
                    if body.get("tyre") is not None:
                        if body["tyre"] not in ("soft", "medium", "hard", "slick", "inter", "wet"):
                            raise ValueError
                        cmd["tyre"] = body["tyre"]
                    if "plan_lap" in body:
                        cmd["plan_lap"] = None if body["plan_lap"] is None else int(body["plan_lap"])
                    if "pit_now" in body:
                        cmd["pit_now"] = bool(body["pit_now"])
                except (KeyError, TypeError, ValueError):
                    return self._json({"error": "bad strategy call"}, 400)
                if not home:
                    from . import teamkeys
                    team = self._car_team(cmd["number"])
                    if teamkeys.blocked(self._visitor()):
                        return self._json({"error": "too many wrong team links, try again later"}, 429)
                    if team is None or not teamkeys.check(team, str(body.get("key") or ""), self._visitor()):
                        return self._json({"error": "this pit wall link isn't valid for that car (ask for your team's link)"}, 403)
                hub.send(cmd)
                return self._json({"ok": True})
            if path == "/api/teamkeys/reset":          # home only (guests were refused above)
                from . import teamkeys
                team = str(body.get("team") or "")
                if team not in {t["id"] for t in setup.current(hub.season)["teams"]}:
                    return self._json({"error": "unknown team"}, 400)
                teamkeys.reset(team)
                return self._json({"ok": True})
            if path == "/api/control":
                action = body.get("action")
                if action not in ACTIONS:
                    return self._json({"error": "unknown action"}, 400)
                if action == "next_round":
                    from ..sim.championship import Championship
                    if Championship.load(hub.season).complete:
                        return self._json({"error": "the championship is complete"}, 409)
                hub.send(dict(cmd=action))
                return self._json({"ok": True})
            return self._json({"error": "not found"}, 404)

        def _wifi(self, fn):
            if not wifi.available():
                return self._json({"available": False, "error": "Wi-Fi settings only work on the Pi "
                                   "(NetworkManager's nmcli isn't on this machine)."}, 501)
            try:
                return self._json(fn())
            except wifi.WifiError as e:
                return self._json({"error": str(e), "fix": wifi.FIX if e.code == 403 else None}, e.code)

        def _audio(self):
            """The race sound, as heard at the TV: a small header, then frames of (when heard,
            monotonic seconds as the view's frames use; 50 ms of 16-bit stereo PCM)."""
            from ..audio.engine import CHUNK, RATE
            if not hub.audio.available:
                return self._json({"error": "no race sound here"}, 404)
            self._stream_head("application/octet-stream", False)
            hub.caster.serve(self.connection, None, head=json.dumps(dict(rate=RATE, channels=2, chunk=CHUNK)).encode().ljust(64))

        def _stream(self, src):
            packed = self._gzip_ok() and "plain=1" not in self.path
            self._stream_head("text/event-stream", packed)
            hub.caster.serve(self.connection, src, packed)

        def _stream_head(self, ctype: str, packed: bool):
            self.close_connection = True
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            if packed:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
            self.send_header("Connection", "close")
            self.end_headers()

    return Handler


PORT80_FIX = ("echo net.ipv4.ip_unprivileged_port_start=80 | sudo tee /etc/sysctl.d/99-grandpi.conf"
              " && sudo sysctl --system")


def address(port: int, host: str | None = None) -> str:
    host = host or f"{socket.gethostname().removesuffix('.local')}.local"
    return f"http://{host}/" if port == 80 else f"http://{host}:{port}/"


class WebServer:
    """The pages on one port, plus any other ports serving the same pages (e.g. 80 and 8080)."""

    def __init__(self, hub: Hub, port: int = 8080, host: str = "0.0.0.0"):
        self.hub = hub
        self.httpd = ThreadingHTTPServer((host, port), make_handler(hub))
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.also: list[ThreadingHTTPServer] = []

    def add_port(self, port: int, host: str = "0.0.0.0", public: bool = False) -> bool:
        try:
            h = ThreadingHTTPServer((host, port), make_handler(self.hub, public))
        except OSError:
            return False
        h.daemon_threads = True
        self.also.append(h)
        return True

    def start(self, quiet: bool = False) -> "WebServer":
        for h in [self.httpd] + self.also:
            threading.Thread(target=h.serve_forever, name="gp-web", daemon=True).start()
        if not quiet:
            extra = "".join(f" (also :{h.server_address[1]}" + (", view only, for the https proxy)"
                            if h.server_address[1] == PUBLIC_PORT else ")") for h in self.also)
            print(f"Web pages: {address(self.port)}{extra}  (live timing, championship, start a race)", flush=True)
        return self

    def stop(self) -> None:
        self.hub.close()
        for h in [self.httpd] + self.also:
            h.shutdown()
            h.server_close()


def start(hub: Hub, port: int | None = None) -> WebServer | None:
    """Start the web pages in a background thread; a busy port only costs the pages, not the race.
    port None: the plain address on port 80, with 8080 as well (old bookmarks and QR codes); if 80
    isn't allowed (an unprivileged user without the one-off sysctl, or a Mac), 8080 alone."""
    if port is None:
        try:
            web = WebServer(hub, 80)
        except OSError as e:
            if e.errno in (errno.EADDRINUSE,):
                print("Port 80 is in use by another program: web pages on port 8080 only.", flush=True)
            else:
                print(f"Port 80 needs permission: web pages on port 8080 only. For {address(80)} on a Pi, "
                      f"run once: {PORT80_FIX}", flush=True)
            return start(hub, 8080)
        web.add_port(8080)
        web.add_port(PUBLIC_PORT, "127.0.0.1", public=True)
        return web.start()
    try:
        web = WebServer(hub, port)
        if port != PUBLIC_PORT:
            web.add_port(PUBLIC_PORT, "127.0.0.1", public=True)
        return web.start()
    except OSError as e:
        print(f"Web pages not started (port {port}: {e.strerror})", flush=True)
        return None
