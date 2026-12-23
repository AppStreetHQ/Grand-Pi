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
                race = Race(load_track(venue), default_entries(), laps=3, seed=7)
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


if __name__ == "__main__":
    unittest.main()
