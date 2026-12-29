"""Season boosts (Nige): a pit wall raises one car rating, and one characteristic per driver."""
import json

import pytest

from formulazero.sim import boosts as B
from formulazero.sim.championship import Championship
from formulazero.sim.entities import Library, Season, data_dir, default_entries
from formulazero.sim.race import Race
from formulazero.sim.track import load_track
from formulazero.web.hub import Hub, snapshot
from formulazero.web.server import WebServer
from tests.test_web import _get, _post


def _field():
    return Library.load(data_dir() / "library", custom=False), Season.load(data_dir() / "seasons" / "season-1.json")


def test_options_leave_out_the_peak_and_the_weakest():
    lib, season = _field()
    car_peak, drv_peak = B.peaks(lib, season)
    for team_id, drivers in season.lineup:
        ok = B.options(lib, season, team_id)
        assert all(getattr(lib.teams[team_id], k) < car_peak[k] for k in ok["car"])
        assert "reliability" not in ok["car"]
        for d in drivers:
            weak = B.weakest(lib, season, d)
            assert weak and not weak & set(ok["drivers"][d]) and "aggression" not in ok["drivers"][d]
            assert ok["drivers"][d]


def test_car_boosts_worth_the_same_lap_time_never_past_the_best():
    lib, season = _field()
    car_peak, _ = B.peaks(lib, season)
    team_id, (d1, d2) = season.lineup[-1]
    ok = B.options(lib, season, team_id)
    for car in ok["car"]:
        before, after = getattr(lib.teams[team_id], car), \
            getattr(B.apply(lib, season, {team_id: {"car": car}}).teams[team_id], car)
        assert after <= car_peak[car]
        assert after == car_peak[car] or abs((after - before) * B.CAR_S_PER_POINT[car] - B.CAR_WORTH_S) < 1e-9
    dk = ok["drivers"][d1][0]
    out = B.apply(lib, season, {team_id: {"car": ok["car"][0], "drivers": {d1: dk}}})
    assert getattr(out.drivers[d1], dk) == min(100, getattr(lib.drivers[d1], dk) + B.DRIVER_STEP)
    assert out.drivers[d2] == lib.drivers[d2]
    with pytest.raises(ValueError):
        B.check(lib, season, team_id, {"car": "reliability"})
    with pytest.raises(ValueError):
        B.check(lib, season, team_id, {"drivers": {d1: sorted(B.weakest(lib, season, d1))[0]}})
    with pytest.raises(ValueError):
        B.check(lib, season, team_id, {"drivers": {"nobody": "pace"}})


def test_saved_with_the_season_and_cleared_by_a_new_one(tmp_path, monkeypatch):
    monkeypatch.setenv("FZ_DATA", str(tmp_path))
    champ = Championship.load("season-1")
    team_id, (d1, _) = champ.season.lineup[-1]
    ok = B.options(champ.base, champ.season, team_id)
    champ.set_boost(team_id, {"car": ok["car"][0], "drivers": {d1: ok["drivers"][d1][0]}})
    again = Championship.load("season-1")
    assert again.boosts[team_id]["car"] == ok["car"][0]
    k = ok["car"][0]
    want = B.car_value(getattr(again.base.teams[team_id], k), k, B.peaks(again.base, again.season)[0][k])
    assert getattr(next(e for e in again.entries() if e.team.id == team_id).team, k) == want
    assert {e.team.id: e.team for e in default_entries()}[team_id] == again.lib.teams[team_id]
    again.reset()
    assert Championship.load("season-1").boosts == {}


def test_pit_wall_boost_from_home_and_with_the_team_link(tmp_path, monkeypatch):
    monkeypatch.setenv("FZ_DATA", str(tmp_path))
    from formulazero.web import teamkeys
    hub = Hub()
    web = WebServer(hub, port=0, host="127.0.0.1").start()       # loopback = outside visitor
    try:
        port = web.port
        info = json.loads(_get(port, "/api/boost?team=vantor")[2])
        assert info["locked"] is False and info["car"] is None
        car = info["car_options"][0]
        assert _post(port, "/api/boost", {"team": "vantor", "car": car})[0] == 403
        key = teamkeys.all_keys(["vantor"])["vantor"]
        code, out = _post(port, "/api/boost", {"team": "vantor", "car": car, "key": key})
        assert code == 200 and out["car"] == car
        assert _post(port, "/api/boost", {"team": "vantor", "car": "reliability", "key": key})[0] == 400
        hub.trust_loopback = True                                # from home, round 1 under way: locked
        race = Race(load_track("harbour"), default_entries(), laps=1, seed=5)
        hub.publish(snapshot(race, "racing", extra=dict(mode=dict(kind="season", round=1), waiting=False)))
        assert _post(port, "/api/boost", {"team": "vantor", "car": None})[0] == 409
        assert json.loads(_get(port, "/api/boost?team=vantor")[2])["locked"] is True
    finally:
        teamkeys._fails.clear()
        web.stop()


def test_held_grid_rebuilt_with_the_boosts(tmp_path, monkeypatch):
    monkeypatch.setenv("FZ_DATA", str(tmp_path))
    from formulazero.web.headless import Runner
    hub = Hub()
    hub.season = "season-1"
    run = Runner(hub)
    champ = Championship.load("season-1")
    run.start(champ.next_round()[1], 2, 9, champ=champ)
    car = run.race.cars[0]
    run.race.set_strategy(car.number, "hard", None, None)
    team_id = car.entry.team.id
    k = B.options(champ.base, champ.season, team_id)["car"][0]
    Championship.load("season-1").set_boost(team_id, {"car": k})
    run.handle({"cmd": "go"})
    now = run.race.car(car.number)
    assert getattr(now.entry.team, k) > getattr(champ.base.teams[team_id], k)
    assert now.compound == "hard" and run.race.seed == 9
