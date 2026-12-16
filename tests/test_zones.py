import unittest

from formulazero.sim.entities import default_entries
from formulazero.sim.physics import speed_profile
from formulazero.sim.race import Race
from formulazero.sim.track import load_track
from formulazero.sim.zones import find_zones, reference_profile


class ZoneTests(unittest.TestCase):
    def test_neon_main_straight_is_best_spot(self):
        t = load_track("neon-strip")
        ref = reference_profile([speed_profile(t, e.team.physics(), 852.5, e.driver.corner_skill,
                                               e.driver.brake_skill) for e in default_entries()])
        zones, zmap = find_zones(ref)
        self.assertGreaterEqual(len(zones), 4)
        self.assertEqual(max(zones, key=lambda z: z.rating).name, "T1")
        self.assertTrue(all(0.0 < z.rating <= 1.0 for z in zones))
        self.assertEqual(len(zmap), t.n)

    def test_passes_are_attributed_to_zones(self):
        race = Race(load_track("neon-strip"), default_entries(), laps=8, seed=3, hz=25)
        race.run()
        self.assertGreater(sum(ok for _, ok in race.zone_stats), 0)
        self.assertTrue(any(" INTO T" in e.text for e in race.events if e.kind == "overtake"))


if __name__ == "__main__":
    unittest.main()
