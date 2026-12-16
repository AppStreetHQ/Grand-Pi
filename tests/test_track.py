import unittest

from formulazero.sim.physics import CarPhysics, lap_time, speed_profile
from formulazero.sim.track import list_tracks, load_track


class TrackTests(unittest.TestCase):
    def test_all_tracks_load_and_pass_check(self):
        ids = list_tracks()
        self.assertIn("neon-strip", ids)
        self.assertIn("grauwald-ring", ids)
        self.assertIn("harbour", ids)
        self.assertIn("boulevard", ids)
        self.assertIn("airfield", ids)
        for tid in ids:
            t = load_track(tid)
            self.assertEqual(t.check(), [], tid)
            self.assertGreater(t.length, 3000)
            self.assertLess(t.length, 8000)

    def test_position_wraps(self):
        t = load_track("neon-strip")
        a = t.position(10.0)
        b = t.position(10.0 + t.length)
        c = t.position(10.0 - t.length)
        self.assertAlmostEqual(a[0], b[0], places=6)
        self.assertAlmostEqual(a[1], c[1], places=6)

    def test_speed_profile_sane(self):
        car = CarPhysics(800, 750e3, 1.44, 4.0, 1.70, 1.62)
        for tid in list_tracks():
            t = load_track(tid)
            p = speed_profile(t, car, 850)
            self.assertEqual(len(p), t.n)
            self.assertGreater(min(p), 20)           # > 72 km/h everywhere
            self.assertLess(max(p), car.v_top + 1e-6)
            self.assertTrue(60 < lap_time(p) < 110, lap_time(p))


if __name__ == "__main__":
    unittest.main()
