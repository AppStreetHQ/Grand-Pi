import unittest

from formulazero.sim.control import GREEN, SC
from formulazero.sim.entities import default_entries
from formulazero.sim.race import Race
from formulazero.sim.track import load_track


class ControlTests(unittest.TestCase):
    def test_sectors_cover_lap(self):
        for tid in ("neon-strip", "grauwald-ring"):
            r = Race(load_track(tid), default_entries(), laps=2, seed=1, hz=25)
            secs = r.control.sectors
            self.assertTrue(3 <= len(secs) <= 8, (tid, len(secs)))      # a few posts, not one per bend
            self.assertTrue({"corner", "straight"} <= {s.kind for s in secs})
            self.assertEqual(r.control.flags(), ["G"] * len(secs))
            n = r.track.n                                            # contiguous, whole lap covered
            for a, b in zip(secs, secs[1:] + secs[:1]):
                self.assertEqual(a.end, b.start)
            self.assertEqual(sum((s.end - s.start) % n for s in secs), n)
            for z in r.zones:                                        # every apex in a corner sector
                self.assertEqual(secs[r.control.sector_at(z.apex_i)].kind, "corner", (tid, z.name))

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
