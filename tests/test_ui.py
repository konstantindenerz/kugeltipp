"""Drives the interface against a fake curses window."""
import curses
import os
import tempfile
import unittest
from unittest import mock

from kugeltipp import engine, keyboards, ui
from kugeltipp.keymap import Keymap


class FakeScreen:
    def __init__(self, cols, rows, keys):
        self.cols, self.rows, self.keys = cols, rows, keys
        self.grid = [[" "] * cols for _ in range(rows)]

    def getmaxyx(self):
        return self.rows, self.cols

    def erase(self):
        self.grid = [[" "] * self.cols for _ in range(self.rows)]

    def addstr(self, y, x, s, attr=0):
        assert 0 <= y < self.rows and 0 <= x and x + len(s) <= self.cols, (y, x, s)
        self.grid[y][x:x + len(s)] = s

    def text(self):
        return "\n".join("".join(r) for r in self.grid)

    def get_wch(self):
        k = next(self.keys)
        if k is None:
            raise curses.error("timeout")
        return k

    def refresh(self): pass
    def timeout(self, ms): pass
    def keypad(self, on): pass


def setup(keyboard="keyball39", seed=5):
    path = os.path.join(tempfile.mkdtemp(), "stats.json")
    km = Keymap.builtin(keyboards.load(keyboard))
    return engine.Engine(set(km.reach), path, seed=seed), km


class Ui(unittest.TestCase):
    def drive(self, cols, rows, big, want_level, keyboard="keyball39"):
        """Type without mistakes until a level is done, or for two lessons."""
        eng, km = setup(keyboard)
        eng.big_text = big
        seen = {"results": 0, "level": False, "screens": []}
        box = {}

        def keys():
            while True:
                app = box.get("app")
                if app is None:
                    yield None
                    continue
                if app.result:
                    res, les = app.result, app.lesson
                    seen["results"] += 1
                    seen["level"] |= bool(res.unlocked)
                    # particles land on random cells and may cover the text
                    app.fx.clear()
                    yield None
                    seen["screens"].append(scr.text())
                    yield "x"
                    self.assertIs(app.result, res)
                    for _ in range(3):
                        yield None
                    yield curses.KEY_RESIZE
                    yield "\x1b"
                    self.assertTrue(app.menu)
                    yield "\x1b"
                    self.assertIs(app.result, res)
                    if seen["level"] if want_level else seen["results"] >= 2:
                        raise KeyboardInterrupt
                    yield " "
                    self.assertIsNone(app.result)
                    self.assertIsNot(app.lesson, les)
                    self.assertFalse(app.fx.alive)
                else:
                    self.assertLess(seen["results"], 40)
                    yield app.lesson.expected

        scr = FakeScreen(cols, rows, keys())
        with mock.patch.multiple(curses, raw=mock.DEFAULT, noecho=mock.DEFAULT,
                                 curs_set=mock.DEFAULT), \
                mock.patch.object(ui, "RESULT_GUARD", 0.0):
            app = ui.App(scr, eng, km)
            box["app"] = app
            app.run()
        return seen, app

    def test_result_screen_and_level_up(self):
        for cols, rows, big in ((80, 24, True), (120, 40, True), (160, 45, True),
                                (80, 24, False), (60, 16, True)):
            seen, app = self.drive(cols, rows, big, want_level=True)
            self.assertTrue(seen["level"], (cols, rows))
            first, last = seen["screens"][0], seen["screens"][-1]
            self.assertIn("accuracy", first)
            if big:
                self.assertIn("No mistakes!", first)
            self.assertIn("space: continue", first)
            self.assertIn("done, new:", last)
            self.assertIn("Lv 2", last)
            if not big:
                self.assertIn("WPM", first.splitlines()[ui.TEXT_TOP])
                self.assertIn("LEVEL 2", last)
            self.assertEqual(app.eng.level(), 2)
            self.assertEqual(app.eng.today()[1], seen["results"])
            self.assertEqual(app.eng.streak(), 1)

    def test_small_terminals(self):
        for cols, rows in ((50, 10), (52, 12), (40, 8)):
            seen, _ = self.drive(cols, rows, True, want_level=False)
            self.assertEqual(seen["results"], 2)

    def test_every_keyboard(self):
        for name in keyboards.names():
            for cols, rows in ((80, 24), (140, 40)):
                seen, app = self.drive(cols, rows, True, want_level=False, keyboard=name)
                self.assertEqual(seen["results"], 2, name)
                if (cols, rows) == (140, 40):
                    self.assertIsNotNone(app.kbd_at, name)
                    self.assertIn(app.kb.title, seen["screens"][0])

    def test_stats_screen(self):
        for name in ("keyball39", "ansi-60"):
            eng, km = setup(name)
            for _ in range(3):
                les = eng.lesson()
                for i, ch in enumerate(les.text):
                    eng.keystroke(les, ch, 10.0 + i * 0.2)
                eng.finish(les)
            for cols, rows in ((80, 24), (120, 40), (50, 10)):
                scr = FakeScreen(cols, rows, iter(["+", curses.KEY_RESIZE, "x"]))
                app = ui.App(scr, eng, km)
                app.stats_screen()
                self.assertIn("14 days ", scr.text())
                self.assertIn("streak 1", scr.text())
                self.assertIn("Fingers:", scr.text())


