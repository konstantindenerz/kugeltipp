# kugeltipp: what it is supposed to do

These are the requirements the program is built against. They were worked out
while building it and written down here afterwards, so the order is by topic,
not by time. Decisions that needed a reason are in [decisions/](decisions/).

## Purpose

Typing trainers assume a row staggered board with QWERTY. On a Keyball39 or a
Ferris Sweep with a custom keymap they show the wrong finger and cannot teach
symbols that live on a layer. kugeltipp is a typing trainer for the terminal
that shows the keyboard one actually types on, with the keymap that is actually
flashed.

## Keyboards and keymaps

- Supported out of the box: Keyball39, Ferris Sweep, Corne, Planck, and normal
  keyboards in 60% and full size, ANSI and ISO.
- A keyboard is a data file, not code. Adding one must not require touching
  Python. A `keyboard.json` from QMK can be used as it is.
- For keyboards running VIA firmware the keymap is read from the device over
  USB. Read only: the program never writes to the keyboard.
- The last keymap that was read is kept, so training works with the keyboard
  unplugged.
- Without VIA there is a built-in keymap per keyboard and a choice of letter
  layout: QWERTY, Colemak, Colemak-DH, Dvorak, Workman.
- The OS layout matters too (US or German), because it decides which character
  a keycode produces.
- For every character the program works out how to type it: which key, which
  layer keys to hold, whether shift is needed and which shift key to use. If
  there are several ways, the cheapest one counts.

## Keyboard display

- The keyboard is drawn in the terminal with braille characters, with a bit of
  depth so keys look like keycaps.
- Every key is coloured by the finger that presses it.
- The next key to press is highlighted, together with the layer and shift keys
  to hold. The legends switch to the layer that is needed.
- A pressed key moves down briefly.
- Keys that are not unlocked yet are dimmed.
- The Keyball's trackball is drawn as a ball that rolls a little with every
  keystroke.
- The drawing scales with the terminal. If there is no room it is left out and
  the text alone remains.

## Learning

- Start with the six most frequent letters of the language. The rest is locked.
- For every key keep a smoothed time per keystroke and a smoothed error rate.
  Both are measured against a target speed (default 30 WPM) and combined into
  one confidence value between 0 and 1.
- A key is learned when it has been at the target at the end of two lessons,
  with at least 15 hits. One fast stretch is not enough.
- The next key is unlocked when every unlocked key is learned and none of them
  is below 85% right now. A key that got worse again holds up the next one.
- A new key starts with an assumed error rate, so its first mistakes count.
- The weakest key is the focus: it is marked in the header and appears more
  often in the text.
- Lessons use real words where enough of them can be built from the unlocked
  letters, and pronounceable made-up words otherwise.
- After a wrong key the cursor stays where it is until the right key is typed.
- After 5 seconds without a key the lesson starts over with the same text, so a
  break does not pull the speed down. The time typed so far still counts for
  the day, and a key after such a pause is not timed.
- Three modes: letters (letters, then capitals, then punctuation), numbers,
  symbols. Symbols are practised in patterns that look like code.
- Practice text in German and English. German without umlaut keys falls back
  to ae, oe, ue, ss.

## Score

- Levels: finishing all unlocked keys completes a level.
- A daily goal in minutes (default 10) and a streak of consecutive days.
- A personal best per language and mode. It only counts at 90% accuracy or more.
- After each lesson a result screen: speed, accuracy, difference to the average
  of the last ten lessons, the keys that were missed and what was typed
  instead, and what is still missing for the next level, with the reason per
  key (hits, speed, errors, one more lesson).
- The result screen ignores letters, so typing on after the last character does
  not skip it.
- A stats screen with the speed over time, the last 14 days, the weakest keys
  and the confidence per finger.

## Feedback

- A finished level is celebrated: fireworks, confetti, a wave running over the
  keyboard, the new key blinking.
- Smaller sparks for a key learned for the first time and for a new best.

## Screen

- Two text sizes: a large 5x7 pixel font, and the normal terminal font.
  Switchable while running.
- Must stay usable from 50x10 characters. The keyboard drawing appears from
  about 80x24.

## Controls

- Tab for a new text, Esc for the menu.
- No Ctrl shortcuts. With home row mods they get triggered by accident.

## Technical

- Python standard library only, no dependencies.
- Linux first. Reading the keymap uses hidraw; everything else is portable.
- Progress is stored per keyboard, as plain JSON in the XDG directories.
