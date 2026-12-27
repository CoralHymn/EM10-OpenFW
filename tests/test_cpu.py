"""MN103S CPU 子集测试。"""

from __future__ import annotations

import struct
import unittest

from emulator.em10.cpu import CPU, PSW_N, PSW_V, PSW_Z
from emulator.em10.errors import CpuFault, MemoryFault
from emulator.em10.memory import Memory


class CpuTests(unittest.TestCase):
    def make_cpu(self, code: bytes, *, sp: int = 0x2800) -> CPU:
        memory = Memory()
        memory.map_region(0x1000, code, writable=False, name="code")
        memory.map_region(0x2000, bytes(0x1000), name="stack")
        cpu = CPU(memory, 0x1000)
        cpu.sp = sp
        return cpu

    def test_immediate_mov_and_zero_extension(self) -> None:
        cpu = self.make_cpu(bytes([0x80, 0xFF, 0x90, 0x7F]))
        cpu.step()
        cpu.step()
        self.assertEqual(cpu.d[0], 0xFFFFFFFF)
        self.assertEqual(cpu.a[0], 0x7F)

    def test_word_and_byte_memory(self) -> None:
        cpu = self.make_cpu(
            bytes.fromhex("fc dc 00 20 00 00 fc cc 78 56 34 12 60 f0 40 70")
        )
        cpu.memory.write(0x2000, 4, 0xAABBCCDD)
        for _ in range(3):
            cpu.step()
        self.assertEqual(cpu.memory.read(0x2000, 4), 0x12345678)
        cpu.memory.write(0x2000, 4, 0xAABBCCDD)
        cpu.step()
        self.assertEqual(cpu.d[0], 0xDD)
        cpu.step()
        self.assertEqual(cpu.d[0], 0xAABBCCDD)

    def test_add_flags_and_compare(self) -> None:
        cpu = self.make_cpu(bytes([0xE4, 0xA0, 0x00]))
        cpu.d[0] = 0x7FFFFFFF
        cpu.d[1] = 1
        cpu.step()
        self.assertEqual(cpu.d[0], 0x80000000)
        self.assertTrue(cpu.psw & PSW_N)
        self.assertTrue(cpu.psw & PSW_V)
        cpu.step()
        self.assertFalse(cpu.psw & PSW_Z)

    def test_conditional_branch_uses_current_pc(self) -> None:
        cpu = self.make_cpu(bytes([0x80, 0x01, 0xA0, 0x01, 0xC8, 0x04, 0x80, 0x02, 0xCB]))
        for _ in range(3):
            cpu.step()
        self.assertEqual(cpu.d[0], 1)
        self.assertEqual(cpu.pc, 0x1008)

    def test_unconditional_jump_uses_current_pc(self) -> None:
        cpu = self.make_cpu(bytes([0xCC, 0x03, 0x00, 0xCB, 0xCB]))
        cpu.step()
        self.assertEqual(cpu.pc, 0x1003)

    def test_call_and_ret_stack_contract(self) -> None:
        code = struct.pack("<i", 9) + bytes([0x00, 0x00])
        code = bytes([0xDD]) + code + bytes([0x80, 0x07])
        function = bytes([0x80, 0x05, 0xDF, 0x00, 0x00])
        cpu = self.make_cpu(code + function)
        cpu.step()
        self.assertEqual(cpu.pc, 0x1009)
        self.assertEqual(cpu.memory.read(cpu.sp, 4), 0x1007)
        cpu.step()
        cpu.step()
        self.assertEqual(cpu.pc, 0x1007)
        cpu.step()
        self.assertEqual(cpu.d[0], 7)

    def test_movm_frame_and_ret(self) -> None:
        cpu = self.make_cpu(bytes([0xCF, 0x10, 0x3F, 0xF2, 0xFC, 0xDF, 0x10, 0x04]), sp=0x2004)
        cpu.a[3] = 0x12345678
        cpu.memory.write(0x2004, 4, 0x1800)
        for _ in range(4):
            cpu.step()
        self.assertEqual(cpu.pc, 0x1800)
        self.assertEqual(cpu.a[3], 0x12345678)
        self.assertEqual(cpu.sp, 0x2004)

    def test_movm_other_restores_general_registers(self) -> None:
        cpu = self.make_cpu(bytes([0xCF, 0xF8, 0xCE, 0xF8]))
        cpu.d[0] = 0x11111111
        cpu.d[1] = 0x22222222
        cpu.d[2] = 0x33333333
        cpu.d[3] = 0x44444444
        cpu.a[0] = 0x55555555
        cpu.a[1] = 0x66666666
        cpu.a[2] = 0x77777777
        cpu.a[3] = 0x88888888
        cpu.mdr = 0x99999999
        cpu.lir = 0xAAAAAAAA
        cpu.lar = 0xBBBBBBBB
        cpu.step()
        cpu.step()
        self.assertEqual(cpu.d, [0x11111111, 0x22222222, 0x33333333, 0x44444444])
        self.assertEqual(cpu.a, [0x55555555, 0x66666666, 0x77777777, 0x88888888])
        self.assertEqual(cpu.mdr, 0x99999999)
        self.assertEqual(cpu.lir, 0xAAAAAAAA)
        self.assertEqual(cpu.lar, 0xBBBBBBBB)
        self.assertEqual(cpu.sp, 0x2800)

    def test_arithmetic_shift_right_immediate(self) -> None:
        cpu = self.make_cpu(bytes.fromhex("F8 C8 01 F8 C8 1F"))
        cpu.d[0] = 0x80000000
        cpu.step()
        self.assertEqual(cpu.d[0], 0xC0000000)
        self.assertTrue(cpu.psw & PSW_N)
        cpu.step()
        self.assertEqual(cpu.d[0], 0xFFFFFFFF)

    def test_shift_left_two_immediate_opcode(self) -> None:
        cpu = self.make_cpu(bytes([0x54]))
        cpu.d[0] = 0x30000000
        cpu.step()
        self.assertEqual(cpu.d[0], 0xC0000000)
        self.assertTrue(cpu.psw & PSW_N)

    def test_multiply_data_registers(self) -> None:
        cpu = self.make_cpu(bytes.fromhex("F2 44"))
        cpu.d[0] = 0x12345678
        cpu.d[1] = 0x01010101
        cpu.step()
        self.assertEqual(cpu.d[0], (0x12345678 * 0x01010101) & 0xFFFFFFFF)

    def test_halfword_extension_and_immediate_bitwise(self) -> None:
        cpu = self.make_cpu(bytes([0x18, 0x1C, 0xFA, 0xE0, 0xFF, 0x00]))
        cpu.d[0] = 0x0000ABCD
        cpu.step()
        self.assertEqual(cpu.d[0], 0xFFFFABCD)
        cpu.d[0] = 0x12345678
        cpu.step()
        self.assertEqual(cpu.d[0], 0x5678)
        cpu.d[0] = 0x12345678
        cpu.step()
        self.assertEqual(cpu.d[0], 0x78)

    def test_absolute_word_load_and_store(self) -> None:
        cpu = self.make_cpu(bytes.fromhex("fc a4 00 30 00 00 fc 81 00 30 00 00"))
        cpu.memory.map_region(0x3000, bytes(4), name="data")
        cpu.memory.write(0x3000, 4, 0x12345678)
        cpu.step()
        self.assertEqual(cpu.d[0], 0x12345678)
        cpu.d[0] = 0xAABBCCDD
        cpu.step()
        self.assertEqual(cpu.memory.read(0x3000, 4), 0xAABBCCDD)

    def test_rejects_unknown_and_am33_instructions(self) -> None:
        with self.assertRaises(CpuFault):
            self.make_cpu(bytes([0xFF])).step()
        with self.assertRaisesRegex(CpuFault, "AM33"):
            self.make_cpu(bytes([0xCF, 0x01])).step()

    def test_rejects_unaligned_word_access(self) -> None:
        cpu = self.make_cpu(bytes.fromhex("fc dc 01 20 00 00 70"))
        with self.assertRaises(MemoryFault):
            cpu.step()
            cpu.step()


if __name__ == "__main__":
    unittest.main()
