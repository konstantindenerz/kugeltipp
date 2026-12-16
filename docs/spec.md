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
- For ZMK keyboards the keymap comes from the user's own `.keymap` file in
  their zmk-config, with its includes, macros, hold-taps, tap dances,
  mod-morphs, combos and conditional layers. On request the bindings changed
  in ZMK Studio are read from the keyboard over USB serial and laid over the
  file; read only, like VIA.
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

## Arcade score

- Optional, on by default, switched in the menu and remembered.
- A point per correct key, two on the focus key, times a multiplier: x2 from a
  combo of 10, x3 from 25, x4 from 50. A mistake ends the combo.
- A word without a mistake gives 10 times the multiplier and a verdict on its
  speed against the target: PERFECT, GREAT, GOOD, OK.
- A lesson without a mistake is a FULL COMBO, 50 extra. After each lesson a
  rank (S, A, B, C from accuracy and speed) and the high score per language
  and mode.
- Shown compact in the bottom right corner, next to the centred keyboard: the
  score in the large font, rolling up, the multiplier and combo with a bar to
  the next multiplier, and one line for combo, break and full combo messages.
  The verdict of a word appears in the free line right above that word.
- The size follows the room: a compact panel (12 columns), a large one with
  the score at double size, multiplier and combo in the large font and more
  sparks (24 columns), or one line under the text. Digits roll to their next
  value; at x4 a rainbow runs through them.
- The keyboard stays centred. It gives up sizes so the compact score fits,
  but not below the middle size, and one size more for the large score while
  it stays big. It has to work on a clockwork uConsole (about 117x27).
- A restart after a break or a new text starts the score from 0.

## Zen

- A mode that hides everything that can distract. Switched in the menu and
  remembered.
- Only the text is shown, centred on the screen, in the chosen text size. No
  header, no keyboard, no finger hint, no score, no effects, no footer.
- What typing needs stays: the cursor, the mark on a wrong key, the note that
  a character is not on the keymap, and the menu line while the menu is open.
- After a lesson one quiet line: speed, accuracy, and a newly unlocked key.
- Learning goes on as usual. The arcade score is not counted in zen.

## Screen

- Two text sizes: a large 5x7 pixel font, and the normal terminal font.
  Switchable while running.
- Must stay usable from 50x10 characters. The keyboard drawing appears from
  about 80x24.

## Controls

- Tab for a new text, Esc for the menu. Zen is `Z` in the menu.
- No Ctrl shortcuts. With home row mods they get triggered by accident.

## Technical

- Python standard library only, no dependencies.
- Linux first. Reading the keymap over VIA uses hidraw; everything else is
  portable. ZMK Studio is read over USB serial on Linux and macOS.
- Progress is stored per keyboard as plain JSON under the config directory,
  one file per computer, so the folder can be synced with git without
  conflicts. Loading merges the files of all computers.
- A plugged in keyboard wins over the remembered one; with several plugged in
  the remembered one is taken. The letter layout is remembered per keyboard.
  The menu switches to the next keyboard.
