import unittest

from kugeltipp import via


class Parse(unittest.TestCase):
    def test_parse_keymap(self):
        layers = [[[layer * 100 + r * 10 + c for c in range(3)] for r in range(2)]
                  for layer in range(4)]
        buf = bytes(b for layer in layers for row in layer
                    for code in row for b in (code >> 8, code & 0xFF))
        self.assertEqual(via.parse_keymap(buf, 4, 2, 3), layers)
        with self.assertRaises(via.ViaError):
            via.parse_keymap(buf[:-1], 4, 2, 3)

    def test_missing_device(self):
        self.assertIsNone(via.find_device([(0xFFFF, 0xFFFF)]))
        with self.assertRaises(via.ViaError):
            via.Via("/dev/does-not-exist")


if __name__ == "__main__":
    unittest.main()
