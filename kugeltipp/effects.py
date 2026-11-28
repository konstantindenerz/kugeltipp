"""Sparks, rockets and confetti for the result screen."""
from __future__ import annotations

import math
import random

from . import braille

MAX_PARTICLES = 250
# dots per second squared
GRAVITY = 34.0
# particles thin out during their last _FADE seconds
_FADE = 0.35


class Particles:
    """All coordinates are braille dots, see braille.Canvas."""

    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        # [x, y, vx, vy, life, ink, gravity, drag]
        self.parts: list[list] = []
        # [x, y, target_y, delay, inks]
        self.rockets: list[list] = []

    @property
    def alive(self) -> bool:
        return bool(self.parts or self.rockets)

    def clear(self) -> None:
        self.parts, self.rockets = [], []

    def _add(self, *p) -> None:
        if len(self.parts) < MAX_PARTICLES:
            self.parts.append(list(p))

    def burst(self, x: float, y: float, n: int = 40, speed: float = 42.0,
              inks: tuple[int, ...] = (0,), life: float = 1.1) -> None:
        r = self.rng
        for _ in range(n):
            a = r.uniform(0.0, 2.0 * math.pi)
            v = speed * (0.25 + 0.75 * math.sqrt(r.random()))
            self._add(x, y, math.cos(a) * v, math.sin(a) * v - speed * 0.25,
                      life * r.uniform(0.5, 1.0), r.choice(inks), GRAVITY, 1.6)

    def rocket(self, x: float, y: float, target_y: float, delay: float = 0.0,
               inks: tuple[int, ...] = (0,)) -> None:
        if len(self.rockets) < 12:
            self.rockets.append([x, y, target_y, delay, inks])

    def confetti(self, width: int, n: int = 60, inks: tuple[int, ...] = (0,)) -> None:
        r = self.rng
        for _ in range(n):
            self._add(r.uniform(0, width), r.uniform(-60.0, 0.0), r.uniform(-6.0, 6.0),
                      r.uniform(14.0, 30.0), r.uniform(2.0, 3.6), r.choice(inks), 0.0, 0.0)

    def step(self, dt: float) -> None:
        keep = []
        for p in self.parts:
            p[4] -= dt
            if p[4] <= 0:
                continue
            if p[7]:
                damp = math.exp(-p[7] * dt)
                p[2] *= damp
                p[3] *= damp
            else:
                # no drag means confetti, which sways instead
                p[2] += self.rng.uniform(-40.0, 40.0) * dt
            p[3] += p[6] * dt
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            keep.append(p)
        self.parts = keep
        flying = []
        for rk in self.rockets:
            if rk[3] > 0:
                rk[3] -= dt
                flying.append(rk)
                continue
            rk[1] -= 110.0 * dt
            if rk[1] <= rk[2]:
                self.burst(rk[0], rk[2], 46, 46.0, rk[4], 1.3)
            else:
                self._add(rk[0], rk[1], 0.0, 12.0, 0.25, rk[4][0], 0.0, 1.0)
                flying.append(rk)
        self.rockets = flying

    def draw(self, cv: braille.Canvas) -> None:
        for x, y, _, _, life, ink, _, _ in self.parts:
            px, py = int(x), int(y)
            if life >= _FADE or braille.dither(px, py, life / _FADE):
                cv.dot(px, py, ink)
        for x, y, _, delay, inks in self.rockets:
            if delay <= 0:
                cv.dot(int(x), int(y), inks[0])
                cv.dot(int(x), int(y) + 1, inks[0])


WAVE_SECS = 1.0


def wave(dist: float, t: float, width: float = 1.6) -> float:
    """Brightness (0..1 in quarter steps) of a key dist away from the centre.

    dist is relative to the farthest key, so the ring always leaves the
    keyboard after WAVE_SECS.
    """
    front = t / WAVE_SECS * (1.0 + width / 6.0)
    v = 1.0 - abs(front - dist) * 6.0 / width
    return round(max(0.0, v) * 4) / 4.0


def countup(value: float, t: float, dur: float = 0.8) -> float:
    """Ease from 0 up to value."""
    if t >= dur or dur <= 0:
        return value
    return value * (1.0 - (1.0 - max(0.0, t) / dur) ** 3)
