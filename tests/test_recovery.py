"""A/B 槽、journal、启动计数、回滚和读回校验测试。"""

from __future__ import annotations

import hashlib
import unittest

from recovery.engine import CandidateTooLarge, JournalError, ReadbackError, RecoveryEngine, RecoveryError
from recovery.nand import ECCError, NandModel, NandPowerLoss


class RecoveryTests(unittest.TestCase):
    @staticmethod
    def engine(*, max_attempts: int = 3) -> RecoveryEngine:
        nand = NandModel(page_size=256, spare_size=32, pages_per_block=8, block_count=4)
        return RecoveryEngine(nand, max_boot_attempts=max_attempts)

    def test_ab_slots_and_boot_count(self) -> None:
        engine = self.engine()
        first = engine.install(b"firmware-A" * 32, image_id="A")
        self.assertEqual(first["slot"], "A")
        engine.mark_boot_success()
        second = engine.install(b"firmware-B" * 32, image_id="B")
        self.assertEqual(second["slot"], "B")
        self.assertEqual(second["fallback"], "A")
        self.assertEqual(engine.boot_attempt().attempts, 1)
        self.assertEqual(engine.boot_attempt().attempts, 2)
        self.assertEqual(engine.boot_attempt().attempts, 3)
        decision = engine.boot_attempt()
        self.assertTrue(decision.rolled_back)
        self.assertEqual(decision.slot, "A")
        self.assertEqual(decision.reason, "boot-attempts-exceeded")
        self.assertEqual(engine.state()["confirmed"], False)
        self.assertEqual(engine.boot_attempt().attempts, 2)
        self.assertEqual(engine.boot_attempt().attempts, 3)
        with self.assertRaisesRegex(RecoveryError, "均已耗尽"):
            engine.boot_attempt()

    def test_journal_power_loss(self) -> None:
        # 4 次 journal 各含 erase/write，加上槽 erase、6 个数据页和 2 个元数据页。
        for cut in range(1, 18):
            with self.subTest(cut=cut):
                engine = self.engine()
                engine.install(b"firmware-A" * 32, image_id="A")
                engine.nand.arm_power_loss(cut)
                with self.assertRaises(NandPowerLoss):
                    engine.install(b"firmware-B" * 32, image_id="B")
                engine.reboot()
                expected = "B" if cut == 17 else "A"
                self.assertEqual(engine.state()["active"], expected)
                self.assertTrue(engine._slot_is_valid(expected))
                decision = engine.boot_attempt()
                self.assertEqual(decision.slot, expected)

    def test_rollback_and_readback(self) -> None:
        engine = self.engine()
        engine.install(b"firmware-A" * 32, image_id="A")
        engine.install(b"firmware-B" * 32, image_id="B")
        self.assertTrue(engine.verify_slot("B")["readback_verified"])
        block = engine.slot_blocks["B"]
        engine.nand.inject_bit_flip(block, 0, 3)
        self.assertEqual(engine.verify_slot("B")["sha256"], hashlib.sha256(b"firmware-B" * 32).hexdigest())
        engine.nand.inject_bit_flip(block, 0, 11)
        with self.assertRaises((ECCError, ReadbackError)):
            engine.verify_slot("B")
        decision = engine.rollback()
        self.assertEqual(decision.slot, "A")
        self.assertTrue(decision.rolled_back)
        self.assertEqual(engine.boot_attempt().slot, "A")

    def test_corrupt_journal_falls_back_then_fails_closed(self) -> None:
        engine = self.engine()
        engine.install(b"firmware-A" * 32, image_id="A")
        engine.install(b"firmware-B" * 32, image_id="B")
        current = engine.journal.current_block
        engine.nand.inject_bit_flip(current, 0, 2)
        engine.nand.inject_bit_flip(current, 0, 9)
        engine.reboot()
        self.assertEqual(engine.state()["active"], "A")
        self.assertEqual(engine.boot_attempt().slot, "A")

        engine = self.engine()
        engine.install(b"firmware-A" * 32, image_id="A")
        for block in (0, 1):
            engine.nand.inject_bit_flip(block, 0, 2)
            engine.nand.inject_bit_flip(block, 0, 9)
        with self.assertRaises(JournalError):
            engine.reboot()

    def test_state_snapshot_isolated_from_internal_counters(self) -> None:
        engine = self.engine()
        engine.install(b"firmware-A" * 32, image_id="A")
        engine.install(b"firmware-B" * 32, image_id="B")
        engine.boot_attempt()
        snapshot = engine.state()
        snapshot["slot_attempts"]["B"] = 0
        self.assertEqual(engine.state()["slot_attempts"]["B"], 1)
        self.assertEqual(engine.boot_attempt().attempts, 2)

    def test_legacy_journal_is_rejected_without_reinitialization(self) -> None:
        engine = self.engine()
        engine.install(b"firmware-A" * 32, image_id="A")
        legacy = engine.state()
        legacy.pop("slot_attempts")
        legacy["version"] = 1
        legacy["sequence"] = 999
        record = engine.journal._encode(legacy).ljust(engine.nand.page_size, b"\xFF")
        for block in (0, 1):
            engine.nand.erase_block(block)
            engine.nand.program_page(block, 0, record)
        with self.assertRaises(JournalError):
            RecoveryEngine(engine.nand)

    def test_reopen_uses_persisted_attempt_limit(self) -> None:
        engine = self.engine(max_attempts=3)
        engine.install(b"firmware-A" * 32, image_id="A")
        engine.install(b"firmware-B" * 32, image_id="B")
        self.assertEqual(engine.boot_attempt().attempts, 1)
        reopened = RecoveryEngine(engine.nand, max_boot_attempts=1)
        self.assertEqual(reopened.state()["max_attempts"], 3)
        self.assertEqual(reopened.boot_attempt().attempts, 2)

    def test_invalid_journal_state_uses_previous_record(self) -> None:
        engine = self.engine()
        engine.install(b"firmware-A" * 32, image_id="A")
        engine.install(b"firmware-B" * 32, image_id="B")
        engine.journal.append({"active": "Z"})
        engine.reboot()
        self.assertEqual(engine.state()["active"], "B")
        self.assertEqual(engine.boot_attempt().slot, "B")

    def test_negative_install_and_rollback(self) -> None:
        engine = self.engine()
        with self.assertRaises(RecoveryError):
            engine.install(b"")
        with self.assertRaises(CandidateTooLarge):
            engine.install(b"x" * (engine.capacity + 1))
        with self.assertRaises(RecoveryError):
            engine.rollback()
        engine.install(b"firmware-A" * 32, image_id="A")
        with self.assertRaises(RecoveryError):
            engine.install(b"other", preferred_slot="A")
        with self.assertRaises(RecoveryError):
            engine.verify_slot("C")


if __name__ == "__main__":
    unittest.main()
