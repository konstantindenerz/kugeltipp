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


class Arcade(unittest.TestCase):
    def app(self, cols=150, rows=45):
        eng, km = setup("keyball39")
        return ui.App(FakeScreen(cols, rows, iter(())), eng, km)

    def type_lesson(self, app):
        for ch in app.lesson.text:
            app.on_char(ch)

    def test_panel_next_to_the_keyboard(self):
        app = self.app()
        app.draw()
        self.assertIsNotNone(app.hud_at)
        top, left, g = app.kbd_at
        self.assertGreaterEqual(app.hud_at[1], left + g.cols)
        self.assertIn("SCORE", app.scr.text())
        self.type_lesson(app)
        self.assertGreater(app.score.points, len(app.lesson.text))
        self.assertIn(app.final[0], "SABC")
        self.assertEqual(app.eng.high_score(), app.score.points)
        app.draw()
        self.assertIn("RANK", app.scr.text())

    def test_one_line_when_there_is_no_room(self):
        app = self.app(128, 38)
        self.type_lesson(app)
        app.new_lesson()
        for ch in app.lesson.text[:8]:
            app.on_char(ch)
        app.draw()
        self.assertIsNone(app.hud_at)
        self.assertIn("pts", app.scr.text())

    def test_uconsole(self):
        # a clockwork uConsole shows about 117x27: keyboard centred, score in the corner
        app = self.app(117, 27)
        for ch in app.lesson.text[:8]:
            app.on_char(ch)
        app.draw()
        top, left, g = app.kbd_at
        self.assertEqual(left, (117 - g.cols) // 2)
        self.assertIsNotNone(app.hud_at)
        self.assertGreater(app.hud_at[1], left + g.cols)
        self.assertIn("SCORE", app.scr.text())

    def test_keyboard_stays_centred_and_big_enough(self):
        for cols, rows in ((80, 24), (128, 38), (150, 45), (200, 50)):
            app = self.app(cols, rows)
            app.draw()
            top, left, g = app.kbd_at
            self.assertEqual(left, (cols - g.cols) // 2, cols)
            full = ui.Geom.fit(app.kb, cols, rows - top)
            self.assertTrue(g.u == full.u or g.u >= 16, cols)

    def test_word_verdict_above_the_word(self):
        app = self.app()
        text = app.lesson.text
        first = text.index(" ")
        for ch in text[:first + 1]:
            app.on_char(ch)
        app.draw()
        row = app.scr.text().splitlines()[ui.TEXT_TOP - 1]
        self.assertRegex(row, r"\+10 (PERFECT|GREAT|GOOD|OK)")

    def test_score_size_follows_the_room(self):
        for cols, rows, size in ((100, 30, None), (117, 27, "M"), (140, 40, "M"),
                                 (200, 50, "L"), (240, 60, "L")):
            app = self.app(cols, rows)
            for ch in app.lesson.text[:8]:
                app.on_char(ch)
            app.draw()
            self.assertEqual(app.corner, size, (cols, rows))
            top, left, g = app.kbd_at
            self.assertEqual(left, (cols - g.cols) // 2)

    def test_large_result_stays_off_the_footer(self):
        app = self.app(200, 50)
        self.type_lesson(app)
        app.draw()
        lines = app.scr.text().splitlines()
        self.assertIn("RANK", app.scr.text())
        self.assertIn("max combo", app.scr.text())
        self.assertIn(f"{app.kb.title} · {app.km.source}", lines[-1])

    def test_switch_off_in_the_menu_and_remember(self):
        app = self.app()
        app.menu = True
        self.assertTrue(app.menu_key("p"))
        self.assertFalse(app.eng.game)
        for ch in app.lesson.text[:5]:
            app.on_char(ch)
        app.draw()
        text = app.scr.text()
        self.assertNotIn("SCORE", text)
        self.assertNotIn("pts", text)
        self.assertEqual(app.score.points, 0)
        self.assertFalse(engine.Engine(app.eng.reachable, app.eng.path).game)

    def test_result_screen_keeps_animating(self):
        app = self.app()
        self.type_lesson(app)
        app.fx.clear()
        app.score.events.clear()
        app.pressed, app.err_until, app.msg = {}, 0.0, ""
        app.rolls.clear()
        app.shown = app.score.points
        app.spin = [0.0, 0.0]
        self.assertTrue(app.animate(0.01))

    def test_menu_pause_does_not_slow_the_word(self):
        app = self.app()
        word = app.lesson.text.split(" ")[0]
        for ch in word[:-1]:
            app.on_char(ch)
        before = app.score.word_start
        app.menu, app.menu_since = True, app.last_key - 30.0
        app.menu_key("x")
        self.assertGreater(app.score.word_start, before + 29)

    def test_restart_and_new_text_reset_the_score(self):
        app = self.app()
        for ch in app.lesson.text[:5]:
            app.on_char(ch)
        self.assertGreater(app.score.points, 0)
        app.check_idle(app.last_key + engine.IDLE_SECS + 1)
        self.assertEqual(app.score.points, 0)


class Zen(unittest.TestCase):
    def app(self, cols=150, rows=45, big=False):
        eng, km = setup("keyball39")
        eng.big_text, eng.zen = big, True
        return ui.App(FakeScreen(cols, rows, iter(())), eng, km)

    def rows(self, app):
        """Indices of the screen rows that are not empty."""
        return [y for y, line in enumerate(app.scr.text().splitlines()) if line.strip()]

    def test_only_the_text(self):
        app = self.app()
        for ch in app.lesson.text[:6]:
            app.on_char(ch)
        app.draw()
        shown = [line.strip() for line in app.scr.text().splitlines() if line.strip()]
        want = [line.strip() for _, line in ui.wrap(app.lesson.text, app.text_width())]
        self.assertEqual(shown, want[:3])
        self.assertIsNone(app.kbd_at)
        self.assertIsNone(app.hud_at)
        self.assertEqual(app.score.points, 0)
        self.assertFalse(app.pressed)

    def test_text_in_the_middle(self):
        for cols, rows, big in ((150, 45, False), (150, 45, True), (117, 27, False),
                                (117, 27, True), (50, 10, False), (50, 10, True)):
            app = self.app(cols, rows, big)
            app.draw()
            used = self.rows(app)
            above, below = used[0], rows - 1 - used[-1]
            self.assertLessEqual(abs(above - below), 2, (cols, rows, big))
            text = app.scr.text()
            for word in ("kugeltipp", "WPM", "SCORE", "Esc", "Tab"):
                self.assertNotIn(word, text, (cols, rows, big))
            self.assertFalse(any("\u2800" < ch <= "\u28ff" for ch in text))

    def test_big_cursor_is_a_block_not_an_underline(self):
        # an underline closes the foot of h and it reads like b
        app = self.app(big=True)
        app.theme.ok = True
        drawn = []
        app.scr.addstr = lambda y, x, s, attr=0: drawn.append((s, attr))
        glyph = ui.bigfont.cells(app.lesson.text[0])
        with mock.patch.object(ui.curses, "color_pair", lambda n: n << 8):
            for ink, until in ((ui.I_CURSOR, 0.0), (ui.I_CURSOR_ERR, float("inf"))):
                del drawn[:]
                app.err_until = until
                app.draw()
                cursor = tuple(s for s, a in drawn if (a >> 8) & 0xff == ink)
                self.assertEqual(cursor, glyph, ink)

    def test_switch_in_the_menu_and_remember(self):
        eng, km = setup("keyball39")
        app = ui.App(FakeScreen(150, 45, iter(())), eng, km)
        for ch in app.lesson.text[:5]:
            app.on_char(ch)
        app.menu = True
        self.assertTrue(app.menu_key("z"))
        self.assertTrue(eng.zen)
        self.assertEqual(app.score.points, 0)
        self.assertTrue(engine.Engine(eng.reachable, eng.path).zen)
        app.draw()
        text = app.scr.text()
        self.assertIn("Esc Z", text)
        self.assertIn("MENU", text.splitlines()[-1])
        self.assertNotIn("kugeltipp", text)
        self.assertTrue(app.menu_key("z"))
        app.menu_key("x")
        app.draw()
        self.assertIn("kugeltipp", app.scr.text())
        self.assertIsNotNone(app.kbd_at)
        self.assertTrue(eng.game)

    def test_one_quiet_line_after_a_lesson(self):
        for big in (False, True):
            app = self.app(big=big)
            for ch in app.lesson.text:
                app.on_char(ch)
            self.assertIsNotNone(app.result)
            self.assertFalse(app.fx.alive)
            self.assertIsNone(app.final)
            self.assertEqual(app.score.points, 0)
            self.assertEqual(app.eng.high_score(), 0)
            app.draw()
            used = self.rows(app)
            self.assertEqual(len(used), 1, big)
            self.assertLessEqual(abs(used[0] - 22), 2)
            self.assertRegex(app.scr.text().splitlines()[used[0]].strip(),
                             r"^\d+ WPM · \d+%( · new: .+)?$")
            app.spin = [0.0, 0.0]
            self.assertFalse(app.animate(0.01))

    def test_key_missing_from_the_keymap(self):
        app = self.app()
        del app.km.reach[app.lesson.expected]
        app.draw()
        self.assertIn("press Tab for a new text", app.scr.text())

    def test_break_starts_over_without_a_word(self):
        app = self.app()
        for ch in app.lesson.text[:5]:
            app.on_char(ch)
        app.check_idle(app.last_key + engine.IDLE_SECS + 1)
        self.assertEqual(app.lesson.pos, 0)
        app.draw()
        self.assertNotIn("Break", app.scr.text())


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
