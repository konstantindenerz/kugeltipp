"""Arcade score: points per key, combos, word bonuses. Can be switched off.

Pure bookkeeping; the interface draws it. Times are in seconds.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# combo needed for multiplier 2, 3, 4
TIERS = (10, 25, 50)
WORD_BONUS = 10
FULL_COMBO_BONUS = 50
# word speed against the target, best first
JUDGEMENTS = ((1.5, "PERFECT"), (1.15, "GREAT"), (0.9, "GOOD"), (0.0, "OK"))


@dataclass
class Event:
    """Something worth a popup. kind: word, combo, break, full."""
    text: str
    kind: str
    tier: int = 1
    t: float = 0.0
    # for a word: where it starts in the lesson text, -1 if not known
    at: int = -1


@dataclass
class Score:
    points: int = 0
    combo: int = 0
    max_combo: int = 0
    # points of the last key, for the small +n next to the score
    gained: int = 0
    word_ok: bool = True
    word_len: int = 0
    word_start: float = 0.0
    # keys timed for the current word: its letters, the space, and the key before
    word_keys: int = 0
    word_at: int = -1
    last_hit: float = 0.0
    events: list = field(default_factory=list)

    @property
    def mult(self) -> int:
        return 1 + sum(self.combo >= t for t in TIERS)

    def next_tier(self) -> tuple[int, int] | None:
        """(combo reached since the last tier, combo the next tier needs), None at the top."""
        lo = 0
        for t in TIERS:
            if self.combo < t:
                return self.combo - lo, t - lo
            lo = t
        return None

    def _event(self, text: str, kind: str, now: float) -> Event:
        ev = Event(text, kind, self.mult, now)
        self.events.append(ev)
        del self.events[:-6]
        return ev

    def hit(self, ch: str, now: float, target_ms: float, focus: bool = False,
            last: bool = False, at: int = -1) -> list[Event]:
        """A correct key at index at of the text. last means it was the final one."""
        out = []
        before = self.mult
        if ch != " " and self.word_len == 0:
            # the word clock starts at the key before its first letter, if there was one
            self.word_start = self.last_hit or now
            self.word_keys = 1 if self.last_hit else 0
            self.word_at = at
        self.combo += 1
        self.max_combo = max(self.max_combo, self.combo)
        self.gained = self.mult * (2 if focus else 1)
        self.points += self.gained
        if self.mult > before:
            out.append(self._event(f"{self.combo} COMBO ×{self.mult}", "combo", now))
        if ch != " ":
            self.word_len += 1
        self.word_keys += 1
        if ch == " " or last:
            out += self._word_done(now, target_ms)
        self.last_hit = now
        return out

    def _word_done(self, now: float, target_ms: float) -> list[Event]:
        out = []
        if self.word_len and self.word_ok:
            n = max(1, self.word_keys - 1)
            ms = max(1.0, (now - self.word_start) * 1000.0 / n)
            ratio = target_ms / ms
            word = next(name for lim, name in JUDGEMENTS if ratio >= lim)
            bonus = WORD_BONUS * self.mult
            self.points += bonus
            self.gained = bonus
            ev = self._event(f"+{bonus} {word}", "word", now)
            ev.at = self.word_at
            out.append(ev)
        self.word_ok, self.word_len = True, 0
        return out

    def miss(self, now: float) -> list[Event]:
        out = []
        if self.combo >= 5:
            out.append(self._event(f"BREAK {self.combo}", "break", now))
        self.combo, self.gained, self.word_ok = 0, 0, False
        return out

    def finish(self, errors: int, now: float) -> list[Event]:
        if errors:
            return []
        self.points += FULL_COMBO_BONUS
        self.gained = FULL_COMBO_BONUS
        return [self._event("FULL COMBO", "full", now)]


def rank(acc: float, wpm: float, target: float) -> str:
    """S, A, B or C for a finished lesson."""
    if acc >= 0.98 and wpm >= target:
        return "S"
    if acc >= 0.95 and wpm >= target * 0.85:
        return "A"
    if acc >= 0.9:
        return "B"
    return "C"
