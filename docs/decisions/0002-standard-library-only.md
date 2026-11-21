# 2. Standard library only

It should run on any machine with Python, including small ARM boards,
without a virtualenv or a compiler.

Decision: no dependencies. curses for the screen, plain file access to hidraw
instead of hidapi, JSON for all data.

Consequences: no Windows support through curses, and raw HID is Linux only
until someone needs it elsewhere.
