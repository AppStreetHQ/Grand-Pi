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
import json
import queue
import mimetypes
import re
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..sim.track import list_tracks, load_track, tracks_dir
from . import setup, wifi
from .hub import Hub

STATIC = Path(__file__).parent / "static"
PAGES = {"/": "live.html", "/live": "live.html", "/championship": "championship.html", "/race": "race.html",
         "/setup": "setup.html", "/settings": "settings.html", "/wifi": "settings.html", "/view": "view.html"}
ACTIONS = {"pause", "resume", "faster", "slower", "rewind", "next_round", "skip", "restart"}

_track_cache: dict[str, dict] = {}


def track_list() -> list[dict]:
    out = []
    for tid in list_tracks():
        if tid not in _track_cache:
            t = load_track(tid)
            _track_cache[tid] = dict(id=t.id, name=t.name, length_km=round(t.length / 1000, 3),
                                     default_laps=t.default_laps, direction=t.direction,
                                     corners=len(t.corners()) if hasattr(t, "corners") else None)
        out.append(_track_cache[tid])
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


def make_handler(hub: Hub):
    class Handler(BaseHTTPRequestHandler):
        server_version = "FormulaZero"

        def log_message(self, fmt, *args):     # quiet: the Pi's journal doesn't need every GET
            pass

        # ---------------------------------------------------------------- helpers
        def _send(self, code: int, body: bytes, ctype: str, cache: bool = False):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=3600" if cache else "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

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

        def do_GET(self):
            self._seen()
            path = self.path.split("?", 1)[0]
            try:
                if re.fullmatch(r"/team(/[\w-]+)?", path):
                    return self._file(STATIC / "team.html")
                if path in PAGES:
                    return self._file(STATIC / PAGES[path])
                if path.startswith("/static/") and re.fullmatch(r"/static/[\w.-]+", path):
                    return self._file(STATIC / path[len("/static/"):])
                if path == "/api/live":
                    return self._send(200, hub.latest()[1].encode(), "application/json")
                if path == "/api/live/stream":
                    return self._stream(hub)
                if path == "/api/view/stream":
                    return self._stream(hub.view)
                if path == "/api/view/audio":
                    return self._audio()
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
                    return self._json(track_list())
                if path == "/api/championship":
                    return self._json(championship(hub.season))
                if path == "/api/setup":
                    return self._json(setup.current(hub.season))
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

        def do_POST(self):
            self._seen()
            path = self.path.split("?", 1)[0]
            body = self._body()
            if path == "/api/race":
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
            if path == "/api/setup":
                try:
                    return self._json(setup.save(hub.season, body))
                except ValueError as e:
                    return self._json({"error": str(e)}, 400)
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
            if path == "/api/strategy":
                # a Team Principal's call for one car: tyre, planned stop lap (null = team decides), pit now
                try:
                    cmd = dict(cmd="strategy", number=int(body["number"]))
                    if body.get("tyre") is not None:
                        if body["tyre"] not in ("slick", "inter", "wet"):
                            raise ValueError
                        cmd["tyre"] = body["tyre"]
                    if "plan_lap" in body:
                        cmd["plan_lap"] = None if body["plan_lap"] is None else int(body["plan_lap"])
                    if "pit_now" in body:
                        cmd["pit_now"] = bool(body["pit_now"])
                except (KeyError, TypeError, ValueError):
                    return self._json({"error": "bad strategy call"}, 400)
                hub.send(cmd)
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
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            q = hub.audio.join()
            try:
                self.wfile.write(json.dumps(dict(rate=RATE, channels=2, chunk=CHUNK)).encode().ljust(64) )
                while not hub.closed:
                    try:
                        self.wfile.write(q.get(timeout=5.0))
                    except queue.Empty:
                        continue                      # quiet (paused / between races): keep waiting
            finally:
                hub.audio.leave(q)

        def _stream(self, src):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            version, data = src.latest()
            while not src.closed:
                self.wfile.write(b"data: " + data.encode() + b"\n\n")
                self.wfile.flush()
                new_version, data = src.wait(version, timeout=15.0)
                if new_version == version:          # nothing new: keep the connection alive
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    new_version, data = src.wait(version, timeout=15.0)
                    if new_version == version:
                        continue
                version = new_version

    return Handler


PORT80_FIX = ("echo net.ipv4.ip_unprivileged_port_start=80 | sudo tee /etc/sysctl.d/99-formulazero.conf"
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

    def add_port(self, port: int, host: str = "0.0.0.0") -> bool:
        try:
            h = ThreadingHTTPServer((host, port), make_handler(self.hub))
        except OSError:
            return False
        h.daemon_threads = True
        self.also.append(h)
        return True

    def start(self, quiet: bool = False) -> "WebServer":
        for h in [self.httpd] + self.also:
            threading.Thread(target=h.serve_forever, name="fz-web", daemon=True).start()
        if not quiet:
            extra = "".join(f" (also :{h.server_address[1]})" for h in self.also)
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
        return web.start()
    try:
        return WebServer(hub, port).start()
    except OSError as e:
        print(f"Web pages not started (port {port}: {e.strerror})", flush=True)
        return None
