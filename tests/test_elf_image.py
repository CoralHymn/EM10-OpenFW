"""ELF32 解析测试。"""

from __future__ import annotations

import struct
import unittest

from tools.elf_image import EM_MN10300, ElfFormatError, parse_elf


def make_elf() -> bytes:
    ident = b"\x7fELF\x01\x01\x01" + bytes(9)
    header = struct.pack(
        "<16sHHIIIIIHHHHHH",
        ident,
        2,
        EM_MN10300,
        1,
        0x1000,
        52,
        0,
        0,
        52,
        32,
        1,
        40,
        0,
        0,
    )
    program = struct.pack(
        "<IIIIIIII",
        1,
        84,
        0x1000,
        0x1000,
        4,
        8,
        5,
        4,
    )
    return header + program + b"\x00\x01\x02\x03"


class ElfImageTests(unittest.TestCase):
    def test_parse_load_segment(self) -> None:
        image = parse_elf(make_elf())
        self.assertEqual(image.entry, 0x1000)
        self.assertEqual(image.segments[0].data, b"\x00\x01\x02\x03")
        self.assertEqual(image.segments[0].memsz, 8)

    def test_rejects_bad_magic_and_machine(self) -> None:
        for offset, value in ((0, 0), (18, 0)):
            broken = bytearray(make_elf())
            broken[offset] = value
            with self.subTest(offset=offset):
                with self.assertRaises(ElfFormatError):
                    parse_elf(bytes(broken))

    def test_rejects_truncation(self) -> None:
        with self.assertRaises(ElfFormatError):
            parse_elf(make_elf()[:-1])

    def test_rejects_entry_outside_segment(self) -> None:
        broken = bytearray(make_elf())
        struct.pack_into("<I", broken, 24, 0x2000)
        with self.assertRaisesRegex(ElfFormatError, "入口"):
            parse_elf(bytes(broken))


if __name__ == "__main__":
    unittest.main()
