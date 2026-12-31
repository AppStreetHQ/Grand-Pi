"""Cars with no move on take the racing line through the bends, and stay on the road."""
from formulazero.sim.entities import default_entries
from formulazero.sim.race import GREEN, LAT_MAX, RUNNING, Race
from formulazero.sim.track import load_track


def test_followers_take_the_line_and_nobody_is_carried_off_the_road():
    for tid in ("grauwald-ring", "park"):
        r = Race(load_track(tid), default_entries(), laps=3, seed=5, grid="pace")
        L, seen, wide, k = r.track.length, 0, 0, 0
        while r.t < 150 and not r.finished:
            r.step()
            k += 1
            if r.t < 30 or k % 10 or r.control.mode != GREEN:
                continue
            passing = {n for c in r.cars if c.manoeuvre and r.t < c.manoeuvre[1] for n in (c.number, c.manoeuvre[0])}
            for c in r.cars:
                if c.status != RUNNING or c.in_pit or c.off or r.t < c.error_until + 3.0:
                    continue
                assert abs(c.lateral) <= LAT_MAX + 1e-6, (tid, c.code, r.t)
                if c.number in passing or r.t < c.dev_until or not r._bend[int(c.s % L)]:
                    continue
                seen += 1
                wide += abs(c.lateral - r.line_at(c.s)) > 0.3
        assert seen > 1000 and wide / seen < 0.06, (tid, wide / seen)
