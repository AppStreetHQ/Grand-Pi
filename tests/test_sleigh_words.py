"""The North Pole GP talks sleigh, not car (Nige: "no front wings for instance"): every line its
commentary, retirements and team radio can produce, checked for car-only words."""
import re
import unittest

from formulazero.render.radio import LINES
from formulazero.sim.entities import default_entries
from formulazero.sim.race import Race
from formulazero.sim.track import load_track

CAR_WORDS = re.compile(r"\b(CARS?|WINGS?|NEW NOSE|THE NOSE|FLOOR|TYRES?|ENGINE|GEARBOX|WHEELS?|SUSPENSION|HYDRAULICS|SOFTS|MEDIUMS|HARDS|"
                       r"POWER UNIT|LOCKED UP|BRAKED|DIRTY AIR|THE WALL|UNDERSTEER|SAFETY CAR|SC|VSC)\b")
RAIN_ONLY = {"boxwets", "boxslicks", "rain", "aqua", "wetsdone"}     # (it never rains at the North Pole)


class SleighWordsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.track = load_track("sleigh")
        cls.texts, cls.kinds = [], set()
        for seed in range(1, 9):
            race = Race(cls.track, default_entries(), laps=12, seed=seed)
            while not race.finished:
                race.step()
            cls.texts += [e.text for e in race.events]
            cls.texts += [c.dnf_reason for c in race.cars if c.dnf_reason]
            cls.kinds |= {e.kind for e in race.events}

    def test_races_had_the_incidents_to_check(self):
        for kind in ("contact", "pit", "pitout", "dnf", "overtake"):
            self.assertIn(kind, self.kinds)

    def test_commentary_and_retirements_talk_sleigh(self):
        bad = sorted({t for t in self.texts if CAR_WORDS.search(t.upper())})
        self.assertEqual(bad, [])

    def test_every_radio_line_talks_sleigh(self):
        bad = []
        for kind, lines in LINES.items():
            if kind in RAIN_ONLY:
                continue
            for line in self.track.radio.get(kind) or lines:
                text = self.track.venue_text(line)
                if CAR_WORDS.search(text):
                    bad.append((kind, text))
        self.assertEqual(bad, [])

    def test_every_retirement_reason_and_damage_line(self):
        for reason in ("engine failure", "gearbox failure", "hydraulics", "power unit",
                       "suspension damage", "broken suspension", "accident damage"):
            self.assertIsNone(CAR_WORDS.search(self.track.venue_text(reason).upper()), reason)
        for text in ("BUT HAS FRONT WING DAMAGE", "BUT HAS FLOOR DAMAGE", "BUT PITS FOR A NEW NOSE AND MEDIUMS", "BUT PITS FOR MEDIUMS",
                     "STUCK WHEEL! BUT IS STILL IN THE BOX", "ARD CALL BUT IN FOR TYRES",
                     "VIRTUAL SAFETY CAR DEPLOYED", "LAPPED CARS MAY NOW OVERTAKE", "SAFETY CAR IN THIS LAP"):
            self.assertIsNone(CAR_WORDS.search(self.track.venue_text(text)), text)

    def test_other_venues_keep_their_words(self):
        self.assertEqual(load_track("neon-strip").venue_text("BUT HAS FRONT WING DAMAGE"), "BUT HAS FRONT WING DAMAGE")
        self.assertEqual(load_track("moon").venue_text("engine failure"), "engine failure")
        self.assertEqual(load_track("moon").radio, {})


class CarrotStopTests(unittest.TestCase):
    def test_carrot_stops_only_at_the_north_pole(self):
        """One hidden compound and carrot stops at the North Pole GP (Nige: "keep it simple for
        fun"); every other venue keeps soft, medium and hard."""
        from formulazero.sim.weather import SLICKS
        race = Race(load_track("sleigh"), default_entries(), laps=20, seed=5)
        self.assertEqual(race.slicks, ("medium",))
        race.set_strategy(race.cars[0].number, tyre="soft")       # a stray pit wall call is ignored
        while not race.finished:
            race.step()
        self.assertEqual({c.compound for c in race.cars}, {"medium"})
        running = [c.pits for c in race.cars if c.status != "DNF"]
        self.assertGreater(sum(p >= 1 for p in running), len(running) // 2)   # about one carrot stop is normal
        for t in ("neon-strip", "moon", "oval"):
            self.assertEqual(Race(load_track(t), default_entries(), laps=3, seed=5).slicks, SLICKS)
