"""仓库发布审计。"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FORBIDDEN_SUFFIXES = {
    ".bin",
    ".efw",
    ".elf",
    ".o",
    ".a",
    ".so",
    ".dll",
    ".exe",
}
FORBIDDEN_PARTS = {"stock", "dumps", "disassembly"}
REQUIRED_FILES = (
    "LICENSE",
    "NOTICE",
    "README.md",
    ".cnb.yml",
    ".github/workflows/ci.yml",
    ".github/workflows/release.yml",
    "docs/README.md",
    "docs/protocol-emfw.md",
    "docs/verification.md",
    "emulator/em10emu.py",
    "emulator/em10/camera.py",
    "emulator/em10/interrupt.py",
    "emulator/em10/scenario.py",
    "emulator/scenarios/camera-demo.json",
    "firmware/src/main.c",
    "firmware/src/camera_main.c",
    "firmware/src/interrupt_main.c",
    "protocol/emfw.py",
    "tools/camera_demo.py",
    "tools/interrupt_demo.py",
    "tools/ci/install-toolchain.sh",
)


class AuditError(RuntimeError):
    """发布审计失败。"""


def _git_files() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=ROOT,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise AuditError("无法读取 Git 文件清单")
    return [item.decode("utf-8") for item in result.stdout.split(b"\0") if item]


def audit(expected_version: str | None = None) -> dict[str, object]:
    problems: list[str] = []
    files = _git_files()
    for name in files:
        path = Path(name)
        lowered = path.suffix.lower()
        if lowered in FORBIDDEN_SUFFIXES:
            problems.append(f"仓库包含二进制产物 {name}")
        if any(part.lower() in FORBIDDEN_PARTS for part in path.parts):
            problems.append(f"仓库包含受限目录 {name}")
        absolute = ROOT / path
        if absolute.is_file() and absolute.stat().st_size > 1024 * 1024:
            problems.append(f"仓库文件过大 {name}")
        if absolute.is_file():
            content = absolute.read_bytes()
            if b"OLY_E_113_" + b"1400_0000_0000.BIN" in content:
                problems.append(f"仓库包含原厂镜像文件名 {name}")

    for name in REQUIRED_FILES:
        if not (ROOT / name).is_file():
            problems.append(f"缺少必要文件 {name}")

    manifest_path = ROOT / "build" / "manifest.json"
    verification_path = ROOT / "build" / "verification.json"
    if not manifest_path.is_file():
        problems.append("缺少 build/manifest.json")
    else:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        image_path = ROOT / "build" / "firmware.efw"
        if expected_version is not None and manifest.get("version") != expected_version:
            problems.append(f"构建版本不是 {expected_version}")
        elif not isinstance(manifest.get("version"), str) or not manifest.get("version"):
            problems.append("构建版本为空")
        if manifest.get("protocol") != "EMFW/1":
            problems.append("构建协议不是 EMFW/1")
        if manifest.get("isa_audit") != "pass":
            problems.append("ISA 审计未通过")
        if image_path.is_file():
            digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
            if manifest.get("image_sha256") != digest:
                problems.append("镜像摘要与构建清单不一致")

    if not verification_path.is_file():
        problems.append("缺少 build/verification.json")
    else:
        verification = json.loads(verification_path.read_text(encoding="utf-8"))
        if verification.get("passed") is not True:
            problems.append("固件联调未通过")

    report = {
        "passed": not problems,
        "tracked_files": len(files),
        "problems": problems,
    }
    (ROOT / "build").mkdir(exist_ok=True)
    (ROOT / "build" / "audit.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    if problems:
        raise AuditError("，".join(problems))
    return report


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="检查仓库发布条件")
    parser.add_argument("--tag", help="预期发布标签，例如 v0.0.1-dev")
    args = parser.parse_args()
    expected_version = args.tag.removeprefix("v") if args.tag else None
    try:
        report = audit(expected_version=expected_version)
    except (AuditError, OSError, ValueError, json.JSONDecodeError) as error:
        print(f"审计失败：{error}", file=sys.stderr)
        return 1
    print(f"审计通过：{report['tracked_files']} 个受版本控制文件")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
