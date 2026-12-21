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
    ch = s["chart"]
    assert len(ch["grid"]) == 22 and ch["laps"] and all(len(set(lap)) == len(lap) for lap in ch["laps"])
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
        assert _post(port, "/api/control", {"action": "skip"})[0] == 200
        assert hub.commands() == [dict(cmd="start", track="harbour", laps=5, seed=7, grid="quali"),
                                  dict(cmd="next_round"), dict(cmd="skip")]
    finally:
        web.stop()


def test_setup_names_and_new_championship(tmp_path, monkeypatch):
    monkeypatch.setenv("FZ_DATA", str(tmp_path))
    from formulazero.sim.championship import Championship
    hub = Hub()
    web = WebServer(hub, port=0, host="127.0.0.1").start()
    try:
        port = web.port
        assert _get(port, "/setup")[0] == 200
        s = json.loads(_get(port, "/api/setup")[2])
        assert len(s["teams"]) == 11 and not s["customised"]
        lv = [t["traits"]["power"] for t in s["teams"]]
        assert min(lv) == 1 and max(lv) == 5 and len(s["traits"]["driver"]) == len(s["teams"][0]["drivers"][0]["traits"])
        t0 = s["teams"][0]
        t0.update(name="Nige Racing", short="nig", owner="Nige")
        t0["drivers"][0].update(name="Speedy Gonzo", code="spg")
        code, s2 = _post(port, "/api/setup", dict(name="Friends Cup", teams=s["teams"]))
        assert code == 200 and s2["customised"] and s2["name"] == "Friends Cup"
        assert s2["teams"][0]["name"] == "Nige Racing" and s2["teams"][0]["short"] == "NIG"
        # the race and the standings use the new names; ids stay
        champ = Championship.load("season-1")
        e = champ.entries()[0]
        assert (e.team.name, e.team.owner, e.driver.code) == ("Nige Racing", "Nige", "SPG")
        assert champ.season.name == "Friends Cup"
        assert default_entries()[0].driver.name == "Speedy Gonzo"
        assert json.loads(_get(port, "/api/championship")[2])["owners"] == {t0["id"]: "Nige"}
        # clashing codes and empty names are refused
        bad = json.loads(json.dumps(s["teams"]))
        bad[1]["drivers"][0]["code"] = "SPG"
        assert _post(port, "/api/setup", dict(teams=bad))[0] == 400
        bad = json.loads(json.dumps(s["teams"]))
        bad[2]["name"] = "  "
        assert _post(port, "/api/setup", dict(teams=bad))[0] == 400
        # a new championship clears the standings (keeping a copy) and starts round 1
        race = Race(load_track("neon-strip"), champ.entries(), laps=1, seed=2)
        race.run()
        champ.record(race)
        code, r = _post(port, "/api/championship/start", dict(name="Friends Cup", teams=s2["teams"]))
        assert code == 200 and r["archived"]
        assert (tmp_path / "seasons" / r["archived"]).exists()
        assert Championship.load("season-1").done == 0
        assert hub.commands() == [dict(cmd="next_round")]
        # reset puts the original names back
        s3 = _post(port, "/api/setup/reset", {})[1]
        assert not s3["customised"] and s3["teams"][0]["name"] == t0["default"]["name"]
        assert Championship.load("season-1").season.name == "Season 1"
    finally:
        web.stop()
