import unittest

from grandpi.render.radio import Radio
from grandpi.sim.entities import default_entries
from grandpi.sim.race import Race
from grandpi.sim.track import load_track
from grandpi.sim.weather import SLICKS, Forecast, Weather
from grandpi.web.hub import snapshot


def shower(start=100.0, stop=560.0):           # long enough that nobody sane stays on slicks
    return Weather(start, stop, heavy=0.9, soak_s=60.0, dry_s=120.0)


def field(venue="airfield", laps=12, seed=3, **kw):
    return Race(load_track(venue), default_entries(), laps=laps, seed=seed, hz=25, grid="pace", **kw)


class ShowerTests(unittest.TestCase):
    def test_only_the_rainy_venues_get_rain(self):
        for venue in ("grauwald-ring", "airfield"):
            chance = load_track(venue).rain
            wet = sum(Weather.roll(chance, f"{venue}:{s}", 20, 80.0) is not None for s in range(1000))
            self.assertAlmostEqual(wet / 1000, chance, delta=0.05)
        for venue in ("neon-strip", "harbour", "moon"):
            self.assertTrue(all(field(venue, seed=s).weather is None for s in range(3)))

    def test_same_seed_same_weather(self):
        a, b = (Weather.roll(1.0, "airfield:7", 20, 80.0) for _ in range(2))
        self.assertEqual(vars(a), vars(b))

    def test_track_soaks_then_dries_in_up_to_about_two_laps(self):
        for s in range(200):
            w = Weather.roll(1.0, f"airfield:{s}", 20, 80.0)
            self.assertEqual(w.wetness(w.start), 0.0)
            self.assertAlmostEqual(w.wetness(w.stop), w.heavy)
            self.assertEqual(w.wetness(w.dry_at), 0.0)
            self.assertTrue(0.6 <= (w.dry_at - w.stop) / 80.0 <= 2.4)

    def test_short_showers_that_can_run_to_the_flag(self):
        lasts, late = [], 0
        for s in range(2000):
            w = Weather.roll(1.0, f"airfield:{s}", 20, 1.0)
            lasts.append((w.stop - w.start) / 1.1)             # laps
            late += w.dry_at > 21.0
        self.assertTrue(all(1.99 <= n <= 4.01 for n in lasts))
        self.assertTrue(0.05 < sum(n > 3.01 for n in lasts) / 2000 < 0.15)
        self.assertGreater(late / 2000, 0.2)

    def test_pit_walls_guess_how_fast_it_dries(self):
        w = shower()                                      # stops at 560, soaked to 0.9
        quick, slow = (w.expect(570.0, 620.0, 0.0, 60.0, d) for d in (60.0, 200.0))
        self.assertLess(quick, slow)                      # hunches differ just after the rain...
        quick, slow = (w.expect(640.0, 650.0, 0.0, 60.0, d) for d in (60.0, 200.0))
        self.assertAlmostEqual(quick, slow, delta=0.06)   # ...and agree once most of it has gone

    def test_forecast_hints_but_is_sometimes_wrong(self):
        lap, seen, wet, scares, dry = 80.0, 0, 0, 0, 0
        for s in range(1000):
            w = Weather.roll(0.5, f"airfield:{s}", 20, lap)
            f = Forecast(0.5, w, f"airfield:{s}", 20, lap)
            if w:
                wet += 1
                seen += f.at(w.start - 1.0) == "close"
                self.assertEqual((f.at(w.start + 1.0), f.at(w.stop + 1.0)), ("rain", "clear"))
            else:
                dry += 1
                scares += any(f.at(t) == "close" for t in range(0, 1600, 20))
        self.assertTrue(0.7 < seen / wet < 0.95, seen / wet)
        self.assertTrue(0.3 < scares / dry < 0.6, scares / dry)
        self.assertEqual({field("neon-strip").outlook, field("moon").outlook}, {"clear", None})


class WetRaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """A full wet race with the real team radio and web snapshot running alongside."""
        cls.race = r = field(weather=shower())
        radio, cls.heard, cls.skies, n = Radio(r), set(), set(), 0
        while not r.finished:
            r.step()
            n += 1
            if n % 5 == 0:
                msg = radio.update(r.t)
                if msg:
                    cls.heard.add(msg[2])
            if n % 50 == 0:
                cls.skies.add(snapshot(r, "racing")["weather"]["sky"])

    def test_the_field_goes_to_wets_and_back(self):
        went = [c for c in self.race.cars if any(k == "wet" for _, k in c.stop_laps)]
        self.assertGreater(len(went), 11)              # most of them: a few always gamble on slicks
        done = [c for c in went if c.status == "FIN"]
        self.assertGreater(sum(c.compound in SLICKS for c in done), 0.8 * len(done))

    def test_everyone_hears_about_it(self):
        self.assertEqual(self.skies, {"dry", "rain", "wet", "drying"})
        self.assertTrue(any("WETS" in m for m in self.heard)                       # on the radio, or in the
                        or any("FOR WETS" in e.text for e in self.race.events if e.kind == "box"), self.heard)   # ticker
        self.assertEqual(sum(e.kind == "rain" for e in self.race.events), 3)

    def test_wrong_tyres_are_slow_and_slippery(self):
        r = field(weather=shower())
        r.run(until=350)
        while r.control.neutralised:                       # (green flag: SC pace is the same on any tyres)
            r.step()
        c = r.cars[0]
        slowest = c.profile.index(min(c.profile)) * r.track.length / r.track.n
        speed, wobble = {}, {}
        for k in ("medium", "inter", "wet"):
            c.compound = k
            speed[k], wobble[k] = r._target(c, slowest), r._sigma(c, "normal")[1]
        self.assertLess(speed["medium"], 0.9 * speed["wet"])
        self.assertGreater(wobble["medium"], 2 * wobble["wet"])

    def test_cars_short_of_the_pit_entry_dive_in(self):
        r = field()
        r.weather = None
        L, entry = r.track.length, r.track.length - r._lane_m
        r.run(until=330.0)
        while not 0.0 < entry - r.order()[10].s % L < 15.0:    # rain, with a car just short of the entry
            r.step()
        r.weather = shower(r.t, r.t + 300.0)
        last = r.order()[10]
        lap = last.laps + 1
        r.run(until=r.t + 5.0)
        self.assertEqual(last.stop_laps[-1:], [(lap, "wet")])

    def test_no_slicks_while_it_is_still_raining(self):
        """A shower about to end tempted some pit walls onto slicks in the rain (Nige)."""
        r = field(weather=shower())
        r.run(until=530.0)                          # 30 s of rain left, the track soaked
        cars = [c for c in r.cars if c.status == "RUN" and c.compound == "wet" and not c.in_pit]
        self.assertGreater(len(cars), 5)
        r._dread = lambda wear: 0.0
        w = r.weather
        w.expect = lambda *a: 0.0                   # every wall is sure it will be dry at once
        for c in cars:
            c.pit_due = False
            r._weather_call(c)
            self.assertEqual((c.pit_due, c.next_compound), (False, "wet"))
        w.stop = r.t                                # the rain stops: now they may gamble
        for c in cars:
            r._weather_call(c)
        self.assertTrue(any(c.pit_due and c.next_compound in SLICKS for c in cars))

    def test_safety_car_pace_is_the_same_wet_or_dry(self):
        def pace(wet):
            r = field(weather=shower(100.0, 900.0) if wet else False)
            r._weather_call = lambda c: None                   # slicks, soaked track
            r.run(until=300.0)
            r.control._set("SC", 0.0)
            r.run(until=310.0)
            a, t = r.order()[0], r.t
            s = a.s
            r.run(until=t + 60.0)
            self.assertTrue(r.control.neutralised)
            return a.s - s
        self.assertAlmostEqual(pace(True) / pace(False), 1.0, delta=0.06)

    def test_wets_are_ruined_by_a_dry_track(self):
        r = field(weather=False)
        self.assertGreater(r._wear_x("wet", 0.0), 4 * r._wear_x("wet", 1.0))

    def test_team_principal_has_the_last_word(self):
        r = field(weather=shower(), seed=4)         # (a seed where car 1 doesn't break down first)
        r.set_strategy(1, plan_lap=7)               # a set lap: no strategist's stop for the rain
        r.run(until=130)
        while r.car(2).in_pit:                      # (its own stop for the rain: let it finish)
            r.run(until=r.t + 1.0)
        before = len(r.car(2).stop_laps)            # (its team may already have brought it in)
        r.set_strategy(2, tyre="inter", pit_now=True)
        r.run()
        self.assertEqual([lap for lap, _ in r.car(1).stop_laps][:1], [7])
        self.assertEqual(r.car(2).stop_laps[before][1], "inter")

    def test_team_principal_runs_it_all(self):
        """With Team decides unticked the team never calls the car in, rain included; a stop the
        Team Principal calls mends a broken wing; ticking the box hands it all back (Nige)."""
        r = field(weather=shower())
        r.set_strategy(1, plan_lap=r.laps)          # theirs, no stop: to the flag
        r.set_strategy(2, plan_lap=r.laps)
        r.run(until=200)
        self.assertFalse(r.car(1).stop_laps)        # raining: still out on slicks, their call
        r.set_strategy(2, plan_lap=None)            # Team decides again: the team brings it in
        r.car(1).wing = 0.6                         # a broken wing: not called in either
        r.run(until=300)
        self.assertFalse(r.car(1).stop_laps)
        # (called in, whether or not it gets there: on slicks in the wet it may crash on the way)
        called = [e.cars[0] for e in r.events if e.kind == "box" and e.t > 200]
        self.assertIn(2, called)
        self.assertNotIn(1, called)
        r.set_strategy(1, tyre="wet", pit_now=True)
        r.run(until=420)
        self.assertEqual(r.car(1).stop_laps[0][1], "wet")
        self.assertEqual(r.car(1).wing, 0.0)        # their stop fitted a new nose
        self.assertTrue(any("NEW NOSE" in e.text and r.car(1).code in e.text for e in r.events))

    def test_rewind_replays_the_same_rain(self):
        r = field(weather=shower())
        r.run(until=200)
        back = r.snapshot()
        r.run(until=260)
        back.run(until=260)
        self.assertEqual([(c.number, c.s, c.compound) for c in r.cars], [(c.number, c.s, c.compound) for c in back.cars])


if __name__ == "__main__":
    unittest.main()


class SnowVenueTests(unittest.TestCase):
    def test_snow_is_for_looks_only(self):
        """The North Pole GP shows a snow forecast, but its snow never makes anyone pit for wets
        or hold a stop for rain (Nige: forecast should show snow)."""
        race = Race(load_track("sleigh"), default_entries(), laps=3, seed=4, weather=True)
        holds = 0
        while not race.finished:
            race.step()
            self.assertEqual(race.outlook, "snow")
            self.assertEqual(race.sky, "dry")
            holds += sum(c.rain_hold is not None for c in race.cars)
        self.assertEqual(holds, 0)
        self.assertTrue(all(c.compound not in ("inter", "wet") for c in race.cars))
        self.assertEqual(snapshot(race, "racing")["weather"]["outlook"], "snow")
