"""确定性 SD 卡模型测试。"""

from __future__ import annotations

from pathlib import Path
import unittest

from emulator.em10.sd import SDCard
from protocol.block_device import BadBlockError, NotReadyError, PowerLossError, ReadOnlyError, SDInitError


class SdTests(unittest.TestCase):
    def test_init_read_write(self) -> None:
        card = SDCard(block_count=16)
        with self.assertRaises(NotReadyError):
            card.read_blocks(0)
        card.initialize()
        card.write_blocks(0, b"S" * 512)
        card.flush()
        self.assertEqual(card.read_blocks(0), b"S" * 512)
        self.assertEqual(card.digest(), card.digest())
        status = card.status()
        self.assertEqual(status["kind"], "sd-model")
        self.assertTrue(status["ready"])
        self.assertTrue(status["removable"])
        self.assertFalse(status["hardware_verified"])

    def test_init_failure_and_bad_blocks(self) -> None:
        card = SDCard(block_count=16, init_failures=1)
        with self.assertRaises(SDInitError):
            card.initialize()
        card.initialize()
        self.assertTrue(card.initialized)

        with self.assertRaises(SDInitError):
            SDCard(block_count=16, present=False).initialize()
        with self.assertRaises(SDInitError):
            SDCard(block_count=16, bad_card=True).initialize()

        bad = SDCard(block_count=16, bad_blocks=(3,))
        bad.initialize()
        with self.assertRaises(BadBlockError):
            bad.read_blocks(2, 2)
        with self.assertRaises(BadBlockError):
            bad.write_blocks(3, bytes(512))

        protected = SDCard(block_count=16, write_protect=True)
        protected.initialize()
        with self.assertRaises(ReadOnlyError):
            protected.write_blocks(0, bytes(512))
        fixed_readonly = SDCard(block_count=16, readonly=True)
        fixed_readonly.initialize()
        self.assertTrue(fixed_readonly.readonly)
        removed = SDCard(block_count=16)
        removed.initialize()
        removed.present = False
        with self.assertRaises(NotReadyError):
            removed.read_blocks(0)

        power = SDCard(block_count=16)
        power.initialize()
        power.arm_power_loss()
        with self.assertRaises(PowerLossError):
            power.write_blocks(0, bytes(512))
        self.assertFalse(power.status()["ready"])
        with self.assertRaises(NotReadyError):
            power.read_blocks(0)

    def test_controller_stays_blocked_without_register_access(self) -> None:
        source = (Path(__file__).resolve().parents[1] / "firmware" / "src" / "sd_controller.c").read_text(
            encoding="utf-8"
        )
        self.assertIn("BLOCK_DEVICE_RESULT_EVIDENCE_MISSING", source)
        self.assertNotIn("REG32", source)
        self.assertNotIn("REG8", source)


if __name__ == "__main__":
    unittest.main()
