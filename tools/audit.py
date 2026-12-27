"""仓库与三 profile 发布审计。"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.build import PROFILE_MANIFESTS, PROFILE_SUFFIXES, VERSION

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
PROFILE_REPORTS = {
    "selftest": "build/verification.json",
    "camera": "build/camera/simulation.json",
    "interrupt": "build/interrupt/simulation.json",
}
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
    "tools/build.py",
    "tools/verify.py",
    "tools/verify_all.py",
    "tools/camera_demo.py",
    "tools/interrupt_demo.py",
    "tools/ci/install-toolchain.sh",
)


class AuditError(RuntimeError):
    """发布审计失败。"""


def _git_output(arguments: list[str]) -> str:
    result = subprocess.run(
        ["git", *arguments],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise AuditError(result.stderr.strip() or "Git 命令失败")
    return result.stdout.strip()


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


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_json(path: Path, problems: list[str]) -> dict[str, object] | None:
    if not path.is_file():
        problems.append(f"缺少 {path.relative_to(ROOT).as_posix()}")
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        problems.append(f"无法读取 {path.relative_to(ROOT).as_posix()}：{error}")
        return None
    if not isinstance(payload, dict):
        problems.append(f"{path.relative_to(ROOT).as_posix()} 必须是 JSON 对象")
        return None
    return payload


def audit(
    expected_version: str | None = None,
    expected_tag: str | None = None,
) -> dict[str, object]:
    problems: list[str] = []
    files = _git_files()
    head = _git_output(["rev-parse", "HEAD"])
    version = expected_version or VERSION
    if expected_tag is not None and expected_tag.removeprefix("v") != version:
        problems.append(f"标签 {expected_tag} 与发布版本 {version} 不一致")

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

    profiles: dict[str, object] = {}
    toolchains: list[dict[str, str]] = []
    for profile, manifest_name in PROFILE_MANIFESTS.items():
        suffix = PROFILE_SUFFIXES[profile]
        manifest_path = ROOT / "build" / manifest_name
        report_path = ROOT / PROFILE_REPORTS[profile]
        image_path = ROOT / "build" / f"firmware{suffix}.efw"
        elf_path = ROOT / "build" / f"firmware{suffix}.elf"
        manifest = _load_json(manifest_path, problems)
        report = _load_json(report_path, problems)
        if manifest is None:
            continue

        if manifest.get("version") != version:
            problems.append(f"{profile} 构建版本不是 {version}")
        if manifest.get("profile") != profile:
            problems.append(f"{profile} 构建清单 profile 错误")
        if manifest.get("protocol") != "EMFW/1":
            problems.append(f"{profile} 构建协议不是 EMFW/1")
        if manifest.get("isa_audit") != "pass":
            problems.append(f"{profile} ISA 审计未通过")

        toolchain = manifest.get("toolchain")
        if not isinstance(toolchain, dict):
            problems.append(f"{profile} 缺少工具链信息")
        else:
            gcc = toolchain.get("gcc")
            binutils = toolchain.get("binutils")
            machine = toolchain.get("machine")
            if machine != "mn10300-elf":
                problems.append(f"{profile} 工具链目标不正确")
            if not isinstance(gcc, str) or "14.3.0" not in gcc:
                problems.append(f"{profile} GCC 版本不是 14.3.0")
            if not isinstance(binutils, str) or re.search(r"\b2\.45\b", binutils) is None:
                problems.append(f"{profile} Binutils 版本不是 2.45")
            toolchains.append(
                {
                    "machine": str(machine or ""),
                    "gcc": str(gcc or ""),
                    "binutils": str(binutils or ""),
                }
            )

        image_digest = None
        if not image_path.is_file():
            problems.append(f"缺少 {profile} 镜像")
        else:
            image_digest = _sha256(image_path)
            if manifest.get("image_sha256") != image_digest:
                problems.append(f"{profile} 镜像摘要与构建清单不一致")
        if not elf_path.is_file():
            problems.append(f"缺少 {profile} ELF")
        elif manifest.get("elf_sha256") != _sha256(elf_path):
            problems.append(f"{profile} ELF 摘要与构建清单不一致")

        if report is not None:
            if report.get("passed") is not True:
                problems.append(f"{profile} 验证未通过")
            if report.get("version") != version:
                problems.append(f"{profile} 报告版本不是 {version}")
            if report.get("profile") != profile:
                problems.append(f"{profile} 报告 profile 错误")
            if report.get("halted") is not True:
                problems.append(f"{profile} 报告未正常停机")
            if report.get("firmware_result") != 0:
                problems.append(f"{profile} 固件返回错误")
            if report.get("image_sha256") != image_digest:
                problems.append(f"{profile} 报告镜像摘要与构建清单不一致")

        profiles[profile] = {
            "manifest": manifest_name,
            "report": PROFILE_REPORTS[profile],
            "image": f"firmware{suffix}.efw",
            "image_sha256": image_digest,
            "elf_sha256": manifest.get("elf_sha256"),
        }

    if toolchains and any(item != toolchains[0] for item in toolchains[1:]):
        problems.append("三个 profile 的工具链信息不一致")

    report = {
        "passed": not problems,
        "version": version,
        "tag": expected_tag,
        "head": head,
        "tracked_files": len(files),
        "toolchain": toolchains[0] if toolchains else {},
        "profiles": profiles,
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
    parser = argparse.ArgumentParser(description="检查仓库与三 profile 发布条件")
    parser.add_argument("--tag", help="预期发布标签，例如 v0.0.2-dev")
    args = parser.parse_args()
    expected_version = args.tag.removeprefix("v") if args.tag else None
    try:
        report = audit(expected_version=expected_version, expected_tag=args.tag)
    except (AuditError, OSError, ValueError, json.JSONDecodeError) as error:
        print(f"审计失败：{error}", file=sys.stderr)
        return 1
    print(
        f"审计通过：{report['tracked_files']} 个受版本控制文件，"
        f"三个 profile，HEAD={report['head']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
