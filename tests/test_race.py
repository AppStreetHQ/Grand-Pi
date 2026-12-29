import unittest

from formulazero.sim.entities import default_entries
from formulazero.sim.race import DNF, FINISHED, FL_POINT, POINTS, Race
from formulazero.sim.track import load_track


def run(seed, laps=4, track="neon-strip"):
    r = Race(load_track(track), default_entries(), laps=laps, seed=seed, hz=25)
    r.run()
    return r


class RaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.race = run(11)

    def test_completes_with_full_classification(self):
        r = self.race
        self.assertTrue(r.finished)
        res = r.results()
        self.assertEqual(len(res), 22)
        self.assertTrue(all(x["status"] in (FINISHED, DNF) for x in res))
        winner = res[0]
        self.assertEqual(winner["status"], FINISHED)
        self.assertEqual(winner["laps"], r.laps)
        self.assertEqual([x["pos"] for x in res], list(range(1, 23)))

    def test_points(self):
        res = self.race.results()
        finishers = [x for x in res if x["status"] == FINISHED]
        expected = sum(POINTS[: min(len(finishers), len(POINTS))])
        if any(x["fastest"] and x["pos"] <= len(POINTS) and x["status"] == FINISHED for x in res):
            expected += FL_POINT
        self.assertEqual(sum(x["points"] for x in res), expected)

    def test_gaps_increase_down_the_order(self):
        gaps = [x["gap"] for x in self.race.results() if x["status"] == FINISHED and not x["laps_down"]]
        self.assertEqual(gaps[0], 0.0)
        self.assertEqual(gaps, sorted(gaps))

    def test_deterministic(self):
        a = [(x["code"], round(x["gap"] or 0, 6)) for x in run(5, laps=2).results()]
        b = [(x["code"], round(x["gap"] or 0, 6)) for x in run(5, laps=2).results()]
        c = [(x["code"], round(x["gap"] or 0, 6)) for x in run(6, laps=2).results()]
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_fastest_lap_and_events(self):
        r = self.race
        self.assertIsNotNone(r.fastest)
        kinds = {e.kind for e in r.events}
        self.assertIn("start", kinds)
        self.assertIn("chequered", kinds)
        holder = [x for x in r.results() if x["fastest"]]
        self.assertEqual(len(holder), 1)


if __name__ == "__main__":
    unittest.main()


class EmergenceTests(unittest.TestCase):
    def test_change_only_ripples_through_contact(self):
        """Per-car random streams: tweaking a backmarker's braking leaves the front of the field's
        opening laps untouched, because the leaders never meet that car early on."""
        import dataclasses
        from formulazero.sim.entities import default_entries
        from formulazero.sim.race import Race
        from formulazero.sim.track import load_track
        t = load_track("grauwald-ring")
        base = default_entries()
        a = Race(t, base, laps=3, seed=5, hz=25)
        last = a.grid_order[-1]
        tweaked = [dataclasses.replace(e, driver=dataclasses.replace(e.driver, braking=max(0, e.driver.braking - 20)))
                   if e.number == last else e for e in base]
        b = Race(t, tweaked, laps=3, seed=5, hz=25)
        self.assertEqual(a.grid_order[:5], b.grid_order[:5])
        for _ in range(int(60 / a.dt)):
            a.step()
            b.step()
        for n in a.grid_order[:3]:
            self.assertAlmostEqual(a.car(n).s, b.car(n).s, places=6)


class TyreTests(unittest.TestCase):
    def test_wear_costs_pace_with_a_cliff(self):
        from formulazero.sim.race import tyre_loss
        self.assertEqual(tyre_loss(0.0), 0.0)
        self.assertLess(tyre_loss(0.5), tyre_loss(1.0))
        # past a set's life each step of wear costs more than the one before
        self.assertGreater(tyre_loss(1.4) - tyre_loss(1.2), tyre_loss(1.2) - tyre_loss(1.0))

    def test_aggressive_drivers_are_harder_on_tyres(self):
        import dataclasses
        from formulazero.sim.race import tyre_rate
        e = default_entries()[0]
        calm = dataclasses.replace(e, driver=dataclasses.replace(e.driver, aggression=10))
        wild = dataclasses.replace(e, driver=dataclasses.replace(e.driver, aggression=90))
        self.assertGreater(tyre_rate(wild), tyre_rate(calm))

    def test_stops_fit_fresh_tyres_and_can_stick(self):
        import formulazero.sim.race as R
        r = Race(load_track("neon-strip"), default_entries(), laps=20, seed=4, grid="pace")
        stuck_p, R.STUCK_P = R.STUCK_P, 1.0
        try:
            r.run()
        finally:
            R.STUCK_P = stuck_p
        pits = [e for e in r.events if e.kind == "pit"]
        self.assertTrue(any("PITS FOR" in e.text for e in pits))
        self.assertEqual(len([e for e in r.events if e.kind == "stuck"]), len(pits))


