"""构建 storage profile 并验证 SD/FAT32/拍摄文件链。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from emulator.em10.sd import SDCard
from emulator.em10.storage import CaptureStorage
from protocol.capture import parse, serialize
from protocol.fat32 import Fat32Volume, format_fat32
from tools.firmware_demo import FirmwareDemoError, run_firmware_profile

MAX_INSTRUCTIONS = 500_000
REQUIRED_LINES = (
    "sd controller=evidence-missing\n",
    "storage boundary OK\n",
    "halt\n",
)


class StorageDemoError(RuntimeError):
    """存储验证失败。"""


def run_storage_demo(*, prefix: str | None = None, output_dir: Path | None = None) -> dict[str, object]:
    run = run_firmware_profile("storage", max_instructions=MAX_INSTRUCTIONS, prefix=prefix)
    missing = [line for line in REQUIRED_LINES if line not in run.output]
    if missing:
        raise StorageDemoError(f"storage 输出缺少字段：{missing!r}")

    card = SDCard(block_count=256)
    card.initialize()
    format_fat32(card)
    image = serialize(
        2,
        1,
        "rgb24",
        {"filename": "IMG_0001.EMCP", "frame": 1, "tags": ["integration"]},
        b"\x01\x02\x03\x04\x05\x06",
    )
    capture = parse(image)
    with Fat32Volume.mount(card) as volume:
        volume.mkdir("/DCIM")
        storage = CaptureStorage(volume)
        receipt = storage.save(capture, "IMG_0001.EMC")
        loaded = storage.load("IMG_0001.EMC")
        verified = storage.verify("IMG_0001.EMC")
        free_clusters = volume.free_clusters
    if loaded.payload != capture.payload or verified != receipt.sha256:
        raise StorageDemoError("拍摄文件读回或摘要不一致")

    directory = output_dir or ROOT / "build" / "storage"
    directory.mkdir(parents=True, exist_ok=True)
    report = {
        "version": run.manifest["version"],
        "profile": "storage",
        "passed": True,
        "halted": run.result.halted,
        "firmware_result": run.result.firmware_result,
        "instructions": run.result.instructions,
        "cycles": run.result.cycles,
        "final_pc": f"0x{run.result.final_pc:08X}",
        "output": run.output,
        "image_sha256": run.manifest["image_sha256"],
        "storage": {
            "kind": card.status()["kind"],
            "sector_size": card.status()["sector_size"],
            "sector_count": card.status()["sector_count"],
            "free_clusters": free_clusters,
            "filename": "IMG_0001.EMC",
            "sha256": receipt.sha256,
            "capture_sha256": receipt.capture_sha256,
            "payload_bytes": len(loaded.payload),
            "sd_sha256": card.digest(),
            "hardware_verified": False,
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
    parser = argparse.ArgumentParser(description="构建并验证 EM10 storage profile")
    parser.add_argument("--prefix", default=None, help="MN10300 工具链前缀")
    parser.add_argument("--output-dir", type=Path, help="报告输出目录")
    args = parser.parse_args()
    try:
        report = run_storage_demo(prefix=args.prefix, output_dir=args.output_dir)
    except (FirmwareDemoError, StorageDemoError, OSError, ValueError) as error:
        print(f"存储验证失败：{error}", file=sys.stderr)
        return 1
    print(f"存储验证通过：{report['storage']['payload_bytes']} 字节拍摄文件读回一致")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
