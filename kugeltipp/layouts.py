"""Letter arrangements for keyboards whose keymap is not read from the device.

Each layout lists the same 35 positions as QWERTY below: the two keys right of
0, then the three letter rows.
"""
from __future__ import annotations

from . import keycodes as kc

QWERTY = "-= qwertyuiop[] asdfghjkl;' zxcvbnm,./"

LAYOUTS = {
    "qwerty": QWERTY,
    "colemak": "-= qwfpgjluy;[] arstdhneio' zxcvbkm,./",
    "colemak-dh": "-= qwfpbjluy;[] arstgmneio' zxcdvkh,./",
    "dvorak": "[] ',.pyfgcrl/= aoeuidhtns- ;qjkxbmwvz",
    "workman": "-= qdrwbjfup;[] ashtgyneoi' zxmcvkl,./",
}


def remap(code: int, layout: str, protocol: int = 12) -> int:
    """Move a keycode from its QWERTY position to the given layout."""
    if layout == "qwerty":
        return code
    key = kc.decode(code, protocol)
    if key.kind not in ("basic", "mt", "lt"):
        return code
    table = _table(layout)
    return (code & ~0xFF) | table.get(key.base, key.base)


_tables: dict[str, dict[int, int]] = {}


def _table(layout: str) -> dict[int, int]:
    if layout not in _tables:
        target = LAYOUTS[layout]
        _tables[layout] = {kc.encode(a): kc.encode(b)
                           for a, b in zip(QWERTY, target) if a != " " and a != b}
    return _tables[layout]
