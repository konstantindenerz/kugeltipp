import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from kugeltipp import __main__ as cli
from kugeltipp import config, keyboards, zmk
from kugeltipp.keymap import Keymap, KeymapError

KEYMAP = """
#include <behaviors.dtsi>
#include <dt-bindings/zmk/keys.h>

#define BASE 0
#define NAV 1
#define SYM 2
#define TRI 3

#include "morph.dtsi"

/ {
    behaviors {
        hl: hold_layer {
            compatible = "zmk,behavior-hold-tap";
            #binding-cells = <2>;
            bindings = <&mo>, <&kp>;
        };
        td_s: td_shift {
            compatible = "zmk,behavior-tap-dance";
            #binding-cells = <0>;
            bindings = <&kp LSHFT>, <&kp CAPS>;   // a tap dance into Caps
        };
    };

    combos {
        compatible = "zmk,combos";
        tilde { key-positions = <0 1>; bindings = <&kp TILDE>; };
    };

    conditional_layers {
        compatible = "zmk,conditional-layers";
        tri { if-layers = <NAV SYM>; then-layer = <TRI>; };
    };

    keymap {
        compatible = "zmk,keymap";
        base {
            display-name = "Base";
            bindings = <&kp A  &cm  &td_s  &hl NAV SPACE  &mo SYM  &kp LS(B)>;
        };
        nav { bindings = <&kp N1  &trans  &trans  &trans  &mo SYM  &none>; };
        sym {
            display-name = "Sym";
            bindings = <&kp EXCL  &trans  &trans  &mo NAV  &trans  &none>;
        };
        /* only with nav and sym held */
        tri { bindings = <&kp Q  &trans  &trans  &trans  &trans  &custom_thing>; };
    };
};
"""

MORPH = """
#define MORPH(name, a, b) \\
    name: name { compatible = "zmk,behavior-mod-morph"; #binding-cells = <0>; \\
                 bindings = <&kp a>, <&kp b>; mods = <(MOD_LSFT|MOD_RSFT)>; };
/ { behaviors { MORPH(cm, COMMA, SEMI) }; };
"""

LAYOUT = {"name": "tiny", "layouts": {"default": {"layout": [
    {"row": 0, "col": c, "x": x, "y": 0} for c, x in enumerate((0, 1, 2, 5, 6, 7))]}}}


def write_config(d: str) -> str:
    path = os.path.join(d, "tiny.keymap")
    for name, text in (("tiny.keymap", KEYMAP), ("morph.dtsi", MORPH)):
        with open(os.path.join(d, name), "w") as f:
            f.write(text)
    with open(os.path.join(d, "tiny.json"), "w") as f:
        json.dump(LAYOUT, f)
    return path


