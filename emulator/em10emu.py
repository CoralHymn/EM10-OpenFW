#!/usr/bin/env python3
"""EM10-OpenFW 固件模拟器命令行入口。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from emulator.em10.errors import EmulationError
from emulator.em10.machine import Machine
from protocol.emfw import ImageFormatError, parse_image


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="运行 EMFW/1 MN103S 固件")
    parser.add_argument("image", type=Path, help="EMFW/1 镜像")
    parser.add_argument("--max-instructions", type=int, default=1_000_000)
    parser.add_argument("--json", action="store_true", help="输出结构化结果")
    args = parser.parse_args()

    try:
        image = parse_image(args.image.read_bytes())
        result = Machine(image, max_instructions=args.max_instructions).run()
    except (OSError, ImageFormatError, EmulationError, ValueError) as error:
        print(f"模拟器失败：{error}", file=sys.stderr)
        return 1

    if args.json:
        print(
            json.dumps(
                {
                    "halted": result.halted,
                    "instructions": result.instructions,
                    "final_pc": f"0x{result.final_pc:08X}",
                    "output": result.output.decode("utf-8", errors="replace"),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        sys.stdout.buffer.write(result.output)
        sys.stdout.buffer.flush()
        print(
            f"模拟器结束：{result.instructions} 条指令，PC=0x{result.final_pc:08X}",
            file=sys.stderr,
        )
    return 0 if result.halted else 2


if __name__ == "__main__":
    raise SystemExit(main())
