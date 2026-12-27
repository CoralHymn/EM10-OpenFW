"""项目自制的 5×7 最小字体与确定性 indexed-8 文本布局。"""

from __future__ import annotations

from dataclasses import dataclass

FONT_NAME = "EM10 Open 5x7"
FONT_WIDTH = 5
FONT_HEIGHT = 7
REPLACEMENT = "?"

# 每一行用 5 位表示，bit 4 为最左像素。字形为本项目自制。
_GLYPHS: dict[str, tuple[int, ...]] = {
    " ": (0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b00000),
    "!": (0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00000, 0b00100),
    '"': (0b01010, 0b01010, 0b01010, 0b00000, 0b00000, 0b00000, 0b00000),
    "#": (0b01010, 0b01010, 0b11111, 0b01010, 0b11111, 0b01010, 0b01010),
    "$": (0b00100, 0b01111, 0b10100, 0b01110, 0b00101, 0b11110, 0b00100),
    "%": (0b11001, 0b11010, 0b00100, 0b01000, 0b10110, 0b00110, 0b00000),
    "&": (0b01100, 0b10010, 0b10100, 0b01000, 0b10101, 0b10010, 0b01101),
    "'": (0b00100, 0b00100, 0b01000, 0b00000, 0b00000, 0b00000, 0b00000),
    "(": (0b00010, 0b00100, 0b01000, 0b01000, 0b01000, 0b00100, 0b00010),
    ")": (0b01000, 0b00100, 0b00010, 0b00010, 0b00010, 0b00100, 0b01000),
    "*": (0b00000, 0b10101, 0b01110, 0b11111, 0b01110, 0b10101, 0b00000),
    "+": (0b00000, 0b00100, 0b00100, 0b11111, 0b00100, 0b00100, 0b00000),
    ",": (0b00000, 0b00000, 0b00000, 0b00000, 0b00110, 0b00100, 0b01000),
    "-": (0b00000, 0b00000, 0b00000, 0b11111, 0b00000, 0b00000, 0b00000),
    ".": (0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b00110, 0b00110),
    "/": (0b00001, 0b00010, 0b00100, 0b01000, 0b10000, 0b00000, 0b00000),
    "0": (0b01110, 0b10001, 0b10011, 0b10101, 0b11001, 0b10001, 0b01110),
    "1": (0b00100, 0b01100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110),
    "2": (0b01110, 0b10001, 0b00001, 0b00010, 0b00100, 0b01000, 0b11111),
    "3": (0b11110, 0b00001, 0b00001, 0b01110, 0b00001, 0b00001, 0b11110),
    "4": (0b00010, 0b00110, 0b01010, 0b10010, 0b11111, 0b00010, 0b00010),
    "5": (0b11111, 0b10000, 0b10000, 0b11110, 0b00001, 0b00001, 0b11110),
    "6": (0b01110, 0b10000, 0b10000, 0b11110, 0b10001, 0b10001, 0b01110),
    "7": (0b11111, 0b00001, 0b00010, 0b00100, 0b01000, 0b01000, 0b01000),
    "8": (0b01110, 0b10001, 0b10001, 0b01110, 0b10001, 0b10001, 0b01110),
    "9": (0b01110, 0b10001, 0b10001, 0b01111, 0b00001, 0b00001, 0b01110),
    ":": (0b00000, 0b00110, 0b00110, 0b00000, 0b00110, 0b00110, 0b00000),
    ";": (0b00000, 0b00110, 0b00110, 0b00000, 0b00110, 0b00100, 0b01000),
    "<": (0b00010, 0b00100, 0b01000, 0b10000, 0b01000, 0b00100, 0b00010),
    "=": (0b00000, 0b00000, 0b11111, 0b00000, 0b11111, 0b00000, 0b00000),
    ">": (0b01000, 0b00100, 0b00010, 0b00001, 0b00010, 0b00100, 0b01000),
    "?": (0b01110, 0b10001, 0b00001, 0b00010, 0b00100, 0b00000, 0b00100),
    "@": (0b01110, 0b10001, 0b10111, 0b10101, 0b10111, 0b10000, 0b01110),
    "A": (0b01110, 0b10001, 0b10001, 0b11111, 0b10001, 0b10001, 0b10001),
    "B": (0b11110, 0b10001, 0b10001, 0b11110, 0b10001, 0b10001, 0b11110),
    "C": (0b01111, 0b10000, 0b10000, 0b10000, 0b10000, 0b10000, 0b01111),
    "D": (0b11110, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b11110),
    "E": (0b11111, 0b10000, 0b10000, 0b11110, 0b10000, 0b10000, 0b11111),
    "F": (0b11111, 0b10000, 0b10000, 0b11110, 0b10000, 0b10000, 0b10000),
    "G": (0b01111, 0b10000, 0b10000, 0b10111, 0b10001, 0b10001, 0b01111),
    "H": (0b10001, 0b10001, 0b10001, 0b11111, 0b10001, 0b10001, 0b10001),
    "I": (0b01110, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110),
    "J": (0b00111, 0b00010, 0b00010, 0b00010, 0b10010, 0b10010, 0b01100),
    "K": (0b10001, 0b10010, 0b10100, 0b11000, 0b10100, 0b10010, 0b10001),
    "L": (0b10000, 0b10000, 0b10000, 0b10000, 0b10000, 0b10000, 0b11111),
    "M": (0b10001, 0b11011, 0b10101, 0b10101, 0b10001, 0b10001, 0b10001),
    "N": (0b10001, 0b11001, 0b10101, 0b10011, 0b10001, 0b10001, 0b10001),
    "O": (0b01110, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01110),
    "P": (0b11110, 0b10001, 0b10001, 0b11110, 0b10000, 0b10000, 0b10000),
    "Q": (0b01110, 0b10001, 0b10001, 0b10001, 0b10101, 0b10010, 0b01101),
    "R": (0b11110, 0b10001, 0b10001, 0b11110, 0b10100, 0b10010, 0b10001),
    "S": (0b01111, 0b10000, 0b10000, 0b01110, 0b00001, 0b00001, 0b11110),
    "T": (0b11111, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100),
    "U": (0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01110),
    "V": (0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01010, 0b00100),
    "W": (0b10001, 0b10001, 0b10001, 0b10101, 0b10101, 0b10101, 0b01010),
    "X": (0b10001, 0b10001, 0b01010, 0b00100, 0b01010, 0b10001, 0b10001),
    "Y": (0b10001, 0b10001, 0b01010, 0b00100, 0b00100, 0b00100, 0b00100),
    "Z": (0b11111, 0b00001, 0b00010, 0b00100, 0b01000, 0b10000, 0b11111),
    "[": (0b01110, 0b01000, 0b01000, 0b01000, 0b01000, 0b01000, 0b01110),
    "\\": (0b10000, 0b01000, 0b00100, 0b00010, 0b00001, 0b00000, 0b00000),
    "]": (0b01110, 0b00010, 0b00010, 0b00010, 0b00010, 0b00010, 0b01110),
    "^": (0b00100, 0b01010, 0b10001, 0b00000, 0b00000, 0b00000, 0b00000),
    "_": (0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b11111),
    "`": (0b01000, 0b00100, 0b00010, 0b00000, 0b00000, 0b00000, 0b00000),
    "a": (0b00000, 0b00000, 0b01110, 0b00001, 0b01111, 0b10001, 0b01111),
    "b": (0b10000, 0b10000, 0b10110, 0b11001, 0b10001, 0b10001, 0b11110),
    "c": (0b00000, 0b00000, 0b01111, 0b10000, 0b10000, 0b10000, 0b01111),
    "d": (0b00001, 0b00001, 0b01101, 0b10011, 0b10001, 0b10001, 0b01111),
    "e": (0b00000, 0b00000, 0b01110, 0b10001, 0b11111, 0b10000, 0b01110),
    "f": (0b00110, 0b01001, 0b01000, 0b11100, 0b01000, 0b01000, 0b01000),
    "g": (0b00000, 0b01111, 0b10001, 0b10001, 0b01111, 0b00001, 0b01110),
    "h": (0b10000, 0b10000, 0b10110, 0b11001, 0b10001, 0b10001, 0b10001),
    "i": (0b00100, 0b00000, 0b01100, 0b00100, 0b00100, 0b00100, 0b01110),
    "j": (0b00010, 0b00000, 0b00110, 0b00010, 0b00010, 0b10010, 0b01100),
    "k": (0b10000, 0b10000, 0b10010, 0b10100, 0b11000, 0b10100, 0b10010),
    "l": (0b01100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110),
    "m": (0b00000, 0b00000, 0b11010, 0b10101, 0b10101, 0b10101, 0b10101),
    "n": (0b00000, 0b00000, 0b10110, 0b11001, 0b10001, 0b10001, 0b10001),
    "o": (0b00000, 0b00000, 0b01110, 0b10001, 0b10001, 0b10001, 0b01110),
    "p": (0b00000, 0b00000, 0b11110, 0b10001, 0b11110, 0b10000, 0b10000),
    "q": (0b00000, 0b00000, 0b01111, 0b10001, 0b01111, 0b00001, 0b00001),
    "r": (0b00000, 0b00000, 0b10110, 0b11001, 0b10000, 0b10000, 0b10000),
    "s": (0b00000, 0b00000, 0b01111, 0b10000, 0b01110, 0b00001, 0b11110),
    "t": (0b01000, 0b01000, 0b11100, 0b01000, 0b01000, 0b01001, 0b00110),
    "u": (0b00000, 0b00000, 0b10001, 0b10001, 0b10001, 0b10011, 0b01101),
    "v": (0b00000, 0b00000, 0b10001, 0b10001, 0b10001, 0b01010, 0b00100),
    "w": (0b00000, 0b00000, 0b10001, 0b10001, 0b10101, 0b10101, 0b01010),
    "x": (0b00000, 0b00000, 0b10001, 0b01010, 0b00100, 0b01010, 0b10001),
    "y": (0b00000, 0b00000, 0b10001, 0b10001, 0b01111, 0b00001, 0b01110),
    "z": (0b00000, 0b00000, 0b11111, 0b00010, 0b00100, 0b01000, 0b11111),
    "{": (0b00010, 0b00100, 0b00100, 0b01000, 0b00100, 0b00100, 0b00010),
    "|": (0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100),
    "}": (0b01000, 0b00100, 0b00100, 0b00010, 0b00100, 0b00100, 0b01000),
    "~": (0b00000, 0b00000, 0b01001, 0b10110, 0b00000, 0b00000, 0b00000),
}


