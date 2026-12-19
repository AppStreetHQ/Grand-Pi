import math
import unittest

from formulazero.audio.scene import Seat, cars_heard, decode, encode
from formulazero.sim.entities import default_entries
from formulazero.sim.race import Race
from formulazero.sim.track import list_tracks, load_track

try:
    import numpy  # noqa: F401
    from formulazero.audio import engine
except ImportError:          # pragma: no cover
    engine = None


class SeatTest(unittest.TestCase):
    def test_seat_beside_start_line_on_grandstand_side(self):
        for tid in list_tracks():
            tr = load_track(tid)
            seat = Seat(tr)
            x, y, _ = tr.position(0.0)
            d = math.hypot(seat.x - x, seat.y - y)
            self.assertAlmostEqual(d, tr.width_m / 2 + 18.0, places=3, msg=tid)
            lx, ly, _, _ = seat.to_seat(x, y, 0, 0)
            self.assertAlmostEqual(lx, 0.0, places=3)        # the S/F line is straight ahead
            self.assertGreater(ly, 0)

    def test_encode_decode(self):
        tr = load_track("neon-strip")
        race = Race(tr, default_entries(), laps=2, seed=1, grid="pace")
        cars = cars_heard(race, Seat(tr))
        self.assertEqual(len(cars), 22)
        phase, speed, back = decode(encode("g", 2.0, cars).decode())
        self.assertEqual((phase, speed, len(back)), ("g", 2.0, 22))
        self.assertEqual(back[0][:3], cars[0][:3])


@unittest.skipIf(engine is None, "needs numpy")
class EngineTest(unittest.TestCase):
    def _pitch(self, vx):
        st = engine.Grandstand()
        for _ in range(3):
            st.chunk([("1", "f1", "t", -100.0, 30.0, vx, 0.0)], "r")
        return st.voices["1"].dop

    def test_doppler(self):
        self.assertGreater(self._pitch(80.0), 1.15)      # coming towards the seat: higher
        self.assertLess(self._pitch(-80.0), 0.87)        # going away: lower

    def test_chunk_and_fade_out(self):
        st = engine.Grandstand()
        out = st.chunk([("1", "f1", "t", 0.0, 30.0, 80.0, 0.0), ("sc", "sc", "s", 50.0, 40.0, 30.0, 0.0)], "r")
        self.assertEqual(len(out), engine.CHUNK * 4)
        st.chunk([], "r")
        self.assertEqual(st.voices, {})
        st.chunk([], "q")
        self.assertEqual(st.chunk([], "q"), bytes(engine.CHUNK * 4))     # silence once the echo has died

    def test_race_has_sound(self):
        import numpy as np
        tr = load_track("grauwald-ring")
        race = Race(tr, default_entries(), laps=2, seed=1, grid="pace")
        seat, st = Seat(tr), engine.Grandstand()
        loud = 0.0
        for _ in range(40):
            target = race.t + 0.05
            while race.t < target:
                race.step()
            a = np.frombuffer(st.chunk(cars_heard(race, seat), "r"), np.int16)
            loud = max(loud, float(np.abs(a).max()))
        self.assertGreater(loud, 3000)


if __name__ == "__main__":
    unittest.main()
