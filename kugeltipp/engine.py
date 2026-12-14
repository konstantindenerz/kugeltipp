"""What to practise next: per key statistics, unlocking, lesson text."""
from __future__ import annotations

import glob
import json
import math
import os
import random
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta

from . import config

WORDS_DIR = os.path.join(os.path.dirname(__file__), "data")

LANGS = ("de", "en")
TRACKS = ("letters", "numbers", "symbols")
TRACK_NAMES = {"letters": "Letters", "numbers": "Numbers", "symbols": "Symbols"}
SHIFT = "⇧"
PUNCT = ".,'-?!;:\""
DIGITS = "1230456789"
SYMBOLS = "()/=_+*#@$%&[]{}<>|\\~^`"
START = {"letters": 6, "numbers": 3, "symbols": 4}
MIN_HITS = 15
# a key counts as learned after reaching the target in this many lessons
GOOD_LESSONS = 2
# the next key unlocks only while every unlocked key is at least this good
UNLOCK_CONF = 0.85
# error rate a new key starts with, so its first mistakes count
ERR_PRIOR = 0.15
# a lesson starts over after this long without a key, so a break does not
# drag its speed down; a key after a shorter pause is not timed either
IDLE_SECS = 5.0
# a lesson only counts as a personal best above this accuracy
RECORD_ACC = 0.9
MAX_DAYS = 400
UMLAUT = {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}
TEMPLATES = ["(W)", "W(W)", "W/W", "/W", "W=W", "W==W", "W_W", "_W", "W+W", "W+=W",
             "W*W", "*W", "#W", "@W", "W@W", "$W", "W%", "W&W", "&&", "[W]", "W[W]",
             "{W}", "W{}", "<W>", "</W>", "W<W", "W>W", "=>", "W|W", "||", "\\W",
             "~/W", "~W", "^W", "W^W", "`W`", "$(W)", "${W}", "W[W]=W", "(W)=>{W}"]


def unit_of(ch: str) -> str:
    """The thing being learned when typing ch. Capitals all train the shift key."""
    if ch.isalpha() and ch.isupper():
        return SHIFT
    return ch


@dataclass
class KeyStat:
    # ms and err are exponential moving averages
    ms: float = 0.0
    err: float = 0.0
    hits: int = 0
    misses: int = 0
    best: float = 0.0
    # lessons that ended with this key at the target
    good_lessons: int = 0

    def record(self, ms: float | None, wrong: bool) -> None:
        self.hits += 1
        if wrong:
            self.misses += 1
        self.err += 0.08 * ((1.0 if wrong else 0.0) - self.err)
        if ms is not None:
            ms = min(ms, 3000.0)
            self.ms = ms if self.ms <= 0 else self.ms + 0.12 * (ms - self.ms)

    def parts(self, target_ms: float) -> tuple[float, float]:
        """(speed, accuracy), each 0..1; confidence is their product."""
        if self.ms <= 0:
            return 0.0, 0.0
        speed = min(1.0, target_ms / self.ms)
        acc = 1.0 if self.err <= 0.08 else max(0.0, 1.0 - (self.err - 0.08) / 0.32)
        return speed, acc

    def confidence(self, target_ms: float) -> float:
        speed, acc = self.parts(target_ms)
        return speed * acc