def test_team_principal_strategy():
    from formulazero.sim.entities import default_entries
    from formulazero.sim.race import Race
    from formulazero.sim.track import load_track
    race = Race(load_track("neon-strip"), default_entries(), laps=8, seed=4)
    race.set_strategy(1, tyre="inter")              # on the grid: fitted for the start
    race.set_strategy(1, tyre="soft", plan_lap=3)   # first stop end of lap 3, softs on
    race.set_strategy(99, pit_now=True)             # unknown car: ignored
    c = race.car(1)
    assert c.compound == "soft" and c.next_compound == "soft"
    race.run(until=60)
    race.set_strategy(2, pit_now=True)
    race.run()
    assert c.stop_laps and c.stop_laps[0] == (3, "soft") and c.plan_lap is None
    assert race.car(2).stop_laps and race.car(2).stop_laps[0][0] == 1
    assert c.managed and race.car(2).managed and not race.car(3).managed


def test_manual_stop_keeps_the_car_with_the_team_principal():
    """After their own stop the car stays theirs (no stop planned): the strategists make no more
    stops until Team decides is ticked again (Nige: it seemed to go back to Team decides)."""
    from formulazero.sim.entities import default_entries
    from formulazero.sim.race import Race
    from formulazero.sim.track import load_track
    race = Race(load_track("neon-strip"), default_entries(), laps=40, seed=4)
    race.run(until=10)
    for c in race.cars:
        race.set_strategy(c.number, pit_now=True)
    race.run()
    assert all(c.managed and c.plan_lap is None for c in race.cars if c.stop_laps)
    assert not [e for e in race.events if e.kind == "box" and " CALL " in e.text]   # no team calls
    race = Race(load_track("neon-strip"), default_entries(), laps=40, seed=4)
    race.set_strategy(1, plan_lap=2)
    race.set_strategy(1, plan_lap=None)            # ticked Team decides again
    assert race.car(1).team_decides


def test_rewind_keeps_the_pit_wall_calls():
    """Going back 15 s must not undo a Team Principal's calls made since (Nige: unticked Team
    decides, then it was back)."""
    from formulazero.sim.entities import default_entries
    from formulazero.sim.race import Race
    from formulazero.sim.rewind import Rewind
    from formulazero.sim.track import load_track
    race = Race(load_track("neon-strip"), default_entries(), laps=20, seed=4)
    rw = Rewind()
    while race.t < 40:
        rw.note(race)
        race.step()
    race.set_strategy(1, tyre="hard", plan_lap=12)
    back = rw.back(race)
    back.keep_calls(race)
    c = back.car(1)
    assert (c.plan_lap, c.managed, c.next_compound) == (12, True, "hard")


def test_slider_end_means_no_stop():
    """The stop slider's far end (the race's last lap) = no stop: run to the flag, and the team
    doesn't pit the car by itself (Nige); Pit now still works."""
    from formulazero.sim.entities import default_entries
    from formulazero.sim.race import Race
    from formulazero.sim.track import load_track
    race = Race(load_track("neon-strip"), default_entries(), laps=40, seed=4)
    for c in race.cars:
        race.set_strategy(c.number, plan_lap=40)
    assert all(c.managed and c.plan_lap is None for c in race.cars)
    race.run(until=200)
    race.set_strategy(race.cars[0].number, pit_now=True)
    race.run()
    assert not [e for e in race.events if e.kind == "box" and " CALL " in e.text]   # no team calls
    assert race.cars[0].stop_laps
