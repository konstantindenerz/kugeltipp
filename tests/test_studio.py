import os
import threading
import unittest

from kugeltipp import studio
from kugeltipp.studio import decode, encode, frame


class Framing(unittest.TestCase):
    def test_round_trip(self):
        payload = bytes([1, 0xAB, 2, 0xAC, 0xAD, 3])
        data = b"\x00noise" + frame(payload) + frame(b"x")
        u = studio.Unframer()
        self.assertEqual(u.feed(data[:7]) + u.feed(data[7:]), [payload, b"x"])

    def test_escaping(self):
        self.assertEqual(frame(b"\xab"), b"\xab\xac\xab\xad")


class Protobuf(unittest.TestCase):
    def test_wire_format(self):
        # Request {request_id: 1, keymap {get_keymap: true}}, checked by hand
        self.assertEqual(encode([(1, 1), (5, [(1, 1)])]), bytes.fromhex("0801 2a02 0801"))
        self.assertEqual(decode(bytes.fromhex("08 96 01 12 02 68 69")), {1: [150], 2: [b"hi"]})

    def test_packed_varints(self):
        self.assertEqual(studio._varints([bytes([1, 0x96, 0x01, 3])]), [1, 150, 3])


IOREG = """\
+-o USB2.0 Hub@02100000  <class IOUSBHostDevice, id 0x1>
  | {
  |   "idProduct" = 22529
  |   "idVendor" = 7516
  | }
  | +-o Hub@02140000  <class IOUSBHostDevice, id 0x2>
  |   {
  |     "idVendor" = 1060
  |     "idProduct" = 16902
  |   }
  |   +-o Sofle Choc BT@02143100  <class IOUSBHostDevice, id 0x3>
  |   | {
  |   |   "idProduct" = 24926
  |   |   "idVendor" = 7504
  |   | }
  |   | +-o IOUSBHostInterface@0  <class IOUSBHostInterface, id 0x4>
  |   |   +-o IOSerialBSDClient  <class IOSerialBSDClient, id 0x5>
  |   |       {
  |   |         "IOCalloutDevice" = "/dev/cu.usbmodem2143101"
  |   |       }
  |   +-o Stream Deck@02144000  <class IOUSBHostDevice, id 0x6>
  |       {
  |         "idProduct" = 109
  |         "idVendor" = 4057
  |       }
"""


class Ports(unittest.TestCase):
    def test_behind_hubs(self):
        self.assertEqual(studio.ioreg_ports(IOREG, {studio.ZMK_USB}),
                         ["/dev/cu.usbmodem2143101"])
        self.assertEqual(studio.ioreg_ports(IOREG, {(7516, 22529)}), [])


class FakeKeyboard(threading.Thread):
    """Answers like ZMK Studio on the other end of a pty."""

    def __init__(self, fd, locked=False):
        super().__init__(daemon=True)
        self.fd, self.locked = fd, locked

    def reply(self, rid, sub, body):
        rr = [(1, rid), (sub, body)]
        os.write(self.fd, frame(encode([(1, rr)])))

    def run(self):
        u = studio.Unframer()
        while True:
            try:
                data = os.read(self.fd, 4096)
            except OSError:
                return
            for payload in u.feed(data):
                req = decode(payload)
                rid = req[1][0]
                # a notification first, which the client must skip
                os.write(self.fd, frame(encode([(2, [(5, [(1, 1)])])])))
                if 3 in req:
                    self.reply(rid, 3, [] if self.locked else [(2, 1)])
                elif self.locked:
                    self.reply(rid, 2, [(2, studio.UNLOCK_REQUIRED)])
                elif 5 in req:
                    binding = [(1, 2 * 3), (2, 0x07_0004)]  # behavior 3 (zigzag), &kp A
                    layer = [(1, 7), (2, b"base"), (3, binding), (3, [(1, 2)])]
                    self.reply(rid, 5, [(1, [(1, layer)])])
                elif 4 in req:
                    sub = decode(req[4][0])
                    if 1 in sub:
                        self.reply(rid, 4, [(1, [(1, bytes([3, 1]))])])
                    else:
                        bid = decode(sub[2][0])[1][0]
                        name = {3: b"Key Press", 1: b"Transparent"}[bid]
                        self.reply(rid, 4, [(2, [(1, bid), (2, name)])])


class Talking(unittest.TestCase):
    def open(self, locked=False):
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)  # open, or the master side reads EIO
        FakeKeyboard(master, locked).start()
        return os.ttyname(slave)

    def test_read_keymap(self):
        data = studio.read_keymap(self.open())
        self.assertEqual(data["behaviors"], {3: "Key Press", 1: "Transparent"})
        self.assertEqual(data["layers"], [{"id": 7, "name": "base",
                                           "bindings": [[3, 0x07_0004, 0], [1, 0, 0]]}])

    def test_locked(self):
        with self.assertRaises(studio.Locked):
            studio.read_keymap(self.open(locked=True))


if __name__ == "__main__":
    unittest.main()