@dataclass(frozen=True)
class PlacedGlyph:
    character: str
    x: int
    y: int


def _validate_common(scale: int, spacing: int, line_spacing: int) -> None:
    if not isinstance(scale, int) or isinstance(scale, bool) or scale <= 0:
        raise ValueError("scale 必须是正整数")
    if not isinstance(spacing, int) or isinstance(spacing, bool) or spacing < 0:
        raise ValueError("spacing 必须是非负整数")
    if not isinstance(line_spacing, int) or isinstance(line_spacing, bool) or line_spacing < 0:
        raise ValueError("line_spacing 必须是非负整数")


def layout_text(
    text: str,
    *,
    x: int = 0,
    y: int = 0,
    scale: int = 1,
    spacing: int = 1,
    line_spacing: int = 2,
) -> tuple[PlacedGlyph, ...]:
    """返回逐字形位置；不支持的字符使用 replacement 字形。"""
    if not isinstance(text, str):
        raise TypeError("text 必须是字符串")
    _validate_common(scale, spacing, line_spacing)
    placed: list[PlacedGlyph] = []
    cursor_x = x
    cursor_y = y
    advance = (FONT_WIDTH + spacing) * scale
    line_height = (FONT_HEIGHT + line_spacing) * scale
    for character in text:
        if character in ("\n", "\r"):
            if character == "\r":
                continue
            cursor_x = x
            cursor_y += line_height
            continue
        glyph = character if character in _GLYPHS else REPLACEMENT
        placed.append(PlacedGlyph(glyph, cursor_x, cursor_y))
        cursor_x += advance
    return tuple(placed)


