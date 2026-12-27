"""EM10-OpenFW 最小设备模型。"""

from __future__ import annotations

from collections.abc import Callable

from .errors import DeviceFault
from .interrupt import TimerDevice
from .memory import MmioDevice

UART_TXD = 0x98700018
TIMER_COUNTDOWN = 0x98900050
CPUM = 0x8040
CPUM_RESULT = 0x8044
CPUM_HALT = 0x8


class UartDevice(MmioDevice):
    """SIO5 发送寄存器。"""

    def __init__(self, output: Callable[[int], None] | None = None) -> None:
        self._output = output

    def write(self, address: int, size: int, value: int) -> None:
        if address != UART_TXD or size != 1:
            raise DeviceFault("UART 只支持单字节发送")
        if self._output is not None:
            self._output(value & 0xFF)


class CpumDevice(MmioDevice):
    """CPU 模式寄存器，bit 3 表示停机。"""

    def __init__(self) -> None:
        self.value = 0
        self.result = 0
        self.halted = False

    def read(self, address: int, size: int) -> int:
        if size != 4:
            raise DeviceFault("CPUM 只支持 32 位访问")
        if address == CPUM:
            return self.value
        if address == CPUM_RESULT:
            return self.result
        raise DeviceFault(f"不支持的 CPUM 寄存器 0x{address:08X}")

    def write(self, address: int, size: int, value: int) -> None:
        if size != 4:
            raise DeviceFault("CPUM 只支持 32 位访问")
        if address == CPUM_RESULT:
            self.result = value & 0xFFFFFFFF
            return
        if address != CPUM:
            raise DeviceFault(f"不支持的 CPUM 寄存器 0x{address:08X}")
        self.value = value & 0xFFFFFFFF
        if self.value & CPUM_HALT:
            self.halted = True
