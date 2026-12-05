"""Drawing with braille characters: every terminal cell is 2x4 dots."""
from __future__ import annotations

import math

# braille dot bits, indexed [y & 3][x & 1]
_BIT = ((0x01, 0x08), (0x02, 0x10), (0x04, 0x20), (0x40, 0x80))
_BAYER = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))


def dither(x: int, y: int, shade: float) -> bool:
    return shade * 16.0 > _BAYER[y & 3][x & 3] + 0.5


class Canvas:
    def __init__(self, cols: int, rows: int):
        self.cols, self.rows = max(0, cols), max(0, rows)
        self.w, self.h = self.cols * 2, self.rows * 4
        self.bits = [[0] * self.cols for _ in range(self.rows)]
        self.ink = [[0] * self.cols for _ in range(self.rows)]
        self.chars: dict[tuple[int, int], tuple[str, int, bool, bool]] = {}

    def dot(self, x: int, y: int, ink: int = 0, on: bool = True) -> None:
        if 0 <= x < self.w and 0 <= y < self.h:
            cx, cy = x >> 1, y >> 2
            if on:
                self.bits[cy][cx] |= _BIT[y & 3][x & 1]
                if ink:
                    self.ink[cy][cx] = ink
            else:
                self.bits[cy][cx] &= ~_BIT[y & 3][x & 1]
                self.chars.pop((cx, cy), None)

    def line(self, x0: int, y0: int, x1: int, y1: int, ink: int = 0) -> None:
        dx, dy = abs(x1 - x0), -abs(y1 - y0)
        sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
        err = dx + dy
        while True:
            self.dot(x0, y0, ink)
            if x0 == x1 and y0 == y1:
                return
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def span(self, y: int, xa: int, xb: int, ink: int = 0,
             shade: float | None = 1.0) -> None:
        """Horizontal run of dots. shade is the dither density, None erases."""
        for x in range(xa, xb + 1):
            if shade is None:
                self.dot(x, y, on=False)
            elif shade >= 1.0 or dither(x, y, shade):
                self.dot(x, y, ink)

    def label(self, cx: int, cy: int, text: str, ink: int = 0,
              bold: bool = False, reverse: bool = False) -> None:
        for i, ch in enumerate(text):
            if 0 <= cx + i < self.cols and 0 <= cy < self.rows:
                self.chars[(cx + i, cy)] = (ch, ink, bold, reverse)

    def cell(self, cx: int, cy: int) -> tuple[str, int, bool, bool]:
        t = self.chars.get((cx, cy))
        if t:
            return t
        b = self.bits[cy][cx]
        return (chr(0x2800 + b) if b else " ", self.ink[cy][cx], False, False)

    def lines(self) -> list[str]:
        return ["".join(self.cell(cx, cy)[0] for cx in range(self.cols)).rstrip()
                for cy in range(self.rows)]


