import json
import os
import tempfile
import unittest

from kugeltipp import keyboards

BUNDLED = ("ansi-100", "ansi-60", "corne", "iso-100", "iso-60", "keyball39", "planck", "sweep")


class Bundled(unittest.TestCase):
    def test_all_load(self):
        self.assertEqual([n for n in keyboards.names() if n in BUNDLED], list(BUNDLED))
        for name in BUNDLED:
            kb = keyboards.load(name)
            self.assertTrue(kb.keymap, name)
            for layer in kb.keymap:
                self.assertEqual(len(layer), len(kb.keys), name)
            for k in kb.keys:
                self.assertIn(k.finger, range(10), name)
                self.assertEqual(k.hand, "L" if k.finger < 5 else "R", name)
            if kb.usb:
                rows, cols = kb.matrix
                self.assertTrue(all(0 <= k.row < rows and 0 <= k.col < cols for k in kb.keys))

    def test_key_counts(self):
        counts = {name: len(keyboards.load(name).keys) for name in BUNDLED}
        self.assertEqual(counts, {"ansi-100": 104, "ansi-60": 61, "corne": 42, "iso-100": 105,
                                  "iso-60": 62, "keyball39": 39, "planck": 48, "sweep": 34})

    def test_keyball39(self):
        kb = keyboards.load("keyball39")
        self.assertEqual(kb.matrix, (8, 6))
        self.assertEqual(kb.usb, [(0x5957, 0x0200)])
        self.assertIsNotNone(kb.trackball)
        by_matrix = {(k.row, k.col): k for k in kb.keys}
        self.assertEqual(by_matrix[(0, 0)].finger, 0)
        self.assertEqual(by_matrix[(0, 4)].finger, 3)
        self.assertEqual(by_matrix[(3, 4)].finger, 4)
        self.assertEqual(by_matrix[(7, 4)].finger, 5)
        self.assertEqual(by_matrix[(4, 4)].finger, 6)
        self.assertEqual(by_matrix[(7, 0)].finger, 9)

    def test_touch_typing_fingers(self):
        kb = keyboards.load("ansi-60")
        legend = dict(zip("qwertyuiop", [k for k in kb.keys if k.y == 1][1:]))
        self.assertEqual([legend[c].finger for c in "qwertyuiop"], [0, 1, 2, 3, 3, 6, 6, 7, 8, 9])
        space = max(kb.keys, key=lambda k: k.w)
        self.assertEqual((space.w, space.finger), (6.25, 5))

    def test_unknown(self):
        with self.assertRaises(keyboards.KeyboardError):
            keyboards.load("typewriter")


class Custom(unittest.TestCase):
    def test_qmk_file(self):
        qmk = {
            "keyboard_name": "Tiny",
            "usb": {"vid": "0xFEED", "pid": "0x0001"},
            "layouts": {"LAYOUT": {"layout": [
                {"matrix": [0, 0], "x": 0, "y": 0}, {"matrix": [0, 1], "x": 1, "y": 0},
                {"matrix": [1, 1], "x": 3, "y": 0}, {"matrix": [1, 0], "x": 4, "y": 0},
                {"matrix": [0, 2], "x": 1, "y": 1, "w": 2}, {"matrix": [1, 2], "x": 3, "y": 1},
            ]}},
        }
        path = os.path.join(tempfile.mkdtemp(), "tiny.json")
        with open(path, "w") as f:
            json.dump(qmk, f)
        kb = keyboards.load(path)
        self.assertEqual((kb.name, kb.title, kb.matrix), ("tiny", "Tiny", (2, 3)))
        self.assertEqual(kb.usb, [(0xFEED, 1)])
        self.assertEqual([k.finger for k in kb.keys], [3, 3, 6, 6, 4, 6])
        self.assertEqual(kb.keymap, [])

    def test_bad_files(self):
        with self.assertRaises(ValueError):
            keyboards.parse({"layout": []})
        twice = {"layout": [{"matrix": [0, 0], "x": 0, "y": 0}, {"matrix": [0, 0], "x": 1, "y": 0}]}
        with self.assertRaises(ValueError):
            keyboards.parse(twice)
        with self.assertRaises(ValueError):
            keyboards.parse({"layout": [{"x": 0, "y": 0}], "keymap": [["a", "b"]]})


if __name__ == "__main__":
    unittest.main()
