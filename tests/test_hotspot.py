import json

from grandpi.render import hotspot


def test_config_and_join_string(tmp_path, monkeypatch):
    monkeypatch.setenv("GP_DATA", str(tmp_path))
    cfg = hotspot.config()
    assert hotspot.wifi_join(cfg) == "WIFI:T:WPA;S:GrandPi;P:grandprix;;"
    (tmp_path / "hotspot.json").write_text(json.dumps({"password": "a;b"}))
    assert hotspot.wifi_join(hotspot.config()) == "WIFI:T:WPA;S:GrandPi;P:a\\;b;;"


def test_panel_until_someone_joins(tmp_path, monkeypatch):
    monkeypatch.setenv("GP_DATA", str(tmp_path))
    monkeypatch.setenv("GP_HOTSPOT", "1")
    m = hotspot.Monitor()
    assert m.showing()
    m.web_request("192.168.4.20")          # the home LAN doesn't count
    assert m.showing()
    m.web_request("10.42.0.31")
    assert not m.showing()
