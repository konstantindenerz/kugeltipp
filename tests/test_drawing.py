import random
import unittest

from kugeltipp import braille


class Braille(unittest.TestCase):
    def test_dots(self):
        cv = braille.Canvas(2, 1)
        cv.dot(0, 0)
        cv.dot(1, 3)
        cv.dot(99, 99)
        self.assertEqual(cv.lines(), ["⢁"])
        cv.dot(0, 0, on=False)
        self.assertEqual(cv.lines(), ["⢀"])

    def test_keycap_label_inside(self):
        for x in range(0, 6):
            for y in range(1, 9, 2):
                cv = braille.Canvas(12, 6)
                braille.keycap(cv, x, y, 10, 8, 3, slant=1, text="ab")
                (cx, cy), = [k for k, v in cv.chars.items() if v[0] == "a"]
                self.assertGreaterEqual(cy * 4, y + 1)
                self.assertLessEqual(cy * 4 + 3, y + 6)
                self.assertGreaterEqual(cx * 2, x + 1)

    def test_graph_and_sphere_stay_in_bounds(self):
        cv = braille.Canvas(10, 4)
        braille.graph(cv, [random.random() * 50 for _ in range(100)], 0, 0, 20, 16, 0, 50)
        braille.sphere(cv, 10, 8, 30, 1.0, 2.0)
        self.assertEqual(len(cv.lines()), 4)


if __name__ == "__main__":
    unittest.main()
