"""按能力矩阵生成开发发布包与自动发布说明。"""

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
from tools.build import CONTRACT, VERSION
from tools.capabilities import existing_build_targets, unverified_capabilities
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


def _verification_steps() -> list[str]:
    return ["unit-tests", *[identifier for identifier, _target in existing_build_targets(CONTRACT)], "audit"]


def _asset_name(relative: Path) -> str:
    if relative.parent == Path("."):
        return relative.name
    return "-".join((*relative.parent.parts, relative.name))


def _release_notes() -> str:
    verified = [
        capability
        for capability in CONTRACT["capabilities"]
        if capability["status"] in {"implemented", "simulated"}
    ]
    unverified = unverified_capabilities(CONTRACT)
    lines = [
        f"# EM10-OpenFW {VERSION}",
        "",
        "非正式开发版，仅用于开发模拟器，不用于实机刷写。",
        "",
        "## 已验证能力",
        "",
    ]
    lines.extend(f"- `{item['id']}`：{item['title']}（{item['status']}）" for item in verified)
    lines.extend(["", "## 未验证能力", ""])
    if unverified:
        lines.extend(f"- `{item['id']}`：{item['title']}（{item['status']}）" for item in unverified)
    else:
        lines.append("- 无")
    lines.extend(
        [
            "",
            "## 限制",
            "",
            f"- {CONTRACT['release_policy']['reason']}",
            "- 真实传感器、ISP、AF、JPEG、镜头、USB、Wi-Fi、SD/NAND 控制器和次级核释放继续 blocked。",
            "- 恢复流与 candidate 包为确定性软件模型，未验证真实 NAND、启动链或掉电恢复。",
            "- 不包含原厂固件、资源、转储或反汇编正文。",
            "",
        ]
    )
    return "\n".join(lines)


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
        if verification.get("steps") != _verification_steps():
            raise ReleaseError("总验证报告步骤与能力矩阵不一致")
    audit_report = audit(expected_version=version, expected_tag=expected_tag)
    commit = _git_output(["rev-parse", "HEAD"])
    tag = expected_tag or f"v{version}"

    output = ROOT / "release" / version
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)

    build_root = ROOT / "build"
    packaged: set[str] = set()
    for _identifier, target in existing_build_targets(CONTRACT):
        for name in target["outputs"]:
            source = ROOT / name
            relative = source.relative_to(build_root)
            asset_name = _asset_name(relative)
            destination = output / asset_name
            shutil.copy2(source, destination)
            packaged.add(asset_name)
    for name in ("verification-all.json", "audit.json"):
        shutil.copy2(build_root / name, output / name)
        packaged.add(name)
    shutil.copy2(ROOT / "capabilities.json", output / "capabilities.json")
    schema_output = output / "schema" / "capabilities.schema.json"
    schema_output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "schema" / "capabilities.schema.json", schema_output)
    shutil.copy2(ROOT / "LICENSE", output / "LICENSE")
    shutil.copy2(ROOT / "NOTICE", output / "NOTICE")

    archive = output / f"em10-openfw-{version}-source.zip"
    _git_output(["archive", "--format=zip", f"--output={archive}", "HEAD"])

    notes = _release_notes()
    (output / "RELEASE_NOTES.md").write_text(notes, encoding="utf-8")
    (build_root / "RELEASE_NOTES.md").write_text(notes, encoding="utf-8")

    profiles = {}
    for profile, summary in verification["profiles"].items():
        packaged_summary = dict(summary)
        report = packaged_summary.get("report")
        if isinstance(report, str) and report.startswith("build/"):
            packaged_summary["report"] = _asset_name(Path(report.removeprefix("build/")))
        profiles[profile] = packaged_summary

    manifest = json.loads((build_root / "manifest.json").read_text(encoding="utf-8"))
    manifest["tag"] = tag
    manifest["commit"] = commit
    manifest["verification"] = verification
    manifest["profiles"] = profiles
    manifest["audit"] = audit_report
    candidate = CONTRACT["build_targets"]["candidate-package"]
    manifest["candidate_package"] = {
        "state": candidate["state"],
        "outputs": [_asset_name(Path(name).relative_to("build")) for name in candidate["outputs"]],
        "format_implemented": True,
    }
    (output / "release-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    sums: list[str] = []
    for path in sorted(output.rglob("*")):
        if path.is_file() and path.name != "SHA256SUMS":
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            sums.append(f"{digest}  {path.relative_to(output).as_posix()}")
    (output / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")
    return output


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="按能力矩阵生成 EM10-OpenFW 开发发布包")
    parser.add_argument("--tag", help="预期发布标签，例如 v0.1.0-dev")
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
