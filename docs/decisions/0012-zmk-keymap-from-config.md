# 12. ZMK keymaps come from the config file

ZMK keyboards do not speak VIA. The keymap is compiled into the firmware,
and getting it back out of the binary would mean taking the firmware apart.
What every ZMK user does have is the `.keymap` in their zmk-config. ZMK Studio
can change bindings at runtime on top of it.

Decision: `--zmk` points at the user's `.keymap`. A small preprocessor
(local includes, defines, function-like macros) and a devicetree reader turn
it into the same keys the QMK path produces, so the rest of the program does
not know the difference. Hold-taps with a layer on hold count as layer-taps,
a tap dance acts like its first binding, a mod-morph on Shift gives the
shifted character, combos that type a character not on any single key are
taught as combos, conditional layers are reached by holding their layers.
Studio changes are read over USB serial only when the user says yes, and the
question only comes with `--zmk`, when the keymap is set up; training starts
use the copy read then and never wait for the keyboard. A hand-written
minimal protobuf client does the reading. The result is laid over the file:
bindings and layer names from Studio, behavior definitions from the file.
Whether the board is split is taken from the zmk-config's `build.yaml`.

Consequences: no C preprocessor, so `#if` expressions count as true and
system includes are skipped; keymaps that build their layers from helper
macro libraries may need more. Behaviors only have to be known as far as
typing goes; the rest are drawn by name. Timing (tapping terms, tap counts
beyond the first) is not modelled.
