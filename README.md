# kugeltipp

A typing trainer for the terminal that knows your keyboard. It draws the board
you are typing on, reads the keymap from the keyboard itself if it runs VIA,
and teaches one key at a time: where it is, which finger takes it, and which
layer or shift key has to be held.

![kugeltipp in a terminal](docs/demo.gif)

It started as a trainer for the Keyball39 with its trackball ("Kugel"), which is
where the name comes from.

## Running it

Python 3.11 or newer, no dependencies.

From a checkout:

```
python3 -m kugeltipp
```

or `uv run kugeltipp`, or `pip install .` and then `kugeltipp`.

A connected keyboard with a known definition is picked up automatically; with
several plugged in, the one used last wins, and `Esc` `K` switches to the next.
Without one, say what you have:

```
kugeltipp --keyboard sweep
kugeltipp --keyboard iso-100 --host de
kugeltipp --keyboard ansi-60 --layout colemak-dh
```

For a ZMK keyboard, point kugeltipp at the keymap in your zmk-config:

```
kugeltipp --zmk ~/zmk-config/config/sofle_choc_pro.keymap
```

The keyboard and its layout are remembered. Other commands:

```
kugeltipp keyboards     known keyboards and what is plugged in
kugeltipp keymap        print all layers as text
kugeltipp stats         progress without the interface
```

Options: `--zmk FILE`, `--lang de|en`, `--track letters|numbers|symbols`, `--target WPM`,
`--goal MINUTES`, `--no-usb`.

The keyboard drawing needs about 80x24 characters, the full size boards
somewhat more. In a smaller terminal you get the text only.

## Keys

| Key | |
|-----|---|
| `Tab` | new text |
| `Space` | continue after a lesson (`Enter` and `Tab` work too) |
| `Esc` | menu: `M` mode, `L` language, `G` text size, `K` next keyboard, `P` score on/off, `Z` zen, `S` stats, `+`/`-` target speed, `Q` quit |

There are no Ctrl shortcuts. With home row mods they fire by accident while
you are still learning.

## Keyboards

| Name | | Keymap from |
|------|-|-------------|
| `keyball39` | Keyball39 | the keyboard (VIA), or built-in |
| `sweep` | Ferris Sweep | the keyboard (VIA), or built-in |
| `corne` | Corne, 3x6+3 | the keyboard (VIA), or built-in |
| `planck` | Planck rev7 | the keyboard (VIA), or built-in |
| `sofle` | Sofle Choc | your ZMK keymap (`--zmk`), or built-in |
| any ZMK board | | your ZMK keymap, see below |
| `ansi-60`, `iso-60` | any 60% board | built-in |
| `ansi-100`, `iso-100` | any full size board | built-in |

Only the Keyball39 has been tested on real hardware. The others use the matrix
wiring from QMK and should work, reports are welcome.

The built-in keymaps are QWERTY. `--layout` moves the letters: `qwerty`,
`colemak`, `colemak-dh`, `dvorak`, `workman`. `--host` tells kugeltipp which
layout the OS is set to (`us` or `de`), since that decides what a keycode
turns into.

### Adding a keyboard

`--keyboard` also takes a path to a JSON file, and files in
`~/.config/kugeltipp/keyboards/` are found by name. A `keyboard.json` or
`info.json` from QMK works as it is; if the board runs VIA firmware that is
all you need, the keymap comes from the keyboard.

To write one by hand, copy a file from `kugeltipp/data/keyboards/`. There is a
key list with `matrix`, `x`, `y`, optional `w` and `finger` (0 is the left
pinky, 9 the right one, 4 and 5 the thumbs), and an optional `keymap` used when
the keyboard cannot be read.

### Reading the keymap

kugeltipp talks to the raw HID interface of the keyboard. Your user needs
access to it once:

```
sudo cp udev/70-kugeltipp.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=hidraw
```

For a keyboard that is not in that file, `kugeltipp keyboards` prints the line
to add. Only read commands are sent. The last keymap is cached in
`~/.config/kugeltipp/keymaps/`, so you can practise with the board unplugged.
This part is Linux only.

### ZMK keyboards

