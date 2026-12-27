"""模拟器整机测试。"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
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
        self.assertEqual(result.stop_reason, "halt")
        self.assertEqual(result.firmware_result, 0)
        self.assertEqual(result.output, b"H")

    def test_firmware_error_halt(self) -> None:
        code = bytes.fromhex(
            "fc dc 44 80 00 00"
            "80 07"
            "60"
            "24 40 80"
            "80 08"
            "60"
        )
        result = Machine(parse_image(self.make_image(code))).run()
        self.assertTrue(result.halted)
        self.assertEqual(result.stop_reason, "firmware-error")
        self.assertEqual(result.firmware_result, 7)

    def test_cli_returns_nonzero_for_firmware_error(self) -> None:
        code = bytes.fromhex(
            "fc dc 44 80 00 00"
            "80 07"
            "60"
            "24 40 80"
            "80 08"
            "60"
        )
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temporary:
            image = Path(temporary) / "error.efw"
            image.write_bytes(self.make_image(code))
            result = subprocess.run(
                [
                    sys.executable,
                    str(root / "emulator" / "em10emu.py"),
                    str(image),
                    "--json",
                ],
                cwd=root,
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=False,
            )
        self.assertEqual(result.returncode, 3)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["stop_reason"], "firmware-error")
        self.assertEqual(payload["firmware_result"], 7)

    def test_instruction_budget(self) -> None:
        code = bytes.fromhex("ca 00")
        result = Machine(parse_image(self.make_image(code)), max_instructions=5).run()
        self.assertFalse(result.halted)
        self.assertEqual(result.instructions, 5)


if __name__ == "__main__":
    unittest.main()
