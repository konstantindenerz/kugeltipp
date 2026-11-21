# 3. Draw the keyboard with braille characters

Box drawing characters give one key per 3x2 cells at best and cannot show
column stagger. The keyboard should be recognisable.

Decision: draw on a canvas of braille dots (2x4 per cell). That is enough
resolution for staggered columns, slanted halves, a keycap with a front face
and a shaded trackball. Legends are normal characters placed over the dots.

Consequences: needs a font with braille glyphs, which common terminal fonts
have. Colour is per cell, not per dot.
