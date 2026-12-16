"""Read the keymap from a ZMK keyboard over USB serial, the way ZMK Studio does.

Only read requests are sent: lock state, keymap and the names of the
behaviors. The keyboard has to be unlocked with its &studio_unlock key.

Messages are protobuf (zmk-studio-messages), framed by SOF/EOF bytes with an
escape byte in front of any of the three inside the payload. The few fields
needed are encoded and decoded by hand.
"""
from __future__ import annotations

import glob
import os
import re
import select
import subprocess
import sys
import termios
import time
import tty

SOF, ESC, EOF = 0xAB, 0xAC, 0xAD
# ZMK's default USB id, used by most ZMK keyboards
ZMK_USB = (0x1D50, 0x615E)

UNLOCK_REQUIRED = 1


class StudioError(Exception):
    pass


class Locked(StudioError):
    pass


# -- protobuf, just enough -------------------------------------------------

def _varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def encode(fields: list[tuple[int, int | bytes | list]]) -> bytes:
    """[(field number, int | bytes | nested fields)] as protobuf."""
    out = bytearray()
    for num, val in fields:
        if isinstance(val, int):
            out += _varint(num << 3) + _varint(val)
        else:
            data = encode(val) if isinstance(val, list) else val
            out += _varint(num << 3 | 2) + _varint(len(data)) + data
    return bytes(out)


def decode(buf: bytes) -> dict[int, list]:
    """{field number: [int | bytes, ...]}; nested messages stay bytes."""
    out: dict[int, list] = {}
    i = 0

    def varint() -> int:
        nonlocal i
        n = shift = 0
        while True:
            if i >= len(buf):
                raise StudioError("truncated message")
            b = buf[i]
            i += 1
            n |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                return n

    while i < len(buf):
        key = varint()
        num, wire = key >> 3, key & 7
        if wire == 0:
            val = varint()
        elif wire == 2:
            size = varint()
            val = bytes(buf[i:i + size])
            i += size
        elif wire in (1, 5):
            size = 8 if wire == 1 else 4
            val = int.from_bytes(buf[i:i + size], "little")
            i += size
        else:
            raise StudioError(f"unknown wire type {wire}")
        out.setdefault(num, []).append(val)
    return out


def _first(msg: dict, num: int, default=None):
    return msg.get(num, [default])[0]


def _varints(vals: list) -> list[int]:
    """A repeated varint field, packed or not."""
    out = []
    for v in vals:
        if isinstance(v, int):
            out.append(v)
            continue
        n = shift = 0
        for b in v:
            n |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                out.append(n)
                n = shift = 0
    return out


def _zigzag(n: int) -> int:
    return (n >> 1) ^ -(n & 1)


# -- framing ---------------------------------------------------------------

def frame(payload: bytes) -> bytes:
    out = bytearray([SOF])
    for b in payload:
        if b in (SOF, ESC, EOF):
            out.append(ESC)
        out.append(b)
    out.append(EOF)
    return bytes(out)


class Unframer:
    """Collects bytes and hands out complete payloads."""

    def __init__(self):
        self.buf: bytearray | None = None
        self.escaped = False

    def feed(self, data: bytes) -> list[bytes]:
        done = []
        for b in data:
            if self.buf is None:
                if b == SOF:
                    self.buf = bytearray()
            elif self.escaped:
                self.buf.append(b)
                self.escaped = False
            elif b == ESC:
                self.escaped = True
            elif b == EOF:
                done.append(bytes(self.buf))
                self.buf = None
            elif b == SOF:
                self.buf = bytearray()
            else:
                self.buf.append(b)
        return done


# -- finding the keyboard --------------------------------------------------

