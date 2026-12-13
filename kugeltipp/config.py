"""Where kugeltipp keeps its files, and the few settings remembered between runs.

Everything worth keeping is under ~/.config/kugeltipp, so it can be versioned.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys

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
        # indented and sorted, so that a versioned copy diffs line by line
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def save(cfg: dict) -> None:
    try:
        write_json(CONFIG_FILE, cfg)
    except OSError:
        pass


def _local_name() -> str:
    """On macOS the host name follows the network; the local name does not."""
    if sys.platform != "darwin":
        return ""
    try:
        return subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True,
                              text=True, timeout=2).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def machine() -> str:
    """A name for this computer, used as the file name of its progress."""
    name = os.environ.get("KUGELTIPP_MACHINE") or _local_name() or socket.gethostname()
    name = name.split(".")[0]
    return re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-") or "machine"


def stats_file(profile: str) -> str:
    """This computer's progress file for a profile.

    Progress lives under the config directory so that it can be versioned with
    the other dotfiles. Every computer writes its own file next to the others,
    so syncing with git never conflicts; the engine merges them when loading.
    """
    path = os.path.join(CONFIG_DIR, "progress", profile, machine() + ".json")
    old = os.path.join(DATA_DIR, "stats", profile + ".json")
    if not os.path.isfile(path) and os.path.isfile(old):
        # progress from before, when it lived in the data directory; the
        # folder may already be there, synced from another computer
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            shutil.copyfile(old, path)
        except OSError:
            pass
    return path


def keymap_cache(keyboard: str) -> str:
    return os.path.join(CONFIG_DIR, "keymaps", keyboard + ".json")
