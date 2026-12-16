import json
import urllib.request

from formulazero.sim.entities import default_entries
from formulazero.sim.race import Race
from formulazero.sim.track import load_track
from formulazero.web.hub import Hub, snapshot
from formulazero.web.server import WebServer


def _get(port, path):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as r:
        return r.status, r.headers.get("Content-Type"), r.read()


def _post(port, path, body):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_snapshot_rows_and_sectors():
    race = Race(load_track("neon-strip"), default_entries(), laps=2, seed=3)
    race.run(until=200)
    s = snapshot(race, "racing")
    assert len(s["rows"]) == 22 and s["rows"][0]["pos"] == 1
    assert all(len(r["sectors"]) == 3 for r in s["rows"])
    assert any(k for r in s["rows"] for k in r["sectors"])
    json.dumps(s)


def test_pages_and_api(tmp_path, monkeypatch):
    monkeypatch.setenv("FZ_DATA", str(tmp_path))
    hub = Hub()
    web = WebServer(hub, port=0, host="127.0.0.1").start()
    try:
        port = web.port
        for page in ("/", "/live", "/championship", "/race", "/static/style.css", "/static/common.js"):
            code, _, body = _get(port, page)
            assert code == 200 and body
        race = Race(load_track("harbour"), default_entries(), laps=1, seed=5)
        hub.publish(snapshot(race, "grid"))
        assert json.loads(_get(port, "/api/live")[2])["track"]["id"] == "harbour"
        tracks = json.loads(_get(port, "/api/tracks")[2])
        assert {t["id"] for t in tracks} >= {"neon-strip", "harbour"}
        code, ctype, _ = _get(port, "/tracks/harbour/preview.png")
        assert code == 200 and ctype == "image/png"
        champ = json.loads(_get(port, "/api/championship")[2])
        assert champ["done"] == 0 and champ["next"]["round"] == 1 and champ["next"]["name"]

        assert _post(port, "/api/race", {"track": "nope"})[0] == 400
        assert _post(port, "/api/race", {"track": "harbour", "laps": "x"})[0] == 400
        assert _post(port, "/api/race", {"track": "harbour", "laps": 5, "seed": "7"})[0] == 200
        assert _post(port, "/api/control", {"action": "next_round"})[0] == 200
        assert _post(port, "/api/control", {"action": "explode"})[0] == 400
        assert hub.commands() == [dict(cmd="start", track="harbour", laps=5, seed=7, grid="pace"),
                                  dict(cmd="next_round")]
    finally:
        web.stop()
