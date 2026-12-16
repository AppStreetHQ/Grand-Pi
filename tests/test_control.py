import unittest

from formulazero.sim.control import GREEN, SC
from formulazero.sim.entities import default_entries
from formulazero.sim.race import Race
from formulazero.sim.track import load_track


class ControlTests(unittest.TestCase):
    def test_sectors_cover_lap(self):
        r = Race(load_track("neon-strip"), default_entries(), laps=2, seed=1, hz=25)
        secs = r.control.sectors
        self.assertGreaterEqual(len(secs), len(r.zones))
        self.assertTrue({"corner", "straight"} <= {s.kind for s in secs})
        self.assertEqual(r.control.flags(), ["G"] * len(secs))

    def test_safety_car_freezes_order_and_bunches(self):
        r = Race(load_track("grauwald-ring"), default_entries(), laps=12, seed=2, hz=25)
        r.run(until=200)
        r.control._deploy_sc()
        self.assertEqual(r.control.mode, SC)
        order0 = [c.number for c in r.order() if c.status == "RUN"]
        spread0 = r.order()[0].s - r.order()[9].s
        while r.control.mode != GREEN and not r.finished:
            r.step()
            running = [c.number for c in r.order() if c.status == "RUN" and not c.in_pit]
            self.assertEqual(running, [n for n in order0 if n in running])
        self.assertLess(r.order()[0].s - r.order()[9].s, spread0)


if __name__ == "__main__":
    unittest.main()
