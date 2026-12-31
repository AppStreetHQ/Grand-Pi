import json
import urllib.request

from grandpi.sim.entities import default_entries
from grandpi.sim.race import Race
from grandpi.sim.track import load_track
from grandpi.web.hub import Hub, snapshot
from grandpi.web.server import WebServer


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


def test_venue_list_is_kept_on_disk(tmp_path, monkeypatch):
    from grandpi import cache
    from grandpi.web import server
    monkeypatch.setattr(cache, "ROOT", tmp_path)
    monkeypatch.setattr(cache, "_mem", {})
    monkeypatch.setattr(server, "_track_cache", {})
    first = server.track_list()
    monkeypatch.setattr(cache, "_mem", {})              # as after a restart: nothing is measured again
    monkeypatch.setattr(server, "_track_cache", {})
    monkeypatch.setattr(server, "load_track", lambda tid: 1 / 0)
    assert server.track_list() == first and len(first) >= 10


def test_pages_and_api(tmp_path, monkeypatch):
    monkeypatch.setenv("GP_DATA", str(tmp_path))
    hub = Hub()
    hub.trust_loopback = True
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
    monkeypatch.setenv("GP_DATA", str(tmp_path))
    from grandpi.sim.championship import Championship
    hub = Hub()
    hub.trust_loopback = True
    web = WebServer(hub, port=0, host="127.0.0.1").start()
    try:
        port = web.port
        assert _get(port, "/setup")[0] == 200
        s = json.loads(_get(port, "/api/setup")[2])
        assert len(s["teams"]) == 11 and not s["customised"]
        lv = [t["traits"]["power"] for t in s["teams"]]
        assert min(lv) == 1 and max(lv) == 5 and len(s["traits"]["driver"]) == len(s["teams"][0]["drivers"][0]["traits"])
        t0 = s["teams"][0]
        t0.update(name="Nige Racing", short="nig", owner="Alexandra Hill-Bridges")
        t0["drivers"][0].update(name="Speedy Gonzo", code="spg")
        code, s2 = _post(port, "/api/setup", dict(name="Friends Cup", teams=s["teams"]))
        assert code == 200 and s2["customised"] and s2["name"] == "Friends Cup"
        assert s2["teams"][0]["name"] == "Nige Racing" and s2["teams"][0]["short"] == "NIG"
        # the race and the standings use the new names; ids stay
        champ = Championship.load("season-1")
        e = champ.entries()[0]
        assert (e.team.name, e.team.owner, e.driver.code) == ("Nige Racing", "Alexandra Hill-Bridges", "SPG")
        assert champ.season.name == "Friends Cup"
        assert default_entries()[0].driver.name == "Speedy Gonzo"
        assert json.loads(_get(port, "/api/championship")[2])["owners"] == {t0["id"]: "Alexandra Hill-Bridges"}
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
        # circuits for the next season: at least one, surprise count within the ticks
        assert _post(port, "/api/circuits", {"tracks": []})[0] == 400
        assert _post(port, "/api/circuits", {"tracks": ["oval"], "random": 3})[0] == 400
        code, cir = _post(port, "/api/circuits", {"tracks": ["oval", "harbour", "nope"], "random": None})
        assert code == 200 and sorted(cir["chosen"]) == ["harbour", "oval"] and cir["random"] is None
        # reset puts the original names back
        s3 = _post(port, "/api/setup/reset", {})[1]
        assert not s3["customised"] and s3["teams"][0]["name"] == t0["default"]["name"]
        assert Championship.load("season-1").season.name == "Season 1"
    finally:
        web.stop()


def test_outside_visitors_watch_only(tmp_path, monkeypatch):
    """Loopback without trust_loopback = outside (a proxy or tunnel on the Pi)."""
    monkeypatch.setenv("GP_DATA", str(tmp_path))
    from grandpi.web import teamkeys
    from grandpi.web.server import is_home
    hub = Hub()
    web = WebServer(hub, port=0, host="127.0.0.1").start()
    try:
        port = web.port
        race = Race(load_track("harbour"), default_entries(), laps=1, seed=5)
        hub.publish(snapshot(race, "racing"))
        for page in ("/live", "/view", "/championship", "/api/live", "/api/championship", "/team/vantor", "/api/setup"):
            assert _get(port, page)[0] == 200, page
        assert json.loads(_get(port, "/api/whoami")[2]) == {"home": False}
        for page in ("/race", "/setup", "/settings", "/api/wifi", "/api/teamkeys"):
            try:
                _get(port, page)
                raise AssertionError(page)
            except urllib.error.HTTPError as e:
                assert e.code == 403, page
        assert _post(port, "/api/control", {"action": "pause"})[0] == 403
        assert _post(port, "/api/race", {"track": "harbour"})[0] == 403
        assert _post(port, "/api/teamkeys/reset", {"team": "vantor"})[0] == 403
        car = next(r for r in snapshot(race, "racing")["rows"] if r["team_id"] == "vantor")["number"]
        other = next(r for r in snapshot(race, "racing")["rows"] if r["team_id"] != "vantor")["number"]
        key = teamkeys.all_keys(["vantor"])["vantor"]
        assert _post(port, "/api/strategy", {"number": car, "pit_now": True})[0] == 403
        assert _post(port, "/api/strategy", {"number": other, "pit_now": True, "key": key})[0] == 403
        assert _post(port, "/api/strategy", {"number": car, "pit_now": True, "key": key})[0] == 200
        assert hub.commands() == [dict(cmd="strategy", number=car, pit_now=True)]
        for _ in range(12):                      # wrong guesses lock the visitor out, even with the right key
            _post(port, "/api/strategy", {"number": car, "pit_now": True, "key": "nope"})
        assert _post(port, "/api/strategy", {"number": car, "pit_now": True, "key": key})[0] == 429
    finally:
        web.stop()
        teamkeys._fails.clear()
    assert is_home("192.168.1.20", {}) and not is_home("192.168.1.20", {"X-Forwarded-For": "8.8.8.8"})
    assert not is_home("127.0.0.1", {}) and not is_home("81.2.3.4", {})


