"""确定性软件异常向量与完整上下文帧。

这里的向量号和帧布局是 OpenFW 开发契约，不是尚未证实的 MN103S
硅片异常寄存器定义。真实硬件映射必须等待受控实机证据。
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import struct
from typing import TYPE_CHECKING

from .errors import CpuFault

if TYPE_CHECKING:
    from .memory import Memory


EXCEPTION_VECTOR_COUNT = 16
EXCEPTION_VECTOR_BASE = 0x7D992100
EXCEPTION_PRIORITY = 2
EXCEPTION_FRAME_SIZE = 80
EXCEPTION_MAGIC = 0x45584631

EXC_RESET = 0
EXC_ILLEGAL_INSTRUCTION = 1
EXC_MISALIGNED_ACCESS = 2
EXC_MEMORY_FAULT = 3
EXC_SOFTWARE = 4
EXC_MAILBOX = 5

EXCEPTION_NAMES = {
    EXC_RESET: "reset",
    EXC_ILLEGAL_INSTRUCTION: "illegal-instruction",
    EXC_MISALIGNED_ACCESS: "misaligned-access",
    EXC_MEMORY_FAULT: "memory-fault",
    EXC_SOFTWARE: "software",
    EXC_MAILBOX: "mailbox",
}


@dataclass(frozen=True)
class ExceptionRequest:
    cause: int
    fault_address: int = 0
    cycle: int | None = None


@dataclass(frozen=True)
class ContextFrame:
    """异常入口保存的完整 OpenFW 架构上下文。"""

    cause: int
    fault_address: int
    psw: int
    pc: int
    sp: int
    mdr: int
    lir: int
    lar: int
    d: tuple[int, int, int, int]
    a: tuple[int, int, int, int]

    def __post_init__(self) -> None:
        if self.cause not in EXCEPTION_NAMES:
            raise CpuFault(f"异常编号越界 {self.cause}")
        if len(self.d) != 4 or len(self.a) != 4:
            raise CpuFault("异常帧必须包含 D0-D3 和 A0-A3")
        if not isinstance(self.psw, int) or isinstance(self.psw, bool) or not 0 <= self.psw <= 0xFFFF:
            raise CpuFault("异常帧 PSW 必须是 16 位整数")

    def encode(self) -> bytes:
        if self.cause not in EXCEPTION_NAMES:
            raise CpuFault(f"异常编号越界 {self.cause}")
        values = (
            EXCEPTION_MAGIC,
            EXCEPTION_FRAME_SIZE,
            self.cause,
            self.fault_address & 0xFFFFFFFF,
            self.psw & 0xFFFF,
            self.pc & 0xFFFFFFFF,
            self.sp & 0xFFFFFFFF,
            self.mdr & 0xFFFFFFFF,
            self.lir & 0xFFFFFFFF,
            self.lar & 0xFFFFFFFF,
            *(value & 0xFFFFFFFF for value in self.d),
            *(value & 0xFFFFFFFF for value in self.a),
        )
        checksum = sum(values) & 0xFFFFFFFF
        return struct.pack("<20I", *values, checksum, 0)

    @classmethod
    def decode(cls, data: bytes) -> "ContextFrame":
        if len(data) != EXCEPTION_FRAME_SIZE:
            raise CpuFault(f"异常帧长度错误 {len(data)}")
        values = struct.unpack("<20I", data)
        magic, frame_size, cause = values[:3]
        if magic != EXCEPTION_MAGIC:
            raise CpuFault("异常帧 magic 损坏")
        if frame_size != EXCEPTION_FRAME_SIZE:
            raise CpuFault(f"异常帧大小错误 {frame_size}")
        if cause not in EXCEPTION_NAMES:
            raise CpuFault(f"异常帧编号越界 {cause}")
        checksum = sum(values[:18]) & 0xFFFFFFFF
        if values[18] != checksum:
            raise CpuFault("异常帧校验和损坏")
        if values[19] != 0 or values[4] & ~0xFFFF:
            raise CpuFault("异常帧保留字段或 PSW 非法")
        return cls(
            cause=cause,
            fault_address=values[3],
            psw=values[4],
            pc=values[5],
            sp=values[6],
            mdr=values[7],
            lir=values[8],
            lar=values[9],
            d=tuple(values[10:14]),
            a=tuple(values[14:18]),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "cause": self.cause,
            "name": EXCEPTION_NAMES[self.cause],
            "fault_address": f"0x{self.fault_address:08X}",
            "psw": f"0x{self.psw:04X}",
            "pc": f"0x{self.pc:08X}",
            "sp": f"0x{self.sp:08X}",
            "mdr": f"0x{self.mdr:08X}",
            "lir": f"0x{self.lir:08X}",
            "lar": f"0x{self.lar:08X}",
            "d": [f"0x{value:08X}" for value in self.d],
            "a": [f"0x{value:08X}" for value in self.a],
        }


class ExceptionController:
    """按指令边界交付异常，并记录可复现的向量和帧位置。"""

    def __init__(self, vector_base: int = EXCEPTION_VECTOR_BASE) -> None:
        if (
            not isinstance(vector_base, int)
            or isinstance(vector_base, bool)
            or not 0 <= vector_base <= 0xFFFFFFFF
            or vector_base & 3
        ):
            raise ValueError("异常向量基址必须是 4 字节对齐的 32 位地址")
        self.vector_base = vector_base
        self._memory: Memory | None = None
        self._vectors: list[int | None] = [None] * EXCEPTION_VECTOR_COUNT
        self._pending: deque[ExceptionRequest] = deque()
        self._scheduled: list[tuple[int, int, ExceptionRequest]] = []
        self._sequence = 0
        self._injected = 0
        self._taken: list[dict[str, object]] = []

    def bind_memory(self, memory: "Memory") -> None:
        self._memory = memory

    def set_vector(self, cause: int, handler: int) -> None:
        self._validate_cause(cause)
        if not isinstance(handler, int) or isinstance(handler, bool) or not 0 <= handler <= 0xFFFFFFFF:
            raise ValueError("异常向量必须是 32 位地址")
        self._vectors[cause] = handler

    def vector(self, cause: int) -> int | None:
        self._validate_cause(cause)
        explicit = self._vectors[cause]
        if explicit is not None:
            return explicit
        if self._memory is None:
            return None
        try:
            value = self._memory.read(self.vector_base + cause * 4, 4)
        except Exception as error:
            raise CpuFault(f"异常向量 0x{self.vector_base + cause * 4:08X} 不可读") from error
        return value or None

    def inject(
        self,
        cause: int,
        fault_address: int = 0,
        *,
        cycle: int | None = None,
    ) -> None:
        self._validate_cause(cause)
        if not isinstance(fault_address, int) or isinstance(fault_address, bool) or not 0 <= fault_address <= 0xFFFFFFFF:
            raise ValueError("故障地址必须是 32 位地址")
        if cycle is not None and (
            not isinstance(cycle, int) or isinstance(cycle, bool) or cycle < 0
        ):
            raise ValueError("异常注入 cycle 必须是非负整数")
        if self.vector(cause) is None:
            raise CpuFault(f"异常 {cause} 未配置向量")
        request = ExceptionRequest(cause, fault_address, cycle)
        if cycle is None:
            self._pending.append(request)
        else:
            self._scheduled.append((cycle, self._sequence, request))
            self._sequence += 1
        self._injected += 1

    def due(self, cycle: int) -> list[ExceptionRequest]:
        if not isinstance(cycle, int) or isinstance(cycle, bool) or cycle < 0:
            raise ValueError("cycle 必须是非负整数")
        ready = sorted((item for item in self._scheduled if item[0] <= cycle), key=lambda item: (item[0], item[1]))
        self._scheduled = [item for item in self._scheduled if item[0] > cycle]
        requests = [item[2] for item in ready]
        self._pending.extend(requests)
        return requests

    def take(self) -> ExceptionRequest | None:
        return self._pending.popleft() if self._pending else None

    def record_take(
        self,
        request: ExceptionRequest,
        vector: int,
        frame_address: int,
        instructions: int,
    ) -> None:
        self._taken.append(
            {
                "instructions": instructions,
                "cause": request.cause,
                "name": EXCEPTION_NAMES[request.cause],
                "fault_address": f"0x{request.fault_address:08X}",
                "vector": f"0x{vector:08X}",
                "frame": f"0x{frame_address:08X}",
            }
        )

    def result(self) -> dict[str, object]:
        last = dict(self._taken[-1]) if self._taken else None
        vectors: list[dict[str, object]] = []
        for cause, name in EXCEPTION_NAMES.items():
            try:
                handler = self.vector(cause)
            except CpuFault:
                continue
            if handler is not None:
                vectors.append({"cause": cause, "name": name, "handler": f"0x{handler:08X}"})
        return {
            "injected": self._injected,
            "pending": len(self._pending),
            "scheduled": len(self._scheduled),
            "taken": len(self._taken),
            "last": last,
            "vectors": vectors,
        }

    @staticmethod
    def _validate_cause(cause: int) -> None:
        if not isinstance(cause, int) or isinstance(cause, bool) or cause not in EXCEPTION_NAMES:
            raise ValueError(f"不支持的异常编号 {cause}")
