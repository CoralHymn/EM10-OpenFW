"""FAT32 合成镜像、文件操作和负向测试。"""

from __future__ import annotations

import struct
import unittest

from protocol.block_device import InMemoryBlockDevice, NoSpaceError, ReadOnlyError
from protocol.fat32 import (
    Fat32Corruption,
    Fat32DirectoryNotEmpty,
    Fat32Error,
    Fat32Exists,
    Fat32InvalidPath,
    Fat32Volume,
    format_fat32,
)


class Fat32Tests(unittest.TestCase):
    def make_volume(self, sectors: int = 4096, *, readonly: bool = False) -> tuple[InMemoryBlockDevice, Fat32Volume]:
        device = InMemoryBlockDevice(512, sectors)
        format_fat32(device, volume_label="EM10TEST")
        return device, Fat32Volume.mount(device, readonly=readonly)

    def test_mount_enumerate_read_write(self) -> None:
        device, volume = self.make_volume()
        boot = device.read_blocks(0)
        self.assertEqual(struct.unpack_from("<H", boot, 22)[0], 0)
        self.assertGreater(struct.unpack_from("<I", boot, 36)[0], 0)
        fat = device.read_blocks(volume.reserved_sectors)
        self.assertEqual(struct.unpack_from("<I", fat, 4)[0] & 0x0FFFFFFF, 0x0FFFFFFF)
        self.assertEqual(volume.listdir(), [])
        volume.mkdir("/DCIM")
        volume.write_bytes("/DCIM/Short.txt", b"short")
        volume.write_bytes("/DCIM/Long File Name.txt", b"long-name")
        names = [item.name for item in volume.listdir("/DCIM")]
        self.assertEqual(names, ["Long File Name.txt", "Short.txt"])
        self.assertEqual(volume.read_bytes("/dcim/short.txt"), b"short")
        self.assertEqual(volume.read_bytes("/DCIM/LONG FILE NAME.TXT"), b"long-name")
        self.assertEqual(volume.stat("/DCIM/Short.txt").size, 5)
        self.assertTrue(volume.stat("/DCIM").directory)
        with volume.opendir("/DCIM") as directory:
            self.assertEqual(len(list(directory)), 2)

        with volume.open("/DCIM/Short.txt", "r+b") as handle:
            handle.seek(5)
            handle.write(b"-more")
            handle.seek(0)
            self.assertEqual(handle.read(), b"short-more")
            handle.seek(20)
            handle.write(b"X")
            handle.seek(5)
            self.assertEqual(handle.read(15), b"-more" + bytes(10))
        volume.rename("/DCIM/Short.txt", "/DCIM/Renamed.txt")
        self.assertEqual(volume.read_bytes("/DCIM/Renamed.txt"), b"short-more" + bytes(10) + b"X")
        volume.unlink("/DCIM/Renamed.txt")
        self.assertFalse(volume.exists("/DCIM/Renamed.txt"))
        with self.assertRaises(Fat32DirectoryNotEmpty):
            volume.unlink("/DCIM")
        volume.unlink("/DCIM/Long File Name.txt")
        volume.unlink("/DCIM")
        volume.sync()

        remounted = Fat32Volume.mount(device)
        self.assertEqual(remounted.listdir(), [])
        remounted.close()
        volume.close()

    def test_full_readonly_and_corruption(self) -> None:
        device, volume = self.make_volume(256)
        cluster_bytes = volume.block_size * volume.sectors_per_cluster
        volume.write_bytes("/FULL.BIN", bytes(volume.free_clusters * cluster_bytes))
        with self.assertRaises(NoSpaceError):
            volume.write_bytes("/OVERFLOW.BIN", b"x")
        with self.assertRaises(Fat32Exists):
            volume.mkdir("/FULL.BIN")
        with self.assertRaises(Fat32InvalidPath):
            volume.stat("/../escape")
        volume.close()

        failed_device, failed = self.make_volume(256)
        free_before = failed.free_clusters
        failed_device.fail_write_block = failed._cluster_sector(3)
        with self.assertRaises(Fat32Error):
            failed.write_bytes("/FAIL.BIN", b"x")
        self.assertEqual(failed.free_clusters, free_before)
        self.assertEqual(failed.stat("/FAIL.BIN").size, 0)
        failed.unlink("/FAIL.BIN")
        failed.close()

        readonly_device, readonly = self.make_volume(256, readonly=True)
        with self.assertRaises(ReadOnlyError):
            readonly.write_bytes("/READONLY.TXT", b"x")
        readonly.close()

        corrupt_device = InMemoryBlockDevice(512, 256)
        format_fat32(corrupt_device)
        corrupt_device.write_blocks(0, bytes(512))
        with self.assertRaises(Fat32Corruption):
            Fat32Volume.mount(corrupt_device)

        chain_device = InMemoryBlockDevice(512, 256)
        format_fat32(chain_device)
        broken = Fat32Volume.mount(chain_device)
        broken._write_fat(2, 2)
        with self.assertRaises(Fat32Corruption):
            Fat32Volume.mount(chain_device)
        broken.close()
        self.assertGreater(readonly_device.block_count, 0)


if __name__ == "__main__":
    unittest.main()
