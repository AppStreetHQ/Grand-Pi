import math
import unittest

from formulazero.sim.line import LIMIT, geometry_key, half_width_m, racing_line, simple_line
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

    def test_every_circuit_ships_a_line_for_its_shape(self):
        """If this fails after changing a circuit, run tools/racing_lines.py for it."""
        for tid in list_tracks():
            t = load_track(tid)
            self.assertEqual(t.line.get("shape"), geometry_key(t), tid)

    def test_a_circuit_without_one_still_gets_a_line(self):
        t = load_track("oval")
        t.line = {}
        self.assertEqual(racing_line(t), simple_line(t))

    def test_no_jinks_on_the_map(self):
        """Seen from above, the line never flicks one way and back again within a few car lengths."""
        for tid in list_tracks():
            t = load_track(tid)
            line, hw = racing_line(t), half_width_m(t)
            pts = [(t.xs[i] - math.sin(t.heading[i]) * line[i] * hw, t.ys[i] + math.cos(t.heading[i]) * line[i] * hw)
                   for i in range(t.n)]
            even = [pts[0]]                                   # points about 4 m apart along the path
            for p in pts:
                if math.dist(p, even[-1]) >= 4.0:
                    even.append(p)
            hd = [math.atan2(b[1] - a[1], b[0] - a[0]) for a, b in zip(even, even[2:])]
            turn = [(b - a + math.pi) % (2 * math.pi) - math.pi for a, b in zip(hd, hd[1:])]
            for i in range(len(turn) - 7):                    # about 30 m
                left = right = hi = lo = at = 0.0             # the biggest swing each way
                for d in turn[i:i + 7]:
                    at += d
                    hi, lo = max(hi, at), min(lo, at)
                    left, right = max(left, hi - at), max(right, at - lo)
                self.assertLess(math.degrees(min(left, right)), 7.0, f"{tid} near {even[i]}")


if __name__ == "__main__":
    unittest.main()
