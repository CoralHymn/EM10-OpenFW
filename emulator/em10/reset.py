"""确定性冷启动、热启动和看门狗复位模型。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import TYPE_CHECKING

from .errors import MemoryFault

if TYPE_CHECKING:
    from .memory import Memory


class ResetCause(IntEnum):
    UNKNOWN = 0
    COLD = 1
    WARM = 2
    WATCHDOG = 3

    @classmethod
    def from_value(cls, value: ResetCause | str | int) -> ResetCause:
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized == "cold":
                return cls.COLD
            if normalized == "warm":
                return cls.WARM
            if normalized == "watchdog":
                return cls.WATCHDOG
            if normalized == "unknown":
                return cls.UNKNOWN
            raise ValueError(f"不支持的复位原因 {value}")
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("复位原因必须是 cold、warm、watchdog 或 unknown")
        try:
            return cls(value)
        except ValueError as error:
            raise ValueError(f"不支持的复位原因码 {value}") from error


@dataclass(frozen=True)
class ResetEvent:
    generation: int
    cause: ResetCause


@dataclass
class ResetController:
    """记录复位代次，并保留每次启动的原因。"""

    cause: ResetCause = ResetCause.COLD
    generation: int = 0
    history: list[ResetEvent] | None = None

    def __post_init__(self) -> None:
        self.cause = ResetCause.from_value(self.cause)
        if self.history is None:
            self.history = []
        if not isinstance(self.generation, int) or isinstance(self.generation, bool) or self.generation < 0:
            raise ValueError("复位代次必须是非负整数")
        if not isinstance(self.history, list) or not all(isinstance(event, ResetEvent) for event in self.history):
            raise ValueError("复位历史必须是 ResetEvent 数组")

    def reset(self, cause: ResetCause | str | int = ResetCause.COLD) -> ResetEvent:
        self.cause = ResetCause.from_value(cause)
        self.generation += 1
        event = ResetEvent(self.generation, self.cause)
        assert self.history is not None
        self.history.append(event)
        return event

    def result(self) -> dict[str, object]:
        assert self.history is not None
        return {
            "cause": self.cause.name.lower(),
            "cause_code": int(self.cause),
            "generation": self.generation,
            "history": [
                {"generation": event.generation, "cause": event.cause.name.lower()}
                for event in self.history
            ],
        }


MEMORY_SELFTEST_PATTERNS = (
    0x00000000,
    0xFFFFFFFF,
    0xAAAAAAAA,
    0x55555555,
    0x12345678,
    0x87654321,
)


class MemorySelftestError(MemoryFault):
    """启动内存自检失败。"""

    def __init__(self, address: int, detail: str) -> None:
        super().__init__(f"{detail}，地址 0x{address:08X}")
        self.address = address


@dataclass(frozen=True)
class MemorySelftestResult:
    address: int
    size: int
    patterns: int

    def to_dict(self) -> dict[str, object]:
        return {
            "address": f"0x{self.address:08X}",
            "size": self.size,
            "patterns": self.patterns,
            "passed": True,
        }


def memory_selftest(memory: "Memory", address: int, size: int) -> MemorySelftestResult:
    """对一块 4 字节对齐 RAM 执行确定性图案和地址唯一性测试。"""

    if not isinstance(address, int) or isinstance(address, bool) or not 0 <= address <= 0xFFFFFFFF:
        raise ValueError("自检地址必须是 32 位整数")
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0 or size % 4:
        raise ValueError("自检大小必须是正的 4 字节倍数")
    if address % 4 or address + size > 0x100000000:
        raise MemorySelftestError(address, "自检范围未对齐或越界")
    words = size // 4
    for pattern in MEMORY_SELFTEST_PATTERNS:
        for index in range(words):
            memory.write(address + index * 4, 4, pattern)
        for index in range(words):
            current = address + index * 4
            if memory.read(current, 4) != pattern:
                raise MemorySelftestError(current, "图案校验失败")
    for selected in range(words):
        for index in range(words):
            memory.write(address + index * 4, 4, 0)
        probe = (0x01010101 * (selected + 1)) & 0xFFFFFFFF
        memory.write(address + selected * 4, 4, probe)
        for index in range(words):
            current = address + index * 4
            expected = probe if index == selected else 0
            if memory.read(current, 4) != expected:
                raise MemorySelftestError(current, "地址唯一性校验失败")
    for index in range(words):
        memory.write(address + index * 4, 4, 0)
    return MemorySelftestResult(address, size, len(MEMORY_SELFTEST_PATTERNS))
