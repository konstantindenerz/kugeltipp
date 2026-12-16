"""kugeltipp - adaptive typing trainer for the terminal."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

from . import config, engine, keyboards, keymap, layouts, via, zmk
from . import keycodes as kc


def connected(use_usb: bool) -> list[keyboards.Keyboard]:
    """Known keyboards that are plugged in, each once."""
    out: list[keyboards.Keyboard] = []
    if use_usb:
        for dev in via.find_devices():
            kb = keyboards.by_usb(dev.vid, dev.pid)
            if kb and kb.name not in [k.name for k in out]:
                out.append(kb)
    return out


def pick_keyboard(arg: str | None, cfg: dict, use_usb: bool) -> keyboards.Keyboard:
    """--keyboard, else a plugged in keyboard (the remembered one first), else
    the remembered one, else a plain 60% board."""
    if arg:
        return keyboards.load(arg)
    plugged = connected(use_usb)
    for kb in plugged:
        if kb.name == cfg.get("keyboard"):
            return kb
    if plugged:
        return plugged[0]
    if cfg.get("keyboard"):
        try:
            return keyboards.load(cfg["keyboard"])
        except keyboards.KeyboardError:
            pass
    return keyboards.load("ansi-60")


def next_keyboard(current: str, cfg: dict,
                  use_usb: bool) -> tuple[str, keyboards.Keyboard]:
    """The keyboard after the one named current, and how to load it again:
    plugged in ones first, then the remembered one (maybe a file), then all
    known ones. Each keyboard comes once."""
    cycle: list[tuple[str, keyboards.Keyboard]] = []
    for src in [k.name for k in connected(use_usb)] + [cfg.get("keyboard") or ""] \
            + keyboards.names():
        if not src:
            continue
        try:
            kb = keyboards.load(src)
        except keyboards.KeyboardError:
            continue
        if kb.name not in [k.name for _, k in cycle]:
            cycle.append((src, kb))
    names = [k.name for _, k in cycle]
    if current not in names:
        return cycle[0]
    return cycle[(names.index(current) + 1) % len(cycle)]


def apply_args(eng: engine.Engine, args) -> None:
    """Settings given on the command line, for every keyboard of this run."""
    if args.lang:
        eng.lang = args.lang
    if args.track:
        eng.track = args.track
    if args.target:
        eng.target_wpm = max(10, min(120, args.target))
    if args.goal:
        eng.goal_min = max(1, min(240, args.goal))


def layout_for(kb: keyboards.Keyboard, arg: str | None, cfg: dict) -> str:
    """The letter layout for kb: --layout, else the one remembered for kb."""
    layout = arg or (cfg.get("layouts") or {}).get(kb.name) or cfg.get("layout")
    return layout if layout in layouts.LAYOUTS else "qwerty"


def zmk_file(kb: keyboards.Keyboard, args, cfg: dict) -> str:
    """The ZMK keymap for kb: --zmk, else the one remembered for kb."""
    if args.zmk:
        return os.path.abspath(os.path.expanduser(args.zmk))
    return (cfg.get("zmk") or {}).get(kb.name, "")


def zmk_layout(path: str) -> str:
    """The physical layout that zmk-config keeps next to a keymap, if there is one."""
    json_file = os.path.splitext(path)[0] + ".json"
    return json_file if os.path.isfile(json_file) else ""


def unlock_hint(km: keymap.Keymap, cfg: zmk.Config) -> str:
    """Where &studio_unlock is, from the file."""
    for layer, bindings in enumerate(cfg.raw):
        for pos, b in enumerate(bindings):
            if b[0] == "studio_unlock" and layer in km.paths:
                base = km.labels(0)
                holds = [km.layer_name(layer)] if layer else []
                return " + ".join(holds + [base[pos] or f"key {pos}"])
    return "the Studio Unlock key"


def wait_for_studio(kb: keyboards.Keyboard, hint: str, secs: float = 60) -> dict:
    """The keymap from ZMK Studio, waiting for the keyboard to be plugged in and unlocked."""
    from . import studio
    told = ""
    end = time.monotonic() + secs
    while time.monotonic() < end:
        ports = studio.find_ports(kb.usb or [studio.ZMK_USB])
        try:
            if not ports:
                raise studio.StudioError("Connect the keyboard over USB. On a split board only "
                                         "the central half answers; a Y cable with both halves "
                                         "plugged in carries power only.")
            return studio.read_keymap(ports[0])
        except studio.Locked:
            msg = f"Unlock the keyboard: press {hint}."
        except studio.StudioError as e:
            msg = str(e)
        if msg != told:
            print(f"{msg}  (Ctrl-C skips)", file=sys.stderr)
            told = msg
        time.sleep(0.5)
    raise studio.StudioError(f"no keymap from ZMK Studio ({told.rstrip('.')})")


def zmk_keymap(kb: keyboards.Keyboard, path: str, host: str, cfg: dict,
               ask: bool) -> keymap.Keymap:
    """From the ZMK config file, with the changes made in ZMK Studio on top if
    the user wants them. They are read from the keyboard only when asked, that
    is when --zmk is given; every other start uses the copy read then."""
    from . import studio
    try:
        conf = zmk.read(path)
    except zmk.ZmkError as e:
        raise keymap.KeymapError(str(e)) from None
    km = keymap.Keymap.from_zmk(kb, conf, host)
    wanted = bool((cfg.get("studio") or {}).get(kb.name))
    cache = config.keymap_cache(kb.name + ".studio")
    err = ""
    if ask:
        try:
            answer = input("Read the changes made in ZMK Studio from the keyboard over USB? "
                           "[y/N] ")
        except EOFError:
            answer = ""
        wanted = answer.strip().lower() in ("y", "yes", "j", "ja")
        cfg["studio"] = {**(cfg.get("studio") or {}), kb.name: wanted}
        config.save(cfg)
        if wanted:
            try:
                data = wait_for_studio(kb, unlock_hint(km, conf))
                try:
                    config.write_json(cache, data)
                except OSError:
                    pass
                return keymap.Keymap.from_zmk(kb, conf, host, studio=data, source="studio")
            except studio.StudioError as e:
                err = str(e)
            except KeyboardInterrupt:
                err = "skipped"
    if not wanted:
        return km
    try:
        with open(cache, encoding="utf-8") as f:
            km = keymap.Keymap.from_zmk(kb, conf, host, studio=json.load(f), source="cache")
    except (OSError, ValueError, KeyError, TypeError):
        err = err or "nothing read from ZMK Studio yet, start once with --zmk"
    if err:
        km.error = err
        print(f"kugeltipp: {err}, using the keymap from {km.source}", file=sys.stderr)
    return km


def session(kb: keyboards.Keyboard, cfg: dict, args) -> tuple[keymap.Keymap, engine.Engine]:
    """Keymap and progress of one keyboard."""
    layout = layout_for(kb, args.layout, cfg)
    host = args.host or cfg.get("host") or keymap.detect_host()
    zmk_path = zmk_file(kb, args, cfg)
    if zmk_path:
        ask = bool(args.zmk) and not args.no_usb and args.command in ("train", "keymap") \
            and sys.stdin.isatty()
        km = zmk_keymap(kb, zmk_path, host, cfg, ask)
    elif args.layout:
        km = keymap.Keymap.builtin(kb, layout, host)
    else:
        km = keymap.load(kb, layout, not args.no_usb, host)
    profile = kb.name if km.source != "builtin" else f"{kb.name}-{layout}"
    return km, engine.Engine(set(km.reach), config.stats_file(profile))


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
    ap.add_argument("--zmk", metavar="FILE",
                    help="the .keymap of a ZMK keyboard, from your zmk-config")
    ap.add_argument("--no-usb", action="store_true", help="do not talk to the keyboard")
    args = ap.parse_args(argv)
    if args.zmk and not args.keyboard:
        args.keyboard = zmk_layout(args.zmk) or None

    if args.command == "keyboards":
        list_keyboards()
        return 0

    cfg = config.load()
    try:
        kb = pick_keyboard(args.keyboard, cfg, not args.no_usb)
        km, eng = session(kb, cfg, args)
    except (keyboards.KeyboardError, keymap.KeymapError) as e:
        print(f"kugeltipp: {e}", file=sys.stderr)
        return 1

    # remember the choice, and a keyboard found on USB for runs without it
    if args.keyboard or args.layout or args.host or args.zmk or km.source == "usb":
        new = dict(cfg)
        new["keyboard"] = args.keyboard or kb.name
        if args.zmk:
            new["zmk"] = {**(cfg.get("zmk") or {}), kb.name: zmk_file(kb, args, cfg)}
        if args.layout:
            new["layouts"] = {**(cfg.get("layouts") or {}), kb.name: args.layout}
        if args.host:
            new["host"] = args.host
        if new != cfg:
            cfg = new
            config.save(cfg)

    if args.command == "keymap":
        print(km.dump())
        if km.error:
            print(f"\nnote: {km.error}", file=sys.stderr)
        return 0

    apply_args(eng, args)

    if args.command == "stats":
        print_stats(eng)
        return 0

    if not sys.stdout.isatty():
        print("kugeltipp needs a terminal.", file=sys.stderr)
        return 1
    from . import ui
    # K in the menu switches to the next keyboard; the others come back here
    while ui.run(eng, km) == "keyboard":
        try:
            src, kb = next_keyboard(kb.name, cfg, not args.no_usb)
            args.layout = args.zmk = None
            km, eng = session(kb, cfg, args)
        except (keyboards.KeyboardError, keymap.KeymapError) as e:
            print(f"kugeltipp: {e}", file=sys.stderr)
            return 1
        apply_args(eng, args)
        cfg["keyboard"] = src
        config.save(cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
