"""生成包含三 profile 的发布包。"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.audit import AuditError, audit
from tools.build import VERSION
from tools.verify_all import VerificationError, verify_all


class ReleaseError(RuntimeError):
    """发布失败。"""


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
        raise ReleaseError(result.stderr.strip() or "Git 命令失败")
    return result.stdout.strip()


def _load_verification(path: Path) -> dict[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ReleaseError(f"无法读取总验证报告：{error}") from error
    if not isinstance(payload, dict) or payload.get("passed") is not True:
        raise ReleaseError("总验证报告未通过")
    return payload


def release(expected_tag: str | None = None, verification_path: Path | None = None) -> Path:
    if _git_output(["status", "--porcelain"]):
        raise ReleaseError("工作区必须干净后才能生成发布包")
    version = expected_tag.removeprefix("v") if expected_tag else VERSION
    if version != VERSION:
        raise ReleaseError(f"标签 {expected_tag} 与构建版本 {VERSION} 不一致")

    head = _git_output(["rev-parse", "HEAD"])
    if verification_path is None:
        verification = verify_all(expected_tag=expected_tag)
    else:
        verification = _load_verification(verification_path)
        if verification.get("version") != version:
            raise ReleaseError("总验证报告版本不匹配")
        if verification.get("head") != head:
            raise ReleaseError("总验证报告与当前 HEAD 不一致")
        if verification.get("steps") != ["unit-tests", "selftest", "camera", "interrupt", "audit"]:
            raise ReleaseError("总验证报告步骤不完整")
    audit_report = audit(expected_version=version, expected_tag=expected_tag)
    commit = _git_output(["rev-parse", "HEAD"])
    tag = expected_tag or f"v{version}"

    output = ROOT / "release" / version
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)

    names = (
        "firmware.efw",
        "firmware.elf",
        "firmware.map",
        "manifest.json",
        "verification.json",
        "firmware-camera.efw",
        "firmware-camera.elf",
        "firmware-camera.map",
        "manifest-camera.json",
        "firmware-interrupt.efw",
        "firmware-interrupt.elf",
        "firmware-interrupt.map",
        "manifest-interrupt.json",
        "verification-all.json",
        "audit.json",
    )
    for name in names:
        shutil.copy2(ROOT / "build" / name, output / name)
    shutil.copy2(ROOT / "build" / "camera" / "simulation.json", output / "camera-simulation.json")
    shutil.copy2(
        ROOT / "build" / "interrupt" / "simulation.json",
        output / "interrupt-simulation.json",
    )
    shutil.copy2(ROOT / "LICENSE", output / "LICENSE")
    shutil.copy2(ROOT / "NOTICE", output / "NOTICE")

    archive = output / f"em10-openfw-{version}-source.zip"
    _git_output(["archive", "--format=zip", f"--output={archive}", "HEAD"])

    notes = (
        f"# EM10-OpenFW {version}\n\n"
        "非正式开发版，仅用于开发模拟器，不用于实机刷写。\n\n"
        "## 已验证能力\n\n"
        "- EMFW/1 镜像封装、CRC32、边界检查和 MN10300/AM33 反汇编差异审计\n"
        "- selftest：交叉编译固件完成整数自检、轮询定时器并正常停机\n"
        "- camera：固件与合成相机模型完成预览、对焦、拍摄和回放场景\n"
        "- interrupt：Timer1 channel 1 的 IRQ 58 路由到 level 1，ISR 处理 5 次中断并通过 rti 返回\n"
        "- 三个 profile 的镜像、清单、验证报告和工具链摘要一致性\n\n"
        "## 限制\n\n"
        "- 不证明实机启动、显示、传感器、ISP、AF、镜头、存储或外设时序\n"
        "- 相机画面、AF、JPEG 和镜头动作均为合成模型\n"
        "- 不包含 SD、NAND、USB、Wi-Fi、三核调度、异常陷阱或完整上下文切换\n"
        "- 不包含原厂固件、资源、转储或反汇编正文\n"
    )
    (output / "RELEASE_NOTES.md").write_text(notes, encoding="utf-8")
    (ROOT / "build" / "RELEASE_NOTES.md").write_text(notes, encoding="utf-8")

    report_names = {
        "selftest": "verification.json",
        "camera": "camera-simulation.json",
        "interrupt": "interrupt-simulation.json",
    }
    profiles = {}
    for profile, summary in verification["profiles"].items():
        packaged = dict(summary)
        packaged["report"] = report_names[profile]
        profiles[profile] = packaged

    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    manifest["tag"] = tag
    manifest["commit"] = commit
    manifest["verification"] = verification
    manifest["profiles"] = profiles
    manifest["audit"] = audit_report
    (output / "release-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    sums: list[str] = []
    for path in sorted(output.iterdir()):
        if path.is_file() and path.name != "SHA256SUMS":
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            sums.append(f"{digest}  {path.name}")
    (output / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")
    return output


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="生成 EM10-OpenFW 三 profile 发布包")
    parser.add_argument("--tag", help="预期发布标签，例如 v0.0.2-dev")
    parser.add_argument(
        "--verification",
        type=Path,
        help="复用 verify_all.py 生成的 build/verification-all.json",
    )
    args = parser.parse_args()
    try:
        output = release(expected_tag=args.tag, verification_path=args.verification)
    except (ReleaseError, AuditError, VerificationError, OSError, ValueError, json.JSONDecodeError) as error:
        print(f"发布失败：{error}", file=sys.stderr)
        return 1
    print(f"发布完成：{output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
