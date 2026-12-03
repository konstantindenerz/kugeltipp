import unittest

from kugeltipp import keyboards, layouts
from kugeltipp.keymap import Keymap, KeymapError

# base layer as read from a Keyball39: Colemak-DH with home row mods
BASE = [
    [0x0014, 0x001A, 0x0009, 0x0013, 0x0005, 0],
    [0x2404, 0x2815, 0x2216, 0x2117, 0x340A, 0],
    [0x001D, 0x001B, 0x0006, 0x0007, 0x0019, 0],
    [0x5205, 1, 1, 0x5221, 0x00E1, 0x5225],
    [0x0034, 0x001C, 0x0018, 0x000F, 0x000D, 0],
    [0x2412, 0x280C, 0x2208, 0x2111, 0x3410, 0],
    [0x0038, 0x0037, 0x0036, 0x000B, 0x000E, 0],
    [0x50A0, 0, 0, 0, 0x5222, 0x002C],
]
EMPTY = [[1] * 6 for _ in range(8)]


def symbols():
    layer = [row[:] for row in EMPTY]
    layer[0][:5] = [0x021E, 0x021F, 0x0220, 0x0221, 0x0222]
    layer[3][4] = 0x5224
    layer[5][:5] = [0x002D, 0x022F, 0x002F, 0x0226, 0x0225]
    return layer


def numbers():
    layer = [row[:] for row in EMPTY]
    layer[6][:5] = [0x0038, 0x0020, 0x001F, 0x001E, 0x0027]
    return layer


RECORDED = {"protocol": 12, "layers": [BASE, EMPTY, symbols(), EMPTY, numbers()]}


class FromKeyboard(unittest.TestCase):
    def setUp(self):
        self.kb = keyboards.load("keyball39")
        self.km = Keymap.from_via(self.kb, RECORDED)

    def key_at(self, row, col):
        return next(i for i, k in enumerate(self.kb.keys) if (k.row, k.col) == (row, col))

    def test_no_key_on_a_matrix_gap(self):
        for k in self.kb.keys:
            self.assertNotEqual(BASE[k.row][k.col], 0, k)

    def test_reach(self):
        r = self.km.reach
        self.assertEqual((r["a"].layer, r["a"].holds, r["a"].shift), (0, [], -1))
        self.assertEqual(self.kb.keys[r["n"].pos].finger, 6)
        thumb_shift = self.key_at(3, 4)
        self.assertEqual(r["N"].shift, thumb_shift)
        self.assertEqual(r["?"].shift, thumb_shift)
        self.assertEqual(r["("].layer, 2)
        self.assertEqual(len(r["("].holds), 1)

    def test_nested_layer(self):
        # layer 4 is only reachable from layer 2
        r = self.km.reach["1"]
        self.assertEqual((r.layer, len(r.holds)), (4, 2))

    def test_cheapest_way_wins(self):
        self.assertEqual(self.km.reach["/"].layer, 0)

    def test_dump(self):
        text = self.km.dump()
        self.assertIn("Layer 4  (hold", text)
        self.assertIn("toggle only", text)


class Builtin(unittest.TestCase):
    def test_every_keyboard_types_the_basics(self):
        for name in keyboards.names():
            for layout in layouts.LAYOUTS:
                km = Keymap.builtin(keyboards.load(name), layout)
                for ch in "abcdefghijklmnopqrstuvwxyz 1234567890.,?!()'-;:\"":
                    self.assertIn(ch, km.reach, (name, layout, ch))
                self.assertTrue(km.dump())

    def test_layouts_are_permutations(self):
        for name, layout in layouts.LAYOUTS.items():
            self.assertEqual(sorted(layout), sorted(layouts.QWERTY), name)

    def test_letter_positions(self):
        kb = keyboards.load("ansi-60")
        home = [i for i, k in enumerate(kb.keys) if k.y == 2][1:5]
        for layout, expected in (("qwerty", "asdf"), ("colemak-dh", "arst"),
                                 ("dvorak", "aoeu"), ("workman", "asht")):
            km = Keymap.builtin(kb, layout)
            self.assertEqual("".join(km.labels(0)[i] for i in home), expected)

    def test_german_host(self):
        km = Keymap.builtin(keyboards.load("iso-60"), host="de")
        for ch in "zyäöüß<>":
            self.assertIn(ch, km.reach, ch)

    def test_shift_on_other_hand(self):
        kb = keyboards.load("ansi-60")
        km = Keymap.builtin(kb)
        self.assertEqual(kb.keys[km.reach["A"].shift].hand, "R")
        self.assertEqual(kb.keys[km.reach["L"].shift].hand, "L")

    def test_keyboard_without_keymap(self):
        kb = keyboards.parse({"layout": [{"matrix": [0, 0], "x": 0, "y": 0}]}, "bare")
        with self.assertRaises(KeymapError):
            Keymap.builtin(kb)


if __name__ == "__main__":
    unittest.main()
