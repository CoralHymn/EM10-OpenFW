"""构建段转换测试。"""

from __future__ import annotations

import unittest

from protocol.emfw import SEG_EXECUTE, SEG_READ, SEG_WRITE, Segment
from tools.build import _to_protocol_segment
from tools.elf_image import ElfSegment, PF_R, PF_W, PF_X


class BuildTests(unittest.TestCase):
    def test_elf_flags_to_protocol_flags(self) -> None:
        segment = ElfSegment(
            offset=0,
            vaddr=0x1000,
            paddr=0x1000,
            data=b"test",
            memsz=8,
            flags=PF_R | PF_W | PF_X,
        )
        converted = _to_protocol_segment(segment)
        self.assertIsInstance(converted, Segment)
        self.assertEqual(converted.flags, SEG_READ | SEG_WRITE | SEG_EXECUTE)
        self.assertEqual(converted.memsz, 8)


if __name__ == "__main__":
    unittest.main()
