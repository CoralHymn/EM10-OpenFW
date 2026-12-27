"""未验证恢复候选包格式、摘要、兼容性和负向测试。"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from protocol.candidate import (
    MANIFEST_NAME,
    PAYLOAD_NAME,
    SUMS_NAME,
    WARNING,
    CandidateFormatError,
    build_package,
    load_package,
    validate_manifest,
)
from protocol.emfw import SEG_EXECUTE, SEG_READ, Segment, pack_image

ROOT = Path(__file__).resolve().parents[1]


class CandidateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.firmware = pack_image(0x1000, [Segment(vaddr=0x1000, data=b"\x00\x01\x02\x03" * 32, flags=SEG_READ | SEG_EXECUTE)])
        self.source = self.root / "firmware.efw"
        self.source.write_bytes(self.firmware)
        self.package = self.root / "candidate"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def refresh_sums(self, root: Path) -> None:
        names = ("payload.efw", MANIFEST_NAME, "simulation.json", "WARNING.txt")
        sums = "".join(f"{hashlib.sha256((root / name).read_bytes()).hexdigest()}  {name}\n" for name in names)
        (root / SUMS_NAME).write_text(sums, encoding="utf-8")

    def test_unverified_package(self) -> None:
        manifest = build_package(self.source, self.package)
        loaded, payload = load_package(self.package)
        self.assertEqual(loaded, manifest)
        self.assertEqual(payload, self.firmware)
        self.assertEqual(loaded["safety"]["warning"], WARNING)
        self.assertFalse(loaded["safety"]["hardware_verified"])
        self.assertFalse(loaded["safety"]["flash_ready"])
        self.assertFalse(loaded["safety"]["flashing_authorized"])
        self.assertEqual((self.package / "WARNING.txt").read_text(encoding="utf-8").strip(), WARNING)
        self.assertFalse((self.package / "flash.bin").exists())

        for field in ("hardware_verified", "flash_ready", "flashing_authorized"):
            unsafe = deepcopy(manifest)
            unsafe["safety"][field] = True
            with self.subTest(field=field), self.assertRaises(CandidateFormatError):
                validate_manifest(unsafe, firmware=self.firmware)

    def test_digests_and_compatibility(self) -> None:
        manifest = build_package(self.source, self.package)
        self.assertEqual(manifest["compatibility"]["board"], "E113")
        self.assertEqual(manifest["image"]["sha256"], hashlib.sha256(self.firmware).hexdigest())
        self.assertIn(f"  {PAYLOAD_NAME}\n", (self.package / SUMS_NAME).read_text(encoding="utf-8"))

        payload = self.package / PAYLOAD_NAME
        payload.write_bytes(payload.read_bytes()[:-1] + b"\xff")
        with self.assertRaisesRegex(CandidateFormatError, "摘要不匹配"):
            load_package(self.package)

        package = self.root / "wrong-board"
        build_package(self.source, package)
        path = package / MANIFEST_NAME
        changed = json.loads(path.read_text(encoding="utf-8"))
        changed["compatibility"]["board"] = "E999"
        path.write_text(json.dumps(changed, ensure_ascii=False), encoding="utf-8")
        with self.assertRaisesRegex(CandidateFormatError, "兼容性"):
            validate_manifest(changed, firmware=self.firmware)

    def test_cli_generates_verifiable_package(self) -> None:
        output = self.root / "cli-candidate"
        result = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "candidate.py"), "--firmware", str(self.source), "--output", str(output)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(WARNING, result.stdout)
        self.assertIn("hardware_verified=false flash_ready=false", result.stdout)
        load_package(output)

    def test_truncated_and_unsafe_inputs_are_rejected(self) -> None:
        self.source.write_bytes(self.firmware[:-1])
        with self.assertRaises(CandidateFormatError):
            build_package(self.source, self.package)
        self.source.write_bytes(self.firmware)
        build_package(self.source, self.package)
        sums = self.package / SUMS_NAME
        sums.write_text("../outside  " + "0" * 64 + "\n", encoding="utf-8")
        with self.assertRaises(CandidateFormatError):
            load_package(self.package)

    def test_simulation_cannot_claim_readback_without_verification(self) -> None:
        build_package(self.source, self.package)
        simulation_path = self.package / "simulation.json"
        simulation = json.loads(simulation_path.read_text(encoding="utf-8"))
        simulation["installation"]["readback_verified"] = False
        simulation_path.write_text(json.dumps(simulation, ensure_ascii=False), encoding="utf-8")
        self.refresh_sums(self.package)
        with self.assertRaisesRegex(CandidateFormatError, "读回验证"):
            load_package(self.package)

    def test_extra_files_are_rejected_on_build_and_load(self) -> None:
        build_package(self.source, self.package)
        (self.package / "flash.bin").write_bytes(b"not-declared")
        with self.assertRaisesRegex(CandidateFormatError, "未声明文件"):
            load_package(self.package)
        with self.assertRaisesRegex(CandidateFormatError, "未声明文件"):
            build_package(self.source, self.package)

    def test_symlinks_cannot_escape_package_directory(self) -> None:
        build_package(self.source, self.package)
        outside = self.root / "outside.efw"
        outside.write_bytes(self.firmware)
        payload = self.package / PAYLOAD_NAME
        payload.unlink()
        try:
            payload.symlink_to(outside)
        except OSError:
            self.skipTest("当前平台不允许创建符号链接")
        self.refresh_sums(self.package)
        with self.assertRaisesRegex(CandidateFormatError, "普通文件"):
            load_package(self.package)

        linked_output = self.root / "linked-output"
        linked_output.mkdir()
        (linked_output / PAYLOAD_NAME).symlink_to(outside)
        with self.assertRaisesRegex(CandidateFormatError, "普通文件"):
            build_package(self.source, linked_output)

    def test_safety_fields_require_boolean_false(self) -> None:
        manifest = build_package(self.source, self.package)
        for field in ("hardware_verified", "flash_ready", "flashing_authorized", "real_device_accessed"):
            unsafe = deepcopy(manifest)
            unsafe["safety"][field] = 0
            with self.subTest(field=field), self.assertRaises(CandidateFormatError):
                validate_manifest(unsafe, firmware=self.firmware)

    def test_cli_rejects_oversized_valid_firmware_cleanly(self) -> None:
        oversized = pack_image(0x1000, [Segment(vaddr=0x1000, data=b"\0" * 13000, flags=SEG_READ | SEG_EXECUTE)])
        self.source.write_bytes(oversized)
        result = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "candidate.py"), "--firmware", str(self.source), "--output", str(self.package)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("候选包生成失败", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
