"""The keymap of a keyboard and, for every character, the way to type it."""
from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field

from . import config, layouts, via
from . import keycodes as kc
from .keyboards import Keyboard


class KeymapError(Exception):
    pass


@dataclass
class Reach:
    pos: int
    layer: int
    holds: list[int] = field(default_factory=list)
    shift: int = -1
    combo: list[int] = field(default_factory=list)  # pressed together with pos

    @property
    def cost(self) -> int:
        return 2 * len(self.holds) + (1 if self.shift >= 0 else 0)


class Keymap:
    """layers[layer][i] is the keycode of key i of the keyboard, or its Key.

    names, combos ([(positions, Key, layers)]) and conditional layers
    ([(if_layers, then_layer)]) only come with ZMK.
    """

    def __init__(self, kb: Keyboard, layers: list[list[int | kc.Key]], host: str = "us",
                 source: str = "builtin", protocol: int = 12, names: list[str] | None = None,
                 combos: list = (), conditional: list = ()):
        self.kb = kb
        self.host = host
        self.source = source
        self.protocol = protocol
        self.error = ""
        self.nlayers = len(layers)
        self.names = names or []
        self.combos = combos
        self.conditional = conditional
        self.keys = [[c if isinstance(c, kc.Key) else kc.decode(c, protocol) for c in layer]
                     for layer in layers]
        self.paths = self._layer_paths()
        self.reach: dict[str, Reach] = {}
        self._build_reach()
        self._labels: dict[int, list[str]] = {}

    @classmethod
    def from_via(cls, kb: Keyboard, data: dict, host: str = "us", source: str = "usb"):
        layers = [[layer[k.row][k.col] for k in kb.keys] for layer in data["layers"]]
        return cls(kb, layers, host, source, data.get("protocol", 12))

    @classmethod
    def from_zmk(cls, kb: Keyboard, cfg, host: str = "us", studio: dict | None = None,
                 source: str = "file"):
        """From a parsed ZMK config (zmk.Config), with ZMK Studio's keymap on top."""
        from . import zmk
        layers, names = zmk.from_studio(cfg, studio) if studio else (cfg.layers, cfg.names)
        for layer in layers:
            if len(layer) != len(kb.keys):
                raise KeymapError(f"the ZMK keymap has {len(layer)} keys per layer, "
                                  f"{kb.title} has {len(kb.keys)}")
        return cls(kb, layers, host, source, names=names, combos=cfg.combos,
                   conditional=cfg.conditional)

    @classmethod
    def builtin(cls, kb: Keyboard, layout: str = "qwerty", host: str = "us"):
        if not kb.keymap:
            raise KeymapError(f"{kb.name} has no built-in keymap")
        layers = [[layouts.remap(code, layout) for code in layer] for layer in kb.keymap]
        return cls(kb, layers, host)

    def effective(self, layer: int, pos: int) -> kc.Key:
        """The key on a layer, looking through transparent keys."""
        stack = [layer] + [l for l, _ in reversed(self.paths.get(layer, []))] + [0]
        seen = []
        for l in stack:
            if l in seen:
                continue
            seen.append(l)
            key = self.keys[l][pos]
            if key.kind != "trns":
                return key
        return kc.Key("none")

    def _layer_paths(self) -> dict[int, list[tuple[int, int]]]:
        """For each layer reachable by holding keys: [(layer, key to hold), ...]."""
        paths: dict[int, list[tuple[int, int]]] = {0: []}
        queue = [0]
        while queue:
            cur = queue.pop(0)
            held = {p for _, p in paths[cur]}
            for i in range(len(self.kb.keys)):
                if i in held:
                    continue
                key = self.keys[cur][i]
                if key.kind == "trns" and cur != 0:
                    key = self.keys[0][i]
                target = key.momentary_layer
                if 0 < target < self.nlayers and target not in paths:
                    paths[target] = paths[cur] + [(target, i)]
                    queue.append(target)
        # a conditional layer (ZMK) is on while all of its if-layers are held
        changed = True
        while changed:
            changed = False
            for ifs, then in self.conditional:
                if then not in paths and 0 < then < self.nlayers and all(l in paths for l in ifs):
                    paths[then] = list(dict.fromkeys(e for l in ifs for e in paths[l]))
                    changed = True
        return paths

    def layer_name(self, layer: int) -> str:
        return self.names[layer] if layer < len(self.names) and self.names[layer] \
            else f"L{layer}"

    def holds_for(self, layer: int) -> list[int]:
        return [p for _, p in self.paths.get(layer, [])]

    def _shift_for(self, layer: int, target: int) -> int:
        holds = set(self.holds_for(layer))
        best, best_score = -1, None
        for i, pos in enumerate(self.kb.keys):
            if i == target or i in holds:
                continue
            key = self.effective(layer, i)
            if not key.gives_shift:
                continue
            # a plain shift key beats a mod-tap, then prefer the other hand
            score = (0 if key.kind == "basic" else 1,
                     0 if pos.hand != self.kb.keys[target].hand else 1)
            if best_score is None or score < best_score:
                best, best_score = i, score
        return best

    def _build_reach(self) -> None:
        for layer in sorted(self.paths, key=lambda l: len(self.paths[l])):
            holds = self.holds_for(layer)
            for i in range(len(self.kb.keys)):
                if i in holds:
                    continue
                key = self.keys[layer][i]
                if key.kind == "trns":
                    continue
                for shifted in (False, True):
                    ch = kc.char_of(key, self.host, shift=shifted)
                    if not ch:
                        continue
                    if shifted and key.kind == "mods" and key.mods & kc.MOD_SFT:
                        continue
                    r = Reach(i, layer, holds)
                    if shifted:
                        r.shift = self._shift_for(layer, i)
                        if r.shift < 0:
                            continue
                    old = self.reach.get(ch)
                    if old is None or r.cost < old.cost:
                        self.reach[ch] = r
        # a combo only teaches characters no single key gives
        for positions, key, layers in self.combos:
            ch = kc.char_of(key, self.host)
            usable = [l for l in self.paths if not layers or l in layers]
            if ch and ch not in self.reach and usable:
                layer = min(usable, key=lambda l: len(self.paths[l]))
                if not set(positions) & set(self.holds_for(layer)):
                    self.reach[ch] = Reach(positions[0], layer, self.holds_for(layer),
                                           combo=list(positions[1:]))

    def labels(self, layer: int) -> list[str]:
        if layer not in self._labels:
            self._labels[layer] = [self._label(self.effective(layer, i))
                                   for i in range(len(self.kb.keys))]
        return self._labels[layer]

    def _label(self, key: kc.Key) -> str:
        text = kc.label_of(key, self.host)
        if self.names and text in (f"L{key.layer}", f"»{key.layer}"):
            return text[0].replace("L", "") + self.layer_name(key.layer)[:3 - (text[0] == "»")]
        return text

    def dump(self) -> str:
        kb = self.kb
        out = [f"{kb.title}   keymap: {self.source}   host layout: {self.host}   "
               f"layers: {self.nlayers}"]
        base = self.labels(0)
        for layer in range(self.nlayers):
            if layer in self.paths:
                lab = self.labels(layer)
                how = "base" if layer == 0 else "hold " + " + ".join(
                    base[p] or f"key {p}" for p in self.holds_for(layer))
            else:
                lab = [self._label(k) for k in self.keys[layer]]
                how = "toggle only"
            name = f" {self.names[layer]}" if layer < len(self.names) else ""
            out.append(f"\nLayer {layer}{name}  ({how})")
            grid = [[" "] * (int(kb.width * 4) + 4) for _ in range(kb.nrows)]
            for pos, text in zip(kb.keys, lab):
                text = (text or "·")[:3]
                x = 2 + int((pos.x + pos.w / 2) * 4) - (len(text) + 1) // 2
                grid[int(pos.y)][x:x + len(text)] = text
            out.extend("".join(row).rstrip() for row in grid)
        return "\n".join(out)


