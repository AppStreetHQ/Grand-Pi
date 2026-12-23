"""Friends' night: while the Pi runs its own Wi-Fi hotspot, show how to join on the TV.

The panel (Wi-Fi name, password, web address and two QR codes) stays up until the first phone
or laptop connects: a web request from the hotspot's network, or a device in wlan0's neighbour
table. It comes back if the hotspot is switched off and on again.

Details come from hotspot.json in the data folder (FZ_DATA / ~/.local/share/formulazero), so a
new password doesn't need a code change; without it the defaults below are used. Reading the
psk from NetworkManager would need root, so it is never read from there.

    {"ssid": "FormulaZero", "password": "formulazero", "url": "http://10.42.0.1/",
     "connection": "FormulaZero-Hotspot", "address": "10.42.0.1", "device": "wlan0"}

FZ_HOTSPOT=1 shows the panel anyway (for trying it on a Mac); FZ_HOTSPOT=0 never shows it.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time

from ..sim.entities import user_data_dir

DEFAULTS = dict(ssid="FormulaZero", password="formulazero", url="",
                connection="FormulaZero-Hotspot", address="10.42.0.1", device="wlan0")
WEB_PORT = 80        # set by the display to the port the web pages actually got (8080 if 80 wasn't allowed)
POLL_S = 3.0


def config() -> dict:
    cfg = dict(DEFAULTS)
    try:
        data = json.loads((user_data_dir() / "hotspot.json").read_text())
        if isinstance(data, dict):
            cfg.update({k: str(v) for k, v in data.items() if k in DEFAULTS and v})
    except (OSError, ValueError):
        pass
    if not cfg["url"]:      # url left out: the hotspot address on whichever port the pages are on
        port = "" if WEB_PORT == 80 else f":{WEB_PORT}"
        cfg["url"] = f"http://{cfg['address']}{port}/"
    return cfg


def wifi_join(cfg: dict) -> str:
    """The standard Wi-Fi QR payload (phones offer to join when they scan it)."""
    esc = lambda s: "".join("\\" + ch if ch in '\\;,:"' else ch for ch in s)
    return f"WIFI:T:WPA;S:{esc(cfg['ssid'])};P:{esc(cfg['password'])};;"


def qr_matrix(data: str) -> list[list[bool]] | None:
    """QR modules (True = dark), or None if segno isn't installed (then the panel is text only)."""
    try:
        import segno
    except ImportError:
        return None
    return [[bool(v) for v in row] for row in segno.make(data, error="m", micro=False).matrix]


def _run(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def hotspot_up(cfg: dict) -> bool:
    out = _run(["ip", "-4", "-o", "addr", "show", "dev", cfg["device"]])
    if f"inet {cfg['address']}/" in out:
        return True
    names = _run(["nmcli", "-t", "-f", "NAME", "connection", "show", "--active"]).splitlines()
    return cfg["connection"] in names


def device_joined(cfg: dict) -> bool:
    """Any neighbour on the hotspot that has answered (a phone that joined the Wi-Fi)."""
    for line in _run(["ip", "neigh", "show", "dev", cfg["device"]]).splitlines():
        if "lladdr" in line and not line.split()[-1] in ("FAILED", "INCOMPLETE"):
            return True
    return False


class Monitor:
    """Polls in a background thread so the frame loop never waits on `ip`/`nmcli`."""

    def __init__(self):
        self.cfg = config()
        self.prefix = self.cfg["address"].rsplit(".", 1)[0] + "."
        self.force = os.environ.get("FZ_HOTSPOT")
        self.active = self.force == "1"
        self.joined = False
        self._web_guest = False
        self._stop = threading.Event()
        self.qr = (qr_matrix(wifi_join(self.cfg)), qr_matrix(self.cfg["url"]))
        if self.force is None:
            threading.Thread(target=self._loop, name="fz-hotspot", daemon=True).start()

    def web_request(self, client_ip: str) -> None:
        """Called by the web server for every request: a visitor from the hotspot means someone's in."""
        if client_ip.startswith(self.prefix):
            self._web_guest = True
            self.joined = True

    def showing(self) -> bool:
        return self.active and not self.joined and self.force != "0"

    def _loop(self):
        while not self._stop.is_set():
            up = hotspot_up(self.cfg)
            if up and not self.active:              # (re)started: wait for someone new
                self.joined = self._web_guest = False
            self.active = up
            if up and not self.joined and device_joined(self.cfg):
                self.joined = True
            self._stop.wait(POLL_S)

    def stop(self):
        self._stop.set()


MONITOR: Monitor | None = None      # set by the display's run()


# ---------------------------------------------------------------------------------- drawing
PANEL_W, PANEL_H = 300, 128
QR_W = 62          # world px per QR code, quiet zone included


def rect(track_w: int) -> tuple[int, int, int, int]:
    return ((track_w - PANEL_W) // 2, 58, PANEL_W, PANEL_H)


def draw(c, mon: Monitor, track_w: int, accent=(255, 210, 60)):
    x0, y0, w, h = rect(track_w)
    white, dim = (240, 240, 250), (150, 152, 175)
    c.rect((10, 11, 24), (x0, y0, w, h), radius=4)
    c.rect(accent, (x0, y0, w, 3))
    c.text("big", "JOIN THE RACE", accent, (x0 + 10, y0 + 8))
    c.text("small", "Pick your team and follow the timing on your phone", dim, (x0 + 10, y0 + 27))
    cfg = mon.cfg
    y = y0 + 42
    c.text("code", "1  JOIN THE WI-FI", white, (x0 + 10, y))
    c.text("small", "Network", dim, (x0 + 18, y + 12))
    c.text("monob", cfg["ssid"], white, (x0 + 60, y + 12))
    c.text("small", "Password", dim, (x0 + 18, y + 23))
    c.text("monob", cfg["password"], white, (x0 + 60, y + 23))
    y += 42
    c.text("code", "2  OPEN THE WEB PAGE", white, (x0 + 10, y))
    c.text("monob", cfg["url"].removeprefix("http://").rstrip("/"), accent, (x0 + 18, y + 12))
    c.text("small", "This goes away when the first phone connects", dim, (x0 + 10, y0 + h - 12))
    qx = x0 + w - 2 * QR_W - 14
    for k, (mat, label) in enumerate(zip(mon.qr, ("Wi-Fi", "Web page"))):
        if mat is None:
            continue
        _qr(c, mat, qx + k * (QR_W + 6), y0 + 40)
        c.text("small", label, dim, (qx + k * (QR_W + 6) + QR_W / 2 - c.size("small", label) / 2, y0 + 40 + QR_W + 3))


def _qr(c, mat, x, y):
    """Crisp modules: whole device pixels each, centred in a white QR_W square."""
    import pygame
    n = len(mat)
    side = round(QR_W * c.k)
    m = max(1, side // (n + 4))                  # 2-module quiet zone each side
    px, py = (round(v) for v in c._p(x, y))
    pygame.draw.rect(c.surf, (255, 255, 255), (px, py, side, side), border_radius=max(1, round(c.k)))
    off = (side - m * n) // 2
    for r, row in enumerate(mat):
        for col, dark in enumerate(row):
            if dark:
                c.surf.fill((0, 0, 0), (px + off + col * m, py + off + r * m, m, m))
