# Plan: ZMK support (fork gingters/kugeltipp)

Goal: train on a ZMK keyboard with its *effective* keymap = the user's own
`.keymap` from their zmk-config, overlaid with what ZMK Studio changed on the
keyboard. Nothing in the QMK/VIA path changes; every new path only runs when
`--zmk` is given (or remembered).

## Usage

```
kugeltipp --zmk ~/dev/sg/zmk-config/config/sofle_choc_pro.keymap
kugeltipp --zmk path/to/board.keymap --keyboard sofle      # geometry from a definition
kugeltipp --zmk ... --no-usb                                # file only, no Studio
kugeltipp keymap --zmk ...                                  # print the effective layers
```

`--zmk` is remembered per keyboard in `config.json`, like `--keyboard`.

Geometry: `--keyboard NAME|FILE` if given, else the ZMK physical layout JSON
next to the keymap (`board.json`, as zmk-config and the keymap editor have it:
`layouts.<name>.layout[]` with `row`, `col`, `x`, `y`). So any ZMK user
gets a drawing from their own repo. A bundled `sofle` definition adds finger
assignment, the encoder buttons and the USB id `1d50:615e`.

## Where it plugs in

How it works today: `Keymap(kb, layers)` takes `layers[layer][key index]`
as 16 bit QMK codes and decodes them into `keycodes.Key`. Everything after
that (reach, holds, shift, drawing, engine) only sees `Key`.

The ZMK path produces `Key` objects directly and skips the QMK codes:

| File | Change |
|------|--------|
| `kugeltipp/zmk.py` (new) | parse `.keymap`/`.dtsi` → layers of `Key`, layer names, combos, conditional layers |
| `kugeltipp/studio.py` (new) | ZMK Studio over USB serial: framing + minimal protobuf, read-only RPCs |
| `keycodes.py` | `Key` gets two optional fields: `text` (label for unknown behaviors, e.g. `F1`, `Mut`) and `morph` (mod-morph alternative); `char_of` and `label_of` use them. QMK decoding unchanged |
| `keymap.py` | `Keymap` also accepts `Key` (not only ints), takes optional layer names, combos and conditional layers; `load()` branches to ZMK when a keymap file is set |
| `keyboards.py` | `_from_entries` also reads `row`/`col` (ZMK JSON) instead of `matrix` |
| `ui.py` | "hold lower" instead of "hold L1"; highlight combo keys like held keys |
| `__main__.py` | `--zmk FILE`, remember it, pass it to `session()` |
| `data/keyboards/sofle.json` (new) | Sofle Choc geometry from the zmk-config JSON + fingers |

Key index = binding order in ZMK (no matrix needed), which is also how Studio
counts.

## 1. Read the config file (stdlib only, no `cc`)

Small own preprocessor:
- `#include "file"` relative to the keymap; `<...>` includes are ignored
- `#define NAME value` and function-like macros with `##` (needed for
  `MAC_FKEY(n)` in mac_fkeys.dtsi), comments, line continuations
- ZMK key names → ZMK keycode (`page<<16 | usage`, implicit mods in the
  top byte) from our own table: letters, digits, punctuation including the
  shifted aliases (`EXCL`, `LBRC`, `DQT`…), control keys, F1–F24, keypad,
  modifiers, the common consumer keys; `LS()/LC()/LA()/LG()/RA()…`.
  Unknown name → `Key("other", text=name)`; it is drawn but not trained.

Then the devicetree nodes (only what a trainer needs):

| ZMK | becomes |
|-----|---------|
| `&kp X` | `basic` / `mods` (with implicit mods) |
| `&mo &to &tog &sl &sk &lt &mt &trans &none` | `mo to tg osl osm lt mt trns none` |
| `zmk,behavior-hold-tap` (custom `&hl`, `&hr`, `&hx`) | hold is `&mo` → `lt`; hold is a modifier → `mt`; tap side resolved recursively |
| `zmk,behavior-tap-dance` (`&td_ls`, layer dances) | its first binding (that is what a hold or single tap does) → `td_ls` counts as Shift |
| `zmk,behavior-mod-morph` (`&mac_f1`) | first binding, `morph` = second; with Shift in `mods` the second gives the shifted character (`keep-mods` respected) |
| `zmk,combos` | `(positions, binding, layers)`; a combo that types a character gets a `Reach` with the extra positions |
| `zmk,conditional-layers` | adjust = hold lower + raise, added to the layer paths |
| `display-name` / node name | layer names |
| `zmk,behavior-macro`, `sensor-bindings` | label only |

## 2. Overlay the runtime changes from ZMK Studio

What Studio changes is bindings and layer names. The behavior *definitions*
(what `hold_lower` does, combos, mod-morphs) always come from the file.

- Port: Linux `/dev/serial/by-id` / sysfs, macOS `ioreg`, both matched against
  the USB id of the keyboard. Only that port is opened, never an unknown
  serial device.
- Protocol: frames `0xAB … 0xAD` with escape byte `0xAC`, protobuf
  `zmk.studio.Request`/`Response` written by hand (varint + length-delimited,
  about 60 lines). Only read calls: `core.getLockState`,
  `keymap.getKeymap`, `behaviors.listAllBehaviors`/`getBehaviorDetails`.
  Field numbers are taken from `zmk-studio-messages` and pinned with a test
  against a recorded answer.
- Locked: print "press Studio Unlock (raise + B)", where that key comes from
  the keymap itself; wait up to 30 s, then go on with the cached copy or the
  file only and show the note in the header, like `km.error` today.
- Behavior ID → our behavior: Studio's `displayName` = node name for custom
  behaviors (`hold_lower`), fixed names for the built-in ones (same table as
  `studio-compare.mjs`). Parameters are numeric, `&kp` param = ZMK keycode,
  which is the same encoding as the file path.
- Cache: `~/.config/kugeltipp/keymaps/<keyboard>.json` like VIA; source shown
  as `studio`, `cache` or `file`.
- Only one half answers (the central half), and a USB Y cable with both halves
  plugged in carries power only. The note in the header says that.

## 3. Tests (unittest, no hardware)

- `tests/test_zmk.py`: a fixture copy of the Sofle keymap + dtsi (in the
  test, not a file from the home directory): 4 layers, names, `td_ls` gives
  Shift, `hl` reaches lower, adjust through the conditional layer, mod-morph,
  macro expansion, a combo, unknown behavior stays drawable
- `tests/test_studio.py`: framing/escaping round trip, protobuf decoding of
  a recorded `getKeymap` answer, overlay over the file keymap
- existing 106 tests stay green; `ruff` like upstream

## 4. Local test with the keyboard

1. `kugeltipp keymap --zmk …sofle_choc_pro.keymap --no-usb` → compare
   layer by layer with the file
2. Plug in one half (left) over USB, `kugeltipp keymap --zmk …` → asks for
   unlock → effective keymap; compare with `tools/studio-dump.mjs` +
   `studio-compare.mjs` from zmk-config
3. Train a few lessons in letters/symbols mode: capitals through `td_ls`,
   symbols on lower

## Not planned

- reading the firmware (`.uf2`/`zephyr.dts`)
- writing to the keyboard (Studio writes, save, reset)
- auto-detection without `--zmk` (Studio has no keymap file); later maybe
- combos with more than one non-character step, timing (tapping-term) and
  tap-dance counts beyond the first: the trainer only shows where a key is
