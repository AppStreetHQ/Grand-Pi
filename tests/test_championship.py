import os
import tempfile
import unittest

from formulazero.sim.championship import Championship, Standing, _rank
from formulazero.sim.race import Race
from formulazero.sim.track import load_track


class ChampionshipTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls._old = os.environ.get("FZ_DATA")
        os.environ["FZ_DATA"] = cls.tmp.name
        cls.champ = Championship.load("season-1")
        cls.races = []
        for seed in (3, 4):
            rnd, tid = cls.champ.next_round()
            race = Race(load_track(tid), cls.champ.entries(), laps=2, seed=seed, hz=25)
            race.run()
            cls.champ.record(race)
            cls.races.append(race)

    @classmethod
    def tearDownClass(cls):
        if cls._old is None:
            os.environ.pop("FZ_DATA", None)
        else:
            os.environ["FZ_DATA"] = cls._old
        cls.tmp.cleanup()

    def test_calendar_order(self):
        self.assertEqual([r["track"] for r in self.champ.rounds], self.champ.season.calendar[:2])
        self.assertEqual(self.champ.next_round(), (3, self.champ.season.calendar[2]))

    def test_points_add_up(self):
        total = sum(r["points"] for race in self.races for r in race.results())
        self.assertEqual(sum(s.points for s in self.champ.drivers()), total)
        self.assertEqual(sum(s.points for s in self.champ.constructors()), total)
        self.assertEqual(len(self.champ.drivers()), 22)
        self.assertEqual(len(self.champ.constructors()), 11)

    def test_standings_sorted_and_gained(self):
        d = self.champ.drivers()
        self.assertEqual([s.pos for s in d], list(range(1, 23)))
        self.assertEqual([s.points for s in d], sorted((s.points for s in d), reverse=True))
        last = {r["driver"]: r["points"] for r in self.champ.rounds[-1]["results"]}
        for s in d:
            self.assertEqual(s.gained, last[s.id])

    def test_saved_and_reloaded(self):
        again = Championship.load("season-1")
        self.assertEqual(again.done, 2)
        self.assertEqual([s.id for s in again.drivers()], [s.id for s in self.champ.drivers()])
        self.assertEqual(again.rounds[0]["seed"], 3)

    def test_countback(self):
        a = Standing(0, "a", "AAA", "A", "T", "#fff", 30, [1, 9], 1)
        b = Standing(0, "b", "BBB", "B", "T", "#fff", 30, [2, 2], 0)
        c = Standing(0, "c", "CCC", "C", "T", "#fff", 30, [2, 3], 0)
        self.assertEqual([s.id for s in _rank([c, b, a])], ["a", "b", "c"])


if __name__ == "__main__":
    unittest.main()


def test_complete_championship_is_frozen(tmp_path, monkeypatch):
    import json
    monkeypatch.setenv("FZ_DATA", str(tmp_path))
    from formulazero.sim.championship import Championship
    from formulazero.sim.race import Race
    from formulazero.sim.track import load_track
    champ = Championship.load("season-1")
    race = Race(load_track("neon-strip"), champ.entries(), laps=1, seed=3)
    race.run()
    for _ in range(champ.total + 2):              # two races too many (as the Pi did: round 10/8)
        champ.rounds.append(champ.rounds[-1] if champ.rounds else champ.record(race))
    champ.save()
    champ = Championship.load("season-1")
    assert champ.done == champ.total and champ.complete
    assert champ.record(race) is None and champ.done == champ.total


def test_new_season_shuffles_rounds(tmp_path, monkeypatch):
    monkeypatch.setenv("FZ_DATA", str(tmp_path))
    from formulazero.sim.championship import Championship
    base = list(Championship.load("season-1").season.calendar)
    orders = set()
    for _ in range(6):
        c = Championship.load("season-1")
        c.reset(shuffle=True)
        again = Championship.load("season-1").season.calendar   # the order is kept for the season
        assert again == c.season.calendar and sorted(again) == sorted(base)
        orders.add(tuple(again))
    assert len(orders) > 1


