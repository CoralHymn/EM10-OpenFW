"""构建 hardware profile 并验证真实后端阻塞与模拟后端边界。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from emulator.em10.hardware import BackendMode, DriverId, HardwareBackend
from tools.firmware_demo import FirmwareDemoError, run_firmware_profile

MAX_INSTRUCTIONS = 100_000
REQUIRED_LINES = tuple(
    f"{driver.value}=evidence-missing\n" for driver in DriverId
) + ("hardware boundary OK\n", "halt\n")


class HardwareDemoError(RuntimeError):
    """硬件边界验证失败。"""


def run_hardware_demo(*, prefix: str | None = None, output_dir: Path | None = None) -> dict[str, object]:
    run = run_firmware_profile("hardware", max_instructions=MAX_INSTRUCTIONS, prefix=prefix)
    missing = [line for line in REQUIRED_LINES if line not in run.output]
    if missing:
        raise HardwareDemoError(f"hardware 输出缺少字段：{missing!r}")

    real = HardwareBackend(BackendMode.REAL).report()
    if real.hardware_verified or real.flash_ready or any(state != "blocked" for state in real.drivers.values()):
        raise HardwareDemoError("真实后端未保持 blocked")
    simulated = HardwareBackend(BackendMode.SIMULATED)
    frame = simulated.capture(4, 4)
    yuv = simulated.process(frame)
    af = simulated.autofocus(yuv, 4, 4, frame.frame_id)
    jpeg = simulated.encode_jpeg(yuv)
    simulated_report = simulated.report()
    if simulated_report.hardware_verified or simulated_report.flash_ready:
        raise HardwareDemoError("模拟后端错误宣称实机验证")

    directory = output_dir or ROOT / "build" / "hardware"
    directory.mkdir(parents=True, exist_ok=True)
    report = {
        "version": run.manifest["version"],
        "profile": "hardware",
        "passed": True,
        "halted": run.result.halted,
        "firmware_result": run.result.firmware_result,
        "instructions": run.result.instructions,
        "cycles": run.result.cycles,
        "final_pc": f"0x{run.result.final_pc:08X}",
        "output": run.output,
        "image_sha256": run.manifest["image_sha256"],
        "real_backend": {
            "drivers": real.drivers,
            "hardware_verified": real.hardware_verified,
            "flash_ready": real.flash_ready,
        },
        "simulated_backend": {
            "drivers": simulated_report.drivers,
            "frame_bytes": len(frame.data),
            "yuv_bytes": len(yuv),
            "af_locked": af.locked,
            "jpeg_bytes": len(jpeg.payload),
            "hardware_verified": simulated_report.hardware_verified,
            "flash_ready": simulated_report.flash_ready,
        },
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
    parser = argparse.ArgumentParser(description="构建并验证 EM10 hardware profile")
    parser.add_argument("--prefix", default=None, help="MN10300 工具链前缀")
    parser.add_argument("--output-dir", type=Path, help="报告输出目录")
    args = parser.parse_args()
    try:
        report = run_hardware_demo(prefix=args.prefix, output_dir=args.output_dir)
    except (FirmwareDemoError, HardwareDemoError, OSError, ValueError) as error:
        print(f"硬件边界验证失败：{error}", file=sys.stderr)
        return 1
    print(f"硬件边界验证通过：{len(report['real_backend']['drivers'])} 个真实驱动保持 blocked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
