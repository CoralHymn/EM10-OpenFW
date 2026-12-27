"""统一启动入口、复位原因、内存自检和启动日志契约测试。"""

from __future__ import annotations

from pathlib import Path
import unittest

from emulator.em10.machine import Machine
from emulator.em10.memory import Memory, MemoryAccessFault
from emulator.em10.reset import MemorySelftestError, ResetCause, ResetController, memory_selftest
from protocol.emfw import SEG_EXECUTE, SEG_READ, SEG_WRITE, Segment, pack_image, parse_image

ROOT = Path(__file__).resolve().parents[1]


class BootTests(unittest.TestCase):
    def test_profiles_share_entry_contract(self) -> None:
        makefile = (ROOT / "firmware" / "Makefile").read_text(encoding="utf-8")
        start = (ROOT / "firmware" / "src" / "start.S").read_text(encoding="utf-8")
        self.assertIn("COMMON_OBJECTS = $(BUILD_DIR)/start.o $(BUILD_DIR)/main.o $(BUILD_DIR)/boot.o", makefile)
        self.assertIn("_start:", start)
        self.assertIn("mov _stack_top,a0", start)
        self.assertIn("call _em10_boot_prepare,[],0", start)
        boot_source = (ROOT / "firmware" / "src" / "boot.c").read_text(encoding="utf-8")
        for line in boot_source.splitlines():
            if line.startswith("extern volatile"):
                self.assertNotIn(" _", line, "MN103S C 符号由编译器添加下划线")
        self.assertFalse((ROOT / "firmware" / "src" / "start-camera.S").exists())
        self.assertFalse((ROOT / "firmware" / "src" / "start-interrupt.S").exists())
        for name in ("link.ld", "link-camera.ld", "link-interrupt.ld"):
            linker = (ROOT / "firmware" / "src" / name).read_text(encoding="utf-8")
            for symbol in ("_data_load", "_data_start", "_data_end", "_bss_start", "_bss_end", "_stack_start", "_stack_top"):
                self.assertIn(symbol, linker)

    def test_data_bss_and_stack(self) -> None:
        start = (ROOT / "firmware" / "src" / "start.S").read_text(encoding="utf-8")
        data_loop = start.index("mov _data_load,a0")
        bss_loop = start.index("mov _bss_start,a0")
        stack_setup = start.index("mov _stack_top,a0")
        self.assertLess(stack_setup, data_loop)
        self.assertLess(data_loop, bss_loop)
        self.assertIn("mov d0,(a1)", start[data_loop:bss_loop])
        self.assertIn("clr d0", start[bss_loop:])
        self.assertIn(". = ALIGN(8);", (ROOT / "firmware" / "src" / "link.ld").read_text(encoding="utf-8"))

    def test_reset_causes(self) -> None:
        controller = ResetController()
        self.assertEqual(controller.result()["cause"], "cold")
        self.assertEqual(controller.reset("warm").cause, ResetCause.WARM)
        self.assertEqual(controller.reset(ResetCause.WATCHDOG).cause, ResetCause.WATCHDOG)
        with self.assertRaises(ValueError):
            controller.reset("invalid")
        self.assertEqual(controller.generation, 2)
        self.assertEqual([event.cause for event in controller.history], [
            ResetCause.WARM,
            ResetCause.WATCHDOG,
        ])

    def test_memory_selftest(self) -> None:
        memory = Memory()
        memory.map_region(0x6000, bytes(0x100), name="ram")
        result = memory_selftest(memory, 0x6000, 0x40)
        self.assertTrue(result.to_dict()["passed"])
        self.assertEqual(result.patterns, 6)
        self.assertEqual(memory.read_block(0x6000, 0x40), bytes(0x40))

        memory.inject_access_fault(MemoryAccessFault(0x6004, 4, "write", 1))
        with self.assertRaises(MemorySelftestError) as caught:
            memory_selftest(memory, 0x6000, 0x40)
        self.assertEqual(caught.exception.address, 0x6004)
        self.assertEqual(memory.fault_result(), {"pending": 0, "taken": 1})

    def test_startup_log(self) -> None:
        source = (ROOT / "firmware" / "src" / "boot.c").read_text(encoding="utf-8")
        for text in (
            "boot begin",
            "boot version=",
            "boot profile=",
            "boot reset=",
            "boot data=OK",
            "boot bss=OK",
            "boot stack=OK",
            "boot memory=OK",
            "boot ready",
        ):
            self.assertIn(text, source)
        self.assertIn("#ifdef EM10_BOOT_PROFILE", source)
        self.assertIn("-DEM10_BOOT_PROFILE", (ROOT / "firmware" / "Makefile").read_text(encoding="utf-8"))

    def test_loader_supplies_reset_cause_to_firmware(self) -> None:
        code = bytes.fromhex(
            "fc dc 00 40 99 bd"
            "60"
            "24 40 80"
            "80 08"
            "60"
        )
        image = parse_image(pack_image(0x7D991020, [
            Segment(vaddr=0x7D991020, data=code, flags=SEG_READ | SEG_EXECUTE),
            Segment(vaddr=0xBD994000, data=b"", memsz=0x1000, flags=SEG_READ | SEG_WRITE),
        ]))
        machine = Machine(image, reset_cause=ResetCause.WATCHDOG)
        result = machine.run()
        self.assertTrue(result.halted)
        self.assertEqual(result.reset["cause"], "watchdog")
        self.assertEqual(machine.memory.read(0xBD994000, 4), int(ResetCause.WATCHDOG))


if __name__ == "__main__":
    unittest.main()
