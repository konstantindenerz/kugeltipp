"""Where kugeltipp keeps its files, and the few settings remembered between runs."""
from __future__ import annotations

import json
import os

CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME",
                                         os.path.expanduser("~/.config")), "kugeltipp")
DATA_DIR = os.path.join(os.environ.get("XDG_DATA_HOME",
                                       os.path.expanduser("~/.local/share")), "kugeltipp")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")


def load() -> dict:
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        return {}
    return cfg if isinstance(cfg, dict) else {}


def write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def save(cfg: dict) -> None:
    try:
        write_json(CONFIG_FILE, cfg)
    except OSError:
        pass


def stats_file(profile: str) -> str:
    return os.path.join(DATA_DIR, "stats", profile + ".json")


def keymap_cache(keyboard: str) -> str:
    return os.path.join(CONFIG_DIR, "keymaps", keyboard + ".json")
