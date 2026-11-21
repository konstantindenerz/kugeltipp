import unittest

from kugeltipp import keycodes as kc


class Decode(unittest.TestCase):
    def test_kinds(self):
        k = kc.decode(0x2216)
        self.assertEqual((k.kind, k.base, k.mods), ("mt", 0x16, kc.MOD_SFT))
        self.assertTrue(k.gives_shift)
        self.assertEqual(kc.decode(0x5221).momentary_layer, 1)
        self.assertEqual(kc.decode(0x50A0).momentary_layer, 5)
        # TO() switches for good, nothing to hold
        self.assertEqual(kc.decode(0x5205).momentary_layer, -1)
        self.assertEqual(kc.decode(0x52A2).kind, "osm")

    def test_old_protocol(self):
        self.assertEqual(kc.decode(0x6216, protocol=9).kind, "mt")
        self.assertEqual(kc.decode(0x5101, protocol=9).momentary_layer, 1)

    def test_chars(self):
        self.assertEqual(kc.char_of(kc.decode(0x021E)), "!")
        self.assertEqual(kc.char_of(kc.decode(0x2404)), "a")
        self.assertEqual(kc.char_of(kc.decode(0x0034), shift=True), '"')
        self.assertEqual(kc.char_of(kc.decode(0x001C), "de"), "z")
        self.assertEqual(kc.char_of(kc.decode(0x0104)), "")
        self.assertEqual(kc.label_of(kc.decode(0x00E1)), "⇧")


class Encode(unittest.TestCase):
    def test_names(self):
        self.assertEqual(kc.encode("q"), 0x14)
        self.assertEqual(kc.encode("!"), 0x021E)
        self.assertEqual(kc.encode("\\"), 0x31)
        self.assertEqual(kc.encode("space"), 0x2C)
        self.assertEqual(kc.encode("mo(2)"), 0x5222)
        self.assertEqual(kc.encode(None), 0)
        self.assertEqual(kc.encode("trns"), 1)
        with self.assertRaises(ValueError):
            kc.encode("hyper")

    def test_round_trip(self):
        for ch in "abcxyz0189-=[];',./`!@#$%^&*()_+{}|:\"<>?~":
            self.assertEqual(kc.char_of(kc.decode(kc.encode(ch))), ch)


if __name__ == "__main__":
    unittest.main()
