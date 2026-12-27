"""NAND 坏块、ECC、1→0 编程和掉电模型测试。"""

from __future__ import annotations

import unittest

from recovery.nand import ECCError, NandError, NandModel, NandPowerLoss, decode_ecc, encode_ecc


class NandTests(unittest.TestCase):
    def model(self, **kwargs: int) -> NandModel:
        values = {"page_size": 256, "spare_size": 32, "pages_per_block": 4, "block_count": 4}
        values.update(kwargs)
        return NandModel(**values)

    def test_bad_blocks_and_ecc(self) -> None:
        nand = self.model()
        nand.erase_block(0)
        data = bytes(range(256))
        nand.program_page(0, 0, data, b"meta")
        self.assertEqual(nand.read_page(0, 0).data, data)
        self.assertEqual(nand.read_raw_page(0, 0)[1][4:8], b"meta")

        nand.inject_bit_flip(0, 0, 19)
        corrected = nand.read_page(0, 0)
        self.assertEqual(corrected.data, data)
        self.assertEqual(corrected.corrected_bits, 1)
        with self.assertRaises(ECCError):
            nand.read_page(0, 0, strict_ecc=True)
        nand.inject_bit_flip(0, 0, 27)
        with self.assertRaises(ECCError):
            nand.read_page(0, 0)

        nand.mark_bad_block(1)
        with self.assertRaisesRegex(NandError, "坏块"):
            nand.erase_block(1)
        with self.assertRaisesRegex(NandError, "坏块"):
            nand.read_page(1, 0)

    def test_programming_is_one_to_zero(self) -> None:
        nand = self.model()
        with self.assertRaisesRegex(NandError, "尚未擦除"):
            nand.program_page(0, 0, bytes(256))
        nand.erase_block(0)
        nand.program_page(0, 0, b"\xF0" * 256)
        nand.program_page(0, 0, b"\x0F" * 256)
        self.assertEqual(nand.read_page(0, 0).data, b"\x00" * 256)
        nand.program_page(0, 0, b"\xFF" * 256)
        self.assertEqual(nand.read_page(0, 0).data, b"\x00" * 256)

    def test_power_loss(self) -> None:
        nand = self.model()
        nand.erase_block(0)
        nand.arm_power_loss(1)
        with self.assertRaises(NandPowerLoss):
            nand.program_page(0, 0, bytes(256))
        self.assertTrue(nand.power_lost)
        with self.assertRaises(NandPowerLoss):
            nand.read_page(0, 0)
        nand.power_on()
        self.assertFalse(nand.power_lost)
        self.assertEqual(nand.read_page(0, 0).data, bytes(256))

        nand.arm_power_loss(1)
        with self.assertRaises(NandPowerLoss):
            nand.erase_block(0)
        nand.power_on()
        self.assertEqual(nand.read_page(0, 0).data, b"\xFF" * 256)

    def test_negative_geometry_and_ecc_inputs(self) -> None:
        with self.assertRaises(ValueError):
            self.model(block_count=0)
        with self.assertRaises(ValueError):
            encode_ecc(b"")
        with self.assertRaises(ECCError):
            decode_ecc(b"abc", b"bad")
        data = b"abcdefgh"
        ecc = encode_ecc(data)
        damaged = bytearray(data)
        damaged[0] ^= 1
        damaged[7] ^= 0x80
        with self.assertRaises(ECCError):
            decode_ecc(bytes(damaged), ecc)
        damaged = bytearray(data)
        damaged[0] ^= 1
        damaged_ecc = bytearray(ecc)
        damaged_ecc[3] ^= 1
        with self.assertRaises(ECCError):
            decode_ecc(bytes(damaged), bytes(damaged_ecc))
        with self.assertRaises(ECCError):
            decode_ecc(data, bytes(damaged_ecc))
        damaged_ecc = bytearray(ecc)
        damaged_ecc[2] |= 0x02
        with self.assertRaises(ECCError):
            decode_ecc(bytes(damaged), bytes(damaged_ecc))


if __name__ == "__main__":
    unittest.main()
