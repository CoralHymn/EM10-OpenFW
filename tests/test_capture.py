"""EMCP/1 拍摄容器测试。"""

from __future__ import annotations

import hashlib
import struct
import unittest

from emulator.em10.storage import CaptureStorage
from protocol.block_device import InMemoryBlockDevice, NoSpaceError
from protocol.fat32 import Fat32Error, Fat32Volume, format_fat32
from protocol.capture import (
    HEADER_SIZE,
    MAGIC,
    MAX_FILE_SIZE,
    MAX_METADATA_SIZE,
    MAX_PAYLOAD_SIZE,
    SHA256_SIZE,
    VERSION,
    Capture,
    CaptureFormatError,
    capture_digest,
    parse,
    serialize,
    verify,
)

_HEADER = struct.Struct("<4sHHHHII32s")


def _raw_container(metadata: bytes, payload: bytes) -> bytes:
    header = _HEADER.pack(
        MAGIC,
        VERSION,
        2,
        1,
        1,
        len(metadata),
        len(payload),
        b"\0" * SHA256_SIZE,
    )
    digest = hashlib.sha256(header + metadata + payload).digest()
    return header[:-SHA256_SIZE] + digest + metadata + payload


class CaptureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.metadata = {"filename": "IMG_0001.EMCP", "frame": 1, "tags": ["test"]}
        self.payload = b"\x01\x02\x03\x04\x05\x06"
        self.image = serialize(2, 1, "rgb24", self.metadata, self.payload)

    def test_format_and_metadata(self) -> None:
        parsed = parse(self.image)
        self.assertEqual(self.image[:4], b"EMCP")
        self.assertEqual(struct.unpack_from("<H", self.image, 4)[0], 1)
        self.assertEqual(parsed.magic, MAGIC)
        self.assertEqual(parsed.version, VERSION)
        self.assertEqual((parsed.width, parsed.height), (2, 1))
        self.assertEqual(parsed.pixel_format, "rgb24")
        self.assertEqual(parsed.metadata, self.metadata)
        self.assertEqual(parsed.metadata["filename"], "IMG_0001.EMCP")
        self.assertEqual(parsed.payload, self.payload)
        digest_input = self.image[: HEADER_SIZE - SHA256_SIZE] + b"\0" * SHA256_SIZE + self.image[HEADER_SIZE:]
        self.assertEqual(parsed.sha256, hashlib.sha256(digest_input).hexdigest())
        self.assertEqual(serialize(parsed), self.image)
        self.assertTrue(verify(self.image))

    def test_pixel_formats_and_payload_sizes(self) -> None:
        for pixel_format, payload in (
            ("rgb24", bytes(range(12))),
            ("rgba32", bytes(range(16))),
            ("gray8", bytes(range(4))),
            ("yuv422", bytes(range(8))),
        ):
            with self.subTest(pixel_format=pixel_format):
                image = serialize(2, 2, pixel_format, self.metadata, payload)
                parsed = parse(image)
                self.assertEqual(parsed.pixel_format, pixel_format)
                self.assertEqual(parsed.payload, payload)
        with self.assertRaisesRegex(CaptureFormatError, "偶数"):
            serialize(3, 1, "yuv422", self.metadata, bytes(6))
        for pixel_format, payload in (
            ("rgb24", bytes(5)),
            ("rgba32", bytes(7)),
            ("gray8", bytes(3)),
            ("yuv422", bytes(7)),
        ):
            with self.subTest(pixel_format=pixel_format):
                with self.assertRaisesRegex(CaptureFormatError, "payload 长度"):
                    serialize(2, 1, pixel_format, self.metadata, payload)

    def test_corrupt_file(self) -> None:
        broken_images = []
        for offset, replacement in (
            (0, b"BAD!"),
            (4, struct.pack("<H", 2)),
            (6, struct.pack("<H", 0)),
            (10, struct.pack("<H", 99)),
            (12, struct.pack("<I", MAX_METADATA_SIZE + 1)),
            (16, struct.pack("<I", MAX_PAYLOAD_SIZE + 1)),
            (20, b"\x01" + b"\0" * (SHA256_SIZE - 1)),
        ):
            broken = bytearray(self.image)
            broken[offset : offset + len(replacement)] = replacement
            broken_images.append(bytes(broken))
        broken_images.extend((self.image[:-1], self.image + b"x", self.image[:20]))
        payload_corruption = bytearray(self.image)
        payload_corruption[-1] ^= 1
        broken_images.append(bytes(payload_corruption))
        metadata_corruption = bytearray(self.image)
        metadata_corruption[HEADER_SIZE] ^= 1
        broken_images.append(bytes(metadata_corruption))

        for index, broken in enumerate(broken_images):
            with self.subTest(index=index):
                with self.assertRaises(CaptureFormatError):
                    parse(broken)
                self.assertFalse(verify(broken))

    def test_rejects_invalid_metadata_json_and_duplicate_keys(self) -> None:
        invalid_metadata = (
            b"[]",
            b"null",
            b'{"filename":"x","filename":"y"}',
            b'{"filename":"x","nested":{"key":1,"key":2}}',
            b'{"filename":"x","value":NaN}',
            b'{"frame":1}',
            b'{"filename":""}',
            b'{"filename":"../x"}',
            b"\xff",
        )
        for metadata in invalid_metadata:
            with self.subTest(metadata=metadata):
                broken = _raw_container(metadata, self.payload)
                with self.assertRaises(CaptureFormatError):
                    parse(broken)
                self.assertFalse(verify(broken))

    def test_rejects_invalid_serialization_arguments(self) -> None:
        invalid_calls = (
            (0, 1, "rgb24", self.metadata, b""),
            (True, 1, "rgb24", self.metadata, b"\0" * 3),
            (1, 1, "jpeg", self.metadata, b"\0"),
            (1, 1, "rgb24", [], b"\0" * 3),
            (1, 1, "rgb24", {"frame": 1}, b"\0" * 3),
            (1, 1, "rgb24", {"filename": "x", "value": float("nan")}, b"\0" * 3),
            (1, 1, "rgb24", {"filename": "x", "value": (1, 2)}, b"\0" * 3),
            (1, 1, "rgb24", {"filename": "x"}, "not bytes"),
        )
        for arguments in invalid_calls:
            with self.subTest(arguments=arguments):
                with self.assertRaises(CaptureFormatError):
                    serialize(*arguments)

    def test_serialization_is_deterministic(self) -> None:
        reversed_metadata = {"tags": ["test"], "frame": 1, "filename": "IMG_0001.EMCP"}
        self.assertEqual(
            serialize(2, 1, "rgb24", reversed_metadata, self.payload),
            self.image,
        )

    def test_write_read_digest(self) -> None:
        image = serialize(2, 1, "rgb24", self.metadata, self.payload)
        capture = parse(image)
        self.assertIsInstance(capture, Capture)
        self.assertEqual(capture_digest(image), hashlib.sha256(image).hexdigest())
        self.assertEqual(capture_digest(capture), capture_digest(image))
        self.assertEqual(capture_digest(bytearray(image)), capture_digest(image))
        changed = serialize(2, 1, "rgb24", self.metadata, b"\x01\x02\x03\x04\x05\x07")
        self.assertNotEqual(capture_digest(changed), capture_digest(image))
        with self.assertRaises(CaptureFormatError):
            capture_digest(changed[:-1])

        device = InMemoryBlockDevice(512, 256)
        format_fat32(device)
        with Fat32Volume.mount(device) as volume:
            volume.mkdir("/DCIM")
            storage = CaptureStorage(volume)
            receipt = storage.save(capture, "IMG_0001.EMC")
            self.assertEqual(receipt.sha256, receipt.capture_sha256)
            loaded = storage.load("IMG_0001.EMC")
            self.assertEqual(loaded.payload, self.payload)
            self.assertEqual(loaded.metadata["filename"], "IMG_0001.EMC")
            self.assertEqual(storage.verify("IMG_0001.EMC"), receipt.sha256)

    def test_storage_full(self) -> None:
        with self.assertRaisesRegex(CaptureFormatError, "可用写入空间"):
            serialize(
                2,
                1,
                "rgb24",
                self.metadata,
                self.payload,
                max_bytes=len(self.image) - 1,
            )
        self.assertEqual(
            serialize(
                2,
                1,
                "rgb24",
                self.metadata,
                self.payload,
                max_bytes=len(self.image),
            ),
            self.image,
        )
        oversized = bytearray(self.image)
        struct.pack_into("<I", oversized, 16, MAX_PAYLOAD_SIZE + 1)
        with self.assertRaisesRegex(CaptureFormatError, "超出大小限制"):
            parse(bytes(oversized))
        self.assertFalse(verify(bytes(oversized)))
        self.assertGreater(MAX_FILE_SIZE, HEADER_SIZE)
        with self.assertRaises(CaptureFormatError):
            serialize(1, 1, "gray8", self.metadata, b"\0", max_bytes=-1)

        device = InMemoryBlockDevice(512, 256)
        format_fat32(device)
        with Fat32Volume.mount(device) as volume:
            volume.mkdir("/DCIM")
            storage = CaptureStorage(volume)
            cluster_bytes = volume.block_size * volume.sectors_per_cluster
            volume.write_bytes("/FULL.BIN", bytes(volume.free_clusters * cluster_bytes))
            with self.assertRaises(NoSpaceError):
                storage.save(parse(self.image), "IMG_0001.EMC")
            self.assertFalse(volume.exists("/DCIM/IMG_0001.EMC"))

        failed_device = InMemoryBlockDevice(512, 256)
        format_fat32(failed_device)
        with Fat32Volume.mount(failed_device) as volume:
            volume.mkdir("/DCIM")
            storage = CaptureStorage(volume)
            free_before = volume.free_clusters
            larger = serialize(2, 100, "rgb24", self.metadata, bytes(600))
            failed_device.fail_write_block = volume._cluster_sector(5)
            with self.assertRaises(Fat32Error):
                storage.save(larger, "IMG_0001.EMC")
            self.assertEqual(volume.free_clusters, free_before)
            self.assertFalse(volume.exists("/DCIM/IMG_0001.EMC"))


if __name__ == "__main__":
    unittest.main()
