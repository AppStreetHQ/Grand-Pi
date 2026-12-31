"""Wi-Fi settings from the web page: see what the Pi is on, scan, add a network, forget one.

Everything goes through NetworkManager's `nmcli` (as Raspberry Pi OS Bookworm and later use),
with argument lists, never a shell. The display runs as an ordinary user, so changing system
connections needs a one-off polkit rule: `sudo bash deploy/wifi-permissions.sh` on the Pi. Without
it the page still shows the status and says what to run.

Adding a network only saves it (NetworkManager joins it by itself next time it's in range, ahead
of the Grand Pi hotspot fallback). "Connect now" also switches over in a background thread,
since the phone that asked is usually on the hotspot that is about to go: if joining fails, the
connection that was up before (hotspot or home Wi-Fi) is brought back. Passwords are never sent
back to the page.
"""
from __future__ import annotations

import getpass
import ipaddress
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

from ..render.hotspot import config as hotspot_config

SETTLE_S = 2.0
PRIORITY = 10                       # ahead of the hotspot fallback and imager's "preconfigured" (0)
WIFI_TYPES = ("802-11-wireless", "wifi")
SCRIPT = Path(__file__).resolve().parents[2] / "deploy" / "wifi-permissions.sh"
FIX = f"ssh -t {getpass.getuser()}@{socket.gethostname()}.local 'sudo bash {SCRIPT}'"


class WifiError(Exception):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


def _run(args: list[str], timeout: float = 15) -> tuple[int, str, str]:
    """Run a command; (returncode, stdout, stderr). Tests replace this."""
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except FileNotFoundError:
        return 127, "", f"{args[0]} not found"
    except subprocess.TimeoutExpired:
        return 124, "", "timed out"


def available() -> bool:
    return shutil.which("nmcli") is not None


def nmcli(*args: str, timeout: float = 15) -> str:
    rc, out, err = _run(["nmcli", *args], timeout)
    if rc != 0:
        msg = (err or out).strip().removeprefix("Error: ")
        if "not authorized" in msg.lower() or "insufficient privileges" in msg.lower():
            raise WifiError(f"The Pi won't let Grand Pi change Wi-Fi settings yet. Run this once: {FIX}", 403)
        raise WifiError(msg or f"nmcli failed ({rc})", 500)
    return out


def split_terse(line: str) -> list[str]:
    """One line of `nmcli -t` output: fields split on ':', with '\\:' and '\\\\' escaped."""
    fields, cur, esc = [], [], False
    for ch in line:
        if esc:
            cur.append(ch)
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            fields.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    fields.append("".join(cur))
    return fields


def _props(name: str, *fields: str) -> dict[str, str]:
    out = nmcli("-t", "-f", ",".join(fields), "connection", "show", name)
    props = {}
    for line in out.splitlines():
        key, _, val = line.partition(":")
        props[key] = val.replace("\\:", ":").replace("\\\\", "\\")
    return props


# ------------------------------------------------------------------------------------ reading
def saved() -> list[dict]:
    """Wi-Fi networks the Pi knows (the hotspot and any other access-point profile left out)."""
    hotspot = hotspot_config()["connection"]
    nets = []
    for line in nmcli("-t", "-f", "NAME,TYPE,AUTOCONNECT,AUTOCONNECT-PRIORITY,ACTIVE", "connection", "show").splitlines():
        f = split_terse(line)
        if len(f) < 5 or f[1] not in WIFI_TYPES or f[0] == hotspot:
            continue
        try:
            p = _props(f[0], "802-11-wireless.ssid", "802-11-wireless.mode")
        except WifiError:
            p = {}
        if p.get("802-11-wireless.mode") == "ap":
            continue
        try:
            prio = int(f[3])
        except ValueError:
            prio = 0
        nets.append(dict(name=f[0], ssid=p.get("802-11-wireless.ssid") or f[0], autoconnect=f[2] == "yes",
                         priority=prio, active=f[4] == "yes"))
    nets.sort(key=lambda n: (not n["active"], -n["priority"], n["ssid"].lower()))
    return nets


def _ip(device: str) -> str | None:
    rc, out, _ = _run(["ip", "-4", "-o", "addr", "show", "dev", device], 3)
    for part in out.split():
        if "/" in part:
            try:
                return str(ipaddress.ip_interface(part).ip)
            except ValueError:
                continue
    return None


def can_modify() -> bool | None:
    """Whether NetworkManager lets this user change system connections (None if unknown)."""
    try:
        out = nmcli("-t", "-f", "PERMISSION,VALUE", "general", "permissions")
    except WifiError:
        return None
    for line in out.splitlines():
        f = split_terse(line)
        if f[0] == "org.freedesktop.NetworkManager.settings.modify.system":
            return f[1] == "yes"
    return None


def status() -> dict:
    cfg = hotspot_config()
    if not available():
        return dict(available=False, job=JOB.snapshot())
    device, connection = cfg["device"], None
    for line in nmcli("-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device").splitlines():
        f = split_terse(line)
        if len(f) >= 4 and f[1] == "wifi":
            device = f[0]
            connection = f[3] if f[2].startswith("connected") else None
            break
    ssid = None
    if connection:
        try:
            ssid = _props(connection, "802-11-wireless.ssid").get("802-11-wireless.ssid") or connection
        except WifiError:
            ssid = connection
    hotspot = connection == cfg["connection"]
    return dict(available=True, device=device, connection=connection, ssid=ssid, hotspot=hotspot,
                hotspot_ssid=cfg["ssid"], ip=_ip(device), host=socket.gethostname(), can_modify=can_modify(), fix=FIX,
                saved=saved(), job=JOB.snapshot())