def detect_host() -> str:
    """Best guess at the layout the OS applies to our keycodes."""
    env = os.environ.get("KUGELTIPP_HOST")
    if env in kc.HOST_MAPS:
        return env
    for cmd, marker in ((["hyprctl", "getoption", "input:kb_layout"], "str: de"),
                        (["localectl", "status"], "Layout: de")):
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=1).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        if marker in out:
            return "de"
    return "us"


def load(kb: Keyboard, layout: str = "qwerty", use_usb: bool = True,
         host: str = "us") -> Keymap:
    """From the keyboard itself if it speaks VIA, else the last copy, else built-in."""
    err = ""
    cache = config.keymap_cache(kb.name)
    if kb.usb and all(kb.matrix):
        if use_usb:
            try:
                dev = via.find_device(kb.usb)
                if not dev:
                    raise via.ViaError(f"{kb.title} not connected")
                data = via.read_keymap(dev, *kb.matrix)
                try:
                    config.write_json(cache, data)
                except OSError:
                    pass
                return Keymap.from_via(kb, data, host)
            except via.ViaError as e:
                err = str(e)
        try:
            with open(cache, encoding="utf-8") as f:
                km = Keymap.from_via(kb, json.load(f), host, "cache")
            km.error = err
            return km
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            pass
    km = Keymap.builtin(kb, layout, host)
    km.error = err
    return km
