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
        self.assertIn("park", ids)
        self.assertIn("oval", ids)
        self.assertIn("sleigh", ids)
        self.assertIn("moon", ids)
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
            self.assertLess(max(p), car.v_top_in(t.air) + 1e-6)   # thinner air: higher top speed
            self.assertTrue(35 < lap_time(p) < 110, lap_time(p))   # the oval laps in ~41 s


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




class VenuePhysicsTests(unittest.TestCase):
    def test_low_gravity_slows_corners_and_lengthens_braking(self):
        import dataclasses
        from formulazero.sim.entities import default_entries
        from formulazero.sim.physics import speed_profile
        t = load_track("moon")
        car = default_entries()[0].team.physics()
        earth = speed_profile(dataclasses.replace(t, gravity=1.0, air=1.0), car, 850.0)
        moon = speed_profile(t, car, 850.0)
        self.assertLess(t.gravity, 1.0)
        self.assertLess(min(moon), min(earth))           # less weight on the tyres: slower corners
        self.assertGreater(max(moon), max(earth))        # thinner air: faster on the straights


class VenueWordsTests(unittest.TestCase):
    def test_moon_says_buggy(self):
        t = load_track("moon")
        self.assertEqual(t.venue_text("SAFETY CAR DEPLOYED"), "SAFETY BUGGY DEPLOYED")
        self.assertEqual(t.venue_text("VSC END"), "VSB END")
        self.assertEqual(t.venue_text("LAPPED CARS MAY NOW OVERTAKE"), "LAPPED BUGGIES MAY NOW OVERTAKE")
        self.assertEqual(t.venue_text("WHAT A CAR!"), "WHAT A BUGGY!")
        self.assertEqual(t.venue_text("I CAN'T GET CLOSE IN THE DIRTY AIR"), "I CAN'T GET CLOSE IN ALL HIS MOON DUST")
        self.assertEqual(load_track("hills").venue_text("SAFETY CAR"), "SAFETY CAR")
        self.assertEqual(load_track("park").venue_text("OVERTAKE! A PASSES B"), "SORPASSO! A PASSES B")


if __name__ == "__main__":
    unittest.main()
