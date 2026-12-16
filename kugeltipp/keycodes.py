"""Decode the 16 bit QMK keycodes that VIA hands out."""
from __future__ import annotations

import re
from dataclasses import dataclass

MOD_CTL, MOD_SFT, MOD_ALT, MOD_GUI, MOD_RIGHT = 1, 2, 4, 8, 16

# HID usage -> characters (plain, shift, altgr) as the host OS interprets them
_US = {
    0x1E: "1!", 0x1F: "2@", 0x20: "3#", 0x21: "4$", 0x22: "5%", 0x23: "6^",
    0x24: "7&", 0x25: "8*", 0x26: "9(", 0x27: "0)", 0x2D: "-_", 0x2E: "=+",
    0x2F: "[{", 0x30: "]}", 0x31: "\\|", 0x32: "#~", 0x33: ";:", 0x34: "'\"",
    0x35: "`~", 0x36: ",<", 0x37: ".>", 0x38: "/?", 0x64: "\\|",
}
_DE = {
    0x1E: "1!", 0x1F: "2\"²", 0x20: "3§³", 0x21: "4$", 0x22: "5%", 0x23: "6&",
    0x24: "7/{", 0x25: "8([", 0x26: "9)]", 0x27: "0=}", 0x2D: "ß?\\",
    0x2F: "üÜ", 0x30: "+*~", 0x31: "#'", 0x32: "#'", 0x33: "öÖ", 0x34: "äÄ",
    0x35: "^°", 0x36: ",;", 0x37: ".:", 0x38: "-_", 0x64: "<>|",
}


def _host_map(host: str) -> dict[int, tuple[str, str, str]]:
    m = {}
    for i in range(26):
        ch = chr(ord("a") + i)
        if host == "de" and ch in "yz":
            ch = "z" if ch == "y" else "y"
        m[0x04 + i] = (ch, ch.upper(), "")
    for code, s in (_DE if host == "de" else _US).items():
        m[code] = (s[0], s[1] if len(s) > 1 else "", s[2] if len(s) > 2 else "")
    if host == "de":
        m[0x14] = ("q", "Q", "@")
        m[0x08] = ("e", "E", "€")
    m[0x2C] = (" ", " ", "")
    return m


HOST_MAPS = {"us": _host_map("us"), "de": _host_map("de")}

NAMES = {
    0x28: "Ent", 0x29: "Esc", 0x2A: "Bsp", 0x2B: "Tab", 0x2C: "␣", 0x39: "Cap",
    0x46: "PSc", 0x47: "ScL", 0x48: "Pau", 0x49: "Ins", 0x4A: "Hom", 0x4B: "PgU",
    0x4C: "Del", 0x4D: "End", 0x4E: "PgD", 0x4F: "→", 0x50: "←", 0x51: "↓",
    0x52: "↑", 0x53: "Num", 0x54: "/", 0x55: "*", 0x56: "-", 0x57: "+", 0x58: "Ent",
    0x62: "0", 0x63: ".", 0x65: "App",
    0xA8: "Mut", 0xA9: "V+", 0xAA: "V-", 0xAB: "Nxt",
    0xAC: "Prv", 0xAD: "Stp", 0xAE: "Ply", 0xBD: "Br+", 0xBE: "Br-",
    0xD1: "M1", 0xD2: "M2", 0xD3: "M3", 0xD4: "M4", 0xD5: "M5",
    0xE0: "Ctl", 0xE1: "⇧", 0xE2: "Alt", 0xE3: "Gui",
    0xE4: "Ctl", 0xE5: "⇧", 0xE6: "AGr", 0xE7: "Gui",
}
for _i in range(12):
    NAMES[0x3A + _i] = f"F{_i + 1}"
for _i in range(9):
    NAMES[0x59 + _i] = str(_i + 1)

# for keycaps with room for two characters or less
SHORT = {"F10": "10", "F11": "11", "F12": "12", "PgU": "P↑", "PgD": "P↓", "Ent": "↵"}

MOD_KEYS = {0xE0: MOD_CTL, 0xE1: MOD_SFT, 0xE2: MOD_ALT, 0xE3: MOD_GUI,
            0xE4: MOD_CTL | MOD_RIGHT, 0xE5: MOD_SFT | MOD_RIGHT,
            0xE6: MOD_ALT | MOD_RIGHT, 0xE7: MOD_GUI | MOD_RIGHT}

# names accepted in the keymap of a keyboard file
_ENCODE = {
    "enter": 0x28, "esc": 0x29, "bksp": 0x2A, "tab": 0x2B, "space": 0x2C, "caps": 0x39,
    "nuhs": 0x32, "nubs": 0x64,
    "psc": 0x46, "scroll": 0x47, "pause": 0x48, "ins": 0x49, "home": 0x4A, "pgup": 0x4B,
    "del": 0x4C, "end": 0x4D, "pgdn": 0x4E, "right": 0x4F, "left": 0x50, "down": 0x51,
    "up": 0x52, "num": 0x53, "kp/": 0x54, "kp*": 0x55, "kp-": 0x56, "kp+": 0x57,
    "kpenter": 0x58, "kp0": 0x62, "kp.": 0x63, "menu": 0x65,
    "ctrl": 0xE0, "shift": 0xE1, "alt": 0xE2, "gui": 0xE3,
    "rctrl": 0xE4, "rshift": 0xE5, "altgr": 0xE6, "rgui": 0xE7,
}
for _i in range(12):
    _ENCODE[f"f{_i + 1}"] = 0x3A + _i
