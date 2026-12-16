"""Physical keyboards: where the keys sit and which finger presses them.

Definitions are JSON files, bundled in data/keyboards or dropped into
~/.config/kugeltipp/keyboards. Three shapes are understood:

  "layout": [{"matrix": [r, c], "x": 0, "y": 0, "w": 1, "finger": 0}, ...]
      one entry per key, same field names as QMK
  "rows": [["esc", "1", ["bksp", 2], 0.5, ...], ...]
      shorthand for row staggered boards: a name, [name, width] or a gap
  "layouts": {"LAYOUT": {"layout": [...]}}
      a keyboard.json / info.json taken straight from QMK, or the physical
      layout JSON of a ZMK board (keys with "row" and "col")
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

from . import config
from . import keycodes as kc

BUNDLED = os.path.join(os.path.dirname(__file__), "data", "keyboards")

# fingers are numbered left pinky (0) to right pinky (9), thumbs are 4 and 5
FINGERS = ["left pinky", "left ring", "left middle", "left index", "left thumb",
           "right thumb", "right index", "right middle", "right ring", "right pinky"]

_TOUCH = {0: "`1qaz", 1: "2wsx", 2: "3edc", 3: "45rtfgvb",
          6: "67yuhjnm", 7: "8ik,", 8: "9ol.", 9: "0p;/-=[]'\\"}
_TOUCH_FINGER = {ch: f for f, chars in _TOUCH.items() for ch in chars}


class KeyboardError(Exception):
    pass


@dataclass(frozen=True)
class Pos:
    x: float
    y: float
    w: float
    hand: str
    finger: int
    row: int = -1
    col: int = -1


@dataclass
class Keyboard:
    name: str
    keys: list[Pos]
    title: str = ""
    split: bool = False
    usb: list[tuple[int, int]] = field(default_factory=list)
    matrix: tuple[int, int] = (0, 0)
    trackball: tuple[float, float, float] | None = None
    keymap: list[list[int]] = field(default_factory=list)

    @property
    def width(self) -> float:
        return max(k.x + k.w for k in self.keys)

    @property
    def height(self) -> float:
        return max(k.y for k in self.keys) + 1

    @property
    def nrows(self) -> int:
        return int(max(k.y for k in self.keys)) + 1


def _user_dir() -> str:
    return os.path.join(config.CONFIG_DIR, "keyboards")


def names() -> list[str]:
    found = set()
    for d in (BUNDLED, _user_dir()):
        try:
            found.update(f[:-5] for f in os.listdir(d) if f.endswith(".json"))
        except OSError:
            pass
    return sorted(found)


def load(name: str) -> Keyboard:
    """Load by name, or from a path to a JSON file."""
    if name.endswith(".json") or os.sep in name:
        path = name
        name = os.path.splitext(os.path.basename(path))[0]
    else:
        path = os.path.join(_user_dir(), name + ".json")
        if not os.path.exists(path):
            path = os.path.join(BUNDLED, name + ".json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError:
        raise KeyboardError(f"unknown keyboard {name!r}, try: {', '.join(names())}") from None
    except ValueError as e:
        raise KeyboardError(f"{path}: {e}") from None
    if isinstance(data, dict) and "split" not in data and _zmk_split(path):
        data["split"] = True
    try:
        return parse(data, name)
    except (KeyError, TypeError, ValueError, IndexError) as e:
        raise KeyboardError(f"{path}: bad keyboard definition ({e})") from None


def _zmk_split(path: str) -> bool:
    """Whether the zmk-config a layout file sits in builds it as two halves."""
    stem = re.escape(os.path.splitext(os.path.basename(path))[0])
    here = os.path.dirname(os.path.abspath(path))
    for d in (here, os.path.dirname(here)):
        try:
            with open(os.path.join(d, "build.yaml"), encoding="utf-8") as f:
                return bool(re.search(rf"\b{stem}_(left|right)\b", f.read()))
        except OSError:
            continue
    return False


def by_usb(vid: int, pid: int) -> Keyboard | None:
    for name in names():
        try:
            kb = load(name)
        except KeyboardError:
            continue
        if (vid, pid) in kb.usb:
            return kb
    return None


def parse(data: dict, name: str = "") -> Keyboard:
    kb = Keyboard(name=data.get("name", name), keys=[], split=bool(data.get("split", False)))
    kb.title = data.get("title") or data.get("keyboard_name") or kb.name
    usb = data.get("usb", [])
    if isinstance(usb, dict):
        usb = [f"{usb['vid']}:{usb['pid']}"] if "vid" in usb and "pid" in usb else []
    kb.usb = [tuple(int(part, 16) for part in ids.split(":")) for ids in usb]
    ball = data.get("trackball")
    if ball:
        kb.trackball = (float(ball["x"]), float(ball["y"]), float(ball.get("r", 0.85)))

    if "rows" in data:
        kb.keys, legends = _from_rows(data["rows"], data.get("row_y"))
        kb.keymap = [[kc.encode(n) for n in legends]]
    else:
        if "layouts" in data:
            macros = data["layouts"]
            entries = macros.get("LAYOUT", next(iter(macros.values())))["layout"]
        else:
            entries = data["layout"]
        kb.keys = _from_entries(entries, kb.split)
        for layer in data.get("keymap", []):
            flat = [n for part in layer for n in (part if isinstance(part, list) else [part])]
            if len(flat) != len(kb.keys):
                raise ValueError(f"keymap layer has {len(flat)} keys, layout {len(kb.keys)}")
            kb.keymap.append([kc.encode(n) for n in flat])

    if not kb.keys:
        raise ValueError("no keys")
    wired = [(k.row, k.col) for k in kb.keys if k.row >= 0]
    if len(wired) != len(set(wired)):
        raise ValueError("two keys share a matrix position")
    if "matrix_size" in data:
        kb.matrix = tuple(data["matrix_size"])
    elif len(wired) == len(kb.keys):
        kb.matrix = (max(r for r, _ in wired) + 1, max(c for _, c in wired) + 1)
    return kb


def _from_rows(rows: list, row_y: list | None) -> tuple[list[Pos], list[str]]:
    keys, legends = [], []
    for i, row in enumerate(rows):
        y = float(row_y[i]) if row_y else float(i)
        x = 0.0
        for item in row:
            if isinstance(item, (int, float)):
                x += item
                continue
            name, w = (item, 1.0) if isinstance(item, str) else (item[0], float(item[1]))
            if name == "space":
                finger = 5
            elif name in _TOUCH_FINGER:
                finger = _TOUCH_FINGER[name]
            elif name == "nubs":
                finger = 0
            else:
                finger = 0 if x + w / 2 < 7.5 else 9
            keys.append(Pos(x, y, w, "L" if finger < 5 else "R", finger))
            legends.append(name)
            x += w
    return keys, legends


def _from_entries(entries: list, split: bool) -> list[Pos]:
    raw = []
    for e in entries:
        # QMK has "matrix", ZMK physical layouts "row" and "col"
        row, col = e.get("matrix") or (e.get("row", -1), e.get("col", -1))
        raw.append((float(e["x"]), float(e["y"]), float(e.get("w", 1)), row, col,
                    e.get("finger")))
    lo = min(x for x, *_ in raw)
    hi = max(x + w for x, _, w, *_ in raw)
    mid = (lo + hi) / 2
    bottom = max(int(y) for _, y, *_ in raw)
    # a gap down the middle is a split board, also where the file does not say
    # so (the physical layouts of ZMK)
    split = split or not any(x <= mid < x + w for x, _, w, *_ in raw)

    def thumb_row(y: float) -> bool:
        # tilted thumb keys sit a little above the bottom row
        return bottom > 0 and y >= bottom - 0.25

    # finger columns are counted from the middle of the board outwards
    columns = {"L": {}, "R": {}}
    for x, y, w, *_ in raw:
        if not thumb_row(y):
            col = columns["L" if x + w / 2 < mid else "R"]
            col[round(x)] = col.get(round(x), 0) + 1
    # a column with few keys, like the push of an encoder, is not a finger column
    order = {}
    for hand, col in columns.items():
        most = max(col.values(), default=0)
        order[hand] = sorted((c for c, n in col.items() if 2 * n >= most),
                             reverse=hand == "L")

    keys = []
    for x, y, w, row, col, finger in raw:
        hand = "L" if x + w / 2 < mid else "R"
        if finger is None:
            cols = order[hand]
            if thumb_row(y) and (split or w >= 2 or not cols):
                finger = 4 if hand == "L" else 5
            else:
                nearest = min(cols, key=lambda c: abs(c - x))
                rank = min(max(cols.index(nearest) - 1, 0), 3)
                finger = 3 - rank if hand == "L" else 6 + rank
        elif not 0 <= finger <= 9:
            raise ValueError(f"finger {finger}")
        else:
            hand = "L" if finger < 5 else "R"
        keys.append(Pos(x, y, w, hand, finger, row, col))
    return keys
