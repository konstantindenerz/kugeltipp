"""The curses interface: practice screen, keyboard drawing, stats."""
from __future__ import annotations

import curses
import locale
import math
import time

from . import bigfont, braille, effects, engine, game, keycodes
from .keyboards import FINGERS, Keyboard
from .keymap import Keymap

# an ink is a curses colour pair: number -> (256 colour, 8 colour fallback)
I_TEXT, I_DONE, I_ERR, I_ACC, I_DIM, I_FOCUS, I_BALL, I_HOLD, I_OFF = range(1, 10)
# 10..14 run from red to green, 20..29 are one colour per finger
I_CONF = 10
I_FINGER = 20
# the cursor in large text: a glyph on a grey block, the second one after an error
I_CURSOR, I_CURSOR_ERR = 30, 31
# inks with a background: number -> ((fg, bg) in 256 colours, (fg, bg) in 8)
_BLOCKS = {I_CURSOR: ((221, 239), (3, 4)), I_CURSOR_ERR: ((203, 239), (7, 1))}
_COLORS = {
    I_TEXT: (252, 7), I_DONE: (66, 2), I_ERR: (203, 1), I_ACC: (80, 6),
    I_DIM: (244, 7), I_FOCUS: (221, 3), I_BALL: (203, 1), I_HOLD: (255, 7),
    I_OFF: (239, 4),
    10: (203, 1), 11: (209, 1), 12: (221, 3), 13: (150, 2), 14: (114, 2),
    20: (205, 5), 21: (215, 3), 22: (227, 3), 23: (120, 2), 24: (252, 7),
    25: (252, 7), 26: (87, 6), 27: (75, 4), 28: (141, 5), 29: (213, 5),
}
LANG_NAMES = {"de": "German", "en": "English"}
BARS = " ▁▂▃▄▅▆▇█"
TEXT_TOP = 4
# the result screen ignores input this long, people are still typing when it appears
RESULT_GUARD = 0.4
LEVEL_SECS = 6.0
NEXT_KEYS = (" ", "\n", "\r", "\t", curses.KEY_ENTER)
# the score in the corner: (columns, rows) of the compact and the large panel.
# Four digits are 12 columns in the large font, 24 at double size.
HUD_W = 12
CORNER = {"M": (HUD_W, 8), "L": (24, 15)}
# a digit rolls to its next value this long
ROLL_SECS = 0.12
# popups stay this long, the last second dimmed
FEED_SECS = 3.0
# a word verdict stays above its word this long
WORD_SECS = 1.2
# colour per multiplier
TIER_INK = {1: I_TEXT, 2: I_CONF + 4, 3: I_ACC, 4: I_FOCUS}
JUDGE_INK = {"PERFECT": I_FOCUS, "GREAT": I_ACC, "GOOD": I_CONF + 4, "OK": I_DIM}


class Theme:
    def __init__(self):
        self.ok = False
        try:
            curses.start_color()
            curses.use_default_colors()
            wide = curses.COLORS >= 256
            for ink, (c256, c8) in _COLORS.items():
                curses.init_pair(ink, c256 if wide else c8, -1)
            for ink, (c256, c8) in _BLOCKS.items():
                curses.init_pair(ink, *(c256 if wide else c8))
            self.ok = True
        except curses.error:
            pass

    def attr(self, ink: int = 0, bold: bool = False, reverse: bool = False) -> int:
        a = curses.color_pair(ink) if (self.ok and ink) else 0
        if bold:
            a |= curses.A_BOLD
        if reverse:
            a |= curses.A_REVERSE
        return a


def show(u: str) -> str:
    """A unit or typed character as it is shown in a sentence."""
    return u.replace(" ", "␣")


def why(u: str, reason: str, v: float) -> str:
    """One entry of Engine.blockers() in words."""
    if reason == "hits":
        return f"{show(u)} {int(v)} more hits"
    if reason == "slow":
        return f"{show(u)} too slow ({v * 100:.0f}%)"
    if reason == "errors":
        return f"{show(u)} too many errors"
    return f"{show(u)} once more"


def conf_ink(c: float) -> int:
    return I_CONF + max(0, min(4, int(c * 5)))


def put(win, y: int, x: int, s: str, attr: int = 0) -> None:
    h, w = win.getmaxyx()
    if y < 0 or y >= h or x >= w:
        return
    if x < 0:
        s, x = s[-x:], 0
    s = s[:w - x]
    if not s:
        return
    try:
        win.addstr(y, x, s, attr)
    except curses.error:
        # curses raises when writing the bottom right cell
        pass


def put_big(win, y: int, x: int, ch: str, attr: int = 0, underline: bool = False) -> None:
    glyph = bigfont.cells(ch, underline) or (
        "   ", f" {ch} ", "   ", "▄▄▄" if underline else "   ")
    for k, part in enumerate(glyph):
        put(win, y + k, x, part, attr)


def blit(win, cv: braille.Canvas, top: int, left: int, theme: Theme,
         skip_blank: bool = False) -> None:
    """Copy a canvas to the screen. skip_blank leaves what is under empty cells."""
    for cy in range(cv.rows):
        if skip_blank and not any(cv.bits[cy]):
            continue
        run, run_attr, start = [], None, 0
        for cx in range(cv.cols):
            ch, ink, bold, rev = cv.cell(cx, cy)
            a = theme.attr(ink, bold, rev)
            if skip_blank and ch == " ":
                a = -1
            if a != run_attr:
                if run and run_attr != -1 and (
                        "".join(run).strip() or run_attr & curses.A_REVERSE):
                    put(win, top + cy, left + start, "".join(run), run_attr)
                run, run_attr, start = [], a, cx
            run.append(ch)
        if run and run_attr != -1 and ("".join(run).strip() or run_attr & curses.A_REVERSE):
            put(win, top + cy, left + start, "".join(run), run_attr)


