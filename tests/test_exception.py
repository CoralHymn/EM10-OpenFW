"""软件异常向量、完整上下文和嵌套中断测试。"""

from __future__ import annotations

import unittest

from emulator.em10.cpu import CPU, PSW_IE, PSW_LM
from emulator.em10.errors import CpuFault
from emulator.em10.exception import (
    EXCEPTION_FRAME_SIZE,
    EXC_ILLEGAL_INSTRUCTION,
    EXC_MISALIGNED_ACCESS,
    EXC_SOFTWARE,
    ContextFrame,
    ExceptionController,
)
from emulator.em10.interrupt import InterruptController
from emulator.em10.memory import Memory


class ExceptionTests(unittest.TestCase):
    def make_memory(self) -> Memory:
        memory = Memory()
        code = bytearray(0x1000)
        code[0] = 0xCB
        code[0x400:0x405] = bytes.fromhex("FA FD 00 08 CB")
        code[0x800:0x802] = bytes.fromhex("F0 FD")
        memory.map_region(0x1000, code, writable=False, name="code")
        memory.map_region(0x2000, bytes(0x1000), name="stack")
        return memory

    def test_frame_round_trip_and_corruption(self) -> None:
        frame = ContextFrame(
            cause=EXC_SOFTWARE,
            fault_address=0x12345678,
            psw=0x09FF,
            pc=0x1000,
            sp=0x2800,
            mdr=0x11111111,
            lir=0x22222222,
            lar=0x33333333,
            d=(1, 2, 3, 4),
            a=(5, 6, 7, 8),
        )
        encoded = frame.encode()
        self.assertEqual(len(encoded), EXCEPTION_FRAME_SIZE)
        self.assertEqual(ContextFrame.decode(encoded), frame)
        corrupted = bytearray(encoded)
        corrupted[20] ^= 1
        with self.assertRaisesRegex(CpuFault, "校验和"):
            ContextFrame.decode(bytes(corrupted))

    def test_unmapped_vector_table_is_reported_as_empty(self) -> None:
        exceptions = ExceptionController()
        exceptions.bind_memory(Memory())
        self.assertEqual(exceptions.result()["vectors"], [])

    def test_injection_and_context_restore(self) -> None:
        memory = self.make_memory()
        exceptions = ExceptionController()
        exceptions.set_vector(EXC_SOFTWARE, 0x1400)
        cpu = CPU(memory, 0x1000, exceptions=exceptions)
        cpu.sp = 0x2800
        cpu.psw = PSW_IE | (7 << 8) | 0x05
        cpu.d[:] = [0x11111111, 0x22222222, 0x33333333, 0x44444444]
        cpu.a[:] = [0x55555555, 0x66666666, 0x77777777, 0x88888888]
        cpu.mdr = 0x99999999
        cpu.lir = 0xAAAAAAAA
        cpu.lar = 0xBBBBBBBB
        original = ContextFrame(
            cause=EXC_SOFTWARE,
            fault_address=0xDEADBEEF,
            psw=cpu.psw,
            pc=cpu.pc,
            sp=cpu.sp,
            mdr=cpu.mdr,
            lir=cpu.lir,
            lar=cpu.lar,
            d=tuple(cpu.d),
            a=tuple(cpu.a),
        )

        exceptions.inject(EXC_SOFTWARE, 0xDEADBEEF)
        cpu.step()
        self.assertEqual(cpu.pc, 0x1400)
        self.assertEqual(cpu.sp, 0x2800 - EXCEPTION_FRAME_SIZE)
        self.assertFalse(cpu.psw & PSW_IE)
        self.assertEqual(((cpu.psw & PSW_LM) >> 8), 2)
        frame_address = cpu.exception_frames[-1]
        self.assertEqual(ContextFrame.decode(memory.read_block(frame_address, EXCEPTION_FRAME_SIZE)), original)

        cpu.d[0] = 0
        cpu.a[0] = 0
        cpu.mdr = 0
        restored = cpu.restore_exception(frame_address)
        self.assertEqual(restored, original)
        self.assertEqual(cpu.d, list(original.d))
        self.assertEqual(cpu.a, list(original.a))
        self.assertEqual((cpu.pc, cpu.sp, cpu.psw), (original.pc, original.sp, original.psw))
        self.assertEqual((cpu.mdr, cpu.lir, cpu.lar), (original.mdr, original.lir, original.lar))
        self.assertEqual(cpu.exception_count, 1)
        self.assertEqual(cpu.exception_frames, ())
        with self.assertRaisesRegex(CpuFault, "不是当前栈顶"):
            cpu.restore_exception(frame_address)

    def test_illegal_instruction_enters_exception_vector(self) -> None:
        memory = Memory()
        code = bytearray(0x100)
        code[0] = 0xFF
        memory.map_region(0x1000, code, writable=False, name="code")
        memory.map_region(0x2000, bytes(0x1000), name="stack")
        exceptions = ExceptionController()
        exceptions.set_vector(EXC_ILLEGAL_INSTRUCTION, 0x1800)
        cpu = CPU(memory, 0x1000, exceptions=exceptions)
        cpu.sp = 0x2800

        cpu.step()
        self.assertEqual(cpu.pc, 0x1800)
        frame = ContextFrame.decode(memory.read_block(cpu.exception_frames[-1], EXCEPTION_FRAME_SIZE))
        self.assertEqual(frame.cause, EXC_ILLEGAL_INSTRUCTION)
        self.assertEqual(frame.pc, 0x1000)

    def test_misaligned_access_enters_exception_vector(self) -> None:
        memory = Memory()
        code = bytearray(0x100)
        code[:5] = bytes.fromhex("24 01 20 70 CB")
        memory.map_region(0x1000, code, writable=False, name="code")
        memory.map_region(0x2000, bytes(0x1000), name="stack")
        exceptions = ExceptionController()
        exceptions.set_vector(EXC_MISALIGNED_ACCESS, 0x1800)
        cpu = CPU(memory, 0x1000, exceptions=exceptions)
        cpu.sp = 0x2800

        cpu.step()
        cpu.step()
        self.assertEqual(cpu.pc, 0x1800)
        frame = ContextFrame.decode(memory.read_block(cpu.exception_frames[-1], EXCEPTION_FRAME_SIZE))
        self.assertEqual(frame.cause, EXC_MISALIGNED_ACCESS)
        self.assertEqual(frame.pc, 0x1003)

    def test_nested_interrupt_preserves_exception_frame(self) -> None:
        memory = self.make_memory()
        interrupts = InterruptController()
        interrupts.vector_base = 0x1000
        interrupts.ivar[1] = 0x0800
        interrupts.gicr[17] = (1 << 12) | (1 << 8) | 0x10
        exceptions = ExceptionController()
        exceptions.set_vector(EXC_SOFTWARE, 0x1400)
        cpu = CPU(memory, 0x1000, interrupts, exceptions)
        cpu.sp = 0x2800
        cpu.psw = PSW_IE | (7 << 8)

        exceptions.inject(EXC_SOFTWARE)
        cpu.step()
        exception_frame = cpu.exception_frames[-1]
        cpu.step()
        self.assertTrue(cpu.psw & PSW_IE)
        cpu.step()
        self.assertEqual(cpu.pc, 0x1800)
        self.assertEqual(cpu.sp, exception_frame - 8)
        self.assertEqual(cpu.interrupt_count, 1)
        cpu.step()
        self.assertEqual(cpu.pc, 0x1404)
        self.assertEqual(cpu.sp, exception_frame)
        self.assertTrue(cpu.psw & PSW_IE)
        self.assertEqual(ContextFrame.decode(memory.read_block(exception_frame, EXCEPTION_FRAME_SIZE)).cause, EXC_SOFTWARE)
        cpu.restore_exception(exception_frame)
        self.assertEqual((cpu.pc, cpu.sp), (0x1000, 0x2800))


if __name__ == "__main__":
    unittest.main()
