import contextlib
import io
import os
import tempfile
import unittest
from unittest import mock

from kugeltipp import __main__ as cli
from kugeltipp import config, keyboards


class Cli(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp()
        patches = [
            mock.patch.object(config, "CONFIG_DIR", os.path.join(tmp, "config")),
            mock.patch.object(config, "CONFIG_FILE", os.path.join(tmp, "config", "config.json")),
            mock.patch.object(config, "DATA_DIR", os.path.join(tmp, "data")),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def run_cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(list(argv))
        return code, out.getvalue()

    def test_keymap(self):
        code, out = self.run_cli("keymap", "--no-usb", "--keyboard", "sweep", "--host", "us")
        self.assertEqual(code, 0)
        self.assertIn("Ferris Sweep", out)
        self.assertIn("q   w   e   r   t", out)

    def test_choice_is_remembered(self):
        self.run_cli("keymap", "--no-usb", "--keyboard", "ansi-60", "--layout", "dvorak")
        self.assertEqual(config.load()["layouts"], {"ansi-60": "dvorak"})
        code, out = self.run_cli("keymap", "--no-usb", "--host", "us")
        self.assertIn("ANSI 60%", out)
        self.assertIn("a   o   e   u", out)

    def test_stats_and_keyboards(self):
        code, out = self.run_cli("stats", "--no-usb", "--keyboard", "planck")
        self.assertEqual(code, 0)
        self.assertIn("Letters: level 1", out)
        code, out = self.run_cli("keyboards")
        self.assertIn("keyball39", out)

    def test_layout_is_remembered_per_keyboard(self):
        self.run_cli("keymap", "--no-usb", "--keyboard", "ansi-60", "--layout", "dvorak")
        self.run_cli("keymap", "--no-usb", "--keyboard", "sweep", "--layout", "colemak")
        self.assertEqual(config.load()["layouts"], {"ansi-60": "dvorak", "sweep": "colemak"})
        code, out = self.run_cli("keymap", "--no-usb", "--keyboard", "ansi-60", "--host", "us")
        self.assertIn("a   o   e   u", out)

    def test_unknown_keyboard(self):
        code, _ = self.run_cli("keymap", "--keyboard", "typewriter")
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
