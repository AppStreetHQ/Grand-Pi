"""The circuit's character on the waiting-for-start box (Nige: "long straights", "tight street
circuit", "changeable weather"): read from each track's own data, two to four phrases."""
import glob
import os
import unittest

from formulazero.sim.character import traits
from formulazero.sim.entities import default_entries
from formulazero.sim.race import Race
from formulazero.sim.track import load_track
from formulazero.web.hub import snapshot

ROOT = os.path.join(os.path.dirname(__file__), "..", "tracks")


def words(tid):
    return traits(Race(load_track(tid), default_entries(), laps=3, seed=1))


class CharacterTests(unittest.TestCase):
    def test_every_venue_has_two_to_four_phrases(self):
        for p in sorted(glob.glob(os.path.join(ROOT, "*", "track.json"))):
            tid = os.path.basename(os.path.dirname(p))
            w = words(tid)
            self.assertTrue(2 <= len(w) <= 4, (tid, w))
            self.assertEqual(len(set(w)), len(w))

    def test_phrases_match_the_sim(self):
        for tid in ("grauwald-ring", "airfield"):                  # the only venues with rain
            self.assertIn("Changeable weather", words(tid))
        for tid in ("harbour", "neon-strip", "oval", "moon", "sleigh", "park"):
            self.assertNotIn("Changeable weather", words(tid))
        self.assertIn("Tight street circuit", words("harbour"))
        self.assertIn("Flat-out oval", words("oval"))
        self.assertIn("Low gravity", words("moon"))
        self.assertIn("Slippery snow", words("sleigh"))
        self.assertFalse(any("tyre" in x for x in words("sleigh")))  # feed, not tyres
        self.assertIn("Hard on tyres", words("grauwald-ring"))
        self.assertIn("Easy on tyres", words("oval"))

    def test_in_the_web_snapshot(self):
        race = Race(load_track("harbour"), default_entries(), laps=3, seed=1)
        self.assertEqual(snapshot(race, "grid")["track"]["character"], traits(race))
