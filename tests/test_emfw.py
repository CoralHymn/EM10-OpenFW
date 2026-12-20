"""EMFW/1 协议测试。"""

from __future__ import annotations

import struct
import unittest

from protocol.emfw import (
    FLAG_EXECUTABLE,
    HEADER_SIZE,
    SEG_EXECUTE,
    SEG_READ,
    SEG_WRITE,
    TARGET_ID,
    ImageFormatError,
    Segment,
    pack_image,
    parse_image,
)


class EmfwTests(unittest.TestCase):
    def setUp(self) -> None:
        self.segment = Segment(
            vaddr=0x7D991020,
            data=bytes(range(32)),
            flags=SEG_READ | SEG_EXECUTE,
        )
        self.image = pack_image(0x7D991020, [self.segment])

    def test_round_trip(self) -> None:
        parsed = parse_image(self.image)
        self.assertEqual(parsed.entry, 0x7D991020)
        self.assertEqual(parsed.segments, (self.segment,))
        self.assertEqual(parsed.raw, self.image)

    def test_crc_and_sizes(self) -> None:
        self.assertEqual(struct.unpack_from("<I", self.image, 20)[0], len(self.image))
        self.assertEqual(
            struct.unpack_from("<I", self.image, 24)[0], len(self.segment.data)
        )
        self.assertEqual(self.image[32:48], TARGET_ID)
        self.assertEqual(struct.unpack_from("<I", self.image, 8)[0], FLAG_EXECUTABLE)

    def test_rejects_truncation_and_trailing_data(self) -> None:
        for broken in (self.image[:-1], self.image + b"x"):
            with self.subTest(size=len(broken)):
                with self.assertRaises(ImageFormatError):
                    parse_image(broken)

    def test_rejects_bad_header_fields(self) -> None:
        mutations = (
            (0, b"BAD!"),
            (4, struct.pack("<H", 2)),
            (6, struct.pack("<H", 63)),
            (8, struct.pack("<I", 0)),
            (18, struct.pack("<H", 1)),
            (32, b"X" + TARGET_ID[1:]),
            (48, b"x"),
        )
        for offset, replacement in mutations:
            broken = bytearray(self.image)
            broken[offset : offset + len(replacement)] = replacement
            with self.subTest(offset=offset):
                with self.assertRaises(ImageFormatError):
                    parse_image(bytes(broken))

    def test_rejects_crc_corruption(self) -> None:
        broken = bytearray(self.image)
        broken[-1] ^= 0x80
        with self.assertRaisesRegex(ImageFormatError, "CRC32"):
            parse_image(bytes(broken))

    def test_rejects_bad_segment(self) -> None:
        offset = HEADER_SIZE
        mutations = (
            (offset, struct.pack("<H", 2)),
            (offset + 4, struct.pack("<I", self.segment.vaddr + 1)),
            (offset + 8, struct.pack("<I", 33)),
            (offset + 12, struct.pack("<I", 31)),
            (offset + 2, struct.pack("<H", 1)),
        )
        for field_offset, replacement in mutations:
            broken = bytearray(self.image)
            broken[field_offset : field_offset + len(replacement)] = replacement
            with self.subTest(offset=field_offset):
                with self.assertRaises(ImageFormatError):
                    parse_image(bytes(broken))

    def test_zero_fill_segment(self) -> None:
        zero_fill = Segment(
            vaddr=0x7D992000,
            data=b"",
            memsz=0x1000,
            flags=SEG_READ | SEG_WRITE,
        )
        parsed = parse_image(pack_image(self.segment.vaddr, [self.segment, zero_fill]))
        self.assertEqual(parsed.segments[1].data, b"")
        self.assertEqual(parsed.segments[1].memsz, 0x1000)

    def test_rejects_overlap(self) -> None:
        second = Segment(
            vaddr=self.segment.vaddr + 16,
            data=b"abcd",
            flags=SEG_READ | SEG_WRITE,
        )
        with self.assertRaisesRegex(ImageFormatError, "重叠"):
            pack_image(self.segment.vaddr, [self.segment, second])

    def test_rejects_entry_outside_executable_segment(self) -> None:
        with self.assertRaisesRegex(ImageFormatError, "入口"):
            pack_image(0x7D991020 + 32, [self.segment])
        data_only = Segment(
            vaddr=self.segment.vaddr,
            data=self.segment.data,
            flags=SEG_READ,
        )
        with self.assertRaisesRegex(ImageFormatError, "入口"):
            pack_image(self.segment.vaddr, [data_only])

    def test_rejects_random_input(self) -> None:
        for size in (0, 1, 63, 64, 65, 128, 1024):
            with self.subTest(size=size):
                with self.assertRaises(ImageFormatError):
                    parse_image(bytes(size))


if __name__ == "__main__":
    unittest.main()
