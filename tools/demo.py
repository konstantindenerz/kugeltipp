#!/usr/bin/env python3
"""Plays a short session on its own. Used to record docs/demo.gif, see demo.tape."""
import copy
import curses
import locale
import os
import random
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from kugeltipp import engine, keyboards, ui  # noqa: E402
from kugeltipp.keymap import Keymap  # noqa: E402

SEED = 11


def type_out(eng, les):
    for i, ch in enumerate(les.text):
        eng.keystroke(les, ch, 10.0 + i * 0.12)
    return eng.finish(les)


def prepare(reach, path):
    """An engine and a short lesson that finishes level 1 when typed."""
    eng = engine.Engine(reach, path, seed=SEED)
    while True:
        les = eng.lesson(60)
        trial = copy.deepcopy(eng)
        trial.path = path + ".trial"
        if type_out(trial, copy.deepcopy(les)).unlocked:
            return eng, les
        type_out(eng, eng.lesson())


class Autopilot:
    """Stands in for the curses window and presses the keys itself."""

    def __init__(self, scr):
        self.scr = scr
        self.app = None
        self.rng = random.Random(SEED)
        self.script = self.play()
        self.wait_until = time.monotonic() + 1.5

    def __getattr__(self, name):
        return getattr(self.scr, name)

    def get_wch(self):
        time.sleep(0.03)
        if time.monotonic() < self.wait_until:
            raise curses.error("no input")
        key, pause = next(self.script)
        self.wait_until = time.monotonic() + pause
        return key

    def type(self, count=None):
        app, rng = self.app, self.rng
        typed = 0
        while not app.result and (count is None or typed < count):
            ch = app.lesson.expected
            if rng.random() < 0.03 and ch != " ":
                yield rng.choice("etaoin".replace(ch, "")), rng.uniform(0.25, 0.4)
            yield ch, rng.uniform(0.05, 0.13) + (0.08 if ch == " " else 0)
            typed += 1

    def play(self):
        yield from self.type()
        yield "x", 8.0
        yield " ", 1.0
        yield from self.type(22)
        yield "\x1b", 0.8
        yield "s", 3.0
        yield "x", 0.6
        # numbers live on a layer: the drawing switches and the layer key lights up
        yield "\x1b", 0.6
        yield "m", 1.0
        digits = 0
        for key, pause in self.type():
            if key.isdigit():
                digits += 1
                pause += 0.25
            yield key, pause
            if digits >= 14:
                break
        # keep going until the recording stops, so it never ends on a shell prompt
        while True:
            yield from self.type()
            yield " ", 3.0


def main(scr):
    path = os.path.join(tempfile.mkdtemp(), "stats.json")
    km = Keymap.builtin(keyboards.load("keyball39"), "colemak-dh")
    pilot = Autopilot(scr)
    eng, first = prepare(set(km.reach), path)
    pilot.app = ui.App(pilot, eng, km)
    pilot.app.lesson = first
    pilot.app.run()


if __name__ == "__main__":
    locale.setlocale(locale.LC_ALL, "")
    curses.wrapper(main)