class Parse(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = write_config(self.dir)
        self.cfg = zmk.read(self.path)
        self.kb = keyboards.load(os.path.join(self.dir, "tiny.json"))
        self.km = Keymap.from_zmk(self.kb, self.cfg)

    def test_layers_and_names(self):
        self.assertEqual(self.cfg.names, ["Base", "nav", "Sym", "tri"])
        self.assertEqual([len(layer) for layer in self.cfg.layers], [6] * 4)
        self.assertEqual(self.cfg.conditional, [([1, 2], 3)])

    def test_keys(self):
        r = self.km.reach
        self.assertEqual((r["a"].pos, r["a"].layer), (0, 0))
        self.assertEqual(r["A"].shift, 2, "the tap dance holds Shift")
        self.assertEqual(r[" "].pos, 3, "tap of the hold-tap")
        self.assertEqual((r["B"].pos, r["B"].shift), (5, -1), "LS(B) types B by itself")

    def test_mod_morph_from_a_macro(self):
        r = self.km.reach
        self.assertEqual((r[","].pos, r[","].shift), (1, -1))
        self.assertEqual((r[";"].pos, r[";"].shift), (1, 2))
        self.assertNotIn("<", r)

    def test_layers_are_reached(self):
        r = self.km.reach
        self.assertEqual((r["1"].layer, r["1"].holds), (1, [3]))
        self.assertEqual((r["!"].layer, r["!"].holds), (2, [4]))
        self.assertEqual((r["q"].layer, sorted(r["q"].holds)), (3, [3, 4]))
        self.assertEqual(self.km.layer_name(2), "Sym")
        self.assertEqual(self.km.labels(0)[3], "␣")
        self.assertEqual(self.km.labels(0)[4], "Sym")

    def test_combo(self):
        r = self.km.reach["~"]
        self.assertEqual((r.pos, r.combo, r.layer), (0, [1], 0))

    def test_unknown_behavior_keeps_its_name(self):
        self.assertEqual(self.km.labels(3)[5], "cus")

    def test_wrong_keyboard(self):
        kb = keyboards.load("sweep")
        with self.assertRaises(KeymapError):
            Keymap.from_zmk(kb, self.cfg)

    def test_values(self):
        self.assertEqual(zmk.value("LC(LG(SPACE))"), 0x09_07_002C)
        self.assertEqual(zmk.value("(MOD_LSFT|MOD_RSFT)"), 0x22)
        self.assertIsNone(zmk.value("BT_SEL"))

    def test_studio_overlay(self):
        ids = {1: "Key Press", 2: "Transparent", 7: "hold_layer", 9: "Momentary Layer"}
        kp_c = 0x07_0006
        layers = [{"id": i + 10, "name": n, "bindings": [[2, 0, 0]] * 6}
                  for i, n in enumerate(("Mine", "", "", ""))]
        layers[0]["bindings"] = [[1, kp_c, 0], [2, 0, 0], [2, 0, 0], [7, 11, 0x07_002C],
                                 [9, 12, 0], [2, 0, 0]]
        km = Keymap.from_zmk(self.kb, self.cfg, studio={"layers": layers, "behaviors": ids},
                             source="studio")
        self.assertEqual(km.reach["c"].pos, 0)
        self.assertNotIn("a", km.reach)
        self.assertEqual(km.layer_name(0), "Mine")
        self.assertEqual(km.layer_name(2), "Sym", "empty names come from the file")
        self.assertEqual(km.keys[0][3].layer, 1, "Studio layer ids become indexes")


class Cli(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp()
        for p in (mock.patch.object(config, "CONFIG_DIR", os.path.join(tmp, "config")),
                  mock.patch.object(config, "CONFIG_FILE",
                                    os.path.join(tmp, "config", "config.json"))):
            p.start()
            self.addCleanup(p.stop)
        self.path = write_config(tmp)

    def run_cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(list(argv))
        return code, out.getvalue()

    def test_layout_next_to_the_keymap(self):
        code, out = self.run_cli("keymap", "--no-usb", "--host", "us", "--zmk", self.path)
        self.assertEqual(code, 0)
        self.assertIn("keymap: file", out)
        self.assertIn("Layer 2 Sym  (hold Sym)", out)

    def test_remembered(self):
        self.run_cli("keymap", "--no-usb", "--zmk", self.path)
        self.assertEqual(config.load()["zmk"], {"tiny": self.path})
        _, out = self.run_cli("keymap", "--no-usb")
        self.assertIn("keymap: file", out)

    def test_does_not_ask_without_a_terminal(self):
        with mock.patch("builtins.input") as ask:
            self.run_cli("keymap", "--zmk", self.path)
        ask.assert_not_called()

    def test_studio_asked_once(self):
        layers = [{"id": i, "name": "", "bindings": [[2, 0, 0]] * 6} for i in range(4)]
        layers[0]["bindings"] = [[1, 0x07_0006, 0]] + [[2, 0, 0]] * 5
        data = {"layers": layers, "behaviors": {1: "Key Press", 2: "Transparent"}}
        with mock.patch("sys.stdin.isatty", return_value=True), \
                mock.patch("builtins.input", return_value="y") as ask, \
                mock.patch.object(cli, "wait_for_studio", return_value=data):
            _, out = self.run_cli("keymap", "--zmk", self.path)
            self.assertIn("keymap: studio", out)
            self.assertEqual(config.load()["studio"], {"tiny": True})
            # later starts neither ask nor talk to the keyboard
            ask.reset_mock()
            _, out = self.run_cli("keymap")
            ask.assert_not_called()
            self.assertIn("keymap: cache", out)

    def test_studio_declined(self):
        with mock.patch("sys.stdin.isatty", return_value=True), \
                mock.patch("builtins.input", return_value="n"), \
                mock.patch.object(cli, "wait_for_studio") as wait:
            _, out = self.run_cli("keymap", "--zmk", self.path)
        wait.assert_not_called()
        self.assertIn("keymap: file", out)


if __name__ == "__main__":
    unittest.main()
