"""Read the keymap from a keyboard over VIA raw HID. Only read commands are sent."""
from __future__ import annotations

import glob
import os
import select
from dataclasses import dataclass

REPORT = 32

CMD_PROTOCOL_VERSION = 0x01
CMD_LAYER_COUNT = 0x11
CMD_KEYMAP_BUFFER = 0x12
# report descriptor of the QMK raw HID interface: usage page 0xFF60, usage 0x61
RAW_USAGE = bytes([0x06, 0x60, 0xFF, 0x09, 0x61])


class ViaError(Exception):
    pass


@dataclass(frozen=True)
class Device:
    path: str
    vid: int
    pid: int
    name: str


def find_devices() -> list[Device]:
    """All hidraw nodes that expose a raw HID interface."""
    found = []
    for sysdir in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        try:
            with open(os.path.join(sysdir, "device", "uevent")) as f:
                uevent = dict(line.split("=", 1) for line in f.read().splitlines() if "=" in line)
            with open(os.path.join(sysdir, "device", "report_descriptor"), "rb") as f:
                desc = f.read()
        except OSError:
            continue
        if not desc.startswith(RAW_USAGE):
            continue
        parts = uevent.get("HID_ID", "").split(":")
        try:
            vid, pid = int(parts[1], 16), int(parts[2], 16)
        except (IndexError, ValueError):
            continue
        found.append(Device("/dev/" + os.path.basename(sysdir), vid, pid,
                            uevent.get("HID_NAME", "")))
    return found


def find_device(ids) -> Device | None:
    ids = set(ids)
    for dev in find_devices():
        if (dev.vid, dev.pid) in ids:
            return dev
    return None


class Via:
    def __init__(self, path: str):
        self.path = path
        try:
            self.fd = os.open(path, os.O_RDWR)
        except PermissionError as e:
            raise ViaError(f"no access to {path} (udev rule missing?)") from e
        except OSError as e:
            raise ViaError(f"{path}: {e}") from e

    def close(self) -> None:
        os.close(self.fd)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def xfer(self, payload: bytes, timeout: float = 1.0) -> bytes:
        # hidraw wants the report id in front, 0 for unnumbered reports
        os.write(self.fd, b"\x00" + payload.ljust(REPORT, b"\x00"))
        for _ in range(8):
            ready, _, _ = select.select([self.fd], [], [], timeout)
            if not ready:
                raise ViaError("timeout, keyboard does not answer")
            resp = os.read(self.fd, REPORT)
            if resp and resp[0] == payload[0]:
                return resp
        raise ViaError("unexpected answer from keyboard")

    def protocol_version(self) -> int:
        r = self.xfer(bytes([CMD_PROTOCOL_VERSION]))
        return (r[1] << 8) | r[2]

    def layer_count(self) -> int:
        return self.xfer(bytes([CMD_LAYER_COUNT]))[1]

    def keymap_buffer(self, offset: int, size: int) -> bytes:
        out = bytearray()
        while size > 0:
            n = min(size, 28)
            r = self.xfer(bytes([CMD_KEYMAP_BUFFER, offset >> 8, offset & 0xFF, n]))
            out += r[4:4 + n]
            offset += n
            size -= n
        return bytes(out)


def parse_keymap(buf: bytes, layers: int, rows: int, cols: int) -> list:
    """Split the raw buffer into layers[layer][row][col]."""
    per_layer = rows * cols * 2
    if len(buf) < layers * per_layer:
        raise ViaError("keymap buffer too short")
    out = []
    for layer in range(layers):
        base = layer * per_layer
        out.append([[(buf[i] << 8) | buf[i + 1]
                     for i in range(base + r * cols * 2, base + (r + 1) * cols * 2, 2)]
                    for r in range(rows)])
    return out


def read_keymap(dev: Device, rows: int, cols: int) -> dict:
    # VIA cannot tell us the matrix size, the caller has to know it
    with Via(dev.path) as v:
        protocol = v.protocol_version()
        layers = v.layer_count()
        if not 1 <= layers <= 32:
            raise ViaError(f"implausible layer count {layers}")
        buf = v.keymap_buffer(0, layers * rows * cols * 2)
    return {"vid": dev.vid, "pid": dev.pid, "protocol": protocol,
            "layers": parse_keymap(buf, layers, rows, cols)}
