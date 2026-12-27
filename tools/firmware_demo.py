"""固件 profile 的确定性构建与模拟器运行辅助。"""

from __future__ import annotations

from dataclasses import dataclass

from emulator.em10.machine import Machine
from protocol.emfw import parse_image
from tools.build import ROOT, build, profile_artifacts


class FirmwareDemoError(RuntimeError):
    """固件 profile 验证失败。"""


@dataclass(frozen=True)
class FirmwareRun:
    manifest: dict[str, object]
    result: object
    output: str


def run_firmware_profile(profile: str, *, max_instructions: int, prefix: str | None = None) -> FirmwareRun:
    manifest = build(clean=True, prefix=prefix, profile=profile)
    image_path = ROOT / profile_artifacts(profile)["image"]
    image = parse_image(image_path.read_bytes())
    result = Machine(image, max_instructions=max_instructions).run()
    output = result.output.decode("utf-8", errors="replace").replace("\r\n", "\n")
    if not result.halted:
        raise FirmwareDemoError(f"{profile} 固件未停机")
    if result.firmware_result != 0:
        raise FirmwareDemoError(f"{profile} 固件返回错误 {result.firmware_result}")
    if result.instructions > max_instructions:
        raise FirmwareDemoError(f"{profile} 固件超出指令预算")
    return FirmwareRun(manifest=manifest, result=result, output=output)
