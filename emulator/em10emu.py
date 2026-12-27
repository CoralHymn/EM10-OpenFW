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
from emulator.em10.reset import ResetCause
from emulator.em10.scenario import ScenarioError, CameraScenario, default_scenario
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
    parser.add_argument("--camera", action="store_true", help="启用 DCON、FE 和合成相机模型")
    parser.add_argument("--scenario", type=Path, help="相机场景 JSON")
    parser.add_argument("--frames-dir", type=Path, help="导出相机状态 PNG 帧")
    parser.add_argument(
        "--reset-cause",
        choices=("cold", "warm", "watchdog", "unknown"),
        default="cold",
        help="加载器注入的项目复位原因",
    )
    args = parser.parse_args()

    if args.frames_dir is not None and not args.camera:
        parser.error("--frames-dir 需要同时指定 --camera")
    if args.scenario is not None and not args.camera:
        parser.error("--scenario 需要同时指定 --camera")

    try:
        image = parse_image(args.image.read_bytes())
        scenario = None
        if args.camera:
            scenario = CameraScenario.load(args.scenario) if args.scenario else default_scenario()
        machine = Machine(
            image,
            max_instructions=args.max_instructions,
            camera=args.camera,
            scenario=scenario,
            reset_cause=ResetCause.from_value(args.reset_cause),
        )
        result = machine.run()
        if args.frames_dir is not None and machine.camera is not None:
            machine.camera.export_snapshots(args.frames_dir)
    except (OSError, ImageFormatError, EmulationError, ScenarioError, ValueError) as error:
        print(f"模拟器失败：{error}", file=sys.stderr)
        return 1

    if args.json:
        print(
            json.dumps(
                {
                    "halted": result.halted,
                    "instructions": result.instructions,
                    "final_pc": f"0x{result.final_pc:08X}",
                    "stop_reason": result.stop_reason,
                    "firmware_result": result.firmware_result,
                    "cycles": result.cycles,
                    "output": result.output.decode("utf-8", errors="replace"),
                    "camera": result.camera,
                    "interrupts": result.interrupts,
                    "reset": result.reset,
                    "exceptions": result.exceptions,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        sys.stdout.buffer.write(result.output)
        sys.stdout.buffer.flush()
        print(
            f"模拟器结束：{result.instructions} 条指令，PC=0x{result.final_pc:08X}，{result.stop_reason}",
            file=sys.stderr,
        )
        if result.camera is not None:
            print(
                f"相机状态：{result.camera['state']}，帧 {result.camera['frames']}，拍摄 {result.camera['captures']}",
                file=sys.stderr,
            )
    if not result.halted:
        return 2
    return 0 if result.firmware_result == 0 else 3


if __name__ == "__main__":
    raise SystemExit(main())