ZMK has no VIA, and reading the keymap out of the firmware is not worth it.
`--zmk` takes the `.keymap` from your zmk-config instead, with the files it
includes: layers and their names, modifiers, hold-taps, tap dances (a tap
dance into Shift counts as Shift), mod-morphs, combos and conditional layers.
Unknown behaviors are drawn with their name. The key positions come from
`--keyboard`, or from the physical layout JSON next to the keymap
(`board.json` for `board.keymap`), as zmk-config has it; whether the board is
split comes from `build.yaml` (`board_left`, `board_right`).

If you changed the keymap with ZMK Studio, kugeltipp asks when started with
`--zmk` whether to read those changes from the keyboard, and remembers the
answer. Say yes, plug the keyboard in over USB
(on a split board the central half) and press its Studio Unlock key;
kugeltipp tells you which key that is. Only read requests are sent, and only
to a serial port with the USB id of the keyboard (ZMK's default `1d50:615e`
unless the keyboard file says otherwise). The answer is kept in
`~/.config/kugeltipp/keymaps/`, and later starts use it without asking or
talking to the keyboard. After changing the keymap in Studio or flashing new
firmware, start once more with `--zmk`. `--no-usb` skips the question. Close zmk.studio in the browser first, it
holds the port.

## How it teaches

You start with the six most frequent letters of the language. For every key
kugeltipp keeps a moving average of the time per keystroke and of the error
rate, and compares both to the target speed (30 WPM by default). A key is
learned when it was at the target at the end of two lessons. Once every
unlocked key is learned and none has slipped below 85%, the next one is added.
That is a level.

The weakest key is the focus. It is shown inverted in the header and turns up
more often in the text. After a mistake the cursor waits for the right key.
Stop for five seconds and the text starts over, so a break does not spoil the
speed.

There are three modes. Letters goes through the alphabet, then capitals, then
punctuation. Numbers and symbols have their own chains; the drawing switches
to the layer they are on and shows which keys to hold.

After every lesson you see speed, accuracy, the keys you missed and what you
typed instead, and what the next level still needs. Letters are ignored on that screen so you do not skip
it by typing on. The header shows the level, today's practice time against the
daily goal and your streak.

In the bottom right corner runs an arcade score: a point per key, double on
the focus key, +10 for a word without a mistake with a verdict on its speed
(PERFECT, GREAT, GOOD, OK) shown right above the word, a multiplier that
climbs with the combo and drops on the next mistake, and a rank per lesson and
a high score per language and mode. `Esc` `P` switches it off; the choice is
remembered. The keyboard stays centred and the score takes the room next to
it: compact on a small screen like the clockwork uConsole, at double size with
more sparks on a large one, and one line under the text where the corner is
taken.

`Esc` `Z` is zen mode: only the text, in the middle of the screen. Header,
keyboard, finger hint, score, effects and footer are gone, and a lesson ends
with one line for speed and accuracy. No arcade score is counted meanwhile;
keys, levels and the daily time are tracked as always. `Esc` `Z` again brings
everything back. This is remembered too.

Progress is stored per keyboard, see below.

## Several computers

Everything kugeltipp keeps is in `~/.config/kugeltipp`: the settings, the
keymaps read from your keyboards, and the progress under
`progress/<profile>/<computer>.json`, where the profile is the keyboard, plus
the layout for a built-in keymap. Put that folder in git with your other
dotfiles to train on more than one computer.

Each computer writes only its own file, so pulling and pushing never
conflicts. On start kugeltipp merges the files of all computers: levels, bests
and high scores take the highest value, the lesson history is combined, and
the settings come from the computer that saved last. The computer name is the
host name, on macOS the local host name; set `KUGELTIPP_MACHINE` to choose
another. Progress from before this, in `~/.local/share/kugeltipp/stats/`, is
copied over on the first run.

The requirements are written down in [docs/spec.md](docs/spec.md), the reasons
behind a few choices in [docs/decisions](docs/decisions).

## Tests

```
python3 -m unittest
```

## License

MIT, see [LICENSE](LICENSE). The word lists come from FrequencyWords and are
CC BY-SA 4.0, see [kugeltipp/data/LICENSE.md](kugeltipp/data/LICENSE.md).
