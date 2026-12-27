"""构建并验证 0.1.0-dev selftest 固件联调。"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.build import VERSION, build

EXPECTED_OUTPUT = (
    "EM10-OpenFW 0.1.0-dev\n"
    "protocol EMFW/1\n"
    "selftest OK\n"
    "timer OK\n"
    "halt\n"
)
MAX_INSTRUCTIONS = 200000


class VerificationError(RuntimeError):
    """联调验证失败。"""


def verify() -> dict[str, object]:
    manifest = build()
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "emulator" / "em10emu.py"),
            str(ROOT / "build" / "firmware.efw"),
            "--max-instructions",
            str(MAX_INSTRUCTIONS),
            "--json",
        ],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise VerificationError(result.stderr.strip() or "模拟器返回失败")
    payload = json.loads(result.stdout)
    output = payload["output"].replace("\r\n", "\n")
    if not payload["halted"]:
        raise VerificationError("固件未停机")
    if payload["firmware_result"] != 0:
        raise VerificationError(f"固件返回错误 {payload['firmware_result']}")
    if payload["instructions"] > MAX_INSTRUCTIONS:
        raise VerificationError("固件超出指令预算")
    if output != EXPECTED_OUTPUT:
        raise VerificationError(f"固件输出不匹配：{output!r}")

    report = {
        "version": VERSION,
        "profile": "selftest",
        "passed": True,
        "halted": payload["halted"],
        "firmware_result": payload["firmware_result"],
        "image_sha256": manifest["image_sha256"],
        "instructions": payload["instructions"],
        "final_pc": payload["final_pc"],
        "output": output,
        "max_instructions": MAX_INSTRUCTIONS,
    }
    (ROOT / "build" / "verification.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    try:
        report = verify()
    except (VerificationError, OSError, ValueError, json.JSONDecodeError) as error:
        print(f"验证失败：{error}", file=sys.stderr)
        return 1
    print(f"联调通过：{report['instructions']} 条指令，PC={report['final_pc']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