class ResultLines(unittest.TestCase):
    def test_wording(self):
        eng, km = setup("keyball39")
        app = ui.App(FakeScreen(80, 24, iter(())), eng, km)
        act = eng.active()
        les = engine.Lesson(" ".join(act))
        eng.keystroke(les, "#", 1.0)
        for i, ch in enumerate(les.text):
            eng.keystroke(les, ch, 2.0 + i * 0.1)
        app.result = eng.finish(les)
        text = "\n".join(s for s, _ in app.result_lines())
        self.assertIn(f"Missed: {act[0]}×1 (typed #)", text)
        self.assertIn(f"Level 2 needs: {act[0]} 14 more hits", text)

    def test_reasons(self):
        self.assertEqual(ui.why("e", "slow", 0.8), "e too slow (80%)")
        self.assertEqual(ui.why(" ", "errors", 0.5), "␣ too many errors")
        self.assertEqual(ui.why("r", "again", 0.0), "r once more")


class Idle(unittest.TestCase):
    def test_break_starts_the_text_over(self):
        eng, km = setup("keyball39")
        app = ui.App(FakeScreen(80, 24, iter(())), eng, km)
        text = app.lesson.text
        for ch in text[:5]:
            app.on_char(ch)
        now = app.last_key
        app.check_idle(now + engine.IDLE_SECS - 0.5)
        self.assertEqual(app.lesson.pos, 5)
        app.menu = True
        app.check_idle(now + 60)
        self.assertEqual(app.lesson.pos, 5)
        app.menu = False
        app.check_idle(now + engine.IDLE_SECS + 0.5)
        self.assertEqual((app.lesson.pos, app.lesson.text), (0, text))
        self.assertIn("over", app.msg)
        # not before the first key
        app.check_idle(now + 600)
        self.assertEqual(app.lesson.pos, 0)


class Geometry(unittest.TestCase):
    def test_keys_stay_on_the_canvas(self):
        for name in keyboards.names():
            kb = keyboards.load(name)
            for u in (28, 16, 8):
                g = ui.Geom(kb, u)
                for i in range(len(kb.keys)):
                    x, y, w, slant = g.key(i)
                    self.assertGreaterEqual(x + min(0, slant), 0, (name, u, i))
                    self.assertLess(x + w + max(0, slant), g.w, (name, u, i))
                    self.assertLess(y + g.d + g.e, g.h + 1, (name, u, i))

    def test_fit(self):
        kb = keyboards.load("keyball39")
        self.assertIsNone(ui.Geom.fit(kb, 40, 8))
        self.assertEqual(ui.Geom.fit(kb, 80, 16).u, 12)
        self.assertGreater(ui.Geom.fit(kb, 200, 60).u, 20)
        self.assertIsNotNone(ui.Geom.fit(keyboards.load("ansi-60"), 80, 14))


if __name__ == "__main__":
    unittest.main()
