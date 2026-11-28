import random
import unittest

from kugeltipp import braille, effects


class Particles(unittest.TestCase):
    def test_die_and_stay_bounded(self):
        fx = effects.Particles(random.Random(3))
        cv = braille.Canvas(40, 12)
        for _ in range(20):
            fx.burst(40, 24, 60, inks=(1, 2))
        fx.confetti(80, 500, (3,))
        for k in range(30):
            fx.rocket(10, 47, 5, 0.1 * k, (4, 5))
        self.assertLessEqual(len(fx.parts), effects.MAX_PARTICLES)
        self.assertLessEqual(len(fx.rockets), 12)
        self.assertTrue(fx.alive)
        for _ in range(400):
            fx.step(0.04)
            self.assertLessEqual(len(fx.parts), effects.MAX_PARTICLES)
            fx.draw(cv)
        self.assertFalse(fx.alive)
        self.assertEqual(len(cv.lines()), 12)

    def test_rocket_waits_then_bursts(self):
        fx = effects.Particles(random.Random(1))
        fx.rocket(20, 40, 10, 0.2, (7,))
        fx.step(0.1)
        self.assertEqual(len(fx.parts), 0)
        for _ in range(20):
            fx.step(0.04)
        self.assertFalse(fx.rockets)
        self.assertGreater(len(fx.parts), 20)


class Easing(unittest.TestCase):
    def test_countup(self):
        vals = [effects.countup(42.0, t / 20) for t in range(30)]
        self.assertEqual(vals[0], 0.0)
        self.assertEqual(vals, sorted(vals))
        self.assertEqual(vals[-1], 42.0)

    def test_wave_crosses_the_keyboard(self):
        dists = [d / 10 for d in range(11)]
        self.assertEqual(effects.wave(0.0, 0.0), 1.0)
        self.assertTrue(effects.wave(1.0, 0.8) > 0)
        self.assertTrue(all(effects.wave(d, effects.WAVE_SECS) == 0 for d in dists))
        self.assertTrue(all(0 <= effects.wave(d, t / 10) <= 1 for d in dists for t in range(12)))


if __name__ == "__main__":
    unittest.main()
