import time

import pytest

from formulazero.web import wifi


def _home_hub():
    from formulazero.web.hub import Hub
    h = Hub()
    h.trust_loopback = True
    return h


class FakeNM:
    """Just enough nmcli for the Wi-Fi page: a home network, the hotspot, an imager profile."""

    def __init__(self, allowed=True):
        self.allowed = allowed
        self.calls = []
        self.conns = {
            "preconfigured": dict(ssid="HomeNet", mode="infrastructure", auto="yes", prio="0", key="wpa-psk"),
            "FormulaZero-Hotspot": dict(ssid="FormulaZero", mode="ap", auto="yes", prio="-100", key="wpa-psk"),
        }
        self.active = "preconfigured"
        self.fail_up = set()

    def __call__(self, args, timeout=15):
        self.calls.append(args)
        if args[0] == "ip":
            return 0, "3: wlan0    inet 192.168.4.24/24 brd 192.168.4.255 scope global wlan0", ""
        a = [x for x in args[1:] if x not in ("-t",)]
        if a[:2] == ["--wait", "45"]:
            a = a[2:]
        if a[:2] == ["-f", "PERMISSION,VALUE"]:
            v = "yes" if self.allowed else "auth"
            return 0, f"org.freedesktop.NetworkManager.settings.modify.system:{v}\n", ""
        if a[:3] == ["-f", "DEVICE,TYPE,STATE,CONNECTION", "device"]:
            return 0, f"wlan0:wifi:connected:{self.active}\nlo:loopback:connected (externally):lo\n", ""
        if a[0] == "-f" and a[2:] == ["connection", "show"]:
            rows = [f"{n}:802-11-wireless:{c['auto']}:{c['prio']}:{'yes' if n == self.active else 'no'}"
                    for n, c in self.conns.items()]
            return 0, "\n".join(r if a[1] != "NAME" else r.split(":")[0] for r in rows) + "\nlo:loopback:no:0:yes\n", ""
        if a[0] == "-f" and a[2] == "connection" and a[3] == "show":
            c = self.conns.get(a[4])
            if c is None:
                return 10, "", "Error: no such connection profile."
            vals = {"802-11-wireless.ssid": c["ssid"], "802-11-wireless.mode": c["mode"],
                    "802-11-wireless-security.key-mgmt": c["key"]}
            return 0, "\n".join(f"{k}:{vals[k]}" for k in a[1].split(",")), ""
        if a[:3] == ["-f", "IN-USE,SSID,SIGNAL,SECURITY", "device"]:
            return 0, ("*:HomeNet:70:WPA2\n:HomeNet:80:WPA2\n:Cafe\\: Free:40:--\n:FormulaZero:99:WPA2\n"
                       "::30:WPA2\n"), ""
        write = a[0] == "connection" and a[1] in ("add", "modify", "delete", "up")
        if write and not self.allowed and a[1] != "up":
            return 4, "", "Error: Failed to add/activate new connection: Not authorized to control networking."
        if a[:2] == ["connection", "add"]:
            kv = dict(zip(a[2::2], a[3::2]))
            self.conns[kv["con-name"]] = dict(ssid=kv["ssid"], mode="infrastructure", auto="yes",
                                              prio=kv["connection.autoconnect-priority"],
                                              key=kv.get("wifi-sec.key-mgmt", ""), psk=kv.get("wifi-sec.psk"))
            return 0, "Connection successfully added.", ""
        if a[:2] == ["connection", "modify"]:
            kv = dict(zip(a[3::2], a[4::2]))
            if "wifi-sec.psk" in kv:
                self.conns[a[2]]["psk"] = kv["wifi-sec.psk"]
            return 0, "", ""
        if a[:2] == ["connection", "delete"]:
            del self.conns[a[2]]
            return 0, "", ""
        if a[:2] == ["connection", "up"]:
            if a[2] in self.fail_up:
                return 4, "", "Error: Connection activation failed: Secrets were required, but not provided."
            self.active = a[2]
            return 0, "", ""
        return 2, "", f"unexpected {args}"


@pytest.fixture
def nm(monkeypatch, tmp_path):
    monkeypatch.setenv("FZ_DATA", str(tmp_path))
    fake = FakeNM()
    monkeypatch.setattr(wifi, "_run", fake)
    monkeypatch.setattr(wifi, "available", lambda: True)
    monkeypatch.setattr(wifi, "SETTLE_S", 0)
    wifi.JOB.state = dict(state="idle")
    return fake


