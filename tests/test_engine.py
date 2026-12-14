import json
import os
import tempfile
import unittest
from datetime import date

from kugeltipp import engine, keyboards
from kugeltipp.keymap import Keymap


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "stats.json")
        self.reach = set(Keymap.builtin(keyboards.load("keyball39")).reach)
        self.eng = engine.Engine(self.reach, self.path, seed=7)

    def type_all(self, les, dt=0.1, t0=100.0):
        t = t0
        for ch in les.text:
            t += dt
            self.eng.keystroke(les, ch, t)
        return t

    def test_lesson_uses_only_unlocked(self):
        for lang in engine.LANGS:
            self.eng.lang = lang
            allowed = set(self.eng.active()) | {" "}
            self.assertEqual(len(allowed), 7)
            for _ in range(20):
                text = self.eng.lesson().text
                self.assertTrue(set(text) <= allowed, (lang, text))
                self.assertNotIn("  ", text)

    def test_tracks(self):
        self.eng.track = "numbers"
        text = self.eng.lesson().text
        self.assertTrue(any(c.isdigit() for c in text))
        self.assertTrue(set(c for c in text if c.isdigit()) <= set("123"))
        self.eng.track = "symbols"
        allowed = set(self.eng.active()) | set(self.eng.active("letters")) | {" "}
        self.assertTrue(set(self.eng.lesson().text) <= allowed)

    def test_no_umlauts_without_keys(self):
        self.eng.lang = "de"
        self.assertFalse(set("äöüß") & set(self.eng.chain()))

    def test_chain_follows_the_keys_of_each_engine(self):
        self.eng.chain()
        fewer = engine.Engine(set("abcdefghijklm"), self.path)
        self.assertLessEqual(set(fewer.chain()), set("abcdefghijklm"))

    def test_errors_and_unlock(self):
        les = self.eng.lesson()
        first = les.text[0]
        wrong = "#"
        self.assertEqual(self.eng.keystroke(les, wrong, 1.0), "err")
        self.assertEqual(les.pos, 0)
        self.assertEqual(self.eng.keystroke(les, first, 1.2), "ok")
        self.assertIn(0, les.errors)
        n = self.eng.unlocked_count()
        for _ in range(12):
            les = self.eng.lesson()
            self.type_all(les)
            self.assertTrue(les.done)
            self.assertAlmostEqual(les.wpm(), 120, delta=3)
            self.eng.finish(les)
        self.assertGreater(self.eng.unlocked_count(), n)
        again = engine.Engine(self.reach, self.path)
        self.assertEqual(again.unlocked_count(), self.eng.unlocked_count())
        self.assertEqual(len(again.history), 12)

    def test_slow_typing_does_not_unlock(self):
        n = self.eng.unlocked_count()
        for _ in range(6):
            les = self.eng.lesson()
            self.type_all(les, dt=1.0)
            self.assertEqual(self.eng.finish(les).unlocked, [])
        self.assertEqual(self.eng.unlocked_count(), n)

    def finish_fast(self, units, ms=100.0, wrong=()):
        """A lesson made of the given units, each typed after ms; wrong ones missed once."""
        les = engine.Lesson(" ".join(units))
        t = 100.0
        for ch in les.text:
            if ch in wrong:
                self.eng.keystroke(les, "#", t)
            t += ms / 1000.0
            self.eng.keystroke(les, ch, t)
        return self.eng.finish(les)

    def test_one_good_lesson_is_not_enough(self):
        act = self.eng.active()
        res = self.finish_fast(act * engine.MIN_HITS)
        self.assertEqual(res.unlocked, [])
        self.assertTrue(all(r == "again" for _, r, _ in self.eng.blockers()))
        res = self.finish_fast(act * 3)
        self.assertEqual(res.unlocked, [self.eng.chain()[len(act)]])
        self.assertEqual(sorted(res.mastered), sorted(act))

    def test_a_key_that_got_slow_holds_the_next_one(self):
        act = self.eng.active()
        self.finish_fast(act * engine.MIN_HITS)
        self.finish_fast(act * 3)
        n = self.eng.unlocked_count()
        weak = act[0]
        self.finish_fast([weak] * 20, ms=2000.0)
        self.assertTrue(self.eng.learned(weak))
        self.assertIn((weak, "slow"), [(u, r) for u, r, _ in self.eng.blockers()])
        self.assertEqual(self.eng.unlocked_count(), n)

    def test_first_mistake_on_a_new_key_counts(self):
        u = self.eng.active()[0]
        self.finish_fast([u] * engine.MIN_HITS, wrong=u)
        speed, acc = self.eng.stats[u].parts(self.eng.target_ms)
        self.assertEqual(speed, 1.0)
        self.assertLess(acc, 0.85)
        self.assertEqual([r for x, r, _ in self.eng.blockers() if x == u], ["errors"])

    def test_old_stats_keep_learned_keys(self):
        u = self.eng.active()[0]
        with open(self.path, "w") as f:
            json.dump({"version": 1, "stats": {
                u: {"ms": 200.0, "err": 0.0, "hits": 40, "misses": 0, "best": 1.0}}}, f)
        self.assertTrue(engine.Engine(self.reach, self.path).learned(u))

    def test_confused_keys(self):
        les = engine.Lesson("ab")
        self.eng.keystroke(les, "x", 1.0)
        self.eng.keystroke(les, "y", 1.1)
        for i, ch in enumerate("ab"):
            self.eng.keystroke(les, ch, 2.0 + i)
        res = self.eng.finish(les)
        self.assertEqual(res.confused, {"a": "x"})

    def test_restart_after_a_break(self):
        les = self.eng.lesson()
        for i, ch in enumerate(les.text[:10]):
            self.eng.keystroke(les, ch, 100.0 + i * 0.2)
        les.errors.add(3)
        again = self.eng.restart(les, today=date(2026, 1, 5))
        self.assertEqual((again.text, again.pos, again.t_start), (les.text, 0, 0.0))
        self.assertEqual(again.errors, set())
        day = self.eng.days["2026-01-05"]
        self.assertEqual((day["secs"], day["chars"], day["lessons"]), (1.8, 10, 0))

    def test_key_after_a_long_pause_is_not_timed(self):
        les = engine.Lesson("ab")
        self.eng.keystroke(les, "a", 1.0)
        self.eng.keystroke(les, "b", 1.0 + engine.IDLE_SECS + 0.1)
        self.assertEqual(self.eng.stats["b"].ms, 0.0)

    def test_progress_of_two_computers_is_merged(self):
        folder = tempfile.mkdtemp()
        desk, pocket = os.path.join(folder, "desk.json"), os.path.join(folder, "pocket.json")
        a = engine.Engine(self.reach, desk, seed=1)
        a.unlocked["en/letters"] = 9
        a.stats["e"] = engine.KeyStat(ms=200.0, hits=50)
        a.history = [{"t": 1, "wpm": 30.0, "lang": "en", "track": "letters"}]
        a.days = {"2026-01-01": {"secs": 100.0, "lessons": 2, "chars": 300}}
        a.score_best["en/letters"] = 500
        a.save()
        b = engine.Engine(self.reach, pocket, seed=2)
        self.assertEqual(b.unlocked["en/letters"], 9)
        b.unlocked["en/letters"] = 8
        b.stats["e"] = engine.KeyStat(ms=300.0, hits=40)
        b.stats["t"] = engine.KeyStat(ms=250.0, hits=20)
        b.history.append({"t": 2, "wpm": 35.0, "lang": "en", "track": "letters"})
        b.score_best["en/letters"] = 700
        b.target_wpm = 40
        b.save()
        c = engine.Engine(self.reach, desk, seed=3)
        self.assertEqual(c.unlocked["en/letters"], 9)
        self.assertEqual(c.stats["e"].hits, 50)
        self.assertEqual(c.stats["t"].hits, 20)
        self.assertEqual([x["t"] for x in c.history], [1, 2])
        self.assertEqual(c.score_best["en/letters"], 700)
        self.assertEqual(c.days["2026-01-01"]["secs"], 100.0)
        # settings follow the file saved last
        self.assertEqual(c.target_wpm, 40)

    def test_word_lists_are_clean(self):
        unwanted = {"satan", "teufel", "hölle", "hitler", "töten", "mord", "sex", "drogen",
                    "kill", "murder", "damn", "devil", "gun", "drugs", "bastard"}
        for lang in ("de", "en"):
            path = os.path.join(engine.WORDS_DIR, f"words_{lang}.txt")
            with open(path, encoding="utf-8") as f:
                words = {line.split()[0] for line in f}
            self.assertFalse(words & unwanted, lang)
            self.assertIn("dass" if lang == "de" else "hello", words)

    def test_corrupt_stats_file(self):
        with open(self.path, "w") as f:
            f.write("{broken")
        engine.Engine(self.reach, self.path).lesson()

    def test_big_text_setting_persists(self):
        e = engine.Engine(self.reach, self.path)
        self.assertTrue(e.big_text)
        e.big_text = False
        e.save()
        self.assertFalse(engine.Engine(self.reach, self.path).big_text)
        with open(self.path, "w") as f:
            f.write('{"version": 1}')
        self.assertTrue(engine.Engine(self.reach, self.path).big_text)

    def test_zen_setting_persists(self):
        e = engine.Engine(self.reach, self.path)
        self.assertFalse(e.zen)
        e.zen = True
        e.save()
        self.assertTrue(engine.Engine(self.reach, self.path).zen)

    def fast_lesson(self, eng=None, **kw):
        eng = eng or self.eng
        les = eng.lesson()
        t = 100.0
        for ch in les.text:
            t += 0.1
            eng.keystroke(les, ch, t)
        return eng.finish(les, **kw)

    def test_result(self):
        les = self.eng.lesson()
        first = les.text[0]
        self.eng.keystroke(les, "#", 1.0)
        # missing the same character twice is one mistake
        self.eng.keystroke(les, "#", 1.1)
        t = 1.2
        for ch in les.text:
            t += 0.1
            self.eng.keystroke(les, ch, t)
        res = self.eng.finish(les)
        self.assertEqual(res.missed, [(first, 1)])
        self.assertEqual(res.chars, len(les.text))
        self.assertAlmostEqual(res.secs, 0.1 * len(les.text) + 0.2, delta=0.05)
        self.assertEqual((res.avg10, res.record, res.level), (0.0, False, 1))
        self.assertEqual(self.eng.history[-1]["secs"], round(res.secs, 1))

    def test_level_up_and_mastered(self):
        seen, results = [], []
        for _ in range(12):
            res = self.fast_lesson()
            results.append(res)
            seen += res.mastered
        self.assertEqual(len(seen), len(set(seen)))
        ups = [r for r in results if r.unlocked]
        self.assertTrue(ups)
        self.assertEqual(ups[0].level, 2)
        self.assertEqual(self.eng.level(), 1 + len(ups))
        self.assertGreater(results[-1].avg10, 100)

    def test_record_needs_accuracy(self):
        # the very first lesson is not announced as a record
        self.assertFalse(self.fast_lesson().record)
        self.assertAlmostEqual(self.eng.best_wpm(), 120, delta=3)
        self.eng.best[self.eng._key()] = 50.0
        les = self.eng.lesson()
        t = 100.0
        # fast, but every third key is wrong
        for i, ch in enumerate(les.text):
            if i % 3 == 0:
                self.eng.keystroke(les, "#", t)
            t += 0.05
            self.eng.keystroke(les, ch, t)
        self.assertFalse(self.eng.finish(les).record)
        self.assertEqual(self.eng.best_wpm(), 50.0)
        self.assertTrue(self.fast_lesson().record)
        self.assertGreater(self.eng.best_wpm(), 100)

    def test_best_derived_from_history(self):
        self.eng.history = [
            {"wpm": 40.0, "acc": 0.95, "lang": "en", "track": "letters"},
            {"wpm": 70.0, "acc": 0.5, "lang": "en", "track": "letters"},
            {"wpm": 90.0, "acc": 1.0, "lang": "de", "track": "letters"}]
        self.assertEqual(self.eng.best_wpm(), 40.0)

    def test_days_and_streak(self):
        d = date(2026, 12, 12)
        e = self.eng
        self.assertEqual((e.today(d), e.streak(d)), ((0.0, 0), 0))
        e.goal_min = 1
        e.days = {"2026-12-08": {"secs": 60.0, "lessons": 1, "chars": 9},
                  "2026-12-10": {"secs": 30.0, "lessons": 1, "chars": 9},
                  "2026-12-11": {"secs": 600.0, "lessons": 9, "chars": 99}}
        # yesterday counts, the gap before it ends the streak
        self.assertEqual(e.streak(d), 2)
        self.assertEqual(e.streak(date(2026, 12, 13)), 0)
        self.assertEqual(e.day_series(3, d), [30.0, 600.0, 0.0])
        e.days[d.isoformat()] = {"secs": 55.0, "lessons": 3, "chars": 300}
        res = self.fast_lesson(today=d)
        self.assertTrue(res.goal_reached)
        self.assertEqual(e.streak(d), 3)
        self.assertEqual(e.today(d)[1], 4)
        self.assertFalse(self.fast_lesson(today=d).goal_reached)
        again = engine.Engine(self.reach, self.path)
        self.assertEqual(again.today(d), e.today(d))
        self.assertEqual((again.goal_min, again.best), (1, e.best))

    def test_old_stats_file_loads(self):
        with open(self.path, "w") as f:
            f.write('{"version": 1, "lang": "de", "unlocked": {"de/letters": 8}, "history": '
                    '[{"t": 1, "wpm": 20.0, "acc": 1.0, "lang": "de", "track": "letters"}]}')
        e = engine.Engine(self.reach, self.path)
        self.assertEqual((e.level(), e.days, e.goal_min, e.streak()), (3, {}, 10, 0))
        self.assertTrue(self.fast_lesson(e).record)


if __name__ == "__main__":
    unittest.main()
