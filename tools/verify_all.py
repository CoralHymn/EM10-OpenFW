"""运行单元测试、三 profile 联调、恢复候选包和发布审计。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.audit import audit
from tools.build import VERSION


class VerificationError(RuntimeError):
    """总验证失败。"""


def _run(script: str) -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / script)],
        cwd=ROOT,
        check=False,
    )
    if result.returncode != 0:
        raise VerificationError(f"{script} 失败，退出码 {result.returncode}")


def verify_all(expected_tag: str | None = None) -> dict[str, object]:
    expected_version = expected_tag.removeprefix("v") if expected_tag else VERSION
    if expected_version != VERSION:
        raise VerificationError(f"标签 {expected_tag} 与当前版本 {VERSION} 不一致")
    steps = (
        ("unit-tests", "test.py"),
        ("selftest", "verify.py"),
        ("candidate", "candidate.py"),
        ("camera", "camera_demo.py"),
        ("interrupt", "interrupt_demo.py"),
    )
    for _name, script in steps:
        _run(script)
    audit_report = audit(expected_version=expected_version, expected_tag=expected_tag)
    report = {
        "passed": True,
        "version": expected_version,
        "tag": expected_tag,
        "head": audit_report["head"],
        "steps": [name for name, _script in steps] + ["audit"],
        "profiles": audit_report["profiles"],
    }
    (ROOT / "build" / "verification-all.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="验证 EM10-OpenFW 全部 profile")
    parser.add_argument("--tag", help="预期发布标签，例如 v0.0.2-dev")
    args = parser.parse_args()
    try:
        report = verify_all(expected_tag=args.tag)
    except (VerificationError, OSError, ValueError, json.JSONDecodeError) as error:
        print(f"总验证失败：{error}", file=sys.stderr)
        return 1
    print(f"总验证通过：{report['version']}，HEAD={report['head']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
