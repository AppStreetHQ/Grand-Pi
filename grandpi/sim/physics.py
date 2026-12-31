"""Point-mass vehicle model: corner limits from grip + downforce, straights from power vs drag,
braking zones from deceleration limits. Produces a per-metre speed profile for a car/driver on a track.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .track import DS, Track

G = 9.81
RHO = 1.225
TRACTION = 0.85  # fraction of grip usable for longitudinal acceleration


@dataclass(frozen=True)
class CarPhysics:
    mass: float        # kg incl. driver, excl. fuel
    power: float       # W at the wheels
    cda: float         # drag area (m^2)
    cla: float         # downforce area (m^2)
    mu: float          # mechanical grip coefficient
    brake_mu: float    # braking grip coefficient

    @property
    def v_top(self) -> float:
        return self.v_top_in(1.0)

    def v_top_in(self, air: float) -> float:
        """Top speed where power meets drag, in air this many times Earth's density."""
        return (2 * self.power / (RHO * air * self.cda)) ** (1 / 3)

    def accel(self, v: float, mass: float, grip: float = 1.0, gravity: float = 1.0,
              air: float = 1.0) -> float:
        """Max forward acceleration (m/s^2) at speed v (gravity and air as multiples of Earth's)."""
        v = max(v, 1.0)
        rho = RHO * air
        down = 0.5 * rho * self.cla * v * v
        traction = TRACTION * self.mu * grip * (mass * G * gravity + down) / mass
        drive = self.power / (mass * v)
        drag = 0.5 * rho * self.cda * v * v / mass
        return min(drive, traction) - drag

    def decel(self, v: float, mass: float, grip: float = 1.0, gravity: float = 1.0,
              air: float = 1.0) -> float:
        rho = RHO * air
        down = 0.5 * rho * self.cla * v * v
        drag = 0.5 * rho * self.cda * v * v
        return (self.brake_mu * grip * (mass * G * gravity + down) + drag) / mass


# corner classes used for driver skill (by radius, metres)
SLOW, MEDIUM, FAST = 0, 1, 2


def corner_class(radius: float) -> int:
    if radius < 90:
        return SLOW
    if radius < 220:
        return MEDIUM
    return FAST


def speed_profile(track: Track, car: CarPhysics, mass: float,
                  corner_skill: tuple[float, float, float] = (1.0, 1.0, 1.0),
                  brake_skill: float = 1.0) -> list[float]:
    """Max speed (m/s) at each 1 m sample for this car+driver, accounting for braking and acceleration."""
    n = track.n
    grip, gravity, air = track.grip, track.gravity, track.air
    k_df = car.mu * grip * 0.5 * RHO * air * car.cla / mass
    vtop = car.v_top_in(air)
    lim = []
    for i in range(n):
        k = abs(track.curvature[i])
        if k <= k_df * 1.0001:
            v = vtop
        else:
            v = math.sqrt(car.mu * grip * G * gravity / (k - k_df))
            v *= corner_skill[corner_class(1 / k)]
        lim.append(min(v, vtop))

    v = lim[:]
    start = min(range(n), key=lambda i: lim[i])  # begin passes at the slowest point
    # forward pass (acceleration), twice round so the loop closes cleanly
    for p in range(2 * n):
        i = (start + p) % n
        j = (i + 1) % n
        reach = math.sqrt(v[i] * v[i] + 2 * max(car.accel(v[i], mass, grip, gravity, air), 0.0) * DS)
        if reach < v[j]:
            v[j] = reach
    # backward pass (braking)
    for p in range(2 * n):
        i = (start - p) % n
        j = (i - 1) % n
        reach = math.sqrt(v[i] * v[i] + 2 * car.decel(v[i], mass, grip, gravity, air) * brake_skill * DS)
        if reach < v[j]:
            v[j] = reach
    return v


def lap_time(profile: list[float]) -> float:
    return sum(DS / max(v, 0.1) for v in profile)