class Words:
    """Word list of one language plus a character level Markov model."""

    def __init__(self, lang: str, reachable: set[str]):
        self.lang = lang
        self.words: list[tuple[str, float]] = []
        self._real: dict[tuple, list[tuple[str, float]]] = {}
        merged: dict[str, float] = {}
        path = os.path.join(WORDS_DIR, f"words_{lang}.txt")
        with open(path, encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) != 2:
                    continue
                w = parts[0]
                for a, b in UMLAUT.items():
                    if a in w and a not in reachable:
                        w = w.replace(a, b)
                merged[w] = merged.get(w, 0.0) + math.sqrt(float(parts[1]))
        self.words = list(merged.items())
        freq: dict[str, float] = {}
        self.model: dict[str, dict[str, float]] = {}
        for w, weight in self.words:
            for ch in w:
                freq[ch] = freq.get(ch, 0.0) + weight * weight
            padded = "^" + w + "$"
            for i in range(1, len(padded)):
                for k in (1, 2, 3):
                    if i - k < 0:
                        break
                    d = self.model.setdefault(padded[i - k:i], {})
                    d[padded[i]] = d.get(padded[i], 0.0) + weight
        self.order = [ch for ch in sorted(freq, key=freq.get, reverse=True)
                      if ch in reachable]

    def pseudo(self, allowed: set[str], rng: random.Random, maxlen: int = 8) -> str:
        w = "^"
        while True:
            n = len(w) - 1
            choice = None
            for k in (3, 2, 1):
                dist = self.model.get(w[-k:])
                if not dist:
                    continue
                cand = [(c, p) for c, p in dist.items()
                        if (c in allowed) or (c == "$" and n >= 2)]
                if n >= maxlen:
                    cand = [(c, p) for c, p in cand if c == "$"] or cand
                if cand and not (len(cand) == 1 and cand[0][0] == "$" and n < 3 and k > 1):
                    choice = rng.choices([c for c, _ in cand], [p for _, p in cand])[0]
                    break
            if choice is None:
                choice = "$" if n >= 2 else rng.choice(sorted(allowed))
            if choice == "$" or n >= maxlen + 2:
                return w[1:]
            w += choice

    def real(self, allowed: set[str], must: str = "") -> list[tuple[str, float]]:
        key = (frozenset(allowed), must)
        if key not in self._real:
            if len(self._real) > 64:
                self._real.clear()
            self._real[key] = [(w, p) for w, p in self.words
                               if (len(w) > 1 or w in "ai") and set(w) <= allowed and must in w]
        return self._real[key]


_WORDS_CACHE: dict[tuple, Words] = {}


@dataclass
class Lesson:
    text: str
    pos: int = 0
    errors: set = field(default_factory=set)
    t_start: float = 0.0
    t_last: float = 0.0
    t_end: float = 0.0
    learned_before: frozenset = frozenset()
    # (expected unit, typed character) for the first wrong key at a position
    confused: Counter = field(default_factory=Counter)

    @property
    def done(self) -> bool:
        return self.pos >= len(self.text)

    @property
    def expected(self) -> str:
        return "" if self.done else self.text[self.pos]

    def elapsed(self, now: float | None = None) -> float:
        if not self.t_start:
            return 0.0
        return (self.t_end or now or time.monotonic()) - self.t_start

    def wpm(self, now: float | None = None) -> float:
        el = self.elapsed(now)
        return (self.pos / 5.0) / (el / 60.0) if el > 0.5 else 0.0

    def accuracy(self) -> float:
        n = max(1, self.pos + (1 if self.pos in self.errors else 0))
        return max(0.0, 1.0 - len(self.errors) / n)


@dataclass
class Result:
    wpm: float = 0.0
    acc: float = 1.0
    secs: float = 0.0
    chars: int = 0
    # [(unit, count)], worst first
    missed: list = field(default_factory=list)
    # unit -> the character most often typed instead
    confused: dict = field(default_factory=dict)
    # average of the ten lessons before this one, 0 if there are none
    avg10: float = 0.0
    record: bool = False
    mastered: list = field(default_factory=list)
    unlocked: list = field(default_factory=list)
    level: int = 1
    goal_reached: bool = False