def scan() -> list[dict]:
    """Networks in range, strongest first, one row per name. In hotspot mode this may be empty."""
    try:
        out = nmcli("-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list", "--rescan", "auto",
                    timeout=25)
    except WifiError as e:
        if e.code == 403:
            raise
        return []
    best: dict[str, dict] = {}
    own = hotspot_config()["ssid"]
    for line in out.splitlines():
        f = split_terse(line)
        if len(f) < 4 or not f[1] or f[1] == own:
            continue
        try:
            sig = int(f[2])
        except ValueError:
            sig = 0
        sec = f[3].strip()
        row = dict(ssid=f[1], signal=sig, secure=bool(sec and sec != "--"), security=sec if sec != "--" else "",
                   in_use=f[0].strip() == "*")
        if f[1] not in best or sig > best[f[1]]["signal"]:
            row["in_use"] = row["in_use"] or best.get(f[1], {}).get("in_use", False)
            best[f[1]] = row
    return sorted(best.values(), key=lambda r: (not r["in_use"], -r["signal"], r["ssid"].lower()))


# ------------------------------------------------------------------------------------ changing
def check(ssid: str, password: str) -> None:
    if not ssid or not ssid.strip():
        raise WifiError("Type the Wi-Fi network's name.")
    if len(ssid.encode()) > 32:
        raise WifiError("A Wi-Fi network name is at most 32 bytes.")
    if password:
        hexkey = len(password) == 64 and all(c in "0123456789abcdefABCDEF" for c in password)
        if not hexkey and not (8 <= len(password) <= 63 and password.isascii()):
            raise WifiError("A Wi-Fi password is 8 to 63 characters.")


def add(ssid: str, password: str = "", hidden: bool = False, connect: bool = False) -> dict:
    """Save a network (or update the password of a saved one with the same name), optionally join it now."""
    ssid = ssid.strip("\r\n")
    password = password or ""
    check(ssid, password)
    existing = next((n for n in saved() if n["ssid"] == ssid), None)
    sec = ["wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", password] if password else []
    common = ["connection.autoconnect", "yes", "connection.autoconnect-priority", str(PRIORITY),
              "802-11-wireless.hidden", "yes" if hidden else "no"]
    if existing:
        name = existing["name"]
        if not password:
            sec = ["remove", "802-11-wireless-security"] if _has_security(name) else []
            nmcli("connection", "modify", name, *common)
            if sec:
                nmcli("connection", "modify", name, *sec)
        else:
            nmcli("connection", "modify", name, *common, *sec)
    else:
        names = {split_terse(l)[0] for l in nmcli("-t", "-f", "NAME", "connection", "show").splitlines()}
        name, k = ssid, 2
        while name in names:
            name, k = f"{ssid} ({k})", k + 1
        dev = hotspot_config()["device"]
        nmcli("connection", "add", "type", "wifi", "con-name", name, "ifname", dev, "ssid", ssid, *common, *sec)
    if connect:
        JOB.start(name, ssid)
    return dict(ok=True, name=name, ssid=ssid, updated=bool(existing), connecting=connect)


def _has_security(name: str) -> bool:
    try:
        return bool(_props(name, "802-11-wireless-security.key-mgmt").get("802-11-wireless-security.key-mgmt"))
    except WifiError:
        return False


def connect(name: str) -> dict:
    net = next((n for n in saved() if n["name"] == name), None)
    if net is None:
        raise WifiError("That network isn't saved on the Pi.", 404)
    JOB.start(net["name"], net["ssid"])
    return dict(ok=True, connecting=True)


def forget(name: str) -> dict:
    net = next((n for n in saved() if n["name"] == name), None)
    if net is None:
        raise WifiError("That network isn't saved on the Pi.", 404)
    if net["active"]:
        raise WifiError("The Pi is on that network right now. Connect it to another one first, "
                        "or it would drop off the Wi-Fi.", 409)
    nmcli("connection", "delete", name)
    return dict(ok=True)


class Job:
    """One "connect now" at a time, in the background, with a way back if it fails."""

    def __init__(self):
        self.lock = threading.Lock()
        self.state: dict = dict(state="idle")

    def snapshot(self) -> dict:
        with self.lock:
            return dict(self.state)

    def start(self, name: str, ssid: str) -> None:
        with self.lock:
            if self.state.get("state") == "connecting":
                raise WifiError("The Pi is already switching networks; give it a moment.", 409)
            self.state = dict(state="connecting", ssid=ssid, since=time.time())
        threading.Thread(target=self._run, args=(name, ssid), name="gp-wifi", daemon=True).start()

    def _run(self, name: str, ssid: str) -> None:
        previous = None
        try:
            st = status()
            previous = st.get("connection") if st.get("connection") != name else None
        except WifiError:
            pass
        time.sleep(SETTLE_S)                # let the page get its answer before the hotspot goes
        try:
            nmcli("--wait", "45", "connection", "up", name, timeout=60)
            ip = _ip(hotspot_config()["device"])
            result = dict(state="connected", ssid=ssid, ip=ip)
        except WifiError as e:
            result = dict(state="failed", ssid=ssid, error=str(e))
            if previous:
                try:
                    nmcli("--wait", "45", "connection", "up", previous, timeout=60)
                    result["back_on"] = previous
                except WifiError:
                    pass
        with self.lock:
            self.state = dict(result, at=time.time())


JOB = Job()
