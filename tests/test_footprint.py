import unittest

from formulazero.sim.entities import default_entries
from formulazero.sim.footprint import rects_overlap
from formulazero.sim.race import RUNNING, Race
from formulazero.sim.track import load_track


class FootprintTests(unittest.TestCase):
    def test_across_and_back(self):
        """A place across the drawn road turns back into the sim's (off the squeezed limit)."""
        r = Race(load_track("park"), default_entries(), laps=1, seed=1, grid="pace")
        for s in range(0, int(r.track.length), 97):
            line = r.line_at(s)
            self.assertAlmostEqual(r.foot.across(s, line), r.foot._at_line(r.foot.station(s)), delta=0.02)
            out = line - 0.4 if line > 0 else line + 0.4
            self.assertAlmostEqual(r.foot.sim_lateral(s, r.foot.across(s, out)), out, places=3)

    def test_racing_cars_keep_a_drawn_cars_room(self):
        """Once the field has strung out, cars fighting on the road aren't on top of each other."""
        for venue in ("park", "harbour"):
            r = Race(load_track(venue), default_entries(), laps=3, seed=1, hz=25, grid="pace")
            r.run(until=40)
            on_top = looks = 0
            while r.t < 160 and not r.finished:
                r.run(until=r.t + 0.5)
                looks += 1
                at = []
                for c in r.cars:
                    if c.status == RUNNING and not c.in_pit and not c.off:
                        s2 = r.foot.station(c.s)
                        at.append(r.foot.at(s2, r.foot.across(c.s, c.lateral)))
                on_top += sum(rects_overlap(*a, *b, (3.2, 1.7)) for i, a in enumerate(at) for b in at[i + 1:])
            self.assertLess(on_top / looks, 0.25, venue)      # was 2 to 6 at any moment


if __name__ == "__main__":
    unittest.main()
