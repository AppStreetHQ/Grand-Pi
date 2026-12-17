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
        self.assertIn("hills", ids)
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


class BridgeTests(unittest.TestCase):
    def test_figure_eight_crosses_only_at_its_bridge(self):
        from formulazero.sim.track import load_track
        t = load_track("hills")
        self.assertEqual(t.check(), [])
        a, b = t.bridge["over"]
        c, d = t.bridge["under"]
        self.assertTrue(t.on_bridge((a + b) / 2) and not t.under_bridge((a + b) / 2))
        self.assertTrue(t.under_bridge((c + d) / 2) and not t.on_bridge((c + d) / 2))
        # the two strands really do cross: their midpoints are (almost) the same spot
        i, j = t.idx((a + b) / 2), t.idx((c + d) / 2)
        self.assertLess(((t.xs[i] - t.xs[j]) ** 2 + (t.ys[i] - t.ys[j]) ** 2) ** 0.5, 5.0)


if __name__ == "__main__":
    unittest.main()
