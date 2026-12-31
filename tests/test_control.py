import unittest

from grandpi.sim.control import GREEN, SC, SC_IN
from grandpi.sim.entities import default_entries
from grandpi.sim.race import Race
from grandpi.sim.track import list_tracks, load_track


class ControlTests(unittest.TestCase):
    def test_sectors_cover_lap(self):
        for tid in ("neon-strip", "grauwald-ring"):
            r = Race(load_track(tid), default_entries(), laps=2, seed=1, hz=25)
            secs = r.control.sectors
            self.assertTrue(3 <= len(secs) <= len(r.track.corners()), (tid, len(secs)))  # <= one per turn
            self.assertEqual(r.control.flags(), ["G"] * len(secs))
            n = r.track.n                                            # contiguous, whole lap covered
            for a, b in zip(secs, secs[1:] + secs[:1]):
                self.assertEqual(a.end, b.start)
            self.assertEqual(sum((s.end - s.start) % n for s in secs), n)
            for name, _, _, apex in r.track.corners():               # every turn has its post's sector
                self.assertIn(name[1:], secs[r.control.sector_at(apex)].name.replace("T", " ").replace("/", " ").split()
                              if "/" not in secs[r.control.sector_at(apex)].name else
                              [str(k) for k in range(int(secs[r.control.sector_at(apex)].name.split("/")[0][1:]),
                                                     int(secs[r.control.sector_at(apex)].name.split("/")[1]) + 1)], (tid, name))

    def test_safety_car_freezes_order_and_bunches(self):
        r = Race(load_track("grauwald-ring"), default_entries(), laps=12, seed=2, hz=25)
        r.run(until=200)
        r.control._deploy_sc()
        self.assertEqual(r.control.mode, SC)
        order0 = [c.number for c in r.order() if c.status == "RUN"]
        spread0 = r.order()[0].s - r.order()[9].s
        pits0 = {c.number: c.pits for c in r.cars}
        boxed = {c.number for c in r.cars if c.in_pit}       # in the lane as it came out: rejoins where it rejoins
        while r.control.mode != GREEN and not r.finished:
            r.step()
            # (a car that stops under the SC rejoins where the stop leaves it: that's not a pass)
            running = [c for c in r.order() if c.status == "RUN" and not c.in_pit and c.pits == pits0[c.number]
                       and c.number not in boxed]
            rank = {n: i for i, n in enumerate(order0)}
            for x, y in zip(running, running[1:]):     # nobody passes (two cars still side by side may swap)
                if rank[x.number] > rank[y.number]:
                    self.assertLess(abs(x.s - y.s), 2.0, (x.code, y.code, r.t))
        self.assertLess(r.order()[0].s - r.order()[9].s, spread0)

    def test_restart_at_the_drawn_line(self):
        """On every circuit the race resumes as the leader's nose, as drawn, reaches the line, and by
        then the Safety Car has gone in at the pit entry (Nige: it let the cars go past the line)."""
        for tid in list_tracks():
            with self.subTest(tid):
                r = Race(load_track(tid), default_entries(), laps=12, seed=1, hz=25)
                r.run(until=60)
                ctl, L = r.control, r.track.length
                ctl._deploy_sc()
                ctl.sc_laps_left = 1                       # in at the end of the lap it's called on
                seen = []
                while ctl.mode != GREEN:
                    r.step()
                    if ctl.mode == SC_IN and ctl.sc_s() is not None:
                        seen.append(ctl.sc_s())
                nose = r.order()[0].s + ctl.nose_m
                self.assertTrue(0 <= nose - ctl.restart_s < 5.0, nose - ctl.restart_s)
                self.assertAlmostEqual(ctl.restart_s % L, 0.0)
                self.assertGreater(ctl.nose_m, 0.0)
                self.assertTrue(seen)
                self.assertLess(max(seen), ctl.restart_s - r._lane_m)

    def test_backmarkers_catch_the_queue(self):
        """Under the Safety Car a car that has dropped back drives faster until it's in the queue;
        under a VSC nobody does."""
        r = Race(load_track("grauwald-ring"), default_entries(), laps=12, seed=1, hz=25)
        r.run(until=200)
        ctl, last = r.control, [c for c in r.order() if c.status == "RUN" and not c.in_pit][-1]
        ctl._deploy_vsc()
        r.step()
        self.assertEqual(len({ctl.speed_factor(c, 0) for c in r.cars}), 1)
        last.s -= 2000.0
        ctl._deploy_sc()
        r.step()
        self.assertIn(last.number, ctl._chasing)
        self.assertGreater(ctl.speed_factor(last, 0), 1.5 * ctl.speed_factor(r.car(ctl.sc_leader), 0))
        while ctl.mode != GREEN and last.number in ctl._chasing:
            r.step()
        self.assertIn(ctl.mode, (SC, SC_IN))               # joined it before the restart


if __name__ == "__main__":
    unittest.main()
