"""构建并验证 v0.1.0-dev boot profile。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.build import VERSION
from tools.firmware_demo import FirmwareDemoError, run_firmware_profile

MAX_INSTRUCTIONS = 200_000
REQUIRED_LINES = (
    "boot begin\n",
    f"boot version={VERSION}\n",
    "boot profile=boot\n",
    "boot reset=cold\n",
    "boot data=OK\n",
    "boot bss=OK\n",
    "boot stack=OK\n",
    "boot memory=OK\n",
    "boot ready\n",
    "selftest OK\n",
    "timer OK\n",
    "halt\n",
)


def run_boot_demo(*, prefix: str | None = None, output_dir: Path | None = None) -> dict[str, object]:
    run = run_firmware_profile("boot", max_instructions=MAX_INSTRUCTIONS, prefix=prefix)
    missing = [line for line in REQUIRED_LINES if line not in run.output]
    if missing:
        raise FirmwareDemoError(f"boot 输出缺少字段：{missing!r}")
    directory = output_dir or ROOT / "build" / "boot"
    directory.mkdir(parents=True, exist_ok=True)
    report = {
        "version": run.manifest["version"],
        "profile": "boot",
        "passed": True,
        "halted": run.result.halted,
        "firmware_result": run.result.firmware_result,
        "instructions": run.result.instructions,
        "cycles": run.result.cycles,
        "final_pc": f"0x{run.result.final_pc:08X}",
        "output": run.output,
        "image_sha256": run.manifest["image_sha256"],
        "hardware_verified": False,
        "flash_ready": False,
    }
    (directory / "simulation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="构建并验证 EM10 boot profile")
    parser.add_argument("--prefix", default=None, help="MN10300 工具链前缀")
    parser.add_argument("--output-dir", type=Path, help="报告输出目录")
    args = parser.parse_args()
    try:
        report = run_boot_demo(prefix=args.prefix, output_dir=args.output_dir)
    except (FirmwareDemoError, OSError, ValueError) as error:
        print(f"boot 验证失败：{error}", file=sys.stderr)
        return 1
    print(f"boot 验证通过：{report['instructions']} 条指令")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
