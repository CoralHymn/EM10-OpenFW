"""中断控制器、Timer1 和 CPU 中断入口测试。"""

from __future__ import annotations

import unittest

from emulator.em10.cpu import CPU, PSW_IE
from emulator.em10.errors import DeviceFault
from emulator.em10.interrupt import (
    CPU0_BLOCK,
    GICR_BASE,
    IAGR,
    IVAR_BASE,
    IVAR_VECTOR_BASE,
    TIMER_BASE,
    TIMER_IEN,
    TIMER_IST,
    InterruptController,
    TimerDevice,
)
from emulator.em10.memory import Memory


class InterruptTests(unittest.TestCase):
    def test_gicr_mask_and_priority(self) -> None:
        controller = InterruptController()
        controller.write(GICR_BASE + 17 * 4, 4, (1 << 12) | (1 << 8) | (1 << 4) | 1)
        self.assertEqual(controller.best_pending(), (1, 17))
        controller.write(GICR_BASE + 17 * 4, 4, (1 << 12) | (1 << 8) | 1)
        self.assertIsNone(controller.best_pending())

    def test_route_pending_iagar_and_vector(self) -> None:
        controller = InterruptController()
        controller.write(GICR_BASE + 17 * 4, 4, (1 << 12) | (1 << 8))
        controller.write(CPU0_BLOCK + 58 * 4, 4, 1 << 1)
        controller.set_irq(58, True)
        self.assertEqual(controller.best_pending(), (1, 17))
        self.assertEqual(controller.read(CPU0_BLOCK + 0x204, 4), 59 * 4)
        self.assertEqual(controller.read(IAGR, 4), 17 * 4)
        controller.write(IVAR_VECTOR_BASE, 4, 0x7D990000)
        controller.write(IVAR_BASE + 4, 4, 0x1234)
        self.assertEqual(controller.vector(1), 0x7D991234)

    def test_timer_periodic_irq_and_ack(self) -> None:
        events: list[tuple[int, bool]] = []
        timer = TimerDevice(irq_callback=lambda irq, asserted: events.append((irq, asserted)))
        timer.write(TIMER_BASE + 0x28 + 4, 4, 4)
        timer.write(TIMER_IEN, 4, 1)
        timer.write(TIMER_IST, 4, 1)
        timer.write(TIMER_BASE + 4, 4, 0xC0)
        timer.advance(4)
        self.assertEqual(events, [])
        timer.advance(1)
        self.assertEqual(events[-1], (58, True))
        self.assertEqual(timer.read(TIMER_IST, 4), 1)
        timer.write(TIMER_IST, 4, 1)
        self.assertEqual(events[-1], (58, False))
        self.assertEqual(timer.read(TIMER_IST, 4), 0)

    def test_unknown_cpu_block_register_fails(self) -> None:
        controller = InterruptController()
        with self.assertRaises(DeviceFault):
            controller.read(CPU0_BLOCK + 0x400, 4)
        with self.assertRaises(DeviceFault):
            controller.write(CPU0_BLOCK + 0x400, 4, 0)

    def test_cpu_takes_and_returns_from_interrupt(self) -> None:
        memory = Memory()
        code = bytearray(0x1000)
        code[0] = 0xCB
        code[0x400:0x402] = b"\xF0\xFD"
        memory.map_region(0x1000, code, writable=False, name="code")
        memory.map_region(0x2000, bytes(0x1000), name="stack")
        controller = InterruptController()
        controller.vector_base = 0x00001000
        controller.ivar[1] = 0x0400
        controller.gicr[17] = (1 << 12) | (1 << 8) | 0x10
        cpu = CPU(memory, 0x1000, controller)
        cpu.sp = 0x2800
        cpu.psw = PSW_IE | (7 << 8)

        cpu.step()
        self.assertEqual(cpu.pc, 0x1400)
        self.assertEqual(cpu.sp, 0x27F8)
        self.assertFalse(cpu.psw & PSW_IE)
        self.assertEqual(cpu.interrupt_count, 1)
        self.assertEqual(memory.read(0x27F8, 4), PSW_IE | (7 << 8))
        self.assertEqual(memory.read(0x27FC, 4), 0x1000)

        cpu.step()
        self.assertEqual(cpu.pc, 0x1000)
        self.assertEqual(cpu.sp, 0x2800)
        self.assertEqual(cpu.psw, PSW_IE | (7 << 8))
        self.assertEqual(cpu.instructions, 1)


if __name__ == "__main__":
    unittest.main()
