import unittest

from formulazero.sim.entities import default_entries
from formulazero.sim.race import DNF, FINISHED, POINTS, Race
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