def test_added_venue_waits_for_next_season(tmp_path, monkeypatch):
    monkeypatch.setenv("FZ_DATA", str(tmp_path))
    from formulazero.sim import championship as ch
    c = ch.Championship.load("season-1")
    c.reset(shuffle=True)
    started = list(c.season.calendar)
    real = ch.Season.load

    def plus_one(path):
        s = real(path)
        s.calendar = s.calendar + ["extra-venue"]
        return s
    monkeypatch.setattr(ch.Season, "load", staticmethod(plus_one))
    mid = ch.Championship.load("season-1")
    assert mid.season.calendar == started                 # the season under way is unchanged
    mid.reset(shuffle=True)
    assert "extra-venue" in mid.season.calendar and len(mid.season.calendar) == len(started) + 1


def test_circuits_for_next_season(tmp_path, monkeypatch):
    monkeypatch.setenv("FZ_DATA", str(tmp_path))
    from formulazero.sim.championship import Championship, save_circuits
    c = Championship.load("season-1")
    c.reset(shuffle=True)
    running = list(c.season.calendar)
    save_circuits(["harbour", "oval", "moon"], None)        # picked mid-season: this season is unchanged
    assert Championship.load("season-1").season.calendar == running
    c = Championship.load("season-1")
    c.reset(shuffle=True)                                     # any new season uses the saved pick
    assert sorted(Championship.load("season-1").season.calendar) == ["harbour", "moon", "oval"]
    save_circuits(["harbour", "oval", "moon"], 2)            # surprise me: 2 of them
    c.reset()
    cal = Championship.load("season-1").season.calendar
    assert len(cal) == 2 and set(cal) <= {"harbour", "moon", "oval"}


def test_randomised_performance(tmp_path, monkeypatch):
    monkeypatch.setenv("FZ_DATA", str(tmp_path))
    import random
    from formulazero.sim.championship import Championship
    from formulazero.sim.entities import (RANDOM_DRIVER, RANDOM_TEAM, Library, Season, data_dir, default_entries,
                                          random_ratings, save_custom, with_ratings)
    from formulazero.web.setup import DRIVER_TRAITS, TEAM_TRAITS, _levels
    season = Season.load(data_dir() / "seasons" / "season-1.json")
    lib = Library.load(data_dir() / "library", custom=False)
    for seed in range(5):
        r = random_ratings(season, lib, random.Random(seed))
        new = with_ratings(lib, r)
        for key in RANDOM_TEAM:                       # the same values as the library, dealt out again
            assert sorted(getattr(t, key) for t in new.teams.values()) == sorted(getattr(t, key) for t in lib.teams.values())
        for objs, traits in (([new.teams[t] for t, _ in season.lineup], TEAM_TRAITS),
                             ([new.drivers[d] for _, ds in season.lineup for d in ds], DRIVER_TRAITS)):
            for lv in _levels(objs, [t for t in traits if t[0] not in ("aggression", "reliability")]).values():
                assert max(lv.values()) >= 4 and min(lv.values()) <= 2     # strengths and weaknesses, always
        for lv in _levels(list(new.teams.values()), TEAM_TRAITS).values():
            assert lv["reliability"] >= 3                                   # nobody fragile (Nige)
    # a season keeps the performance it started with; the shuffle applies from the next one
    c = Championship.load("season-1")
    c.reset()
    before = c.entries()[0].team.power
    save_custom({"ratings": r})
    assert Championship.load("season-1").entries()[0].team.power == before
    c = Championship.load("season-1")
    c.reset(shuffle=True)
    after = Championship.load("season-1")
    assert after.ratings == r and after.entries()[0].team.power == r["teams"][after.entries()[0].team.id]["power"]
    assert default_entries()[0].team.power == r["teams"][default_entries()[0].team.id]["power"]   # one-offs too