def merge(docs: list[dict]) -> dict:
    """Progress from several computers as one.

    Settings come from the file saved last. Levels, bests and high scores take
    the highest value, the lesson history is the union, a day takes the larger
    count, and each key the statistics with the most hits behind them.
    """
    docs = sorted(docs, key=lambda d: d.get("saved_at", 0) if isinstance(
        d.get("saved_at", 0), (int, float)) else 0)
    out = dict(docs[-1])
    if len(docs) == 1:
        return out

    def dicts(key: str) -> list[dict]:
        return [d[key] for d in docs if isinstance(d.get(key), dict)]

    for key in ("unlocked", "best", "score_best"):
        m: dict = {}
        for part in dicts(key):
            for k, v in part.items():
                if isinstance(v, (int, float)):
                    m[k] = max(m.get(k, v), v)
        out[key] = m
    stats: dict = {}
    for part in dicts("stats"):
        for u, s in part.items():
            if isinstance(s, dict) and s.get("hits", 0) >= stats.get(u, {}).get("hits", -1):
                stats[u] = s
    out["stats"] = stats
    days: dict = {}
    for part in dicts("days"):
        for day, v in part.items():
            if not isinstance(v, dict):
                continue
            cur = days.setdefault(day, {})
            for k, n in v.items():
                if isinstance(n, (int, float)):
                    cur[k] = max(cur.get(k, n), n)
    out["days"] = days
    seen, hist = set(), []
    for d in docs:
        for x in d.get("history", []) if isinstance(d.get("history"), list) else []:
            if not isinstance(x, dict):
                continue
            key = (x.get("t"), x.get("lang"), x.get("track"), x.get("wpm"))
            if key not in seen:
                seen.add(key)
                hist.append(x)
    hist.sort(key=lambda x: x.get("t", 0) if isinstance(x.get("t", 0), (int, float)) else 0)
    out["history"] = hist
    return out


