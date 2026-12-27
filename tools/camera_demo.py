"""构建并运行 EM10 合成相机场景。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from emulator.em10.machine import Machine
from emulator.em10.scenario import (
    KEY_POWER,
    KEY_SHUTTER,
    CameraScenario,
    ScenarioError,
    default_scenario,
)
from protocol.emfw import parse_image
from tools.build import BuildError, build

MAX_INSTRUCTIONS = 2_500_000
EXPECTED_PREFIX = "EM10-OpenFW 0.1.0-dev camera\ncamera init\n"


class CameraDemoError(RuntimeError):
    """相机场景验证失败。"""


def run_camera_demo(
    *,
    prefix: str | None = None,
    scenario: CameraScenario | None = None,
    output_dir: Path | None = None,
) -> dict[str, object]:
    scenario = scenario or default_scenario()
    if not scenario.events or scenario.events[-1].code != KEY_POWER:
        raise CameraDemoError("场景必须以 power 按键结束")
    expected_captures = sum(
        1 for event in scenario.events if event.code == KEY_SHUTTER and event.pressed
    )
    manifest = build(clean=True, prefix=prefix, profile="camera")
    image_path = ROOT / "build" / "firmware-camera.efw"
    image = parse_image(image_path.read_bytes())
    machine = Machine(
        image,
        max_instructions=MAX_INSTRUCTIONS,
        camera=True,
        scenario=scenario,
    )
    result = machine.run()
    output = result.output.decode("utf-8", errors="replace").replace("\r\n", "\n")
    if not result.halted:
        raise CameraDemoError("相机固件未停机")
    if result.firmware_result != 0:
        raise CameraDemoError(f"相机固件返回错误 {result.firmware_result}")
    if not output.startswith(EXPECTED_PREFIX) or not output.endswith("power off\n"):
        raise CameraDemoError(f"相机固件输出不匹配：{output!r}")
    if output.count("capture OK\n") != expected_captures:
        raise CameraDemoError(f"拍摄完成输出次数错误：{output.count('capture OK')}")
    camera = result.camera
    if camera is None:
        raise CameraDemoError("相机模型未启用")
    if camera["state"] != "off":
        raise CameraDemoError(f"相机未进入关闭状态：{camera['state']}")
    if camera["captures"] != expected_captures:
        raise CameraDemoError(f"拍摄次数错误：{camera['captures']}")
    if camera["frames"] < 4:
        raise CameraDemoError(f"显示帧数不足：{camera['frames']}")
    if len(camera["keys"]) != len(scenario.events):
        raise CameraDemoError(f"按键事件数量错误：{len(camera['keys'])}")
    required_snapshots = {"preview"}
    if expected_captures:
        required_snapshots.update({"focus", "capture", "playback"})
    missing = required_snapshots - set(camera["snapshots"])
    if missing:
        raise CameraDemoError(f"缺少相机状态帧：{', '.join(sorted(missing))}")

    directory = output_dir or ROOT / "build" / "camera"
    if machine.camera is None:
        raise CameraDemoError("相机设备不存在")
    exported = machine.camera.export_snapshots(directory)
    report = {
        "version": manifest["version"],
        "profile": "camera",
        "passed": True,
        "halted": result.halted,
        "firmware_result": result.firmware_result,
        "instructions": result.instructions,
        "cycles": result.cycles,
        "final_pc": f"0x{result.final_pc:08X}",
        "output": output,
        "scenario": scenario.to_dict(),
        "camera": camera,
        "frames": exported,
        "image_sha256": manifest["image_sha256"],
    }
    (directory / "simulation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    shutil.copy2(ROOT / "build" / "manifest-camera.json", directory / "manifest.json")
    return report


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="构建并验证 EM10 合成相机场景")
    parser.add_argument("--prefix", default=None, help="MN10300 工具链前缀")
    parser.add_argument("--scenario", type=Path, help="自定义场景 JSON")
    parser.add_argument("--output-dir", type=Path, help="场景输出目录")
    args = parser.parse_args()
    try:
        scenario = CameraScenario.load(args.scenario) if args.scenario else default_scenario()
        report = run_camera_demo(
            prefix=args.prefix,
            scenario=scenario,
            output_dir=args.output_dir,
        )
    except (BuildError, CameraDemoError, OSError, ScenarioError, ValueError) as error:
        print(f"相机验证失败：{error}", file=sys.stderr)
        return 1
    camera = report["camera"]
    print(
        f"相机验证通过：{report['instructions']} 条指令，"
        f"{camera['frames']} 帧，{camera['captures']} 次拍摄"
    )
    print(f"输出目录：{args.output_dir or ROOT / 'build' / 'camera'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