def test_terse_escapes():
    assert wifi.split_terse(r"*:Cafe\: Free:40:WPA\\2") == ["*", "Cafe: Free", "40", "WPA\\2"]


def test_status_hides_hotspot(nm):
    s = wifi.status()
    assert s["ssid"] == "HomeNet" and s["ip"] == "192.168.4.24" and not s["hotspot"] and s["can_modify"]
    assert [n["ssid"] for n in s["saved"]] == ["HomeNet"]


def test_scan_dedups_and_skips_own_hotspot(nm):
    nets = wifi.scan()
    assert [n["ssid"] for n in nets] == ["HomeNet", "Cafe: Free"]
    assert nets[0]["signal"] == 80 and nets[0]["in_use"] and not nets[1]["secure"]


def test_add_new_and_update_existing(nm):
    r = wifi.add("Grandma's Wi-Fi", "biscuits1")
    assert r["name"] == "Grandma's Wi-Fi" and not r["updated"]
    assert nm.conns["Grandma's Wi-Fi"]["psk"] == "biscuits1" and nm.conns["Grandma's Wi-Fi"]["prio"] == "10"
    r = wifi.add("HomeNet", "newpassword")
    assert r["updated"] and r["name"] == "preconfigured" and nm.conns["preconfigured"]["psk"] == "newpassword"


def test_add_checks_input(nm):
    for ssid, pw in [("", "password1"), ("x" * 33, "password1"), ("Net", "short"), ("Net", "x" * 64)]:
        with pytest.raises(wifi.WifiError):
            wifi.add(ssid, pw)
    wifi.add("Open", "")
    assert nm.conns["Open"]["key"] == ""


def test_forget_rules(nm):
    with pytest.raises(wifi.WifiError) as e:
        wifi.forget("preconfigured")
    assert e.value.code == 409
    with pytest.raises(wifi.WifiError):
        wifi.forget("FormulaZero-Hotspot")
    wifi.add("Spare", "password1")
    wifi.forget("Spare")
    assert "Spare" not in nm.conns


def _wait_job():
    for _ in range(200):
        if wifi.JOB.snapshot()["state"] != "connecting":
            return wifi.JOB.snapshot()
        time.sleep(0.01)
    raise AssertionError("job never finished")


def test_connect_now_and_fall_back(nm):
    nm.active = "FormulaZero-Hotspot"
    assert wifi.status()["hotspot"]
    wifi.add("HomeNet2", "password1", connect=True)
    assert _wait_job()["state"] == "connected" and nm.active == "HomeNet2"
    nm.active = "FormulaZero-Hotspot"
    nm.fail_up.add("preconfigured")
    wifi.connect("preconfigured")
    j = _wait_job()
    assert j["state"] == "failed" and j["back_on"] == "FormulaZero-Hotspot" and nm.active == "FormulaZero-Hotspot"


def test_not_allowed_says_what_to_run(nm):
    nm.allowed = False
    assert wifi.status()["can_modify"] is False
    with pytest.raises(wifi.WifiError) as e:
        wifi.add("Net", "password1")
    assert e.value.code == 403 and "wifi-permissions.sh" in str(e.value)


def test_web_routes(nm):
    from tests.test_web import _get, _post
    from formulazero.web.hub import Hub
    from formulazero.web.server import WebServer
    web = WebServer(_home_hub(), port=0, host="127.0.0.1").start()
    try:
        code, ctype, body = _get(web.port, "/settings")
        assert code == 200 and b"Add a Wi-Fi network" in body and _get(web.port, "/wifi")[2] == body
        code, _, body = _get(web.port, "/api/wifi")
        assert code == 200 and b"HomeNet" in body and b"psk" not in body
        code, r = _post(web.port, "/api/wifi", {"ssid": "Net", "password": "short"})
        assert code == 400 and "8 to 63" in r["error"]
        code, r = _post(web.port, "/api/wifi", {"ssid": "Net", "password": "password1"})
        assert code == 200 and r["ok"]
        nm.allowed = False
        code, r = _post(web.port, "/api/wifi/forget", {"name": "Net"})
        assert code == 403 and r["fix"]
    finally:
        web.stop()
