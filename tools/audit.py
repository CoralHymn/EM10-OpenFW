"""仓库、能力矩阵与已启用 target 的发布审计。"""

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

from tools.build import CONTRACT, VERSION
from tools.capabilities import (
    evaluate_release_gate,
    existing_build_targets,
    unverified_capabilities,
    validate_contract,
)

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
    "capabilities.json",
    "schema/capabilities.schema.json",
    "docs/README.md",
    "docs/protocol-emfw.md",
    "docs/verification.md",
    "emulator/em10emu.py",
    "emulator/em10/block_device.py",
    "emulator/em10/camera.py",
    "emulator/em10/hardware.py",
    "emulator/em10/interrupt.py",
    "emulator/em10/multicore.py",
    "emulator/em10/scenario.py",
    "emulator/em10/sd.py",
    "emulator/em10/storage.py",
    "emulator/scenarios/camera-demo.json",
    "firmware/src/start.S",
    "firmware/src/boot.c",
    "firmware/src/main.c",
    "firmware/src/camera_main.c",
    "firmware/src/interrupt_main.c",
    "firmware/src/storage_main.c",
    "firmware/src/hardware_main.c",
    "firmware/src/block_device.c",
    "firmware/src/fat32.c",
    "firmware/src/capture.c",
    "firmware/src/text.c",
    "firmware/src/hardware.c",
    "firmware/src/sd_controller.c",
    "firmware/src/usb.c",
    "firmware/src/wifi.c",
    "firmware/src/nand_controller.c",
    "protocol/emfw.py",
    "protocol/block_device.py",
    "protocol/fat32.py",
    "protocol/capture.py",
    "tools/build.py",
    "tools/capabilities.py",
    "tools/verify.py",
    "tools/verify_all.py",
    "tools/camera_demo.py",
    "tools/interrupt_demo.py",
    "tools/boot_demo.py",
    "tools/multicore_demo.py",
    "tools/storage_demo.py",
    "tools/hardware_demo.py",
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


def _target_artifacts(target: dict[str, object]) -> dict[str, Path | None]:
    outputs = [ROOT / value for value in target["outputs"]]
    if target["kind"] == "firmware":
        image = next((path for path in outputs if path.suffix == ".efw"), None)
        manifest = next(
            (path for path in outputs if path.name.startswith("manifest") and path.suffix == ".json"),
            None,
        )
        report = next(
            (path for path in outputs if path.name in {"simulation.json", "verification.json"}),
            None,
        )
        if image is None or manifest is None or report is None:
            raise AuditError(f"{target['profile']} firmware target 缺少 image、manifest 或 report")
        return {"image": image, "manifest": manifest, "report": report}
    report = next(
        (path for path in outputs if path.name in {"simulation.json", "verification.json"}),
        None,
    )
    if report is None:
        raise AuditError(f"{target['profile']} target 缺少验证报告")
    return {"image": None, "manifest": None, "report": report}


