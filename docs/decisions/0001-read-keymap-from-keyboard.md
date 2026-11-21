# 1. Read the keymap from the keyboard

The keymap of a programmable keyboard keeps changing while one is tuning it. A
trainer with its own copy of the keymap would be out of date most of the time.

Decision: ask the keyboard. VIA firmware answers a handful of raw HID commands,
among them "give me the keymap buffer". We only use the read commands.

Consequences: needs a udev rule for hidraw access, and works on Linux only for
now. VIA does not tell the matrix size, so each keyboard definition has to
carry it. The last keymap is cached for training without the keyboard.
