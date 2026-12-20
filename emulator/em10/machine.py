"""固件加载与机器运行循环。"""

from __future__ import annotations

from dataclasses import dataclass

from protocol.emfw import SEG_EXECUTE, SEG_WRITE, FirmwareImage

from .cpu import CPU
from .devices import CPUM, TIMER_COUNTDOWN, UART_TXD, CpumDevice, TimerDevice, UartDevice
from .memory import Memory


@dataclass(frozen=True)
class RunResult:
    halted: bool
    instructions: int
    output: bytes
    final_pc: int


class Machine:
    """一台 0.0.1-dev MN103S 开发机。"""

    def __init__(
        self,
        image: FirmwareImage,
        *,
        max_instructions: int = 1_000_000,
        output: list[int] | None = None,
    ) -> None:
        if max_instructions <= 0:
            raise ValueError("max_instructions 必须大于 0")
        self.memory = Memory()
        self.output = output if output is not None else []
        self.uart = UartDevice(self.output.append)
        self.timer = TimerDevice()
        self.cpum = CpumDevice()
        self.memory.map_mmio(UART_TXD, 1, self.uart)
        self.memory.map_mmio(TIMER_COUNTDOWN, 4, self.timer)
        self.memory.map_mmio(CPUM, 4, self.cpum)
        for index, segment in enumerate(image.segments):
            self.memory.map_region(
                segment.vaddr,
                segment.data,
                memsz=segment.memsz,
                writable=bool(segment.flags & SEG_WRITE),
                name=f"firmware-{index}",
            )
        self.cpu = CPU(self.memory, image.entry)
        self.max_instructions = max_instructions

    def run(self) -> RunResult:
        instructions = 0
        while not self.cpum.halted and instructions < self.max_instructions:
            self.cpu.step()
            self.memory.advance(1)
            instructions += 1
        return RunResult(
            halted=self.cpum.halted,
            instructions=instructions,
            output=bytes(self.output),
            final_pc=self.cpu.pc,
        )
