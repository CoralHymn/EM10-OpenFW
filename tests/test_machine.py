"""模拟器整机测试。"""

from __future__ import annotations

import unittest

from emulator.em10.machine import Machine
from protocol.emfw import SEG_EXECUTE, SEG_READ, SEG_WRITE, Segment, pack_image, parse_image


class MachineTests(unittest.TestCase):
    def make_image(self, code: bytes) -> bytes:
        return pack_image(
            0x7D991020,
            [
                Segment(
                    vaddr=0x7D991020,
                    data=code,
                    flags=SEG_READ | SEG_EXECUTE,
                ),
                Segment(
                    vaddr=0xBD994000,
                    data=b"",
                    memsz=0x1000,
                    flags=SEG_READ | SEG_WRITE,
                ),
            ],
        )

    def test_uart_and_halt(self) -> None:
        code = bytes.fromhex(
            "fc dc 18 00 70 98"
            "80 48"
            "f0 50"
            "24 40 80"
            "80 08"
            "60"
        )
        result = Machine(parse_image(self.make_image(code))).run()
        self.assertTrue(result.halted)
        self.assertEqual(result.output, b"H")

    def test_instruction_budget(self) -> None:
        code = bytes.fromhex("ca 00")
        result = Machine(parse_image(self.make_image(code)), max_instructions=5).run()
        self.assertFalse(result.halted)
        self.assertEqual(result.instructions, 5)


if __name__ == "__main__":
    unittest.main()
