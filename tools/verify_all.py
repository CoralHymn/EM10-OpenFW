"""按能力矩阵运行单元测试、已启用 target、恢复候选包和发布审计。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shlex
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.audit import audit
from tools.build import CONTRACT, VERSION
from tools.capabilities import evaluate_release_gate, existing_build_targets


class VerificationError(RuntimeError):
    """总验证失败。"""


def _run(command: str) -> None:
    arguments = shlex.split(command)
    if not arguments:
        raise VerificationError("能力矩阵包含空命令")
    if Path(arguments[0]).name in {"python", "python3"}:
        arguments[0] = sys.executable
    result = subprocess.run(arguments, cwd=ROOT, check=False)
    if result.returncode != 0:
        raise VerificationError(f"{command} 失败，退出码 {result.returncode}")


def verify_all(expected_tag: str | None = None) -> dict[str, object]:
    expected_version = expected_tag.removeprefix("v") if expected_tag else VERSION
    if expected_version != VERSION:
        raise VerificationError(f"标签 {expected_tag} 与当前版本 {VERSION} 不一致")
    _run("python tools/test.py")
    targets = existing_build_targets(CONTRACT)
    for identifier, target in targets:
        _run(target["command"])
    audit_report = audit(expected_version=expected_version, expected_tag=expected_tag)
    report = {
        "passed": True,
        "version": expected_version,
        "tag": expected_tag,
        "head": audit_report["head"],
        "steps": ["unit-tests", *[identifier for identifier, _target in targets], "audit"],
        "targets": [identifier for identifier, _target in targets],
        "profiles": audit_report["profiles"],
        "release_gates": [evaluate_release_gate(CONTRACT, level) for level in (1, 2, 3)],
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
    parser = argparse.ArgumentParser(description="验证 EM10-OpenFW 能力矩阵中的全部已启用 target")
    parser.add_argument("--tag", help="预期发布标签，例如 v0.1.0-dev")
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
