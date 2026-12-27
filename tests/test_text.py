"""项目最小字体、布局和 OSD 帧测试。"""

from __future__ import annotations

import inspect
from pathlib import Path
import re
import unittest

from emulator.em10 import text as text_module
from emulator.em10.text import (
    FONT_HEIGHT,
    FONT_NAME,
    FONT_WIDTH,
    layout_text,
    measure_text,
    render_text,
)


class TextTests(unittest.TestCase):
    def test_deterministic_frame(self) -> None:
        first = render_text("EM10\nREADY", 80, 32, x=2, y=3, color=7)
        second = render_text("EM10\nREADY", 80, 32, x=2, y=3, color=7)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 80 * 32)
        self.assertEqual(measure_text("EM10"), (23, 7))
        self.assertEqual(measure_text("EM10\nREADY"), (29, 16))
        placed = layout_text("A\nB", x=4, y=5)
        self.assertEqual([(item.character, item.x, item.y) for item in placed], [("A", 4, 5), ("B", 4, 14)])
        self.assertGreater(first.count(7), 0)
        self.assertEqual(render_text("?", 5, 7, color=1), render_text("☃", 5, 7, color=1))
        clipped = render_text("A", 2, 2, x=-1, y=-1, color=1)
        self.assertEqual(len(clipped), 4)
        with self.assertRaises(ValueError):
            render_text("A", 5, 7, color=128)

    def test_project_font_only(self) -> None:
        self.assertEqual(FONT_NAME, "EM10 Open 5x7")
        self.assertEqual((FONT_WIDTH, FONT_HEIGHT), (5, 7))
        self.assertEqual(len(text_module._GLYPHS), 95)
        source = inspect.getsource(text_module)
        self.assertNotIn("OLYMPUS", source.upper())
        self.assertNotIn("PIL", source)
        self.assertNotIn("FREETYPE", source.upper())
        self.assertTrue(all(len(rows) == FONT_HEIGHT for rows in text_module._GLYPHS.values()))
        self.assertTrue(all(0 <= row < (1 << FONT_WIDTH) for rows in text_module._GLYPHS.values() for row in rows))
        c_source = (Path(__file__).resolve().parents[1] / "firmware" / "src" / "text.c").read_text(
            encoding="utf-8"
        )
        columns = [
            tuple(int(value, 16) for value in re.findall(r"0x[0-9A-Fa-f]{2}", match))
            for match in re.findall(r"\{\s*(0x[0-9A-Fa-f]{2}(?:\s*,\s*0x[0-9A-Fa-f]{2}){4})\s*\}", c_source)
        ]
        self.assertEqual(len(columns), 95)
        for character, column_bits in zip(sorted(text_module._GLYPHS), columns):
            rows = tuple(
                sum(1 << (FONT_WIDTH - 1 - column) for column in range(FONT_WIDTH) if column_bits[column] & (1 << row))
                for row in range(FONT_HEIGHT)
            )
            self.assertEqual(rows, text_module._GLYPHS[character], character)


if __name__ == "__main__":
    unittest.main()