def _audit_report(
    report: dict[str, object] | None,
    *,
    profile: str,
    version: str,
    firmware: bool,
    image_digest: str | None,
    problems: list[str],
) -> None:
    if report is None:
        return
    if report.get("passed") is not True:
        problems.append(f"{profile} 验证未通过")
    if report.get("version") != version:
        problems.append(f"{profile} 报告版本不是 {version}")
    if report.get("profile") != profile:
        problems.append(f"{profile} 报告 profile 错误")
    if report.get("hardware_verified") not in {None, False}:
        problems.append(f"{profile} 报告错误宣称实机验证")
    if report.get("flash_ready") not in {None, False}:
        problems.append(f"{profile} 报告错误宣称可刷写")
    if firmware:
        if report.get("halted") is not True:
            problems.append(f"{profile} 报告未正常停机")
        if report.get("firmware_result") != 0:
            problems.append(f"{profile} 固件返回错误")
        if report.get("image_sha256") != image_digest:
            problems.append(f"{profile} 报告镜像摘要与构建清单不一致")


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

    validate_contract(CONTRACT, root=ROOT)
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
    for identifier, target in existing_build_targets(CONTRACT):
        profile = target["profile"]
        artifacts = _target_artifacts(target)
        manifest_path = artifacts["manifest"]
        report_path = artifacts["report"]
        image_path = artifacts["image"]
        assert report_path is not None
        for output in target["outputs"]:
            if not (ROOT / output).is_file():
                problems.append(f"缺少 {profile} target 输出 {output}")

        manifest = _load_json(manifest_path, problems) if manifest_path is not None else None
        report = _load_json(report_path, problems)
        image_digest = _sha256(image_path) if image_path is not None and image_path.is_file() else None
        firmware = target["kind"] == "firmware"

        if firmware:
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
            assert image_path is not None
            if image_digest is None:
                problems.append(f"缺少 {profile} 镜像")
            elif manifest.get("image_sha256") != image_digest:
                problems.append(f"{profile} 镜像摘要与构建清单不一致")
            elf_path = image_path.with_suffix(".elf")
            if not elf_path.is_file():
                problems.append(f"缺少 {profile} ELF")
            elif manifest.get("elf_sha256") != _sha256(elf_path):
                problems.append(f"{profile} ELF 摘要与构建清单不一致")

        _audit_report(
            report,
            profile=profile,
            version=version,
            firmware=firmware,
            image_digest=image_digest,
            problems=problems,
        )
        profiles[profile] = {
            "target": identifier,
            "kind": target["kind"],
            "manifest": manifest_path.relative_to(ROOT).as_posix() if manifest_path else None,
            "report": report_path.relative_to(ROOT).as_posix(),
            "image": image_path.relative_to(ROOT).as_posix() if image_path else None,
            "image_sha256": image_digest,
            "elf_sha256": manifest.get("elf_sha256") if manifest else None,
        }

    if toolchains and any(item != toolchains[0] for item in toolchains[1:]):
        problems.append("已启用 firmware target 的工具链信息不一致")

    gates = [evaluate_release_gate(CONTRACT, level) for level in (1, 2, 3)]
    if not gates[0]["passed"]:
        problems.append("L1 开发验证门未通过")
    if gates[2]["passed"]:
        problems.append("L3 实机门在缺少受控验证时不得通过")
    if CONTRACT["release_policy"]["hardware_verified"] or CONTRACT["release_policy"]["flash_ready"]:
        problems.append("开发版本 release_policy 不得宣称实机验证或可刷写")

    unverified = unverified_capabilities(CONTRACT)
    report = {
        "passed": not problems,
        "version": version,
        "tag": expected_tag,
        "head": head,
        "tracked_files": len(files),
        "toolchain": toolchains[0] if toolchains else {},
        "targets": [identifier for identifier, _target in existing_build_targets(CONTRACT)],
        "profiles": profiles,
        "capabilities": {
            capability["id"]: capability["status"] for capability in CONTRACT["capabilities"]
        },
        "unverified": [
            {"id": capability["id"], "title": capability["title"], "status": capability["status"]}
            for capability in unverified
        ],
        "release_gates": gates,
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
    parser = argparse.ArgumentParser(description="检查仓库、能力矩阵与已启用 target 的发布条件")
    parser.add_argument("--tag", help="预期发布标签，例如 v0.1.0-dev")
    args = parser.parse_args()
    expected_version = args.tag.removeprefix("v") if args.tag else None
    try:
        report = audit(expected_version=expected_version, expected_tag=args.tag)
    except (AuditError, OSError, ValueError, json.JSONDecodeError) as error:
        print(f"审计失败：{error}", file=sys.stderr)
        return 1
    print(
        f"审计通过：{report['tracked_files']} 个受版本控制文件，"
        f"{len(report['targets'])} 个已启用 target，HEAD={report['head']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