class Geom:
    """Size of the keyboard drawing in braille dots, with u dots per key unit."""

    def __init__(self, kb: Keyboard, u: int):
        self.kb, self.u = kb, u
        self.d = u - 4
        self.e = max(3, u // 4)
        # split boards get their halves sheared towards the middle, row by row
        self.sh = 2 * max(1, u // 12) if kb.split else 0
        self.w = math.ceil(kb.width * u) + 2
        self.h = round((kb.height - 1) * u) + self.d + self.e + 3
        self.cols = (self.w + 1) // 2
        self.rows = (self.h + 3) // 4

    @staticmethod
    def fit(kb: Keyboard, cols: int, rows: int) -> "Geom | None":
        for u in (28, 24, 20, 16, 12, 10, 8):
            g = Geom(kb, u)
            if g.cols <= cols and g.rows <= rows:
                return g
        return None

    def key(self, i: int) -> tuple[int, int, int, int]:
        """x, y, width and slant of key i."""
        p = self.kb.keys[i]
        sign = 1 if p.hand == "L" else -1
        x = round(p.x * self.u) + 1 + sign * (self.kb.nrows - 1 - int(p.y)) * self.sh
        return x, 1 + round(p.y * self.u), round(p.w * self.u) - 2, sign * (self.sh // 2)

    def centre(self) -> tuple[float, float]:
        """Middle of the trackball, or of the board if it has none."""
        if self.kb.trackball:
            return self.kb.trackball[0] * self.u, 1 + self.kb.trackball[1] * self.u
        return self.w / 2.0, self.h / 2.0


class KeyboardView:
    """Draws the keyboard. Keeps the canvas and only repaints keys that changed."""

    def __init__(self, kb: Keyboard):
        self.kb = kb
        self.order = sorted(range(len(kb.keys)), key=lambda i: kb.keys[i].y)
        self.g: Geom | None = None
        self.cv: braille.Canvas | None = None
        self.sig: list = []

    def render(self, g: Geom, labels: list[str], style, ball) -> braille.Canvas:
        """style(i) returns a dict with ink, fill, text_ink, bold, reverse, pressed."""
        if self.g is None or self.g.u != g.u:
            self.g, self.cv = g, braille.Canvas(g.cols, g.rows)
            self.sig = [None] * len(self.kb.keys)
        cv = self.cv
        for i in self.order:
            st = style(i)
            sig = (labels[i], tuple(sorted(st.items())))
            if sig == self.sig[i]:
                continue
            self.sig[i] = sig
            x, y, w, slant = g.key(i)
            lo = x + min(0, slant)
            for yy in range(y, y + g.d + g.e):
                cv.span(yy, lo, lo + w + abs(slant), shade=None)
            dz = 2 if st.get("pressed") else 0
            braille.keycap(cv, x, y + dz, w, g.d, g.e - dz, slant,
                           ink=st.get("ink", I_OFF), fill=st.get("fill"),
                           text=labels[i], text_ink=st.get("text_ink", 0),
                           bold=st.get("bold", False), reverse=st.get("reverse", False),
                           short=keycodes.SHORT.get(labels[i], ""))
        if not self.kb.trackball:
            return cv
        out = braille.Canvas(g.cols, g.rows)
        out.bits = [row[:] for row in cv.bits]
        out.ink = [row[:] for row in cv.ink]
        out.chars = dict(cv.chars)
        bx, by = g.centre()
        braille.sphere(out, bx, by, self.kb.trackball[2] * g.u, ball[0], ball[1], I_BALL)
        return out


def wrap(text: str, width: int) -> list[tuple[int, str]]:
    """Wrap at spaces into [(start index, line)]. The spaces stay in the lines."""
    out, start, n = [], 0, len(text)
    while start < n:
        end = min(n, start + width)
        if end < n:
            cut = text.rfind(" ", start, end)
            if cut > start:
                end = cut + 1
        out.append((start, text[start:end]))
        start = end
    return out


class App:
    def __init__(self, stdscr, eng: engine.Engine, keymap: Keymap):
        self.scr = stdscr
        self.eng = eng
        self.km = keymap
        self.kb = keymap.kb
        self.theme = Theme()
        self.lesson = None
        self.last = None
        self.msg, self.msg_until = "", 0.0
        self.last_key = 0.0
        self.ball = [0.6, 0.3]
        self.spin = [0.0, 0.0]
        self.pressed: dict[int, float] = {}
        self.err_until = 0.0
        self.menu = False
        self.menu_since = 0.0
        # set when the menu asks for another keyboard, returned by run()
        self.leave = None
        self.kbd = KeyboardView(self.kb)
        self.kbd_stats = KeyboardView(self.kb)
        # (top, left, Geom) of the keyboard drawing on screen
        self.kbd_at = None
        cx, cy = self.kb.width / 2, self.kb.height / 2
        dist = [math.hypot(k.x + k.w / 2 - cx, (k.y + 0.5 - cy) * 1.3) for k in self.kb.keys]
        self.key_dist = [d / max(dist) for d in dist]
        self.result: engine.Result | None = None
        self.result_at = 0.0
        self.fx = effects.Particles()
        self.score = game.Score()
        # the score as shown, rolling up towards score.points
        self.shown = 0.0
        self.shake_until = 0.0
        # (rank, new high score) once a lesson is done
        self.final: tuple[str, bool] | None = None
        # (top, left) of the score panel, None when it is drawn in one line
        self.hud_at = None
        # "L", "M" or None (one line), decided with the keyboard size
        self.corner = None
        # per number, per position from the right: (char, previous char, since)
        self.rolls: dict[str, dict[int, tuple[str, str, float]]] = {}
        # first row of the text; zen centres it
        self.top = TEXT_TOP
        self.new_lesson()

    @property
    def scoring(self) -> bool:
        """The arcade score runs; zen mode leaves it out."""
        return self.eng.game and not self.eng.zen

    def text_width(self) -> int:
        return max(20, min(self.scr.getmaxyx()[1] - 8, 76))

    def new_lesson(self) -> None:
        self.result = None
        self.lesson = self.eng.lesson(max(40, min(150, self.text_width() * 3 - 30)))
        self.reset_score()

    def reset_score(self) -> None:
        self.score, self.shown, self.final = game.Score(), 0.0, None

    def say(self, msg: str, secs: float = 5.0) -> None:
        self.msg, self.msg_until = msg, time.monotonic() + secs

    def active_units(self) -> set[str]:
        s = {" "}
        for t in engine.TRACKS:
            s.update(self.eng.active(t))
        return s

    def _frame(self, w: int, h: int) -> tuple[int, int, int, int]:
        """(cell width, cell height, characters per line, lines) of the text area."""
        big_n = (min(w - 4, 120) // bigfont.CELL_W) if self.eng.big_text else 0
        if self.eng.zen:
            if big_n >= 12:
                return (bigfont.CELL_W, bigfont.CELL_H, big_n,
                        max(1, min(3, (h - 3) // bigfont.CELL_H)))
            return 1, 1, self.text_width(), 3
        if big_n >= 12:
            if Geom.fit(self.kb, w, h - 14):
                nlines = 2
            elif Geom.fit(self.kb, w, h - 10):
                nlines = 1
            else:
                nlines = 2 if h >= 14 else 1
            return bigfont.CELL_W, bigfont.CELL_H, big_n, nlines
        return 1, 1, self.text_width(), 3

    def draw(self) -> None:
        scr, th = self.scr, self.theme
        h, w = scr.getmaxyx()
        scr.erase()
        if h < 10 or w < 50:
            put(scr, 0, 0, "Terminal too small (50x10 at least)", th.attr(I_ERR))
            scr.refresh()
            return
        now = time.monotonic()
        if self.eng.zen:
            self._draw_zen(w, h, now)
            scr.refresh()
            return
        self.top = TEXT_TOP
        self._draw_header(w, now)
        cw, chh, per, nlines = self._frame(w, h)
        hint_y = TEXT_TOP + nlines * chh
        if self.result:
            self._draw_result(w, now, chh, nlines, hint_y)
        else:
            self._draw_text(w, now, cw, chh, per, nlines, hint_y)
        self._draw_keyboard(w, h, hint_y + 1, now)
        self.hud_at = None
        if self.scoring:
            self._draw_score(w, h, hint_y, now)
        self._draw_footer(w, h)
        if self.fx.alive:
            cv = braille.Canvas(w, h)
            self.fx.draw(cv)
            blit(scr, cv, 0, 0, th, skip_blank=True)
        scr.refresh()

    def _draw_zen(self, w: int, h: int, now: float) -> None:
        """Zen mode: the text in the middle of the screen and nothing else."""
        scr, th = self.scr, self.theme
        cw, chh, per, nlines = self._frame(w, h)
        self.top = max(1, (h - nlines * chh) // 2)
        self.kbd_at = self.hud_at = self.corner = None
        hint_y = self.top + nlines * chh
        if self.result:
            # one quiet line where the text was
            res = self.result
            line = f"{res.wpm:.0f} WPM · {res.acc * 100:.0f}%"
            if res.unlocked:
                line += " · new: " + " ".join(show(u) for u in res.unlocked)
            put(scr, self.top + nlines * chh // 2, max(0, (w - len(line)) // 2), line,
                th.attr(I_DIM))
        else:
            self._draw_text(w, now, cw, chh, per, nlines, hint_y)
        if self.msg and now < self.msg_until:
            put(scr, self.top - 1, max(0, (w - len(self.msg)) // 2), self.msg, th.attr(I_DIM))
        if self.menu:
            self._draw_footer(w, h)

    def _draw_header(self, w: int, now: float) -> None:
        scr, th, e, les = self.scr, self.theme, self.eng, self.lesson
        act, chain, focus = e.active(), e.chain(), e.focus()
        left = (f" kugeltipp │ {LANG_NAMES[e.lang]} │ {engine.TRACK_NAMES[e.track]} "
                f"Lv {e.level()} · {len(act)}/{len(chain)} │ target {e.target_wpm}")
        put(scr, 0, 0, left, th.attr(I_ACC, bold=True))
        if les.t_start and not self.result:
            wpm, acc, tag = les.wpm(now), les.accuracy(), ""
        elif self.last:
            wpm, acc, tag = self.last[0], self.last[1], "last "
        else:
            wpm, acc, tag = 0.0, 1.0, ""
        hist = [x["wpm"] for x in e.history[-16:]]
        spark = ""
        if len(hist) > 1:
            lo, hi = min(hist), max(hist)
            spark = "".join(BARS[1 + int((v - lo) / max(1e-9, hi - lo) * 7)] for v in hist) + " "
        core = f"{tag}{wpm:4.0f} WPM {acc * 100:4.0f}% "
        secs = e.today()[0]
        day = f"today {int(secs // 60)}/{e.goal_min} min · streak {e.streak()} │ "
        room = w - len(left) - 1
        if len(day) + len(spark) + len(core) > room:
            day = ""
        if len(spark) + len(core) > room:
            spark = ""
        x = max(len(left) + 1, w - len(day) - len(spark) - len(core))
        put(scr, 0, x, day, th.attr(I_DONE if secs >= e.goal_min * 60 else I_DIM))
        put(scr, 0, x + len(day), spark + core,
            th.attr(conf_ink(min(1.0, wpm / e.target_wpm)) if wpm else I_DIM, bold=True))

        gap = 2 if len(chain) * 2 <= w - 2 else 1
        x0 = max(1, (w - len(chain) * gap) // 2)
        for i, u in enumerate(chain):
            if i < len(act):
                c = e.confidence(u)
                a = th.attr(conf_ink(c), bold=True, reverse=(u == focus))
                put(scr, 1, x0 + i * gap, u, a)
                put(scr, 2, x0 + i * gap, "✓" if e.learned(u) and c >= 1.0
                    else BARS[1 + int(min(0.999, c) * 8)], th.attr(conf_ink(c)))
            else:
                put(scr, 1, x0 + i * gap, u, th.attr(I_OFF))

        if self.msg and now < self.msg_until:
            put(scr, 3, max(0, (w - len(self.msg)) // 2), self.msg, th.attr(I_FOCUS, bold=True))

    def _draw_text(self, w: int, now: float, cw: int, chh: int, per: int,
                   nlines: int, hint_y: int) -> None:
        scr, th, les = self.scr, self.theme, self.lesson
        zen = self.eng.zen
        focus = self.eng.focus()
        lines = wrap(les.text, per)
        cur = 0
        for i, (start, line) in enumerate(lines):
            if start <= les.pos:
                cur = i
        first = max(0, min(cur - (nlines - 1) // 2, len(lines) - nlines))
        tx = max(0, (w - per * cw) // 2)
        for row, (start, line) in enumerate(lines[first:first + nlines]):
            for j, ch in enumerate(line):
                idx = start + j
                if idx < les.pos:
                    bad = idx in les.errors
                    a = th.attr(I_ERR if bad else I_DONE)
                    ch = "␣" if (bad and ch == " ") else ch
                elif idx == les.pos:
                    flash = now < self.err_until
                    wrong = flash or idx in les.errors
                    # big glyphs stand on a grey block. Not reverse video: reversed,
                    # strokes at the cell border vanish and h reads like n. And not
                    # an underline: it closes the open foot and h reads like b.
                    block = chh > 1 and th.ok
                    a = th.attr((I_CURSOR_ERR if wrong else I_CURSOR) if block
                                else (I_ERR if wrong else I_FOCUS),
                                bold=True, reverse=(chh == 1))
                else:
                    hot = engine.unit_of(ch) == focus and not zen
                    a = th.attr(I_HOLD if (hot and chh > 1) else I_TEXT, bold=hot)
                y, x = self.top + row * chh, tx + j * cw
                if chh == 1:
                    put(scr, y, x, ch, a)
                    continue
                put_big(scr, y, x, ch, a, underline=(idx == les.pos and not th.ok))
        if self.scoring and not (self.msg and now < self.msg_until):
            self._draw_word_popups(lines[first:first + nlines], tx, cw, now)

        ch = les.expected
        reach = self.km.reach.get(ch)
        if reach and zen:
            return
        if reach:
            parts = []
            if reach.holds:
                parts.append(f"hold {self.km.layer_name(reach.layer)}")
            if reach.combo:
                parts.append("combo")
            if reach.shift >= 0:
                parts.append("⇧")
            parts.append(FINGERS[self.kb.keys[reach.pos].finger])
            shown = "space" if ch == " " else ch
            hint = f"{shown}  ·  " + " + ".join(parts)
            put(scr, hint_y, max(0, (w - len(hint)) // 2), hint,
                th.attr(I_FINGER + self.kb.keys[reach.pos].finger))
        elif ch:
            hint = f"{ch} is not on your keymap, press Tab for a new text"
            put(scr, hint_y, max(0, (w - len(hint)) // 2), hint, th.attr(I_ERR))

    def result_lines(self) -> list[tuple[str, int]]:
        """Lines of the result screen as (text, ink)."""
        e, res = self.eng, self.result
        out = []
        gold = []
        if res.unlocked:
            gold.append(f"Level {res.level - 1} done, new: " + " ".join(res.unlocked))
        if res.record:
            gold.append("New best!")
        if res.mastered:
            gold.append("Mastered: " + " ".join(res.mastered))
        if res.goal_reached:
            gold.append("Daily goal reached!")
        if gold:
            out.append(("  ·  ".join(gold), I_FOCUS))
        stat = f"{res.acc * 100:.0f}% accuracy  ·  {res.secs:.0f} s"
        if res.avg10:
            stat += f"  ·  {res.wpm - res.avg10:+.1f} WPM vs average"
        out.append((stat, I_TEXT))
        if res.missed:
            def miss(u: str, n: int) -> str:
                s = f"{show(u)}×{n}"
                typed = res.confused.get(u)
                return s + f" (typed {show(typed)})" if typed else s
            out.append(("Missed: " + "  ".join(miss(u, n) for u, n in res.missed), I_ERR))
        else:
            out.append(("No mistakes!", I_CONF + 4))
        blockers = e.blockers()
        if blockers:
            nxt = "Still open" if e.complete() else f"Level {e.level() + 1} needs"
            out.append((f"{nxt}: " + " · ".join(why(*b) for b in blockers[:4]), I_DIM))
        elif e.complete():
            out.append(("Every key of this mode is learned.", I_CONF + 4))
        return out

    def _draw_result(self, w: int, now: float, chh: int, nlines: int, hint_y: int) -> None:
        scr, th, e, res = self.scr, self.theme, self.eng, self.result
        t = now - self.result_at
        wpm = effects.countup(res.wpm, t)
        head = f"LEVEL {res.level}" if res.unlocked else f"{wpm:.0f} WPM"
        lines = self.result_lines()
        if res.unlocked:
            lines.insert(1, (f"{res.wpm:.0f} WPM  ·  " + lines.pop(1)[0], I_TEXT))
        if res.unlocked or res.record:
            ink = I_FOCUS
        else:
            ink = conf_ink(min(1.0, res.wpm / e.target_wpm))

        def head_attr(j: int) -> int:
            if res.unlocked and t < LEVEL_SECS:
                return th.attr(I_FINGER + (j + int(t * 10)) % 10, bold=True)
            return th.attr(ink, bold=True)

        if chh == 1:
            lines = lines[:2]
            x = max(0, (w - len(head)) // 2)
            for j, ch in enumerate(head):
                put(scr, self.top, x + j, ch, head_attr(j))
            for k, (s, i) in enumerate(lines):
                put(scr, self.top + 1 + k, max(0, (w - len(s)) // 2), s, th.attr(i))
        else:
            hw = len(head) * bigfont.CELL_W
            if nlines >= 2:
                hx, lx, ly = max(0, (w - hw) // 2), None, self.top + chh
            else:
                # no room below, put the lines next to the number
                lw = max(len(s) for s, _ in lines)
                hx = max(1, (w - hw - 3 - lw) // 2)
                lx, ly = hx + hw + 3, self.top
            for j, ch in enumerate(head):
                put_big(scr, self.top, hx + j * bigfont.CELL_W, ch, head_attr(j))
            for k, (s, i) in enumerate(lines[:chh]):
                put(scr, ly + k, max(0, (w - len(s)) // 2) if lx is None else lx, s,
                    th.attr(i, bold=(i == I_FOCUS)))
        if t >= RESULT_GUARD:
            hint = "space: continue"
            put(scr, hint_y, max(0, (w - len(hint)) // 2), hint, th.attr(I_DIM))

    def _draw_keyboard(self, w: int, h: int, kbd_top: int, now: float) -> None:
        scr, th, res = self.scr, self.theme, self.result
        self.kbd_at = None
        avail = h - kbd_top - 1
        g = Geom.fit(self.kb, w, avail)
        self.corner = self.corner_size(w, h, kbd_top, g) if self.scoring else None
        if not g:
            return
        if self.scoring:
            # The keyboard stays centred. It gives up sizes, down to the middle
            # one, so that the compact score fits next to it, and one size more
            # for the large score, as long as it stays big itself.
            sizes = [g] + [Geom(self.kb, u) for u in (24, 20, 16) if u < g.u]
            fits = [(c, self.corner_size(w, h, kbd_top, c)) for c in sizes]
            compact = next((c for c, s in fits if s), None)
            large = next((c for c, s in fits if s == "L" and c.u >= 20), None)
            if large and compact and large.u >= compact.u - 4:
                g = large
            elif compact:
                g = compact
            self.corner = self.corner_size(w, h, kbd_top, g)
        if res:
            new = res.unlocked[0] if res.unlocked else ""
            reach = self.km.reach.get(new) if len(new) == 1 else None
        else:
            reach = self.km.reach.get(self.lesson.expected)
        layer = reach.layer if reach else 0
        labels = self.km.labels(layer)
        if reach and reach.shift >= 0:
            labels = [l.upper() if len(l) == 1 and l.isalpha() else l for l in labels]
        units = self.active_units()
        holds = (set(reach.holds) | set(reach.combo)
                 | ({reach.shift} if reach.shift >= 0 else set())) if reach else set()
        t = now - self.result_at if res else 0.0
        waves = (3 if res.unlocked else 1) if res else 0
        mastered = set(res.mastered) if res else set()

        def unit(i: int) -> str:
            lab = " " if labels[i] == "␣" else labels[i]
            return engine.unit_of(lab.lower() if layer == 0 else lab) if len(lab) == 1 else ""

        def style(i: int) -> dict:
            fing = I_FINGER + self.kb.keys[i].finger
            pressed = self.pressed.get(i, 0.0) > now
            if res:
                if reach and i == reach.pos:
                    on = t >= LEVEL_SECS or int(t * 4) % 2 == 0
                    return {"ink": I_FOCUS, "fill": 1.0 if on else 0.5, "bold": True,
                            "reverse": on}
                glow = effects.wave(self.key_dist[i], t % effects.WAVE_SECS) \
                    if t < waves * effects.WAVE_SECS else 0.0
                u = unit(i)
                if u and u in mastered:
                    st = {"ink": I_CONF + 4, "fill": max(0.5, glow), "bold": True}
                elif u and u in units:
                    st = {"ink": fing}
                else:
                    st = {"ink": I_OFF, "text_ink": I_DIM if labels[i] else 0}
                if glow and "fill" not in st:
                    st["fill"] = glow
                return st
            if reach and i == reach.pos:
                return {"ink": fing, "fill": 1.0, "bold": True, "reverse": True,
                        "pressed": pressed}
            if i in holds:
                return {"ink": I_HOLD, "fill": 0.5, "bold": True, "pressed": pressed}
            if unit(i) and unit(i) in units:
                return {"ink": fing, "pressed": pressed}
            return {"ink": I_OFF, "text_ink": I_DIM if labels[i] else 0, "pressed": pressed}

        cv = self.kbd.render(g, labels, style, self.ball)
        top = kbd_top + max(0, (avail - g.rows) // 2)
        left = max(0, (w - g.cols) // 2)
        self.kbd_at = (top, left, g)
        blit(scr, cv, top, left, th)

    def _draw_word_popups(self, shown: list[tuple[int, str]], tx: int, cw: int,
                          now: float) -> None:
        """The verdict of a finished word, in the free line right above it."""
        if not shown:
            return
        start, line = shown[0]
        words = [ev for ev in self.score.events if ev.kind == "word"]
        # only the newest one, short words would put them side by side
        for ev in words[-1:]:
            if now - ev.t >= WORD_SECS or not start <= ev.at < start + len(line):
                continue
            ink = JUDGE_INK.get(ev.text.split()[-1], I_TEXT)
            if now - ev.t > WORD_SECS - 0.4:
                ink = I_DIM
            put(self.scr, self.top - 1, tx + (ev.at - start) * cw, ev.text,
                self.theme.attr(ink, bold=True))

    @staticmethod
    def corner_size(w: int, h: int, kbd_top: int, g: Geom | None) -> str | None:
        """The largest score panel that fits right of a centred keyboard of size g."""
        right = (w - g.cols) // 2 + g.cols if g else 0
        for size in ("L", "M"):
            cw, ch = CORNER[size]
            if w - cw - 2 >= right + 1 and h - 1 - ch >= kbd_top:
                return size
        return None

    def number(self, key: str, y: int, x_right: int, text: str, scale: int,
               ink, now: float) -> None:
        """text in the large font, right-aligned to x_right; changed digits roll.

        ink(row) gives the attribute per character row.
        """
        st = self.rolls.setdefault(key, {})
        n, cw = len(text), bigfont.CELL_W * scale
        for k in [k for k in st if k >= n]:
            del st[k]
        for i, ch in enumerate(text):
            pos = n - 1 - i
            cur = st.get(pos)
            if cur is None or cur[0] != ch:
                st[pos] = (ch, cur[0] if cur else ch, now if cur else -9.0)
            ch, old, since = st[pos]
            p = (now - since) / ROLL_SECS
            px = bigfont.pixels(ch) if p >= 1 else bigfont.roll(
                bigfont.pixels(old), bigfont.pixels(ch), p)
            for r, row in enumerate(bigfont.quads(px, scale)):
                put(self.scr, y + r, x_right - (n - i) * cw, row, ink(r))

    def rolling(self, now: float) -> bool:
        return any(now - since < ROLL_SECS for st in self.rolls.values()
                   for _, _, since in st.values())

    def _draw_score(self, w: int, h: int, hint_y: int, now: float) -> None:
        """The score in the bottom right corner next to the keyboard, large or
        compact depending on the room, or one line under the text."""
        scr, th, sc = self.scr, self.theme, self.score
        shown = int(self.shown)
        tier = sc.mult
        tink = TIER_INK[tier]
        if self.corner is None:
            line = f"{shown} pts  ×{tier}  {sc.combo} combo"
            live = [ev for ev in sc.events if ev.kind != "word" and now - ev.t < FEED_SECS]
            # keep clear of the hint in the middle of the same line
            room = w - (w // 2 + 12) - 1
            if live and len(live[-1].text) + 3 + len(line) <= room:
                line = f"{live[-1].text}   " + line
            if len(line) <= room:
                put(scr, hint_y, w - len(line) - 1, line, th.attr(tink, bold=True))
            return
        large = self.corner == "L"
        cw, chh = CORNER[self.corner]
        x, top = w - cw - 2, h - 1 - chh
        if now < self.shake_until:
            x += 1 if int(now * 40) % 2 else -1
        right = x + cw
        scale = 2 if large and len(str(shown)) * 6 <= cw else 1
        self.hud_at = (top + 2, x)
        # the newest combo, break or full combo message
        live = [ev for ev in sc.events if ev.kind != "word" and now - ev.t < FEED_SECS]
        if live and not self.result:
            ev = live[-1]
            age = now - ev.t
            ink = {"combo": TIER_INK.get(ev.tier, I_FOCUS), "break": I_ERR}.get(
                ev.kind, I_FINGER + int(now * 12) % 10)
            if age > FEED_SECS - 1.0:
                ink = I_DIM
            put(scr, top, right - len(ev.text[:cw]), ev.text[:cw],
                th.attr(ink, bold=True, reverse=age < 0.15))
        flash = sc.gained and now - self.last_key < 0.35
        label = "SCORE"
        put(scr, top + 1, x, label, th.attr(I_DIM, bold=True))
        if flash:
            gain = f"+{sc.gained}"
            put(scr, top + 1, right - len(gain), gain, th.attr(tink, bold=True))

        def digit_ink(r: int) -> int:
            if now - self.last_key < 0.12 and sc.gained:
                return th.attr(I_FOCUS, bold=True)
            if tier >= 4 and not self.result:
                # a rainbow running down the digits
                return th.attr(I_FINGER + (r + int(now * 10)) % 10, bold=True)
            return th.attr(TIER_INK[tier] if tier > 1 and not self.result else I_TEXT,
                           bold=True)

        digits = str(shown)
        nh = 4 * scale
        if len(digits) * bigfont.CELL_W * scale <= cw:
            self.number("score", top + 2, right, digits, scale, digit_ink, now)
        else:
            put(scr, top + 2 + nh // 2, right - len(digits), digits, th.attr(I_TEXT, bold=True))
        y = top + 2 + nh
        if self.result and self.final:
            rk, new_high = self.final
            rink = th.attr(I_FOCUS if rk == "S" else I_ACC, bold=True)
            put(scr, top, x, f"RANK {rk}", rink)
            tx = x
            if large:
                # the rank in the large font, the numbers beside it
                put_big(scr, y, x, rk, rink)
                tx = x + bigfont.CELL_W + 2
            if new_high:
                t = now - self.result_at
                on = t >= LEVEL_SECS or int(t * 4) % 2 == 0
                put(scr, y, tx, "HIGH SCORE!", th.attr(I_FOCUS, bold=True, reverse=on))
            else:
                put(scr, y, tx, f"HI {self.eng.high_score() or '-'}", th.attr(I_DIM))
            put(scr, y + 1, tx, f"max combo {sc.max_combo}", th.attr(I_DIM))
            return
        if large:
            # multiplier and combo in the large font, the bar under them
            mul = f"x{tier}"
            for j, ch in enumerate(mul):
                put_big(scr, y, x + j * bigfont.CELL_W, ch, th.attr(tink, bold=True))
            self.number("combo", y, right, str(sc.combo), 1,
                        lambda r: th.attr(tink if sc.combo else I_DIM, bold=True), now)
            y += 4
            bx, bw = x, cw
        else:
            head = f"×{tier} {sc.combo}"
            put(scr, y, x, f"×{tier}", th.attr(tink, bold=True, reverse=tier > 1))
            put(scr, y, x + 3, str(sc.combo), th.attr(tink if sc.combo else I_DIM, bold=True))
            bx = x + len(head) + 1
            bw = right - bx
        nt = sc.next_tier()
        if nt is None:
            for j in range(bw):
                put(scr, y, bx + j, "━", th.attr(I_FINGER + (j + int(now * 12)) % 10, bold=True))
        elif bw > 0:
            fill = round(nt[0] / nt[1] * bw)
            put(scr, y, bx, "━" * fill, th.attr(TIER_INK[min(4, tier + 1)], bold=True))
            put(scr, y, bx + fill, "─" * (bw - fill), th.attr(I_OFF))

    def _draw_footer(self, w: int, h: int) -> None:
        scr, th = self.scr, self.theme
        if self.menu:
            foot = (" MENU  M mode  L lang  G size  K keyboard  P score  Z zen  S stats"
                    "  +/- target  Q quit  Esc back ")
            put(scr, h - 1, 0, foot, th.attr(I_FOCUS, bold=True, reverse=True))
        else:
            foot = " Esc: menu" if self.result else " Tab: new text   Esc: menu"
            put(scr, h - 1, 0, foot, th.attr(I_DIM))
        src = f"{self.kb.title} · {self.km.source} "
        if len(foot) + len(src) + 2 < w:
            put(scr, h - 1, w - len(src) - 1, src,
                th.attr(I_DONE if self.km.source in ("usb", "studio") else I_DIM))

    def key_dot(self, i: int) -> tuple[float, float] | None:
        """Centre of key i in screen dots, None while the keyboard is not drawn."""
        if not self.kbd_at:
            return None
        top, left, g = self.kbd_at
        x, y, kw, _ = g.key(i)
        return left * 2 + x + kw / 2.0, top * 4 + y + g.d / 2.0

    def celebrate(self, res: engine.Result) -> None:
        h, w = self.scr.getmaxyx()
        W, H = w * 2, h * 4
        fx, r = self.fx, self.fx.rng
        fingers = tuple(range(I_FINGER, I_FINGER + 10))
        if self.kbd_at:
            top, left, g = self.kbd_at
            bx, by = g.centre()
            ball = (left * 2 + bx, top * 4 + by)
        else:
            ball = (W / 2.0, H * 0.7)
        fx.burst(ball[0], ball[1], 28, 36.0, (I_BALL, I_FOCUS), 0.9)
        self.spin[0] += 8.0
        for u in res.mastered:
            reach = self.km.reach.get(u) if len(u) == 1 else None
            at = self.key_dot(reach.pos) if reach else None
            if at:
                fx.burst(at[0], at[1], 22, 30.0, (I_CONF + 4, I_CONF + 3), 1.0)
        if res.record:
            fx.burst(W / 2.0, self.top * 4 + 8.0, 44, 50.0, (I_FOCUS, I_HOLD), 1.2)
        if res.unlocked:
            for k in range(5):
                fx.rocket(r.uniform(0.12, 0.88) * W, H - 4.0, r.uniform(0.15, 0.5) * H,
                          0.28 * k, (fingers[r.randrange(10)], I_FOCUS, I_HOLD))
            fx.confetti(W, 60, fingers)
            self.spin[0] += 22.0
            self.spin[1] += 9.0

    def stats_screen(self) -> None:
        scr, th, e = self.scr, self.theme, self.eng
        while True:
            h, w = scr.getmaxyx()
            scr.erase()
            hist = [x for x in e.history if x.get("lang") == e.lang and x.get("track") == e.track]
            wpms = [x["wpm"] for x in hist]
            put(scr, 0, 0, f" Stats │ {LANG_NAMES[e.lang]} │ {engine.TRACK_NAMES[e.track]}"
                f" │ target {e.target_wpm} WPM", th.attr(I_ACC, bold=True))
            gh = max(3, min(8, h - 20)) if h >= 22 else max(3, h - 6)
            gw = max(10, w - 12)
            if wpms:
                lo = min(min(wpms), e.target_wpm) - 2
                hi = max(max(wpms), e.target_wpm) + 2
                cv = braille.Canvas(gw, gh)
                ty = gh * 4 - 1 - round((e.target_wpm - lo) / (hi - lo) * (gh * 4 - 1))
                braille.hline(cv, 0, cv.w - 1, ty, I_DIM)
                braille.graph(cv, wpms, 0, 0, cv.w, cv.h, lo, hi, I_ACC)
                blit(scr, cv, 1, 8, th)
                put(scr, 1, 1, f"{hi:5.0f}", th.attr(I_DIM))
                put(scr, gh, 1, f"{lo:5.0f}", th.attr(I_DIM))
                last = wpms[-10:]
                accs = [x["acc"] for x in hist[-10:]]
                summ = (f" lessons {len(wpms)}   last 10: {sum(last) / len(last):.1f} WPM"
                        f"   best {max(wpms):.1f}   accuracy {sum(accs) / len(accs) * 100:.1f}%")
            else:
                summ = " No lesson finished in this mode yet."
            put(scr, gh + 1, 0, summ, th.attr(I_TEXT))
            slow = sorted((u for u in self.active_units() if u in e.stats and u != " "),
                          key=e.confidence)[:8]
            line = " Weakest: " + "   ".join(
                f"{u} {e.stats[u].ms:.0f}ms {e.stats[u].err * 100:.0f}%" for u in slow)
            put(scr, gh + 2, 0, line, th.attr(I_FOCUS))
            days = e.day_series(14)
            top_secs = max(max(days), e.goal_min * 60.0)
            bars = "".join(BARS[min(8, math.ceil(v / top_secs * 8))] for v in days)
            put(scr, gh + 3, 0, f" 14 days {bars}  today {e.today()[0] / 60:.0f}/{e.goal_min} min"
                f"  streak {e.streak()}  level {e.level()}", th.attr(I_ACC))
            put(scr, gh + 4, 0, " Fingers:", th.attr(I_DIM))
            per_finger: dict[int, list[float]] = {}
            for u, st in e.stats.items():
                r = self.km.reach.get(u) if len(u) == 1 and u != " " else None
                if r and st.hits:
                    per_finger.setdefault(self.kb.keys[r.pos].finger, []).append(e.confidence(u))
            for f in range(10):
                cs = per_finger.get(f)
                c = sum(cs) / len(cs) if cs else 0.0
                bar = "··    "
                if cs:
                    bar = BARS[1 + int(min(0.999, c) * 8)] * 2 + f"{c * 100:3.0f}%"
                put(scr, gh + 4, 10 + f * 7 + (3 if f >= 5 else 0), bar,
                    th.attr(I_FINGER + f, bold=True))
            g = Geom.fit(self.kb, w, h - gh - 6)
            if g:
                labels = self.km.labels(0)

                def style(i: int) -> dict:
                    u = labels[i]
                    st = e.stats.get(u)
                    if len(u) == 1 and st and st.hits:
                        c = e.confidence(u)
                        return {"ink": conf_ink(c), "fill": 0.15 + 0.6 * c, "bold": True}
                    return {"ink": I_OFF, "text_ink": I_DIM}

                cv = self.kbd_stats.render(g, labels, style, self.ball)
                blit(scr, cv, gh + 5, max(0, (w - g.cols) // 2), th)
            put(scr, h - 1, 0, " +/-: target   M: mode   L: language   any other key: back",
                th.attr(I_DIM))
            scr.refresh()
            scr.timeout(-1)
            try:
                k = scr.get_wch()
            except curses.error:
                continue
            except KeyboardInterrupt:
                return
            if k == curses.KEY_RESIZE:
                continue
            if k in ("+", "="):
                e.target_wpm = min(120, e.target_wpm + 5)
            elif k in ("-", "_"):
                e.target_wpm = max(10, e.target_wpm - 5)
            elif k in ("m", "M"):
                self.next_track()
            elif k in ("l", "L"):
                self.next_lang()
            else:
                return

    def animate(self, dt: float) -> bool:
        moving = False
        for k in (0, 1):
            if abs(self.spin[k]) > 0.02:
                self.ball[k] = (self.ball[k] + self.spin[k] * dt) % (2 * math.pi)
                self.spin[k] *= math.exp(-3.5 * dt)
                moving = True
            else:
                self.spin[k] = 0.0
        now = time.monotonic()
        self.pressed = {i: t for i, t in self.pressed.items() if t > now}
        self.fx.step(dt)
        if self.fx.alive:
            moving = True
        elif self.result and not self.eng.zen:
            hold = LEVEL_SECS if (self.result.unlocked or (self.final and self.final[1])) else 1.2
            moving = moving or now - self.result_at < hold
        if self.scoring:
            gap = self.score.points - self.shown
            if gap > 0.5:
                self.shown += max(1.0, gap * min(1.0, dt * 10.0))
                self.shown = min(self.shown, float(self.score.points))
                moving = True
            else:
                self.shown = float(self.score.points)
            if self.score.events and now - self.score.events[-1].t < FEED_SECS:
                moving = True
            if now < self.shake_until or self.rolling(now):
                moving = True
        return (moving or bool(self.pressed) or now < self.err_until
                or (bool(self.msg) and now < self.msg_until))

    def check_idle(self, now: float) -> None:
        """Start the lesson over after a break, so the break does not count."""
        les = self.lesson
        if (les.t_start and not les.done and not self.result and not self.menu
                and now - self.last_key > engine.IDLE_SECS):
            self.lesson = self.eng.restart(les)
            self.reset_score()
            if not self.eng.zen:
                self.say("Break: starting the text over", 3.0)

    def on_char(self, ch: str) -> None:
        e, les = self.eng, self.lesson
        self.last_key = time.monotonic()
        reach = self.km.reach.get(les.expected)
        focus = engine.unit_of(les.expected) == e.focus()
        res = e.keystroke(les, ch)
        now = time.monotonic()
        if res == "err":
            self.err_until = now + 0.18
            self.spin[1] -= 2.0
            if self.scoring and self.score.miss(now):
                self.shake_until = now + 0.3
            return
        if self.scoring:
            evs = self.score.hit(ch, now, e.target_ms, focus=focus, last=(res == "done"),
                                 at=les.pos - 1)
            if res == "done":
                evs += self.score.finish(len(les.errors), now)
            self.score_fx(evs)
        if reach and not e.zen:
            self.pressed[reach.pos] = now + 0.13
            left = self.kb.keys[reach.pos].hand == "L"
            self.spin[0] += 3.0
            self.spin[1] += -1.5 if left else 1.5
        if res == "done":
            res = e.finish(les)
            self.last = (res.wpm, res.acc)
            self.result, self.result_at = res, now
            self.msg = ""
            if self.scoring:
                self.final = (game.rank(res.acc, res.wpm, e.target_wpm),
                              e.record_score(self.score.points))
            if not e.zen:
                self.celebrate(res)

    def score_fx(self, events: list) -> None:
        """Sparks at the score panel for the bigger moments."""
        if not self.hud_at:
            return
        top, left = self.hud_at
        large = self.corner == "L"
        cw = CORNER["L" if large else "M"][0]
        x, y = (left + cw / 2.0) * 2, (top + (4 if large else 2)) * 4
        if large:
            for ev in events:
                if ev.kind == "word":
                    self.fx.burst(x, y, 8, 22.0, (JUDGE_INK.get(ev.text.split()[-1], I_TEXT),), 0.5)
        for ev in events:
            if ev.kind == "combo":
                self.fx.burst(x, y, 18 + 6 * ev.tier, 26.0, (TIER_INK[ev.tier], I_FOCUS), 0.8)
            elif ev.kind == "full":
                self.fx.burst(x, y, 40, 34.0, tuple(range(I_FINGER, I_FINGER + 10)), 1.1)
            elif ev.kind == "word" and ev.text.endswith("PERFECT"):
                self.fx.burst(x, y, 10, 18.0, (I_FOCUS,), 0.5)

    def next_track(self) -> None:
        e = self.eng
        e.track = engine.TRACKS[(engine.TRACKS.index(e.track) + 1) % len(engine.TRACKS)]

    def next_lang(self) -> None:
        e = self.eng
        e.lang = engine.LANGS[(engine.LANGS.index(e.lang) + 1) % len(engine.LANGS)]

    def menu_key(self, k) -> bool:
        """Handle a key while the menu is open. False means quit.

        There are no Ctrl shortcuts on purpose: with home row mods they fire by
        accident all the time while one is still learning the layout.
        """
        e = self.eng
        k = k.lower() if isinstance(k, str) else k
        if k == "q":
            return False
        if k == "k":
            self.leave = "keyboard"
            return False
        if k == "m":
            self.next_track()
        elif k == "l":
            self.next_lang()
        elif k in ("+", "="):
            e.target_wpm = min(120, e.target_wpm + 5)
            return True
        elif k in ("-", "_"):
            e.target_wpm = max(10, e.target_wpm - 5)
            return True
        elif k == "g":
            e.big_text = not e.big_text
            return True
        elif k == "p":
            e.game = not e.game
            self.say("Score " + ("on" if e.game else "off"), 2.0)
            e.save()
            return True
        elif k == "z":
            e.zen = not e.zen
            self.fx.clear()
            self.reset_score()
            self.say("Zen on · Esc Z to leave" if e.zen else "Zen off", 3.0)
            e.save()
            return True
        elif k == "s":
            self.stats_screen()
        else:
            # anything else resumes; the pause must not count as typing time
            paused = time.monotonic() - self.menu_since
            if self.lesson.t_start and not self.result:
                self.lesson.t_start += paused
                self.lesson.t_last += paused
            self.last_key += paused
            for name in ("last_hit", "word_start"):
                if getattr(self.score, name):
                    setattr(self.score, name, getattr(self.score, name) + paused)
            self.menu = False
            return True
        self.menu = False
        self.new_lesson()
        return True

    def run(self) -> str | None:
        """Until Q; returns "keyboard" when K asked for the next keyboard."""
        scr = self.scr
        curses.raw()
        curses.noecho()
        scr.keypad(True)
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        if self.km.error:
            self.say(f"Could not read the keyboard ({self.km.error}), "
                     f"using the {self.km.source} keymap", 8)
        t_prev = time.monotonic()
        busy = True
        while True:
            self.draw()
            scr.timeout(40 if busy else 500)
            try:
                k = scr.get_wch()
            except curses.error:
                k = None
            except KeyboardInterrupt:
                break
            now = time.monotonic()
            busy = self.animate(min(0.1, now - t_prev))
            t_prev = now
            if k is None:
                self.check_idle(now)
            if k is None or k == curses.KEY_RESIZE:
                continue
            if self.menu:
                if not self.menu_key(k):
                    break
                busy = True
            elif k == "\x1b":
                self.menu, self.menu_since = True, now
            elif self.result:
                if k in NEXT_KEYS and now - self.result_at >= RESULT_GUARD:
                    self.fx.clear()
                    self.new_lesson()
                    busy = True
            elif k == "\t":
                self.new_lesson()
            elif isinstance(k, str) and len(k) == 1 and k.isprintable():
                self.on_char(k)
                busy = True
        self.eng.save()
        return self.leave


def run(eng: engine.Engine, keymap: Keymap) -> str | None:
    locale.setlocale(locale.LC_ALL, "")
    curses.set_escdelay(25)
    return curses.wrapper(lambda scr: App(scr, eng, keymap).run())