def measure_text(
    text: str,
    *,
    scale: int = 1,
    spacing: int = 1,
    line_spacing: int = 2,
) -> tuple[int, int]:
    if not isinstance(text, str):
        raise TypeError("text 必须是字符串")
    _validate_common(scale, spacing, line_spacing)
    lines = text.replace("\r", "").split("\n")
    width = max((len(line) for line in lines), default=0) * (FONT_WIDTH + spacing) * scale
    if lines and width:
        width -= spacing * scale
    height = len(lines) * FONT_HEIGHT * scale + max(0, len(lines) - 1) * line_spacing * scale
    return width, height


def render_text(
    text: str,
    width: int,
    height: int,
    *,
    x: int = 0,
    y: int = 0,
    color: int = 1,
    scale: int = 1,
    spacing: int = 1,
    line_spacing: int = 2,
    clear: int = 0,
) -> bytes:
    """渲染紧密排列的 indexed-8 帧，自动裁剪到边界。"""
    if not isinstance(width, int) or isinstance(width, bool) or width < 0:
        raise ValueError("width 必须是非负整数")
    if not isinstance(height, int) or isinstance(height, bool) or height < 0:
        raise ValueError("height 必须是非负整数")
    if not isinstance(color, int) or isinstance(color, bool) or not 0 <= color <= 127:
        raise ValueError("color 必须是 0..127 的 indexed 色")
    if not isinstance(clear, int) or isinstance(clear, bool) or not 0 <= clear <= 127:
        raise ValueError("clear 必须是 0..127 的 indexed 色")
    if not isinstance(x, int) or isinstance(x, bool) or not isinstance(y, int) or isinstance(y, bool):
        raise ValueError("文本坐标必须是整数")
    pixels = bytearray([clear]) * (width * height)
    for placed in layout_text(
        text,
        x=x,
        y=y,
        scale=scale,
        spacing=spacing,
        line_spacing=line_spacing,
    ):
        rows = _GLYPHS[placed.character]
        for row_index, row in enumerate(rows):
            for column in range(FONT_WIDTH):
                if not row & (1 << (FONT_WIDTH - 1 - column)):
                    continue
                left = placed.x + column * scale
                top = placed.y + row_index * scale
                for py in range(top, top + scale):
                    if py < 0 or py >= height:
                        continue
                    for px in range(left, left + scale):
                        if 0 <= px < width:
                            pixels[py * width + px] = color
    return bytes(pixels)


__all__ = [
    "FONT_HEIGHT",
    "FONT_NAME",
    "FONT_WIDTH",
    "PlacedGlyph",
    "REPLACEMENT",
    "layout_text",
    "measure_text",
    "render_text",
]
