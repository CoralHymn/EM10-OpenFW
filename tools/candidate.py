"""生成未实机验证、不可刷写的恢复候选包。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from protocol.candidate import MANIFEST_NAME, WARNING, build_package, load_package
from recovery.engine import RecoveryError


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="生成恢复候选包，不连接或刷写实机")
    parser.add_argument("--firmware", default="build/firmware.efw", help="EMFW/1 候选镜像")
    parser.add_argument("--output", default="build/candidate", help="候选包目录")
    parser.add_argument("--package-id", help="可选候选包标识")
    args = parser.parse_args()
    firmware = Path(args.firmware)
    if not firmware.is_absolute():
        firmware = ROOT / firmware
    output = Path(args.output)
    if not output.is_absolute():
        output = ROOT / output
    try:
        build_package(firmware, output, package_id=args.package_id)
        manifest, _payload = load_package(output)
    except (OSError, ValueError, RecoveryError) as error:
        print(f"候选包生成失败：{error}", file=sys.stderr)
        return 1
    print(WARNING)
    print(f"候选包：{output / MANIFEST_NAME}")
    print(f"镜像 SHA-256：{manifest['image']['sha256']}")
    print("hardware_verified=false flash_ready=false")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
