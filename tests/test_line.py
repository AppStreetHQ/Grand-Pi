import unittest

from formulazero.sim.line import LIMIT, racing_line
from formulazero.sim.track import list_tracks, load_track


class RacingLineTests(unittest.TestCase):
    def test_line_stays_on_track_and_uses_the_width(self):
        for tid in list_tracks():
            t = load_track(tid)
            line = racing_line(t)
            self.assertEqual(len(line), t.n)
            self.assertLessEqual(max(abs(v) for v in line), LIMIT + 1e-6)
            self.assertGreater(max(abs(v) for v in line), 0.5 * LIMIT, tid)

    def test_apex_is_on_the_inside(self):
        t = load_track("neon-strip")
        line = racing_line(t)
        i = max(range(t.n), key=lambda i: abs(t.curvature[i]))     # tightest point
        # + lateral is to the right of travel; a right-hand bend (curvature > 0) has its inside there
        self.assertGreater(line[i] * t.curvature[i], 0)


if __name__ == "__main__":
    unittest.main()