def test_public_listener_is_always_outside(tmp_path, monkeypatch):
    monkeypatch.setenv("GP_DATA", str(tmp_path))
    hub = Hub()
    hub.trust_loopback = True                   # even then: the proxy's listener never counts as home
    web = WebServer(hub, port=0, host="127.0.0.1")
    web.add_port(0, "127.0.0.1", public=True)
    web.start(quiet=True)
    try:
        pub = web.also[0].server_address[1]
        assert _post(web.port, "/api/control", {"action": "pause"})[0] == 200
        keys = json.loads(_get(web.port, "/api/teamkeys")[2])
        assert len(keys) == 11 and all(len(k["key"]) >= 16 for k in keys)
        assert _post(web.port, "/api/teamkeys/reset", {"team": keys[0]["id"]})[0] == 200
        assert json.loads(_get(web.port, "/api/teamkeys")[2])[0]["key"] != keys[0]["key"]
        assert _post(pub, "/api/control", {"action": "pause"})[0] == 403
        assert json.loads(_get(pub, "/api/whoami")[2]) == {"home": False}
    finally:
        web.stop()


def test_round_waits_for_start_race(tmp_path, monkeypatch):
    monkeypatch.setenv("GP_DATA", str(tmp_path))
    from grandpi.sim.championship import Championship
    from grandpi.web.headless import Runner
    hub = Hub()
    run = Runner(hub)
    champ = Championship.load("season-1")
    run.start(champ.next_round()[1], 3, 5, champ=champ)
    assert run.snap()["waiting"]
    run.tick(30.0)                                    # held: the lights never come on
    assert run.race.t == 0 and run.snap()["phase"] == "grid"
    num = run.race.cars[0].number
    run.handle(dict(cmd="strategy", number=num, tyre="wet"))
    assert run.race.car(num).compound == "wet"       # picked during the hold: it starts on wets
    run.handle(dict(cmd="go"))
    for _ in range(15):
        run.tick(1.0)
    assert run.race.t > 0 and not run.snap()["waiting"] and run.race.car(num).compound == "wet"
    from grandpi.sim.entities import save_settings
    save_settings(autorun=True)                       # autorun: rounds follow on by themselves
    run.start(champ.next_round()[1], 3, 5, champ=champ)
    assert not run.snap()["waiting"]


def test_one_off_from_the_web_waits_too(tmp_path, monkeypatch):
    """A single race started from the web holds on the grid for Start race too, so Team
    Principals can set their strategy (Nige); a race started on the command line doesn't."""
    monkeypatch.setenv("GP_DATA", str(tmp_path))
    from grandpi.web.headless import Runner
    run = Runner(Hub())
    run.start("park", 3, 5)
    assert not run.snap()["waiting"]
    run.handle(dict(cmd="start", track="park", laps=3, seed=5, grid="quali"))
    assert run.snap()["waiting"]
    run.handle(dict(cmd="restart"))                   # Same race again / Race again here: holds too
    assert run.snap()["waiting"]
    run.handle(dict(cmd="go"))
    assert not run.snap()["waiting"]
    from grandpi.sim.entities import save_settings
    save_settings(autorun=True)
    run.handle(dict(cmd="start", track="park", laps=3, seed=5, grid="quali"))
    assert not run.snap()["waiting"]


def test_pit_wall_links_learn_the_public_address(tmp_path, monkeypatch):
    """Links use the address friends come in on (via the internet-facing listener), kept on the Pi."""
    monkeypatch.setenv("GP_DATA", str(tmp_path))
    from grandpi.sim.entities import load_settings
    from grandpi.web.server import public_address
    assert public_address({"Host": "race.example.com"}) == "https://race.example.com"
    assert public_address({"Host": "race.example.com:443", "X-Forwarded-Proto": "http"}) == "http://race.example.com"
    for bad in ("192.168.4.24:8080", "localhost:8090", "grandpi.local", "", "evil.com/x"):
        assert public_address({"Host": bad}) is None, bad
    hub = Hub()
    hub.trust_loopback = True
    web = WebServer(hub, port=0, host="127.0.0.1")
    web.add_port(0, "127.0.0.1", public=True)
    web.start(quiet=True)
    try:
        home, outside = web.port, web.also[-1].server_address[1]
        _get(home, "/live")                                       # home visits teach nothing
        assert not load_settings().get("public_address")
        req = urllib.request.Request(f"http://127.0.0.1:{outside}/live", headers={"Host": "race.example.com"})
        urllib.request.urlopen(req, timeout=5).read()
        assert load_settings()["public_address"] == "https://race.example.com"
        assert json.loads(_get(home, "/api/settings")[2])["public_address"] == "https://race.example.com"
        assert _post(home, "/api/settings", {"public_address": "not a url"})[0] == 400
        assert _post(home, "/api/settings", {"public_address": "https://other.example.org/"})[1] == \
            {"public_address": "https://other.example.org"}
        assert _post(outside, "/api/settings", {"public_address": "https://evil.example"})[0] == 403
        assert _get(home, "/api/teamkeys")[0] == 200
    finally:
        web.stop()
