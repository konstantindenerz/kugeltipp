import unittest

from kugeltipp import game

TARGET = 400.0


def type_word(sc, word, t, dt=0.1):
    """Type word and the space after it, dt seconds per key."""
    evs = []
    for ch in word + " ":
        t += dt
        evs += sc.hit(ch, t, TARGET)
    return evs, t


class ScoreTest(unittest.TestCase):
    def test_a_point_per_key_and_a_bonus_per_word(self):
        sc = game.Score()
        evs, _ = type_word(sc, "the", 1.0)
        self.assertEqual(sc.points, 4 + game.WORD_BONUS)
        self.assertEqual([e.kind for e in evs], ["word"])
        self.assertEqual(evs[0].text, "+10 PERFECT")

    def test_judgement_follows_the_speed(self):
        for dt, word in ((0.1, "PERFECT"), (0.3, "GREAT"), (0.4, "GOOD"), (0.8, "OK")):
            sc = game.Score()
            evs, _ = type_word(sc, "word", 1.0, dt)
            self.assertTrue(evs[-1].text.endswith(word), (dt, evs))

    def test_combo_raises_the_multiplier(self):
        sc = game.Score()
        t, seen = 1.0, []
        while sc.combo < 60:
            evs, t = type_word(sc, "abcd", t)
            seen += [e.text for e in evs if e.kind == "combo"]
        self.assertEqual(seen, ["10 COMBO ×2", "25 COMBO ×3", "50 COMBO ×4"])
        self.assertEqual(sc.mult, 4)
        self.assertIsNone(sc.next_tier())

    def test_a_mistake_breaks_the_combo_and_the_word_bonus(self):
        sc = game.Score()
        _, t = type_word(sc, "abcdef", 1.0)
        before = sc.points
        evs = sc.miss(t)
        self.assertEqual([e.text for e in evs], ["BREAK 7"])
        self.assertEqual((sc.combo, sc.mult), (0, 1))
        evs, t = type_word(sc, "ab", t)
        self.assertEqual(sc.points, before + 3)
        self.assertEqual(evs, [])
        # the next word counts again
        evs, _ = type_word(sc, "ab", t)
        self.assertEqual([e.kind for e in evs], ["word"])
        self.assertEqual(sc.max_combo, 7)

    def test_focus_key_counts_double(self):
        sc = game.Score()
        sc.hit("a", 1.0, TARGET, focus=True)
        self.assertEqual((sc.points, sc.gained), (2, 2))

    def test_last_character_ends_the_word_and_full_combo(self):
        sc = game.Score()
        sc.hit("o", 1.0, TARGET)
        evs = sc.hit("k", 1.1, TARGET, last=True)
        self.assertEqual([e.kind for e in evs], ["word"])
        evs = sc.finish(0, 1.2)
        self.assertEqual([e.text for e in evs], ["FULL COMBO"])
        self.assertEqual(sc.finish(1, 1.3), [])

    def test_popups_fit_the_panel(self):
        for text in ("+40 PERFECT", "50 COMBO ×4", "BREAK 999", "FULL COMBO"):
            self.assertLessEqual(len(text), 12)

    def test_rank(self):
        self.assertEqual(game.rank(1.0, 40, 30), "S")
        self.assertEqual(game.rank(0.96, 27, 30), "A")
        self.assertEqual(game.rank(0.91, 10, 30), "B")
        self.assertEqual(game.rank(0.5, 90, 30), "C")


if __name__ == "__main__":
    unittest.main()
