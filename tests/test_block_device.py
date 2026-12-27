"""块设备抽象与故障注入测试。"""

from __future__ import annotations

import unittest

from protocol.block_device import (
    BadBlockError,
    BlockDeviceError,
    BlockRangeError,
    InMemoryBlockDevice,
    NotReadyError,
    PowerLossError,
    ReadOnlyError,
)


class BlockDeviceTests(unittest.TestCase):
    def test_read_write_and_errors(self) -> None:
        device = InMemoryBlockDevice(512, 4)
        device.write_blocks(1, b"A" * 512)
        device.write_blocks(2, b"B" * 1024)
        self.assertEqual(device.read_blocks(1), b"A" * 512)
        self.assertEqual(device.read_blocks(2, 2), b"B" * 1024)
        device.erase_blocks(1, 1)
        self.assertEqual(device.read_blocks(1), bytes(512))
        device.flush()
        status = device.status()
        self.assertEqual(status["sector_size"], 512)
        self.assertEqual(status["sector_count"], 4)
        self.assertTrue(status["removable"])
        self.assertFalse(status["hardware_verified"])
        self.assertEqual(len(device.digest()), 64)

        with self.assertRaises(BlockRangeError):
            device.read_blocks(4)
        with self.assertRaises(BlockRangeError):
            device.read_blocks(-1)
        with self.assertRaises(BlockDeviceError):
            device.write_blocks(0, b"x")
        with self.assertRaises(BlockDeviceError):
            device.write_blocks(0, b"")

        readonly = InMemoryBlockDevice(512, 1, readonly=True)
        with self.assertRaises(ReadOnlyError):
            readonly.write_blocks(0, bytes(512))
        with self.assertRaises(ReadOnlyError):
            readonly.erase_blocks(0)

        bad = InMemoryBlockDevice(512, 4, bad_blocks=(2,))
        with self.assertRaises(BadBlockError):
            bad.read_blocks(1, 2)
        with self.assertRaises(BadBlockError):
            bad.write_blocks(2, bytes(512))

        failed = InMemoryBlockDevice(512, 2)
        failed.fail_read_block = 1
        with self.assertRaises(BlockDeviceError):
            failed.read_blocks(0, 2)
        failed.fail_write_block = 0
        with self.assertRaises(BlockDeviceError):
            failed.write_blocks(0, bytes(1024))

        power = InMemoryBlockDevice(512, 2)
        power.arm_power_loss()
        with self.assertRaises(PowerLossError):
            power.write_blocks(0, bytes(512))
        self.assertFalse(power.status()["ready"])
        with self.assertRaises(NotReadyError):
            power.read_blocks(0)
        power.clear_power_loss()
        self.assertEqual(power.read_blocks(0), bytes(512))


if __name__ == "__main__":
    unittest.main()
