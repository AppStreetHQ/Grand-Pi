import pytest

from formulazero.sim import racecode
from formulazero.sim.track import list_tracks


def test_every_circuit_has_a_fixed_number():
    assert set(list_tracks()) <= set(racecode.NUMBER)
    assert racecode.CIRCUITS[14] == "airfield" and racecode.CIRCUITS[10] == "neon-strip"   # never renumber


def test_round_trip_and_old_seeds():
    for grid in racecode.GRIDS:
        code = racecode.make("airfield", 20, 73120, grid)
        assert len(code) == 11 and racecode.is_code(code)
        p = racecode.parse(code)
        assert (p["track"], p["laps"], p["seed"], p["grid"]) == ("airfield", 20, 73120, grid)
    assert racecode.make("airfield", 20, 73120) == "14020073120"
    assert not racecode.is_code("73120") and not racecode.is_code("999999")
    assert racecode.make("airfield", 20, 12_345_678) is None
    for bad in ("73120", "99020073120", "14999073120"):
        with pytest.raises(ValueError):
            racecode.parse(bad)
