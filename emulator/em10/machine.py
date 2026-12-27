"""固件加载与机器运行循环。"""

from __future__ import annotations

from dataclasses import dataclass

from protocol.emfw import SEG_WRITE, FirmwareImage

from .camera import CameraDevice
from .cpu import CPU
from .devices import CPUM, UART_TXD, CpumDevice, UartDevice
from .exception import ExceptionController
from .interrupt import TIMER_BASE, InterruptController, TimerDevice
from .memory import Memory
from .reset import ResetCause, ResetController
from .scenario import CameraScenario


@dataclass(frozen=True)
class RunResult:
    halted: bool
    instructions: int
    output: bytes
    final_pc: int
    stop_reason: str = "halt"
    firmware_result: int = 0
    cycles: int = 0
    camera: dict[str, object] | None = None
    interrupts: dict[str, object] | None = None
    reset: dict[str, object] | None = None
    exceptions: dict[str, object] | None = None


class Machine:
    """一台可注入相机场景的 MN103S 开发机。"""

    def __init__(
        self,
        image: FirmwareImage,
        *,
        max_instructions: int = 1_000_000,
        output: list[int] | None = None,
        camera: bool = False,
        scenario: CameraScenario | None = None,
        reset_cause: ResetCause | str | int = ResetCause.COLD,
        exceptions: ExceptionController | None = None,
    ) -> None:
        if max_instructions <= 0:
            raise ValueError("max_instructions 必须大于 0")
        self.memory = Memory()
        self.reset = ResetController(ResetCause.from_value(reset_cause))
        self.exceptions = exceptions
        if self.exceptions is not None:
            self.exceptions.bind_memory(self.memory)
        self.output = output if output is not None else []
        self.uart = UartDevice(self.output.append)
        self.interrupts = InterruptController()
        self.timer = TimerDevice(irq_callback=self.interrupts.set_irq)
        self.cpum = CpumDevice()
        self.memory.map_mmio(UART_TXD, 1, self.uart)
        self.memory.map_mmio(TIMER_BASE, 0x1000, self.timer)
        self.memory.map_mmio(CPUM, 8, self.cpum)
        for base, size in self.interrupts.mmio_regions():
            self.memory.map_mmio(base, size, self.interrupts)
        self.camera = CameraDevice(scenario) if camera else None
        if self.camera is not None:
            for base, size in self.camera.mmio_regions():
                self.memory.map_mmio(base, size, self.camera)
        for index, segment in enumerate(image.segments):
            self.memory.map_region(
                segment.vaddr,
                segment.data,
                memsz=segment.memsz,
                writable=bool(segment.flags & SEG_WRITE),
                name=f"firmware-{index}",
            )
        if self.camera is not None:
            self.camera.bind(self.memory)
        self.cpu = CPU(
            self.memory,
            image.entry,
            self.interrupts,
            self.exceptions,
            initial_d0=int(self.reset.cause),
        )
        self.max_instructions = max_instructions

    def run(self) -> RunResult:
        cycles = 0
        while not self.cpum.halted and cycles < self.max_instructions:
            if self.exceptions is not None:
                self.exceptions.due(cycles)
            self.cpu.step()
            self.memory.advance(1)
            cycles += 1
        if self.cpum.halted:
            stop_reason = "halt" if self.cpum.result == 0 else "firmware-error"
        else:
            stop_reason = "instruction-budget"
        return RunResult(
            halted=self.cpum.halted,
            instructions=self.cpu.instructions,
            output=bytes(self.output),
            final_pc=self.cpu.pc,
            stop_reason=stop_reason,
            firmware_result=self.cpum.result,
            cycles=cycles,
            camera=self.camera.result() if self.camera is not None else None,
            interrupts=self.interrupts.result(),
            reset=self.reset.result(),
            exceptions=self.exceptions.result() if self.exceptions is not None else None,
        )