class Engine:
    def __init__(self, reachable: set[str], path: str, seed: int | None = None):
        self.reachable = set(reachable)
        self.path = path
        self.rng = random.Random(seed)
        self.stats: dict[str, KeyStat] = {}
        self.unlocked: dict[str, int] = {}
        self.history: list[dict] = []
        self.lang = "en"
        self.track = "letters"
        self.target_wpm = 30
        self.big_text = True
        self.goal_min = 10
        self.days: dict[str, dict] = {}
        self.best: dict[str, float] = {}
        # arcade score: on or off, and the high score per language and mode
        self.game = True
        self.score_best: dict[str, int] = {}
        # zen mode: nothing on screen but the text
        self.zen = False
        self._words: dict[str, Words] = {}
        self._chains: dict[tuple[str, str], list[str]] = {}
        self.load()

    def load(self) -> None:
        docs = []
        # this computer's file and those of the others in the same profile
        for path in sorted(set(glob.glob(os.path.join(os.path.dirname(self.path), "*.json"))
                               + [self.path])):
            try:
                with open(path, encoding="utf-8") as f:
                    d = json.load(f)
            except (OSError, ValueError):
                continue
            if isinstance(d, dict):
                docs.append(d)
        if not docs:
            return
        d = merge(docs)
        try:
            self.stats = {u: KeyStat(**s) for u, s in d.get("stats", {}).items()}
            for u, s in d.get("stats", {}).items():
                # files from before good_lessons: keep what was learned
                if "good_lessons" not in s and self.stats[u].best >= 1.0:
                    self.stats[u].good_lessons = GOOD_LESSONS
            self.unlocked = {k: int(v) for k, v in d.get("unlocked", {}).items()}
            self.history = list(d.get("history", []))[-500:]
            if d.get("lang") in LANGS:
                self.lang = d["lang"]
            if d.get("track") in TRACKS:
                self.track = d["track"]
            self.target_wpm = max(10, min(120, int(d.get("target_wpm", 30))))
            self.big_text = bool(d.get("big_text", True))
            self.goal_min = max(1, min(240, int(d.get("goal_min", 10))))
            self.days = {str(k): {"secs": float(v.get("secs", 0.0)),
                                  "lessons": int(v.get("lessons", 0)),
                                  "chars": int(v.get("chars", 0))}
                         for k, v in d.get("days", {}).items()}
            self.best = {str(k): float(v) for k, v in d.get("best", {}).items()}
            self.game = bool(d.get("game", True))
            self.zen = bool(d.get("zen", False))
            self.score_best = {str(k): int(v) for k, v in d.get("score_best", {}).items()}
        except (TypeError, ValueError, AttributeError):
            self.stats, self.unlocked, self.history = {}, {}, []
            self.days, self.best, self.score_best = {}, {}, {}

    def save(self) -> None:
        d = {"version": 1, "saved_at": round(time.time(), 1),
             "lang": self.lang, "track": self.track,
             "target_wpm": self.target_wpm, "big_text": self.big_text,
             "goal_min": self.goal_min, "days": self.days, "best": self.best,
             "game": self.game, "score_best": self.score_best, "zen": self.zen,
             "stats": {u: vars(s) for u, s in self.stats.items()},
             "unlocked": self.unlocked, "history": self.history[-500:]}
        config.write_json(self.path, d)

    @property
    def target_ms(self) -> float:
        return 12000.0 / self.target_wpm

    def words(self, lang: str | None = None) -> Words:
        lang = lang or self.lang
        if lang not in self._words:
            key = (lang, frozenset(self.reachable))
            if key not in _WORDS_CACHE:
                _WORDS_CACHE[key] = Words(lang, self.reachable)
            self._words[lang] = _WORDS_CACHE[key]
        return self._words[lang]

    def chain(self, track: str | None = None) -> list[str]:
        track = track or self.track
        key = (self.lang, track)
        if key not in self._chains:
            if track == "letters":
                out = list(self.words().order)
                if any(c.isupper() for c in self.reachable):
                    out.append(SHIFT)
                out += [c for c in PUNCT if c in self.reachable]
            else:
                src = DIGITS if track == "numbers" else SYMBOLS
                out = [c for c in src if c in self.reachable]
            self._chains[key] = out
        return self._chains[key]

    def _key(self, track: str | None = None) -> str:
        return f"{self.lang}/{track or self.track}"

    def unlocked_count(self, track: str | None = None) -> int:
        track = track or self.track
        n = max(self.unlocked.get(self._key(track), 0), START[track])
        return min(n, len(self.chain(track)))

    def active(self, track: str | None = None) -> list[str]:
        return self.chain(track)[:self.unlocked_count(track)]

    def confidence(self, unit: str) -> float:
        s = self.stats.get(unit)
        return s.confidence(self.target_ms) if s else 0.0

    def learned(self, unit: str) -> bool:
        s = self.stats.get(unit)
        return bool(s) and s.hits >= MIN_HITS and s.good_lessons >= GOOD_LESSONS

    def blockers(self) -> list[tuple[str, str, float]]:
        """What keeps the next key locked: [(unit, reason, value)], weakest first.

        reason is 'hits' (value: hits missing), 'slow' or 'errors' (value: the
        part that is short of the target), or 'again' (at the target in fewer
        than GOOD_LESSONS lessons so far).
        """
        out = []
        for u in self.active():
            s = self.stats.get(u)
            hits = s.hits if s else 0
            if hits < MIN_HITS:
                out.append((u, "hits", float(MIN_HITS - hits), 0.0))
                continue
            speed, acc = s.parts(self.target_ms)
            conf = speed * acc
            if self.learned(u) and conf >= UNLOCK_CONF:
                continue
            if conf >= 1.0:
                out.append((u, "again", 0.0, conf))
            elif acc < speed:
                out.append((u, "errors", acc, conf))
            else:
                out.append((u, "slow", speed, conf))
        out.sort(key=lambda b: (b[1] != "hits", b[3]))
        return [(u, why, v) for u, why, v, _ in out]

    def focus(self) -> str:
        act = self.active()
        return min(act, key=self.confidence) if act else ""

    def level(self, track: str | None = None) -> int:
        track = track or self.track
        return max(1, self.unlocked_count(track) - START[track] + 1)

    def complete(self) -> bool:
        return self.unlocked_count() >= len(self.chain())

    def best_wpm(self) -> float:
        key = self._key()
        if key not in self.best:
            # stats files from before personal bests were stored
            self.best[key] = max((x.get("wpm", 0.0) for x in self.history
                                  if x.get("lang") == self.lang and x.get("track") == self.track
                                  and x.get("acc", 0.0) >= RECORD_ACC), default=0.0)
        return self.best[key]

    def high_score(self) -> int:
        return self.score_best.get(self._key(), 0)

    def record_score(self, points: int) -> bool:
        """Keep points if they beat the high score. True when they beat an earlier one."""
        old = self.high_score()
        if points <= old:
            return False
        self.score_best[self._key()] = points
        self.save()
        return old > 0

    def today(self, today: date | None = None) -> tuple[float, int]:
        """(seconds practised, lessons) of the day."""
        d = self.days.get((today or date.today()).isoformat(), {})
        return d.get("secs", 0.0), d.get("lessons", 0)

    def streak(self, today: date | None = None) -> int:
        """Days practised in a row. Today may still be missing."""
        d = today or date.today()
        if d.isoformat() not in self.days:
            d -= timedelta(days=1)
        n = 0
        while d.isoformat() in self.days:
            n += 1
            d -= timedelta(days=1)
        return n

    def day_series(self, n: int = 14, today: date | None = None) -> list[float]:
        """Seconds practised on each of the last n days, oldest first."""
        d = today or date.today()
        return [self.days.get((d - timedelta(days=i)).isoformat(), {}).get("secs", 0.0)
                for i in range(n - 1, -1, -1)]

    def keystroke(self, lesson: Lesson, ch: str, now: float | None = None) -> str:
        """Feed one typed character. Returns 'ok', 'err' or 'done'."""
        now = time.monotonic() if now is None else now
        if lesson.done:
            return "done"
        if not lesson.t_start:
            lesson.t_start = lesson.t_last = now
        if ch != lesson.expected:
            if lesson.pos not in lesson.errors:
                lesson.errors.add(lesson.pos)
                lesson.confused[(unit_of(lesson.expected), ch)] += 1
            return "err"
        dt = (now - lesson.t_last) * 1000.0
        unit = unit_of(ch)
        st = self.stats.get(unit)
        if st is None:
            st = self.stats[unit] = KeyStat(err=ERR_PRIOR)
        st.record(dt if (lesson.pos > 0 and dt < IDLE_SECS * 1000.0) else None,
                  lesson.pos in lesson.errors)
        st.best = max(st.best, st.confidence(self.target_ms) if st.hits >= MIN_HITS else 0.0)
        lesson.pos += 1
        lesson.t_last = now
        if lesson.done:
            lesson.t_end = now
            return "done"
        return "ok"

    def restart(self, lesson: Lesson, today: date | None = None) -> Lesson:
        """The same text from the start. The time typed so far still counts for the day."""
        if lesson.t_start and lesson.pos:
            key = (today or date.today()).isoformat()
            day = self.days.setdefault(key, {"secs": 0.0, "lessons": 0, "chars": 0})
            day["secs"] = round(day["secs"] + lesson.t_last - lesson.t_start, 1)
            day["chars"] += lesson.pos
        return Lesson(lesson.text, learned_before=lesson.learned_before)

    def finish(self, lesson: Lesson, today: date | None = None) -> Result:
        wpm, acc, secs = lesson.wpm(), lesson.accuracy(), lesson.elapsed()
        res = Result(wpm=wpm, acc=acc, secs=secs, chars=lesson.pos)
        miss = Counter(unit_of(lesson.text[i]) for i in lesson.errors if i < len(lesson.text))
        res.missed = miss.most_common(4)
        for (u, typed), _ in lesson.confused.most_common():
            res.confused.setdefault(u, typed)
        prev = [x.get("wpm", 0.0) for x in self.history
                if x.get("lang") == self.lang and x.get("track") == self.track][-10:]
        res.avg10 = sum(prev) / len(prev) if prev else 0.0
        best = self.best_wpm()
        if acc >= RECORD_ACC and wpm > best:
            res.record = best > 0
            self.best[self._key()] = round(wpm, 1)
        self.history.append({"t": int(time.time()), "wpm": round(wpm, 1),
                             "acc": round(acc, 4), "secs": round(secs, 1),
                             "lang": self.lang, "track": self.track})
        key = (today or date.today()).isoformat()
        day = self.days.setdefault(key, {"secs": 0.0, "lessons": 0, "chars": 0})
        goal = self.goal_min * 60.0
        res.goal_reached = day["secs"] < goal <= day["secs"] + secs
        day["secs"] = round(day["secs"] + secs, 1)
        day["lessons"] += 1
        day["chars"] += lesson.pos
        for old in sorted(self.days)[:-MAX_DAYS]:
            del self.days[old]
        typed = {unit_of(c) for c in lesson.text[:lesson.pos]}
        for u in typed:
            st = self.stats.get(u)
            if st and st.hits >= MIN_HITS and st.confidence(self.target_ms) >= 1.0:
                st.good_lessons += 1
        chain = self.chain()
        n = self.unlocked_count()
        res.mastered = [u for u in chain[:n]
                        if self.learned(u) and u not in lesson.learned_before]
        if n < len(chain) and not self.blockers():
            self.unlocked[self._key()] = n + 1
            res.unlocked.append(chain[n])
        res.level = self.level()
        self.save()
        return res

    def _word(self, letters: set[str], must: str = "") -> str:
        words = self.words()
        if must and must not in letters:
            must = ""
        pool = words.real(letters, must)
        if len(pool) >= 12 and self.rng.random() < 0.6:
            return self.rng.choices([w for w, _ in pool], [p for _, p in pool])[0]
        w = ""
        for _ in range(40):
            w = words.pseudo(letters, self.rng)
            if len(w) >= 2 and (not must or must in w):
                return w
        if must and len(w) >= 1:
            i = self.rng.randrange(len(w) + 1)
            return w[:i] + must + w[i:]
        return w or self.rng.choice(sorted(letters))

    def lesson(self, length: int = 110) -> Lesson:
        letters = {u for u in self.active("letters") if len(u) == 1 and u.isalpha()}
        act = self.active()
        focus = self.focus()
        r = self.rng
        tokens: list[str] = []
        total = 0
        cap_next = False

        def word(force: str = "") -> str:
            must = force or (focus if focus in letters and r.random() < 0.65 else "")
            return self._word(letters, must)

        while total < length:
            if self.track == "letters":
                tok = word()
                extras = [u for u in act if u in PUNCT]
                has_shift = SHIFT in act
                if has_shift and (cap_next or r.random() < (0.6 if focus == SHIFT else 0.2)):
                    tok = tok[:1].upper() + tok[1:]
                cap_next = False
                if extras and r.random() < 0.3:
                    p = focus if focus in extras and r.random() < 0.6 else r.choice(extras)
                    if p == "'":
                        tok = tok + "'s" if "s" in letters else "'" + tok + "'"
                    elif p == '"':
                        tok = '"' + tok + '"'
                    elif p == "-":
                        tok = tok + "-" + word()
                    else:
                        tok += p
                        cap_next = p in ".?!"
            elif self.track == "numbers":
                if r.random() < 0.6:
                    n = r.choice((1, 2, 2, 3, 3, 4))
                    digs = [r.choice(act) for _ in range(n)]
                    if focus in act and focus not in digs and r.random() < 0.6:
                        digs[r.randrange(n)] = focus
                    tok = "".join(digs)
                else:
                    tok = word()
            else:
                if r.random() < 0.7:
                    aset = set(act)
                    sym = focus if r.random() < 0.5 else r.choice(act)
                    cands = [t for t in TEMPLATES if sym in t and
                             all(c in aset for c in t if c != "W")]
                    tpl = r.choice(cands) if cands else sym + "W"
                    tok = "".join(word() if c == "W" else c for c in tpl)
                else:
                    tok = word()
            tokens.append(tok)
            total += len(tok) + 1
        return Lesson(" ".join(tokens),
                      learned_before=frozenset(u for u in act if self.learned(u)))
