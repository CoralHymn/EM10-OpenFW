"""运行 v0.1.0-dev 三核启动、同步与 mailbox 验证。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from emulator.em10.mailbox import MAILBOX_OK
from emulator.em10.memory import Memory
from emulator.em10.multicore import CoreBarrier, CoreConfig, MulticoreSystem
from emulator.em10.reset import ResetCause
from tools.build import VERSION


class MulticoreDemoError(RuntimeError):
    """三核验证失败。"""


def run_multicore_demo(*, output_dir: Path | None = None) -> dict[str, object]:
    memory = Memory()
    memory.map_region(0x1000, bytes.fromhex("40 CB"), writable=False, name="code")
    memory.map_region(0x2000, bytes(0x3000), name="stacks")
    memory.map_region(0x6000, bytes(0x1000), name="shared")
    configs = [
        CoreConfig(0, 0x1000, 0x2800, ResetCause.COLD),
        CoreConfig(1, 0x1000, 0x3800, ResetCause.WARM),
        CoreConfig(2, 0x1000, 0x4800, ResetCause.WATCHDOG),
    ]
    system = MulticoreSystem(memory, configs)
    system.cores[0].cpu.d[0] = 10
    system.cores[1].cpu.d[0] = 20
    system.cores[2].cpu.d[0] = 30
    system.release_all()
    if system.step([2, 0, 1]) != 3:
        raise MulticoreDemoError("三核未全部执行启动指令")
    if [system.cores[index].cpu.d[0] for index in range(3)] != [11, 21, 31]:
        raise MulticoreDemoError("三核独立寄存器状态错误")

    barrier = CoreBarrier([0, 1, 2])
    if barrier.arrive(0, system.cycle) or barrier.arrive(1, system.cycle):
        raise MulticoreDemoError("屏障过早释放")
    if not barrier.arrive(2, system.cycle):
        raise MulticoreDemoError("屏障未按预期释放")

    address = 0x6000
    for cycle in range(30):
        system.shared_increment(cycle % 3, address)
    if memory.read(address, 4) != 30:
        raise MulticoreDemoError("共享内存计数错误")
    if system.send(0, 1, 0x11111111) != MAILBOX_OK:
        raise MulticoreDemoError("mailbox 发送失败")
    status, message = system.receive(1)
    if status != MAILBOX_OK or message is None or message.value != 0x11111111:
        raise MulticoreDemoError("mailbox 接收失败")

    for core_id in range(3):
        system.halt(core_id, 0)
    result = system.result()
    if any(core["state"] != "halted" for core in result["cores"]):
        raise MulticoreDemoError("三核未全部停机")

    directory = output_dir or ROOT / "build" / "multicore"
    directory.mkdir(parents=True, exist_ok=True)
    report = {
        "version": VERSION,
        "profile": "multicore",
        "passed": True,
        "halted": True,
        "firmware_result": 0,
        "barrier_generation": barrier.generation,
        "shared_counter": memory.read(address, 4),
        "result": result,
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
    parser = argparse.ArgumentParser(description="验证 EM10 三核软件模型")
    parser.add_argument("--output-dir", type=Path, help="报告输出目录")
    args = parser.parse_args()
    try:
        report = run_multicore_demo(output_dir=args.output_dir)
    except (MulticoreDemoError, OSError, ValueError) as error:
        print(f"三核验证失败：{error}", file=sys.stderr)
        return 1
    print(f"三核验证通过：{report['shared_counter']} 次共享增量，屏障代次 {report['barrier_generation']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
