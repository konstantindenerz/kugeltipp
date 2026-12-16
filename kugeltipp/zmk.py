"""Read a ZMK keymap from the config files: the .keymap and the files it includes.

Only what a trainer needs is understood: the layers and their names, key
presses with modifiers, the built-in layer behaviors, hold-taps, tap dances,
mod-morphs, combos and conditional layers. Anything else is drawn with its
name and not trained.

Key i of a layer is the i-th binding, which is also the order of the keys in
the physical layout and in ZMK Studio.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field, replace

from . import keycodes as kc


class ZmkError(Exception):
    pass


# -- key names -------------------------------------------------------------

# ZMK keycodes are (implicit mods << 24) | (usage page << 16) | usage
KEYBOARD, CONSUMER = 0x07, 0x0C
MOD_BITS = {"LCTRL": 0x01, "LSHIFT": 0x02, "LALT": 0x04, "LGUI": 0x08,
            "RCTRL": 0x10, "RSHIFT": 0x20, "RALT": 0x40, "RGUI": 0x80}
MOD_FUNCS = {"LC": 0x01, "LS": 0x02, "LA": 0x04, "LG": 0x08,
             "RC": 0x10, "RS": 0x20, "RA": 0x40, "RG": 0x80}
MOD_NAMES = {"MOD_LCTL": 0x01, "MOD_LSFT": 0x02, "MOD_LALT": 0x04, "MOD_LGUI": 0x08,
             "MOD_RCTL": 0x10, "MOD_RSFT": 0x20, "MOD_RALT": 0x40, "MOD_RGUI": 0x80}

_PLAIN = {
    0x28: "ENTER RET RETURN", 0x29: "ESC ESCAPE", 0x2A: "BSPC BACKSPACE", 0x2B: "TAB",
    0x2C: "SPACE SPC", 0x2D: "MINUS", 0x2E: "EQUAL", 0x2F: "LBKT LEFT_BRACKET",
    0x30: "RBKT RIGHT_BRACKET", 0x31: "BSLH BACKSLASH", 0x32: "NUHS NON_US_HASH",
    0x33: "SEMI SEMICOLON SCLN", 0x34: "SQT APOS APOSTROPHE SINGLE_QUOTE",
    0x35: "GRAVE", 0x36: "COMMA", 0x37: "DOT PERIOD", 0x38: "FSLH SLASH",
    0x39: "CAPS CAPSLOCK CLCK", 0x46: "PSCRN PRINTSCREEN", 0x47: "SLCK SCROLLLOCK",
    0x48: "PAUSE_BREAK", 0x49: "INS INSERT", 0x4A: "HOME", 0x4B: "PG_UP PAGE_UP",
    0x4C: "DEL DELETE", 0x4D: "END", 0x4E: "PG_DN PAGE_DOWN", 0x4F: "RIGHT RARW",
    0x50: "LEFT LARW", 0x51: "DOWN DARW", 0x52: "UP UARW",
    0x53: "KP_NUM KP_NUMLOCK KP_NLCK", 0x54: "KP_SLASH KP_DIVIDE KDIV",
    0x55: "KP_ASTERISK KP_MULTIPLY KMLT", 0x56: "KP_MINUS KP_SUBTRACT KMIN",
    0x57: "KP_PLUS KPLS", 0x58: "KP_ENTER", 0x62: "KP_N0 KP_NUMBER_0", 0x63: "KP_DOT",
    0x64: "NUBS NON_US_BSLH NON_US_BACKSLASH", 0x65: "K_APP K_CMENU K_CONTEXT_MENU",
    0x7A: "K_UNDO", 0x7B: "K_CUT", 0x7C: "K_COPY", 0x7D: "K_PASTE", 0x85: "KP_COMMA",
    0xE0: "LCTRL LCTL LEFT_CONTROL", 0xE1: "LSHFT LSHIFT LEFT_SHIFT",
    0xE2: "LALT LEFT_ALT", 0xE3: "LGUI LCMD LWIN LMETA LEFT_GUI",
    0xE4: "RCTRL RCTL RIGHT_CONTROL", 0xE5: "RSHFT RSHIFT RIGHT_SHIFT",
    0xE6: "RALT RIGHT_ALT", 0xE7: "RGUI RCMD RWIN RMETA RIGHT_GUI",
}
_SHIFTED = {
    0x1E: "EXCL EXCLAMATION", 0x1F: "AT AT_SIGN", 0x20: "HASH POUND",
    0x21: "DLLR DOLLAR", 0x22: "PRCNT PERCENT", 0x23: "CARET",
    0x24: "AMPS AMPERSAND", 0x25: "STAR ASTRK ASTERISK", 0x26: "LPAR LEFT_PARENTHESIS",
    0x27: "RPAR RIGHT_PARENTHESIS", 0x2D: "UNDER UNDERSCORE", 0x2E: "PLUS",
    0x2F: "LBRC LEFT_BRACE", 0x30: "RBRC RIGHT_BRACE", 0x31: "PIPE",
    0x33: "COLON", 0x34: "DQT DOUBLE_QUOTES", 0x35: "TILDE", 0x36: "LT LESS_THAN",
    0x37: "GT GREATER_THAN", 0x38: "QMARK QUESTION",
}
_CONSUMER = {
    0xCD: ("C_PP C_PLAY_PAUSE", "Ply"), 0xE2: ("C_MUTE", "Mut"),
    0xE9: ("C_VOL_UP C_VOLUME_UP", "V+"), 0xEA: ("C_VOL_DN C_VOLUME_DOWN", "V-"),
    0xB5: ("C_NEXT", "Nxt"), 0xB6: ("C_PREV C_PREVIOUS", "Prv"), 0xB7: ("C_STOP", "Stp"),
    0x6F: ("C_BRI_UP C_BRIGHTNESS_INC", "Br+"), 0x70: ("C_BRI_DN C_BRIGHTNESS_DEC", "Br-"),
}

KEYS: dict[str, int] = {}
for _i in range(26):
    KEYS[chr(ord("A") + _i)] = (KEYBOARD << 16) | (0x04 + _i)
for _i in range(10):
    _usage = 0x27 if _i == 0 else 0x1D + _i
    for _n in (f"N{_i}", f"NUMBER_{_i}"):
        KEYS[_n] = (KEYBOARD << 16) | _usage
    if _i:
        for _n in (f"KP_N{_i}", f"KP_NUMBER_{_i}"):
            KEYS[_n] = (KEYBOARD << 16) | (0x58 + _i)
for _i in range(24):
    KEYS[f"F{_i + 1}"] = (KEYBOARD << 16) | ((0x3A if _i < 12 else 0x5C) + _i)
for _usage, _names in _PLAIN.items():
    KEYS.update(dict.fromkeys(_names.split(), (KEYBOARD << 16) | _usage))
for _usage, _names in _SHIFTED.items():
    KEYS.update(dict.fromkeys(_names.split(), (0x02 << 24) | (KEYBOARD << 16) | _usage))
for _usage, (_names, _) in _CONSUMER.items():
    KEYS.update(dict.fromkeys(_names.split(), (CONSUMER << 16) | _usage))


def _qmk_mods(bits: int) -> int:
    """ZMK's eight modifier bits as kugeltipp's four plus a right-hand flag."""
    left, right = bits & 0xF, bits >> 4 & 0xF
    return left if left or not right else right | kc.MOD_RIGHT


def key_of(code: int) -> kc.Key:
    """A ZMK keycode (the parameter of &kp) as a Key."""
    page, usage, mods = code >> 16 & 0xFF, code & 0xFFFF, code >> 24 & 0xFF
    if page == CONSUMER:
        return kc.Key("other", raw=code, text=_CONSUMER.get(usage, ("", ""))[1])
    if page != KEYBOARD or usage > 0xFF:
        return kc.Key("other", raw=code)
    if mods:
        return kc.Key("mods", base=usage, mods=_qmk_mods(mods), raw=code)
    return kc.Key("basic", base=usage, raw=code)


def _mod_of(code: int) -> int:
    """The modifier bits of a modifier keycode like LSHFT, 0 for other keys."""
    usage = code & 0xFFFF
    if code >> 16 & 0xFF == KEYBOARD and 0xE0 <= usage <= 0xE7:
        return 1 << (usage - 0xE0)
    return 0


# -- preprocessor ----------------------------------------------------------

_COMMENT = re.compile(r'"(?:\\.|[^"\\])*"|/\*.*?\*/|//[^\n]*', re.S)
_WORD = re.compile(r'"(?:\\.|[^"\\])*"|[A-Za-z_]\w*')
# not #binding-cells, which is devicetree
_DIRECTIVE = re.compile(r"\s*#\s*(define|undef|include|ifdef|ifndef|if|elif|else|endif|"
                        r"error|warning|pragma|line)\b\s*(.*)")


def _strip(text: str) -> str:
    text = text.replace("\\\n", " ")
    return _COMMENT.sub(lambda m: m.group() if m.group()[0] == '"' else " ", text)


def _args(text: str, pos: int) -> tuple[list[str], int] | None:
    """The arguments of a macro call starting at pos, and where it ends."""
    m = re.compile(r"\s*\(").match(text, pos)
    if not m:
        return None
    depth, start, args, i = 1, m.end(), [], m.end()
    while i < len(text):
        c = text[i]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                args.append(text[start:i])
                return args, i + 1
        elif c == "," and depth == 1:
            args.append(text[start:i])
            start = i + 1
        i += 1
    return None


def _expand(text: str, macros: dict, active: frozenset = frozenset()) -> str:
    out, pos = [], 0
    while (m := _WORD.search(text, pos)):
        out.append(text[pos:m.start()])
        name, pos = m.group(), m.end()
        mac = macros.get(name)
        if name[0] == '"' or mac is None or name in active:
            out.append(name)
            continue
        params, body = mac
        if params is not None:
            call = _args(text, pos)
            if call is None:
                out.append(name)
                continue
            args, pos = call
            values = {p: a.strip() for p, a in zip(params, args)}
            body = re.sub(r"\b\w+\b", lambda w: values.get(w.group(), w.group()), body)
            body = re.sub(r"\s*##\s*", "", body)
        out.append(_expand(body, macros, active | {name}))
    out.append(text[pos:])
    return "".join(out)


def preprocess(path: str, macros: dict | None = None, depth: int = 0) -> str:
    """The file with its local includes inlined, comments gone and macros expanded.

    shortcut: #if <expression> counts as true and <system> includes are
    skipped, enough for keymaps; a real cpp would be needed for more.
    """
    if depth > 20:
        raise ZmkError(f"{path}: includes nested too deep")
    macros = {} if macros is None else macros
    try:
        with open(path, encoding="utf-8") as f:
            text = _strip(f.read())
    except OSError as e:
        raise ZmkError(f"cannot read {path}: {e.strerror}") from None
    out, chunk, skip = [], [], []
    for line in text.split("\n"):
        d = _DIRECTIVE.match(line)
        if not d:
            if not any(skip):
                chunk.append(line)
            continue
        out.append(_expand("\n".join(chunk), macros))
        chunk = []
        word, rest = d.group(1), d.group(2).strip()
        if word in ("ifdef", "ifndef"):
            skip.append((rest.split()[0] in macros) != (word == "ifdef") if rest else False)
        elif word == "if":
            skip.append(False)
        elif word == "else" and skip:
            skip[-1] = not skip[-1]
        elif word == "endif" and skip:
            skip.pop()
        elif any(skip):
            continue
        elif word == "define":
            m = re.match(r"(\w+)(\(([^)]*)\))?\s*(.*)", rest, re.S)
            if m:
                params = [p.strip() for p in m.group(3).split(",")] if m.group(2) else None
                macros[m.group(1)] = (params, m.group(4))
        elif word == "undef":
            macros.pop(rest, None)
        elif word == "include" and rest.startswith('"'):
            inc = os.path.join(os.path.dirname(path), rest.strip('"'))
            out.append(preprocess(inc, macros, depth + 1))
    out.append(_expand("\n".join(chunk), macros))
    return "\n".join(out)


# -- devicetree ------------------------------------------------------------

@dataclass
class Node:
    name: str
    labels: list[str] = field(default_factory=list)
    props: dict = field(default_factory=dict)
    children: list[Node] = field(default_factory=list)

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()

    def cells(self, prop: str) -> list[str]:
        """The words of a <...> property, all cell lists joined."""
        return [w for v in self.props.get(prop, []) if v.startswith("<")
                for w in _cell_words(v[1:-1])]

    def string(self, prop: str) -> str:
        vals = self.props.get(prop) or [""]
        return vals[0].strip('"') if vals[0].startswith('"') else ""


_TOKEN = re.compile(r'\s*("(?:\\.|[^"\\])*"|<[^>]*>|[{};=,]|[^\s{};=,<>"]+)')


def _cell_words(text: str) -> list[str]:
    """Words of a cell list, keeping parenthesised expressions together."""
    words, depth, cur = [], 0, ""
    for tok in re.findall(r"\(|\)|[^\s()]+|\s+", text):
        if tok.isspace() and depth == 0:
            if cur:
                words.append(cur)
            cur = ""
            continue
        depth += (tok == "(") - (tok == ")")
        cur += tok
    if cur:
        words.append(cur)
    return words


def parse_tree(text: str) -> Node:
    tokens = [m.group(1) for m in _TOKEN.finditer(text) if m.group(1)]
    root = Node("/")
    stack, words, i = [root], [], 0
    while i < len(tokens):
        tok = tokens[i]
        i += 1
        if tok == "{":
            labels = [w[:-1] for w in words if w.endswith(":")]
            names = [w for w in words if not w.endswith(":")]
            node = Node(names[-1] if names else "", labels)
            stack[-1].children.append(node)
            stack.append(node)
            words = []
        elif tok == "}":
            if len(stack) > 1:
                stack.pop()
            words = []
        elif tok == "=":
            name, vals = words[-1] if words else "", []
            while i < len(tokens) and tokens[i] != ";":
                if tokens[i] != ",":
                    vals.append(tokens[i])
                i += 1
            stack[-1].props[name] = vals
            words = []
        elif tok == ";":
            if words and not words[-1].startswith("/"):
                stack[-1].props[words[-1]] = []
            words = []
        else:
            words.append(tok)
    return root


# -- behaviors -------------------------------------------------------------

BUILTIN = {"kp", "trans", "none", "mo", "to", "tog", "sl", "sk", "lt", "mt"}

# ZMK Studio reports behaviors by display name: the built-in ones have their
# own, the ones from the keymap their node name
STUDIO_NAMES = {
    "Key Press": "kp", "Transparent": "trans", "None": "none", "Momentary Layer": "mo",
    "To Layer": "to", "Toggle Layer": "tog", "Sticky Layer": "sl", "Sticky Key": "sk",
    "Layer-Tap": "lt", "Mod-Tap": "mt", "Caps Word": "caps_word", "Key Repeat": "key_repeat",
    "Bluetooth": "bt", "Output Selection": "out", "Underglow": "rgb_ug",
    "External Power": "ext_power", "Studio Unlock": "studio_unlock", "Bootloader": "bootloader",
    "Reset": "sys_reset", "Key Toggle": "kt",
}


def value(expr: str, layers: dict[str, int] | None = None) -> int | None:
    """An expression from a binding: a number, a key name, LS(A), MOD_LSFT|MOD_RSFT."""
    expr = expr.strip()
    while expr.startswith("(") and _args(expr, 0) == ([expr[1:-1]], len(expr)):
        expr = expr[1:-1].strip()
    parts = re.split(r"\|(?![^(]*\))", expr)
    if len(parts) > 1:
        out = 0
        for part in parts:
            v = value(part, layers)
            if v is None:
                return None
            out |= v
        return out
    m = re.fullmatch(r"(\w+)\((.*)\)", expr, re.S)
    if m and m.group(1) in MOD_FUNCS:
        inner = value(m.group(2), layers)
        return None if inner is None else inner | MOD_FUNCS[m.group(1)] << 24
    if re.fullmatch(r"0[xX][0-9a-fA-F]+|\d+", expr):
        return int(expr, 0)
    if layers and expr in layers:
        return layers[expr]
    return KEYS.get(expr, MOD_NAMES.get(expr))


@dataclass
class Behavior:
    compatible: str
    bindings: list[list[str]]
    node: Node


def _split_bindings(words: list[str]) -> list[list[str]]:
    out = []
    for w in words:
        if w.startswith("&"):
            out.append([w[1:]])
        elif out:
            out[-1].append(w)
    return out


class Resolver:
    """Turns a binding (behavior and parameters) into a Key."""

    def __init__(self, behaviors: dict[str, Behavior]):
        self.behaviors = behaviors

    def key(self, name: str, params: list[int | None], depth: int = 0) -> kc.Key:
        p = params + [None, None]
        p1, p2 = p[0], p[1]
        if depth > 8:
            return kc.Key("other", text=name)
        if name == "kp":
            return key_of(p1) if p1 is not None else kc.Key("other", text="kp")
        if name in ("trans", "none"):
            return kc.Key("trns" if name == "trans" else "none")
        if name in ("mo", "to", "tog", "sl"):
            kind = {"mo": "mo", "to": "to", "tog": "tg", "sl": "osl"}[name]
            return kc.Key(kind, layer=p1 if p1 is not None else -1)
        if name == "sk" and p1 is not None and _mod_of(p1):
            return kc.Key("osm", mods=_qmk_mods(_mod_of(p1)))
        if name == "lt" and p1 is not None and p2 is not None:
            tap = key_of(p2)
            return kc.Key("lt", base=tap.base if tap.kind == "basic" else 0, layer=p1)
        if name == "mt" and p1 is not None and p2 is not None:
            tap = key_of(p2)
            return kc.Key("mt", base=tap.base if tap.kind == "basic" else 0,
                          mods=_qmk_mods(_mod_of(p1)))
        b = self.behaviors.get(name)
        if b is None or not b.bindings:
            return kc.Key("other", text=name.replace("_", " ")[:3])
        first = self._sub(b.bindings[0], [], depth)
        if b.compatible == "zmk,behavior-hold-tap" and len(b.bindings) > 1:
            hold = self._sub(b.bindings[0], [p1], depth)
            tap = self._sub(b.bindings[1], [p2], depth)
            base = tap.base if tap.kind == "basic" else 0
            if hold.kind == "mo":
                return kc.Key("lt", base=base, layer=hold.layer, text=tap.text)
            if hold.kind == "basic" and hold.base in kc.MOD_KEYS:
                return kc.Key("mt", base=base, mods=kc.MOD_KEYS[hold.base], text=tap.text)
            return tap
        if b.compatible == "zmk,behavior-mod-morph" and len(b.bindings) > 1:
            mods = value(" ".join(b.node.cells("mods")) or "0") or 0
            if not mods & 0x22:  # only Shift changes what a key types
                return first
            other = self._sub(b.bindings[1], [], depth)
            keep = value(" ".join(b.node.cells("keep-mods")) or "0") or 0
            if keep & 0x22 and other.kind in ("basic", "mods"):
                other = replace(other, kind="mods", mods=other.mods | kc.MOD_SFT)
            text = kc.label_of(first) or kc.label_of(other)
            return replace(first, morph=other, text=text)
        if b.compatible in ("zmk,behavior-tap-dance", "zmk,behavior-sticky-key"):
            # what a single tap or a hold does; layer dances included
            key = self._sub(b.bindings[0], [p1, p2], depth)
            if b.compatible == "zmk,behavior-sticky-key" and key.kind == "basic" \
                    and key.base in kc.MOD_KEYS:
                return kc.Key("osm", mods=kc.MOD_KEYS[key.base])
            return key
        return kc.Key("other", text=name.replace("_", " ")[:3])

    def _sub(self, binding: list[str], params: list, depth: int) -> kc.Key:
        """A binding inside a behavior: its own parameters, else the ones passed in."""
        own = [value(w) for w in binding[1:]]
        return self.key(binding[0], own or params, depth + 1)


# -- the keymap ------------------------------------------------------------

@dataclass
class Config:
    layers: list[list[kc.Key]]
    names: list[str]
    combos: list[tuple[list[int], kc.Key, list[int]]]
    conditional: list[tuple[list[int], int]]
    resolver: Resolver
    raw: list[list[list[str]]]


def read(path: str) -> Config:
    """Parse a .keymap file."""
    root = parse_tree(preprocess(path))
    nodes = list(root.walk())
    behaviors = {}
    for n in nodes:
        compatible = n.string("compatible")
        if compatible.startswith("zmk,behavior-"):
            b = Behavior(compatible, _split_bindings(n.cells("bindings")), n)
            for name in n.labels + [n.name]:
                behaviors[name] = b
    resolver = Resolver(behaviors)
    keymaps = [n for n in nodes if n.string("compatible") == "zmk,keymap"]
    if not keymaps:
        raise ZmkError(f"{path}: no keymap node (compatible = \"zmk,keymap\")")
    layer_nodes = [c for km in keymaps for c in km.children if "bindings" in c.props]
    if not layer_nodes:
        raise ZmkError(f"{path}: the keymap has no layers")
    raw = [_split_bindings(n.cells("bindings")) for n in layer_nodes]
    layers = [[resolver.key(b[0], [value(w) for w in b[1:]]) for b in layer] for layer in raw]
    names = [n.string("display-name") or n.string("label") or n.name.removesuffix("_layer")
             for n in layer_nodes]
    combos = []
    for n in nodes:
        if n.string("compatible") == "zmk,combos":
            for c in n.children:
                pos = [value(w) for w in c.cells("key-positions")]
                bind = _split_bindings(c.cells("bindings"))
                if bind and pos and None not in pos:
                    key = resolver.key(bind[0][0], [value(w) for w in bind[0][1:]])
                    on = [v for v in (value(w) for w in c.cells("layers")) if v is not None]
                    combos.append((pos, key, on))
    conditional = []
    for n in nodes:
        if n.string("compatible") == "zmk,conditional-layers":
            for c in n.children:
                ifs = [value(w) for w in c.cells("if-layers")]
                then = [value(w) for w in c.cells("then-layer")]
                if ifs and then and None not in ifs and then[0] is not None:
                    conditional.append((ifs, then[0]))
    return Config(layers, names, combos, conditional, resolver, raw)


def from_studio(cfg: Config, data: dict) -> tuple[list[list[kc.Key]], list[str]]:
    """Layers and names from a ZMK Studio keymap, with the behaviors of the file.

    data is what studio.read_keymap returns: {"layers": [{"id", "name",
    "bindings": [[behavior id, param1, param2], ...]}], "behaviors": {id: name}}.
    """
    index = {layer["id"]: i for i, layer in enumerate(data["layers"])}
    layer_params = {"mo", "to", "tog", "sl", "lt"}
    layers = []
    for layer in data["layers"]:
        keys = []
        for bid, p1, p2 in layer["bindings"]:
            display = data["behaviors"].get(str(bid), data["behaviors"].get(bid, ""))
            name = STUDIO_NAMES.get(display, display)
            b = cfg.resolver.behaviors.get(name)
            # layer parameters are layer ids in Studio, indexes in the file
            if name in layer_params or (b and b.bindings and b.bindings[0][0] in layer_params):
                p1 = index.get(p1, p1)
            keys.append(cfg.resolver.key(name, [p1, p2]))
        layers.append(keys)
    names = [layer.get("name") or (cfg.names[i] if i < len(cfg.names) else "")
             for i, layer in enumerate(data["layers"])]
    return layers, names
