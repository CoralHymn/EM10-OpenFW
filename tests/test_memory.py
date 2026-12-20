"""内存别名与 MMIO 测试。"""

from __future__ import annotations

import unittest

from emulator.em10.devices import (
    CPUM,
    CPUM_HALT,
    TIMER_COUNTDOWN,
    UART_TXD,
    CpumDevice,
    TimerDevice,
    UartDevice,
)
from emulator.em10.errors import DeviceFault, MemoryFault
from emulator.em10.memory import Memory


class MemoryTests(unittest.TestCase):
    def test_cached_and_uncached_alias(self) -> None:
        memory = Memory()
        memory.map_region(0x60000000, b"abcd", name="dram")
        self.assertEqual(memory.read(0xA0000000, 4), 0x64636261)
        memory.write(0xA0000002, 2, 0x1234)
        self.assertEqual(memory.read(0x60000002, 2), 0x1234)

    def test_zero_fill_and_readonly(self) -> None:
        memory = Memory()
        memory.map_region(0x60001000, b"", memsz=16, writable=False, name="ro")
        self.assertEqual(memory.read(0x60001000, 4), 0)
        with self.assertRaises(MemoryFault):
            memory.write(0x60001000, 4, 1)

    def test_alignment_and_bounds(self) -> None:
        memory = Memory()
        memory.map_region(0x60000000, bytes(16))
        with self.assertRaisesRegex(MemoryFault, "未对齐"):
            memory.read(0x60000001, 2)
        with self.assertRaisesRegex(MemoryFault, "未对齐"):
            memory.write(0x60000001, 4, 0)
        with self.assertRaises(MemoryFault):
            memory.read(0x60000010, 4)

    def test_overlap_is_rejected(self) -> None:
        memory = Memory()
        memory.map_region(0x60000000, bytes(8))
        with self.assertRaisesRegex(MemoryFault, "重叠"):
            memory.map_region(0x60000004, bytes(8))

    def test_uart_timer_and_halt(self) -> None:
        output: list[int] = []
        timer = TimerDevice(10)
        cpum = CpumDevice()
        memory = Memory()
        memory.map_mmio(UART_TXD, 1, UartDevice(output.append))
        memory.map_mmio(TIMER_COUNTDOWN, 4, timer)
        memory.map_mmio(CPUM, 4, cpum)
        memory.write(UART_TXD, 1, ord("A"))
        memory.advance(3)
        self.assertEqual(output, [ord("A")])
        self.assertEqual(memory.read(TIMER_COUNTDOWN, 4), 7)
        memory.write(CPUM, 4, CPUM_HALT)
        self.assertTrue(cpum.halted)
        with self.assertRaises(DeviceFault):
            memory.write(UART_TXD, 4, 0)


if __name__ == "__main__":
    unittest.main()
