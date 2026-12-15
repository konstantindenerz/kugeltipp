"""Large text: a 5x7 pixel font drawn with quadrant block characters.

Each glyph takes 3x4 terminal cells.
"""
from __future__ import annotations

from functools import lru_cache

CELL_W, CELL_H = 3, 4
# index bits: 1 top left, 2 top right, 4 bottom left, 8 bottom right
_QUAD = " ▘▝▀▖▌▞▛▗▚▐▜▄▙▟█"

# ASCII 32..126. Five columns per glyph, one byte each, bit 0 is the top pixel.
_ASCII = (
    "0000000000 00005F0000 0007000700 147F147F14 242A7F2A12 2313086462 3649552250 0005030000 "
    "001C224100 0041221C00 14083E0814 08083E0808 0050300000 0808080808 0060600000 2010080402 "
    "3E5149453E 00427F4000 4261514946 2141454B31 1814127F10 2745454539 3C4A494930 0171090503 "
    "3649494936 064949291E 0036360000 0056360000 0814224100 1414141414 0041221408 0201510906 "
    "324979413E 7E1111117E 7F49494936 3E41414122 7F4141221C 7F49494941 7F09090901 3E4149497A "
    "7F0808087F 00417F4100 2040413F01 7F08142241 7F40404040 7F020C027F 7F0408107F 3E4141413E "
    "7F09090906 3E4151215E 7F09192946 4649494931 01017F0101 3F4040403F 1F2040201F 3F4038403F "
    "6314081463 0708700807 6151494543 007F414100 0204081020 0041417F00 0402010204 4040404040 "
    "0001020400 2054545478 7F48444438 3844444420 384444487F 3854545418 087E090102 0C5252523E "
    "7F08040478 00447D4000 2040443D00 7F10284400 00417F4000 7C04180478 7C08040478 3844444438 "
    "7C14141408 081414187C 7C08040408 4854545420 043F444020 3C4040207C 1C2040201C 3C4030403C "
    "4428102844 0C5050503C 4464544C44 0008364100 00007F0000 0041360800 0804081008"
).split()

GLYPHS: dict[str, bytes] = {chr(32 + i): bytes.fromhex(h) for i, h in enumerate(_ASCII)}
GLYPHS["␣"] = bytes.fromhex("6040404060")


def _from_rows(rows: list[str]) -> bytes:
    """Five columns from pixel rows written top to bottom, '#' set."""
    return bytes(sum(1 << y for y, r in enumerate(rows) if r[x] == "#") for x in range(5))


# Letters with a descender reach into the eighth pixel row, below the baseline.
# In the 5x7 table they are squeezed above it, and g looks like a raised 9.
_DESCENDERS = {
    "g": [".....", ".....", ".####", "#...#", "#...#", ".####", "....#", ".###."],
    "j": ["...#.", ".....", "..##.", "...#.", "...#.", "...#.", "#..#.", ".##.."],
    "p": [".....", ".....", "####.", "#...#", "#...#", "####.", "#....", "#...."],
    "q": [".....", ".....", ".####", "#...#", "#...#", ".####", "....#", "....#"],
    "y": [".....", ".....", "#...#", "#...#", "#...#", ".####", "....#", ".###."],
}
GLYPHS.update({ch: _from_rows(rows) for ch, rows in _DESCENDERS.items()})


@lru_cache(maxsize=None)
def cells(ch: str, underline: bool = False) -> tuple[str, ...] | None:
    """Four rows of three characters, or None if there is no glyph for ch.

    underline fills the pixel row at the bottom. It marks the cursor where there
    are no colours; it touches the baseline, so h comes close to b. Only letters
    with a descender draw into that row themselves.
    """
    cols = GLYPHS.get(ch)
    if cols is None:
        return None

    def px(x: int, y: int) -> int:
        if x >= 5:
            return 1 if (underline and y == 7) else 0
        if y == 7 and underline:
            return 1
        return (cols[x] >> y) & 1

    return tuple(
        "".join(_QUAD[px(2 * cx, 2 * cy) | px(2 * cx + 1, 2 * cy) << 1
                      | px(2 * cx, 2 * cy + 1) << 2 | px(2 * cx + 1, 2 * cy + 1) << 3]
                for cx in range(CELL_W))
        for cy in range(CELL_H))


def pixels(ch: str) -> list[list[int]]:
    """Eight rows of six pixels, the last column the gap to the next glyph."""
    cols = GLYPHS.get(ch, GLYPHS[" "])
    return [[(cols[x] >> y) & 1 if x < 5 else 0 for x in range(6)] for y in range(8)]


def roll(old: list[list[int]], new: list[list[int]], p: float) -> list[list[int]]:
    """old moving up out of the cell and new coming in from below, p from 0 to 1."""
    off = max(0, min(8, int(p * 8)))
    return old[off:] + new[:off]


def quads(px: list[list[int]], scale: int = 1) -> list[str]:
    """Pixel rows as quadrant characters, each pixel scale x scale quadrants."""
    big = [[v for v in row for _ in range(scale)] for row in px for _ in range(scale)]
    out = []
    for cy in range(0, len(big), 2):
        top, bot = big[cy], big[cy + 1] if cy + 1 < len(big) else [0] * len(big[cy])
        out.append("".join(
            _QUAD[top[x] | (top[x + 1] if x + 1 < len(top) else 0) << 1
                  | bot[x] << 2 | (bot[x + 1] if x + 1 < len(bot) else 0) << 3]
            for x in range(0, len(top), 2)))
    return out
