import unittest

from formulazero.render.radio import Radio
from formulazero.sim.entities import default_entries
from formulazero.sim.race import RUNNING, Race
from formulazero.sim.track import load_track


class RadioRetirementTests(unittest.TestCase):
    """The real team radio through cars stopping on track: a mechanical failure, a crash and
    damage, at several venues. It must not raise, and the driver says where they stopped."""

    def test_retirements_on_the_radio(self):
        for venue in ("park", "harbour", "moon"):
            with self.subTest(venue=venue):
                race = Race(load_track(venue), default_entries(), laps=3, seed=1)
                radio = Radio(race)
                now = 0.0
                while race.t < 40.0:
                    race.step()
                cars = [c for c in race.order() if c.status == RUNNING][:3]
                for c, reason in zip(cars, ("engine failure", f"crashed at {race.zones[0].name}",
                                            "suspension damage")):
                    race._retire(c, reason)
                heard = []
                for _ in range(400):                       # ~40 s of race, radio polled each step
                    for _ in range(5):
                        race.step()
                    now += 0.1
                    msg = radio.update(now)
                    if msg and msg not in heard:
                        heard.append(msg)
                said = [m[2] for m in heard if m[0] in {c.code for c in cars}]
                self.assertTrue(said, f"no retirement radio at {venue}: {heard}")
                self.assertTrue(any("TURN" in s for s in said), said)


class CupOfTeaTests(unittest.TestCase):
    def test_cup_of_tea_once_a_race(self):
        """A car its Team Principal runs, not stopped yet, a stop set for later and worn tyres asks when it's
        stopping, the pit wall is still deciding, and the driver offers them a cup of tea (Nige).
        Once per race, however many cars qualify."""
        race = Race(load_track("neon-strip"), default_entries(), laps=20, seed=3)
        radio = Radio(race)
        while race.t < 30.0:
            race.step()
        for c in race.cars[:4]:
            race.set_strategy(c.number, plan_lap=15)    # their stop set for later on the slider
            c.tyre = 0.85
        heard, now = [], 0.0
        for _ in range(3000):                           # (a minute: it's a 0.3% chance an update, and busy radios wait)
            race.step()
            now += 0.1
            msg = radio.update(now)
            if msg and (not heard or heard[-1] != msg):
                heard.append(msg)
        tea = [m for m in heard if m[2] in ("WHEN AM I STOPPING?", "WE'RE STILL DECIDING",
                                            "HAVE A CUP OF TEA WHILE YOU'RE AT IT!")]
        self.assertEqual([m[2] for m in tea], ["WHEN AM I STOPPING?", "WE'RE STILL DECIDING",
                                               "HAVE A CUP OF TEA WHILE YOU'RE AT IT!"], heard)
        self.assertEqual(len({m[0] for m in tea}), 1)
        self.assertEqual([m[3] for m in tea], [False, True, False])     # driver, pit wall, driver


if __name__ == "__main__":
    unittest.main()
