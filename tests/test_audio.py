import math
import sys
import unittest

from formulazero.audio.scene import Seat, cars_heard, decode, encode
from formulazero.sim.entities import default_entries
from formulazero.sim.race import Race
from formulazero.sim.track import list_tracks, load_track

try:
    import numpy as np

    from formulazero.audio import engine
except ImportError:          # pragma: no cover
    engine = np = None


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
            st.chunk([("1", "car", "t", -100.0, 30.0, vx, 0.0)], "r")
        return st.voices["1"].dop

    def test_doppler(self):
        self.assertGreater(self._pitch(80.0), 1.15)      # coming towards the seat: higher
        self.assertLess(self._pitch(-80.0), 0.87)        # going away: lower

    def test_chunk_and_fade_out(self):
        st = engine.Grandstand()
        out = st.chunk([("1", "car", "t", 0.0, 30.0, 80.0, 0.0), ("sc", "sc", "s", 50.0, 40.0, 30.0, 0.0)], "r")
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


    def _race_sound(self, workers, kill_at=None):
        import numpy as np
        tr = load_track("neon-strip")
        race = Race(tr, default_entries(), laps=2, seed=3, grid="pace")
        seat, st = Seat(tr), engine.Grandstand(workers=workers)
        out = []
        try:
            for k in range(60):
                if k == kill_at:
                    st.pool.procs[0].kill()
                    st.pool.procs[0].join(2)
                target = race.t + 0.05
                while race.t < target:
                    race.step()
                out.append(np.frombuffer(st.chunk(cars_heard(race, seat), "r" if k > 5 else "g"), np.int16))
            out.append(np.frombuffer(st.chunk([], "q"), np.int16))
        finally:
            st.close()
        return np.concatenate(out).astype(np.int32)

    @unittest.skipUnless(sys.platform.startswith("linux"), "workers are forked (Linux)")
    def test_workers_sound_the_same(self):
        one = self._race_sound(0)
        three = self._race_sound(2)
        self.assertLessEqual(int(np.abs(one - three).max()), 2)       # only float rounding differs
        self.assertGreater(int(np.abs(one).max()), 3000)

    @unittest.skipUnless(sys.platform.startswith("linux"), "workers are forked (Linux)")
    def test_dead_worker_cars_carry_on(self):
        a = self._race_sound(1, kill_at=30)
        self.assertGreater(int(np.abs(a[len(a) // 2 + 4 * engine.CHUNK:]).max()), 3000)

    def test_default_workers(self):
        from formulazero.audio.shards import default_workers
        n = default_workers()
        self.assertTrue(0 <= n <= 2)


if __name__ == "__main__":
    unittest.main()


class ExitSeatTest(unittest.TestCase):
    def test_exit_seat_after_a_slow_corner(self):
        from formulazero.audio.scene import EXIT_AFTER_M, exit_seat
        for tid in list_tracks():
            tr = load_track(tid)
            race = Race(tr, default_entries(), laps=1, seed=1, grid="pace")
            prof = race.cars[0].profile
            s, side = exit_seat(tr, prof)
            apex = int((s - EXIT_AFTER_M) % tr.length)
            self.assertLess(prof[apex], prof[int(s) % len(prof)], tid)     # accelerating past the seat
            self.assertIn(side, (-1.0, 1.0))
            self.assertAlmostEqual(Seat(tr, prof, at="exit").s, s)
            self.assertEqual(Seat(tr, prof, at="start").s, 0.0)


class EndOfRaceTest(unittest.TestCase):
    def test_finished_cars_roll_away_and_sound_fades(self):
        import numpy as np
        if engine is None:
            self.skipTest("needs numpy")
        tr = load_track("neon-strip")
        race = Race(tr, default_entries(), laps=1, seed=1, grid="pace")
        seat = Seat(tr)
        while not race.finished:
            race.step()
        heard = cars_heard(race, seat)
        self.assertTrue(heard)
        # the last car over the line is still moving (rolling away), never parked at full speed
        last = max(race.cars, key=lambda c: c.finish_time or 0)
        x, y, hd = tr.position(last.s)
        self.assertTrue(all(math.hypot(h[3], h[4]) > 0 for h in heard))
        st = engine.Grandstand()
        peaks = [float(np.abs(np.frombuffer(st.chunk(heard, "e"), np.int16)).max()) for _ in range(200)]
        self.assertGreater(peaks[0], peaks[60])                 # fading...
        self.assertEqual(peaks[-1], 0.0)                         # ...to silence within 10 s


@unittest.skipIf(engine is None, "needs numpy")
class PitLaneTest(unittest.TestCase):
    def test_guns_heard_during_a_stop(self):
        from formulazero.audio.pitlane import plan
        st = engine.Grandstand()
        quiet = st.chunk([("p1-1", "guns", "t", 0.0, 40.0, 0.3, 2.3, 2.3)], "r")        # car just stopped
        loud = st.chunk([("p2-1", "guns", "t", 0.0, 40.0, 1.4, 2.3, 2.3)], "r")         # the flurry of guns
        self.assertGreater(np.abs(np.frombuffer(loud, np.int16)).max(), np.abs(np.frombuffer(quiet, np.int16)).max())
        stuck = plan("p3-1", 2.3, 6.0)
        self.assertGreater(sum(1 for p in stuck if p[2] == "stuck"), 2)
        self.assertFalse([p for p in stuck if p[2] == "jack"])           # guns only (Nige)
        # one layered change: six guns, each starting ~0.24 s after the last, each burst ~1.2 s long
        offs = sorted(p[0] for p in plan("p4-1", 2.3, 2.3, wheels=6) if p[2] == "off")
        self.assertEqual(len(offs), 6)
        gaps = [b - a for a, b in zip(offs, offs[1:])]
        self.assertTrue(all(0.2 < d < 0.3 for d in gaps), gaps)

    def test_encode_decode_stop(self):
        stop = ("p5-1", "guns", "t", 1.0, 40.0, 0.125, 2.25, 6.5)
        _, _, back = decode(encode("r", 1.0, [stop]).decode())
        self.assertEqual(back[0], stop)


def test_web_feed_survives_short_reads():
    """A raw pipe hands over whatever has arrived; frames must still come through whole and in step."""
    import os, threading, time
    from formulazero.audio.link import read_exact
    r, w = os.pipe()
    out = os.fdopen(r, "rb", buffering=0)
    size = 8 + 1102 * 4
    frames = [bytes([i]) * size for i in range(5)]
    blob = b"".join(frames)

    def writer():
        for i in range(0, len(blob), 1000):      # dribbled out in pieces that straddle frames
            os.write(w, blob[i:i + 1000])
            time.sleep(0.001)
        os.close(w)

    threading.Thread(target=writer, daemon=True).start()
    got = []
    while (f := read_exact(out, size)) is not None:
        got.append(f)
    assert got == frames
