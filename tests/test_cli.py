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

    def test_plugged_in_keyboard_wins(self):
        sweep, corne = keyboards.load("sweep"), keyboards.load("corne")
        cfg = {"keyboard": "planck"}
        with mock.patch.object(cli, "connected", return_value=[sweep, corne]):
            self.assertEqual(cli.pick_keyboard(None, cfg, True).name, "sweep")
            self.assertEqual(cli.pick_keyboard(None, {"keyboard": "corne"}, True).name, "corne")
            self.assertEqual(cli.next_keyboard("sweep", cfg, True)[1].name, "corne")
            self.assertEqual(cli.next_keyboard("corne", cfg, True)[1].name, "planck")
        with mock.patch.object(cli, "connected", return_value=[]):
            self.assertEqual(cli.pick_keyboard(None, cfg, True).name, "planck")
            self.assertEqual(cli.pick_keyboard("corne", cfg, True).name, "corne")

    def test_k_switches_keyboard(self):
        seen = []

        def fake_run(eng, km):
            seen.append(km.kb.name)
            # options from the command line hold for every keyboard
            self.assertEqual((eng.lang, eng.track, eng.target_wpm), ("de", "numbers", 55))
            return "keyboard" if len(seen) < 3 else None

        class Terminal(io.StringIO):
            def isatty(self):
                return True

        from kugeltipp import ui
        with mock.patch.object(ui, "run", fake_run), \
                contextlib.redirect_stdout(Terminal()), \
                contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(["--no-usb", "--keyboard", "sweep", "--lang", "de",
                             "--track", "numbers", "--target", "55"])
        self.assertEqual(code, 0)
        self.assertEqual(seen[0], "sweep")
        self.assertEqual(len(set(seen)), 3)
        self.assertEqual(config.load()["keyboard"], seen[-1])

    def test_progress_lives_in_config_per_machine(self):
        with mock.patch.dict(os.environ, {"KUGELTIPP_MACHINE": "uConsole"}):
            path = config.stats_file("keyball39")
        self.assertEqual(path, os.path.join(config.CONFIG_DIR, "progress", "keyball39",
                                            "uconsole.json"))

    def test_old_progress_is_taken_over(self):
        old = os.path.join(config.DATA_DIR, "stats", "sweep.json")
        os.makedirs(os.path.dirname(old))
        with open(old, "w") as f:
            f.write('{"version": 1, "unlocked": {"en/letters": 9}}')
        with mock.patch.dict(os.environ, {"KUGELTIPP_MACHINE": "desk"}):
            path = config.stats_file("sweep")
        with open(path) as f:
            self.assertIn('"en/letters": 9', f.read())
        self.assertTrue(os.path.exists(old))

    def test_k_keeps_a_keyboard_file(self):
        mine = os.path.join(tempfile.mkdtemp(), "mine.json")
        with open(os.path.join(keyboards.BUNDLED, "sweep.json")) as f:
            data = f.read()
        with open(mine, "w") as f:
            f.write(data.replace('"Ferris Sweep"', '"My Sweep"'))
        cfg = {"keyboard": mine}
        mine_kb = keyboards.load(mine)
        with mock.patch.object(cli, "connected", return_value=[]):
            seen, cur = [], mine_kb.name
            for _ in range(len(keyboards.names()) + 2):
                src, kb = cli.next_keyboard(cur, cfg, False)
                seen.append(kb.name)
                keyboards.load(src)
                cur = kb.name
        # the bundled ones and the file one, each once per round, all loadable
        n = len(keyboards.names()) + 1
        self.assertEqual(len(set(seen)), n)
        self.assertEqual(seen[n], seen[0])
        self.assertIn(mine_kb.name, seen)

    def test_old_progress_is_taken_over_after_a_sync(self):
        old = os.path.join(config.DATA_DIR, "stats", "corne.json")
        os.makedirs(os.path.dirname(old))
        with open(old, "w") as f:
            f.write('{"version": 1, "unlocked": {"en/letters": 11}}')
        other = os.path.join(config.CONFIG_DIR, "progress", "corne", "laptop.json")
        os.makedirs(os.path.dirname(other))
        with open(other, "w") as f:
            f.write('{"version": 1}')
        with mock.patch.dict(os.environ, {"KUGELTIPP_MACHINE": "desk"}):
            path = config.stats_file("corne")
        self.assertTrue(os.path.isfile(path))

    def test_unknown_keyboard(self):
        code, _ = self.run_cli("keymap", "--keyboard", "typewriter")
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