for _i in range(9):
    _ENCODE[f"kp{_i + 1}"] = 0x59 + _i


@dataclass(frozen=True)
class Key:
    # kind is one of: none trns basic mods mt lt mo to tg df osl osm tt lm other
    kind: str
    base: int = 0
    mods: int = 0
    layer: int = -1
    raw: int = 0
    text: str = ""  # legend when the key has none of its own (ZMK behaviors)
    morph: Key | None = None  # what the key sends while Shift is held (ZMK mod-morph)

    @property
    def momentary_layer(self) -> int:
        """The layer this key activates while held, or -1."""
        return self.layer if self.kind in ("mo", "lt", "lm", "tt", "osl") else -1

    @property
    def gives_shift(self) -> bool:
        if self.kind == "basic":
            return MOD_KEYS.get(self.base, 0) & 0xF == MOD_SFT
        return self.kind in ("mt", "osm") and self.mods & 0xF == MOD_SFT


def decode(code: int, protocol: int = 12) -> Key:
    if code == 0:
        return Key("none", raw=code)
    if code == 1:
        return Key("trns", raw=code)
    if code <= 0xFF:
        return Key("basic", base=code, raw=code)
    if code <= 0x1FFF:
        return Key("mods", base=code & 0xFF, mods=(code >> 8) & 0x1F, raw=code)
    if 0x4000 <= code <= 0x4FFF:
        return Key("lt", base=code & 0xFF, layer=(code >> 8) & 0xF, raw=code)
    if protocol >= 11:
        # keycode ranges were renumbered in QMK 0.19
        if code <= 0x3FFF:
            return Key("mt", base=code & 0xFF, mods=(code >> 8) & 0x1F, raw=code)
        if code <= 0x51FF:
            return Key("lm", layer=(code >> 5) & 0xF, mods=code & 0x1F, raw=code)
        for lo, kind in ((0x5200, "to"), (0x5220, "mo"), (0x5240, "df"),
                         (0x5260, "tg"), (0x5280, "osl"), (0x52C0, "tt")):
            if lo <= code <= lo + 0x1F:
                return Key(kind, layer=code & 0x1F, raw=code)
        if 0x52A0 <= code <= 0x52BF:
            return Key("osm", mods=code & 0x1F, raw=code)
    else:
        for lo, kind in ((0x5000, "to"), (0x5100, "mo"), (0x5200, "df"),
                         (0x5300, "tg"), (0x5400, "osl"), (0x5800, "tt")):
            if lo <= code <= lo + 0xFF:
                return Key(kind, layer=code & 0x1F, raw=code)
        if 0x5500 <= code <= 0x55FF:
            return Key("osm", mods=code & 0x1F, raw=code)
        if 0x5900 <= code <= 0x59FF:
            return Key("lm", layer=(code >> 4) & 0xF, mods=code & 0xF, raw=code)
        if 0x6000 <= code <= 0x7FFF:
            return Key("mt", base=code & 0xFF, mods=(code >> 8) & 0x1F, raw=code)
    return Key("other", raw=code)


def encode(name: str | None) -> int:
    """Keycode for a name from a keyboard file: 'q', '!', 'space', 'mo(1)', None."""
    if not name:
        return 0
    if name == "trns":
        return 1
    if len(name) == 1:
        for code, (plain, shifted, _) in HOST_MAPS["us"].items():
            if name == plain:
                return code
            if name == shifted:
                return 0x0200 | code
    m = re.fullmatch(r"mo\((\d+)\)", name)
    if m:
        return 0x5220 + int(m.group(1))
    try:
        return _ENCODE[name]
    except KeyError:
        raise ValueError(f"unknown key name {name!r}") from None


def _mod_name(mods: int) -> str:
    m = mods & 0xF
    if m == MOD_SFT:
        return "⇧"
    if m == MOD_CTL:
        return "Ctl"
    if m == MOD_ALT:
        return "AGr" if mods & MOD_RIGHT else "Alt"
    if m == MOD_GUI:
        return "Gui"
    return "Mod"


def char_of(key: Key, host: str = "us", shift: bool = False) -> str:
    """The character a tap on this key types, or ''."""
    if shift and key.morph:
        return char_of(key.morph, host)
    if key.kind not in ("basic", "mods", "mt", "lt") or not key.base:
        return ""
    entry = HOST_MAPS[host].get(key.base)
    if not entry:
        return ""
    mods = key.mods if key.kind == "mods" else 0
    if mods & 0xF & ~MOD_SFT:
        if mods & 0x1F == MOD_ALT | MOD_RIGHT and not shift:
            return entry[2]
        return ""
    return entry[1] if (shift or mods & MOD_SFT) else entry[0]


def label_of(key: Key, host: str = "us") -> str:
    """Legend for the keyboard drawing, three characters at most."""
    return _label(key, host) or key.text[:3]


def _label(key: Key, host: str) -> str:
    k = key.kind
    if k in ("none", "trns"):
        return ""
    if k in ("basic", "mods", "mt", "lt"):
        ch = char_of(key, host)
        if ch == " ":
            return "␣"
        if ch:
            return ch
        if k == "mods":
            return ""
        if key.base in NAMES:
            return NAMES[key.base]
        if k == "mt":
            return _mod_name(key.mods)
        if k == "lt":
            return f"L{key.layer}"
        return ""
    if k in ("mo", "osl", "tt", "lm"):
        return f"L{key.layer}"
    if k in ("to", "tg", "df"):
        return f"»{key.layer}"
    if k == "osm":
        return _mod_name(key.mods)
    return ""
