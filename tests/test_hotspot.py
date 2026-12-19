import json

from formulazero.render import hotspot


def test_config_and_join_string(tmp_path, monkeypatch):
    monkeypatch.setenv("FZ_DATA", str(tmp_path))
    cfg = hotspot.config()
    assert hotspot.wifi_join(cfg) == "WIFI:T:WPA;S:FormulaZero;P:formulazero;;"
    (tmp_path / "hotspot.json").write_text(json.dumps({"password": "a;b"}))
    assert hotspot.wifi_join(hotspot.config()) == "WIFI:T:WPA;S:FormulaZero;P:a\\;b;;"


def test_panel_until_someone_joins(tmp_path, monkeypatch):
    monkeypatch.setenv("FZ_DATA", str(tmp_path))
    monkeypatch.setenv("FZ_HOTSPOT", "1")
    m = hotspot.Monitor()
    assert m.showing()
    m.web_request("192.168.4.20")          # the home LAN doesn't count
    assert m.showing()
    m.web_request("10.42.0.31")
    assert not m.showing()