def keycap(cv: Canvas, x: int, y: int, w: int, d: int, e: int, slant: int = 0,
           ink: int = 0, fill: float | None = None, text: str = "",
           text_ink: int = 0, bold: bool = False, reverse: bool = False,
           short: str = "") -> None:
    """A keycap seen from the front: top face w x d dots, front face e dots high.

    (x, y) is the back left corner. slant shifts the back edge sideways, which
    turns the top face into a parallelogram. short is shown when text does not
    fit.
    """
    def left(yy: int) -> int:
        return x + round(slant * (1.0 - (yy - y) / max(1, d - 1)))

    bottom = y + d - 1 + e
    for yy in range(y, bottom + 1):
        lx = left(min(yy, y + d - 1))
        cv.span(yy, lx, lx + w - 1, shade=None)
    if fill:
        for yy in range(y + 1, y + d - 1):
            lx = left(yy)
            cv.span(yy, lx + 1, lx + w - 2, ink, fill)
    for yy in range(y, y + d):
        lx = left(yy)
        if yy in (y, y + d - 1):
            cv.span(yy, lx + 1, lx + w - 2, ink)
        else:
            cv.dot(lx, yy, ink)
            cv.dot(lx + w - 1, yy, ink)
    fx = left(y + d - 1)
    for yy in range(y + d, bottom + 1):
        if yy == bottom:
            cv.span(yy, fx + 1, fx + w - 2, ink)
        else:
            cv.dot(fx, yy, ink)
            cv.dot(fx + w - 1, yy, ink)
            cv.span(yy, fx + 1, fx + w - 2, ink, 0.5)
    if text:
        rows = [cy for cy in range((y + 1 + 3) // 4, (y + d - 2 - 3) // 4 + 1)
                if cy * 4 >= y + 1 and cy * 4 + 3 <= y + d - 2]
        mid = y + d / 2.0
        cy = min(rows, key=lambda r: abs(r * 4 + 2 - mid)) if rows else int(mid) // 4
        cx_mid = (left(cy * 4 + 2) + w / 2.0) / 2.0
        lo = (left(cy * 4 + 2) + 2) // 2
        hi = (left(cy * 4 + 2) + w - 2) // 2 - 1
        room = max(1, hi - lo + 1)
        if len(text) > room:
            # a cut label can look like another key, F10 and F1 for example
            if short and len(short) <= room:
                text = short
            else:
                text = "" if room == 1 else text[:room]
        cx = max(lo, min(hi - len(text) + 1, round(cx_mid - len(text) / 2.0)))
        cv.label(cx, cy, text, text_ink or ink, bold, reverse)


def sphere(cv: Canvas, cx: float, cy: float, r: float, ax: float, ay: float,
           ink: int = 0) -> None:
    """Shaded ball with a checker pattern. ax and ay rotate the pattern."""
    lx, ly, lz = -0.45, -0.62, 0.64
    sa, ca, sb, cb = math.sin(ax), math.cos(ax), math.sin(ay), math.cos(ay)
    ri = int(math.ceil(r))
    for py in range(int(cy) - ri, int(cy) + ri + 1):
        for px in range(int(cx) - ri, int(cx) + ri + 1):
            nx, ny = (px - cx) / r, (py - cy) / r
            rr = nx * nx + ny * ny
            if rr > 1.0:
                continue
            cv.dot(px, py, on=False)
            nz = math.sqrt(1.0 - rr)
            if rr > 0.80:
                cv.dot(px, py, ink)
                continue
            light = max(0.0, nx * lx + ny * ly + nz * lz)
            y1, z1 = ny * ca - nz * sa, ny * sa + nz * ca
            x2, z2 = nx * cb + z1 * sb, -nx * sb + z1 * cb
            lon = math.atan2(x2, z2)
            lat = math.asin(max(-1.0, min(1.0, y1)))
            band = (int(math.floor(lon / (math.pi / 3))) +
                    int(math.floor(lat / (math.pi / 3)))) & 1
            shade = 0.12 + 0.85 * light * (1.0 if band else 0.45)
            if dither(px, py, shade):
                cv.dot(px, py, ink)


def graph(cv: Canvas, values: list[float], x0: int, y0: int, w: int, h: int,
          lo: float, hi: float, ink: int = 0) -> None:
    """Line chart over the full width, oldest value on the left."""
    if not values or w < 2 or h < 2:
        return
    vals = values[-w:]
    span = max(1e-9, hi - lo)
    n = len(vals)
    prev = None
    for i, v in enumerate(vals):
        px = x0 + (round(i * (w - 1) / (n - 1)) if n > 1 else w // 2)
        py = y0 + h - 1 - round(max(0.0, min(1.0, (v - lo) / span)) * (h - 1))
        if prev:
            cv.line(prev[0], prev[1], px, py, ink)
        else:
            cv.dot(px, py, ink)
        prev = (px, py)


def hline(cv: Canvas, x0: int, x1: int, y: int, ink: int = 0, step: int = 4) -> None:
    for x in range(x0, x1 + 1, step):
        cv.dot(x, y, ink)
