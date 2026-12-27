"""构建并验证 MN103S 定时器中断场景。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from emulator.em10.machine import Machine
from protocol.emfw import parse_image
from tools.build import BuildError, build

MAX_INSTRUCTIONS = 100_000
EXPECTED_OUTPUT = (
    "EM10-OpenFW 0.1.0-dev interrupts\n"
    "irq init\n"
    "irq OK\n"
)


class InterruptDemoError(RuntimeError):
    """中断场景验证失败。"""


def run_interrupt_demo(
    *,
    prefix: str | None = None,
    output_dir: Path | None = None,
) -> dict[str, object]:
    manifest = build(clean=True, prefix=prefix, profile="interrupt")
    image = parse_image((ROOT / "build" / "firmware-interrupt.efw").read_bytes())
    result = Machine(image, max_instructions=MAX_INSTRUCTIONS).run()
    output = result.output.decode("utf-8", errors="replace").replace("\r\n", "\n")
    if not result.halted:
        raise InterruptDemoError("中断固件未停机")
    if result.firmware_result != 0:
        raise InterruptDemoError(f"中断固件返回错误 {result.firmware_result}")
    if output != EXPECTED_OUTPUT:
        raise InterruptDemoError(f"中断固件输出不匹配：{output!r}")
    interrupts = result.interrupts
    if interrupts is None or interrupts["taken"] != 5:
        raise InterruptDemoError(f"中断次数错误：{interrupts}")
    if interrupts["pending"] is not None:
        raise InterruptDemoError("停机后仍有未处理中断")
    routes = interrupts["routes"]
    if {"irq": 58, "level": 1} not in routes:
        raise InterruptDemoError("Timer1 中断路由错误")

    directory = output_dir or ROOT / "build" / "interrupt"
    directory.mkdir(parents=True, exist_ok=True)
    report = {
        "version": manifest["version"],
        "profile": "interrupt",
        "passed": True,
        "halted": result.halted,
        "firmware_result": result.firmware_result,
        "instructions": result.instructions,
        "cycles": result.cycles,
        "final_pc": f"0x{result.final_pc:08X}",
        "output": output,
        "interrupts": interrupts,
        "image_sha256": manifest["image_sha256"],
    }
    (directory / "simulation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    shutil.copy2(ROOT / "build" / "manifest-interrupt.json", directory / "manifest.json")
    return report


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="构建并验证 MN103S 定时器中断场景")
    parser.add_argument("--prefix", default=None, help="MN10300 工具链前缀")
    parser.add_argument("--output-dir", type=Path, help="场景输出目录")
    args = parser.parse_args()
    try:
        report = run_interrupt_demo(prefix=args.prefix, output_dir=args.output_dir)
    except (BuildError, InterruptDemoError, OSError, ValueError) as error:
        print(f"中断验证失败：{error}", file=sys.stderr)
        return 1
    interrupts = report["interrupts"]
    print(
        f"中断验证通过：{report['instructions']} 条指令，"
        f"{interrupts['taken']} 次 Timer1 中断"
    )
    print(f"输出目录：{args.output_dir or ROOT / 'build' / 'interrupt'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
