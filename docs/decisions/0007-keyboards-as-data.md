# 7. Keyboards are data files

The first version had the Keyball39 geometry in code. Supporting the Ferris
Sweep and ordinary keyboards the same way would mean a branch per keyboard in
the drawing code.

Decision: one JSON file per keyboard with key positions in key units, the
matrix position, the finger, and a default keymap. Field names follow QMK so
its files can be loaded directly. Row staggered boards have a shorter notation,
a list of rows with key names and widths.

Fingers are worked out from the position when not given. For row staggered
boards the usual touch typing assignment is used.

Consequences: the drawing code only knows x, y and width. The slant of split
halves and the trackball are properties of the keyboard file.