def find_ports(ids: list[tuple[int, int]]) -> list[str]:
    """Serial ports of USB devices with one of these ids. Nothing else is opened."""
    ids = set(ids)
    found = []
    if sys.platform == "darwin":
        try:
            out = subprocess.run(["ioreg", "-r", "-c", "IOUSBHostDevice", "-l", "-w0"],
                                 capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return []
        return ioreg_ports(out, ids)
    for tty_dir in sorted(glob.glob("/sys/class/tty/ttyACM*")):
        dev = os.path.dirname(os.path.realpath(os.path.join(tty_dir, "device")))
        try:
            with open(os.path.join(dev, "idVendor")) as f:
                vid = int(f.read(), 16)
            with open(os.path.join(dev, "idProduct")) as f:
                pid = int(f.read(), 16)
        except (OSError, ValueError):
            continue
        if (vid, pid) in ids:
            found.append("/dev/" + os.path.basename(tty_dir))
    return found


def ioreg_ports(out: str, ids: set[tuple[int, int]]) -> list[str]:
    """Serial ports in the output of ioreg -r -c IOUSBHostDevice -l."""
    found = []
    # one block per USB device, hubs included: its properties, then its
    # interfaces and serial ports, up to the next device
    for block in re.split(r"^(?=[ |]*\+-o .*<class IOUSBHostDevice)", out, flags=re.M):
        vid = re.search(r'"idVendor" = (\d+)', block)
        pid = re.search(r'"idProduct" = (\d+)', block)
        if vid and pid and (int(vid.group(1)), int(pid.group(1))) in ids:
            found += re.findall(r'"IOCalloutDevice" = "([^"]+)"', block)
    return found


# -- talking ---------------------------------------------------------------

class Studio:
    def __init__(self, path: str):
        self.path = path
        try:
            self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY)
        except OSError as e:
            raise StudioError(f"{path}: {e.strerror}"
                              + (" (is zmk.studio open in a browser?)"
                                 if e.errno == 16 else "")) from None
        try:
            tty.setraw(self.fd)
            termios.tcflush(self.fd, termios.TCIOFLUSH)
        except termios.error:
            pass
        self.unframer = Unframer()
        self.next_id = 1

    def close(self) -> None:
        os.close(self.fd)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def call(self, subsystem: int, request: list, timeout: float = 2.0) -> dict:
        """Send a request, return the decoded subsystem response."""
        rid = self.next_id
        self.next_id += 1
        os.write(self.fd, frame(encode([(1, rid), (subsystem, request)])))
        end = time.monotonic() + timeout
        while (left := end - time.monotonic()) > 0:
            ready, _, _ = select.select([self.fd], [], [], left)
            if not ready:
                break
            for payload in self.unframer.feed(os.read(self.fd, 4096)):
                resp = decode(payload)
                if 1 not in resp:
                    continue  # a notification
                rr = decode(resp[1][0])
                if _first(rr, 1, 0) != rid:
                    continue
                if 2 in rr:
                    err = _first(decode(rr[2][0]), 2, 0)
                    if err == UNLOCK_REQUIRED:
                        raise Locked("the keyboard is locked")
                    raise StudioError(f"keyboard answered with error {err}")
                if subsystem not in rr:
                    raise StudioError("unexpected answer from keyboard")
                return decode(rr[subsystem][0])
        raise StudioError("timeout, keyboard does not answer")

    def unlocked(self) -> bool:
        # LOCKED is 0, which protobuf leaves out
        return _first(self.call(3, [(2, 1)]), 2, 0) == 1

    def keymap(self) -> list[dict]:
        km = decode(_first(self.call(5, [(1, 1)]), 1, b""))
        layers = []
        for raw in km.get(1, []):
            layer = decode(raw)
            bindings = []
            for b in layer.get(3, []):
                b = decode(b)
                bindings.append([_zigzag(_first(b, 1, 0)), _first(b, 2, 0), _first(b, 3, 0)])
            layers.append({"id": _first(layer, 1, 0),
                           "name": _first(layer, 2, b"").decode("utf-8", "replace"),
                           "bindings": bindings})
        return layers

    def behaviors(self) -> dict[int, str]:
        ids = _varints(decode(_first(self.call(4, [(1, 1)]), 1, b"")).get(1, []))
        names = {}
        for bid in ids:
            details = decode(_first(self.call(4, [(2, [(1, bid)])]), 2, b""))
            names[bid] = _first(details, 2, b"").decode("utf-8", "replace")
        return names


def read_keymap(port: str) -> dict:
    """{"layers": [...], "behaviors": {id: display name}}; raises Locked."""
    with Studio(port) as s:
        if not s.unlocked():
            raise Locked("the keyboard is locked")
        return {"layers": s.keymap(), "behaviors": s.behaviors()}
