"""生成本地 0.0.1-dev 发布包。"""

from __future__ import annotations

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

VERSION = "0.0.1-dev"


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


def release() -> Path:
    if _git_output(["status", "--porcelain"]):
        raise ReleaseError("工作区必须干净后才能生成发布包")
    verification = verify()
    audit_report = audit()
    commit = _git_output(["rev-parse", "HEAD"])

    output = ROOT / "release" / VERSION
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)

    for name in ("firmware.efw", "firmware.elf", "firmware.map", "manifest.json", "verification.json", "audit.json"):
        shutil.copy2(ROOT / "build" / name, output / name)
    shutil.copy2(ROOT / "LICENSE", output / "LICENSE")
    shutil.copy2(ROOT / "NOTICE", output / "NOTICE")

    archive = output / f"em10-openfw-{VERSION}-source.zip"
    _git_output(["archive", "--format=zip", f"--output={archive}", "HEAD"])

    notes = (
        "# EM10-OpenFW 0.0.1-dev\n\n"
        "首个模拟器开发版。\n\n"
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

    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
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
    try:
        output = release()
    except (ReleaseError, AuditError, OSError, ValueError, json.JSONDecodeError) as error:
        print(f"发布失败：{error}", file=sys.stderr)
        return 1
    print(f"发布完成：{output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
