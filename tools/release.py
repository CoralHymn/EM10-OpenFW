"""生成本地发布包。"""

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
from tools.verify import verify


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


def release(expected_tag: str | None = None) -> Path:
    if _git_output(["status", "--porcelain"]):
        raise ReleaseError("工作区必须干净后才能生成发布包")
    verification = verify()
    build_manifest = json.loads((ROOT / "build" / "manifest.json").read_text(encoding="utf-8"))
    version = build_manifest.get("version")
    if not isinstance(version, str) or not version:
        raise ReleaseError("构建清单缺少版本")
    if expected_tag is not None and expected_tag.removeprefix("v") != version:
        raise ReleaseError(f"标签 {expected_tag} 与构建版本 {version} 不一致")

    audit_report = audit(expected_version=version)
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
        "audit.json",
    )
    for name in names:
        shutil.copy2(ROOT / "build" / name, output / name)
    shutil.copy2(ROOT / "LICENSE", output / "LICENSE")
    shutil.copy2(ROOT / "NOTICE", output / "NOTICE")

    archive = output / f"em10-openfw-{version}-source.zip"
    _git_output(["archive", "--format=zip", f"--output={archive}", "HEAD"])

    notes = (
        f"# EM10-OpenFW {version}\n\n"
        "非正式开发版。\n\n"
        "## 已验证\n\n"
        "- EMFW/1 镜像封装、CRC32 和边界检查\n"
        "- MN103S 基础整数指令、栈帧、UART、轮询定时器和停机\n"
        "- 真实交叉编译固件在模拟器中完成自测并正常停机\n"
        f"- 联调指令数 {verification['instructions']}\n\n"
        "## 限制\n\n"
        "- 仅限开发模拟器，不用于实机刷写\n"
        "- 不包含显示、SD、USB、Wi-Fi、拍摄和恢复功能\n"
        "- 不包含原厂固件、资源、转储或反汇编正文\n"
    )
    (output / "RELEASE_NOTES.md").write_text(notes, encoding="utf-8")
    (ROOT / "build" / "RELEASE_NOTES.md").write_text(notes, encoding="utf-8")

    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    manifest["tag"] = tag
    manifest["commit"] = commit
    manifest["verification"] = verification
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
    parser = argparse.ArgumentParser(description="生成 EM10-OpenFW 发布包")
    parser.add_argument("--tag", help="预期发布标签，例如 v0.0.1-dev")
    args = parser.parse_args()
    try:
        output = release(expected_tag=args.tag)
    except (ReleaseError, AuditError, OSError, ValueError, json.JSONDecodeError) as error:
        print(f"发布失败：{error}", file=sys.stderr)
        return 1
    print(f"发布完成：{output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
