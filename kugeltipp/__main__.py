"""kugeltipp - adaptive typing trainer for the terminal."""
from __future__ import annotations

import argparse
import sys

from . import config, engine, keyboards, keymap, layouts, via
from . import keycodes as kc


def pick_keyboard(arg: str | None, cfg: dict, use_usb: bool) -> keyboards.Keyboard:
    if arg:
        return keyboards.load(arg)
    if cfg.get("keyboard"):
        try:
            return keyboards.load(cfg["keyboard"])
        except keyboards.KeyboardError:
            pass
    if use_usb:
        for dev in via.find_devices():
            kb = keyboards.by_usb(dev.vid, dev.pid)
            if kb:
                return kb
    return keyboards.load("ansi-60")


def list_keyboards() -> None:
    for name in keyboards.names():
        try:
            kb = keyboards.load(name)
        except keyboards.KeyboardError as e:
            print(f"{name:12} {e}")
            continue
        usb = ", ".join(f"{v:04x}:{p:04x}" for v, p in kb.usb) or "-"
        print(f"{name:12} {kb.title:18} {len(kb.keys):3} keys   usb {usb}")
    devices = via.find_devices()
    if devices:
        print("\nConnected keyboards with raw HID:")
    for dev in devices:
        kb = keyboards.by_usb(dev.vid, dev.pid)
        print(f"  {dev.path}  {dev.vid:04x}:{dev.pid:04x}  {dev.name}"
              f"  ({kb.name if kb else 'no definition'})")
        try:
            via.Via(dev.path).close()
        except via.ViaError:
            print("    not readable, add this udev rule:\n"
                  f'    KERNEL=="hidraw*", ATTRS{{idVendor}}=="{dev.vid:04x}", '
                  f'ATTRS{{idProduct}}=="{dev.pid:04x}", TAG+="uaccess"')


def print_stats(eng: engine.Engine) -> None:
    print(f"language {eng.lang}, target {eng.target_wpm} WPM, {len(eng.history)} lessons")
    secs, lessons = eng.today()
    print(f"today {secs / 60:.0f}/{eng.goal_min} min in {lessons} lessons, "
          f"streak {eng.streak()} days")
    for track in engine.TRACKS:
        active = eng.active(track)
        best = eng.best.get(f"{eng.lang}/{track}", 0.0)
        print(f"\n{engine.TRACK_NAMES[track]}: level {eng.level(track)}, "
              f"{len(active)}/{len(eng.chain(track))} unlocked"
              + (f", best {best:.1f} WPM" if best else ""))
        for unit in active:
            s = eng.stats.get(unit)
            if s:
                print(f"  {unit}  {s.ms:6.0f} ms  errors {s.err * 100:4.1f}%  "
                      f"hits {s.hits:5d}  confidence {eng.confidence(unit) * 100:3.0f}%")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="kugeltipp", description=__doc__)
    ap.add_argument("command", nargs="?", default="train",
                    choices=("train", "keymap", "stats", "keyboards"),
                    help="train (default), keymap (print all layers), stats, "
                         "keyboards (list known and connected keyboards)")
    ap.add_argument("--keyboard", metavar="NAME|FILE",
                    help="keyboard definition, see 'kugeltipp keyboards'")
    ap.add_argument("--layout", choices=sorted(layouts.LAYOUTS),
                    help="letter layout when the keymap is not read from the keyboard")
    ap.add_argument("--host", choices=sorted(kc.HOST_MAPS),
                    help="keyboard layout set in the OS")
    ap.add_argument("--lang", choices=engine.LANGS, help="language of the practice text")
    ap.add_argument("--track", choices=engine.TRACKS, help="what to practise")
    ap.add_argument("--target", type=int, metavar="WPM", help="target speed (10-120)")
    ap.add_argument("--goal", type=int, metavar="MIN", help="daily goal in minutes (1-240)")
    ap.add_argument("--no-usb", action="store_true", help="do not talk to the keyboard")
    args = ap.parse_args(argv)

    if args.command == "keyboards":
        list_keyboards()
        return 0

    cfg = config.load()
    try:
        kb = pick_keyboard(args.keyboard, cfg, not args.no_usb)
        layout = args.layout or cfg.get("layout")
        if layout not in layouts.LAYOUTS:
            layout = "qwerty"
        host = args.host or cfg.get("host") or keymap.detect_host()
        if args.layout:
            km = keymap.Keymap.builtin(kb, layout, host)
        else:
            km = keymap.load(kb, layout, not args.no_usb, host)
    except (keyboards.KeyboardError, keymap.KeymapError) as e:
        print(f"kugeltipp: {e}", file=sys.stderr)
        return 1

    # also remember a keyboard that was found on USB, for runs without it
    if args.keyboard or args.layout or args.host or (km.source == "usb" and not cfg):
        cfg.update(keyboard=args.keyboard or cfg.get("keyboard") or kb.name, layout=layout)
        if args.host:
            cfg["host"] = args.host
        config.save(cfg)

    if args.command == "keymap":
        print(km.dump())
        if km.error:
            print(f"\nnote: {km.error}", file=sys.stderr)
        return 0

    profile = kb.name if km.source != "builtin" else f"{kb.name}-{layout}"
    eng = engine.Engine(set(km.reach), config.stats_file(profile))
    if args.lang:
        eng.lang = args.lang
    if args.track:
        eng.track = args.track
    if args.target:
        eng.target_wpm = max(10, min(120, args.target))
    if args.goal:
        eng.goal_min = max(1, min(240, args.goal))

    if args.command == "stats":
        print_stats(eng)
        return 0

    if not sys.stdout.isatty():
        print("kugeltipp needs a terminal.", file=sys.stderr)
        return 1
    from . import ui
    ui.run(eng, km)
    return 0


if __name__ == "__main__":
    sys.exit(main())
