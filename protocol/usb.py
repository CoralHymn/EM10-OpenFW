"""USB PTP/MTP 容器与标准会话辅助模型。

证据来源：E:\\code\\CNB\\EM10固件逆向\\docs\\32-usb-ptp-mtp.md 第 32.3 节
（12 字节小端 PTP 头、四种容器类型、OpenSession/CloseSession 操作码）。

本模块只实现公开的容器字节模型，不实现厂商更新操作，也不代表存在可用的
硬件驱动。文档未给出的传输恢复、分片和厂商操作细节均不作推断。
"""

from __future__ import annotations

from dataclasses import dataclass
import struct
from typing import Iterable

HEADER_SIZE = 12
HEADER_STRUCT = struct.Struct("<IHHI")

CONTAINER_COMMAND = 1
CONTAINER_DATA = 2
CONTAINER_RESPONSE = 3
CONTAINER_EVENT = 4
CONTAINER_TYPES = frozenset(
    {CONTAINER_COMMAND, CONTAINER_DATA, CONTAINER_RESPONSE, CONTAINER_EVENT}
)

OP_OPEN_SESSION = 0x1002
OP_CLOSE_SESSION = 0x1003


class PTPFormatError(ValueError):
    """PTP 容器字段、长度或边界无效。"""


def _validate_u16(value: int, name: str) -> None:
    if not isinstance(value, int) or isinstance(value, bool):
        raise PTPFormatError(f"{name} 必须是整数")
    if not 0 <= value <= 0xFFFF:
        raise PTPFormatError(f"{name} 超出 16 位范围")


def _validate_u32(value: int, name: str) -> None:
    if not isinstance(value, int) or isinstance(value, bool):
        raise PTPFormatError(f"{name} 必须是整数")
    if not 0 <= value <= 0xFFFFFFFF:
        raise PTPFormatError(f"{name} 超出 32 位范围")


def _as_bytes(data: bytes | bytearray | memoryview, name: str) -> bytes:
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise PTPFormatError(f"{name} 必须是字节数据")
    return bytes(data)


def _validate_container_fields(
    container_type: int, code: int, transaction_id: int, payload: bytes
) -> None:
    _validate_u16(container_type, "container type")
    if container_type not in CONTAINER_TYPES:
        raise PTPFormatError("container type 必须是 1、2、3 或 4")
    _validate_u16(code, "code")
    if code == 0:
        raise PTPFormatError("code 不能为零")
    _validate_u32(transaction_id, "transaction ID")
    _validate_u32(HEADER_SIZE + len(payload), "container length")
    if container_type != CONTAINER_DATA and len(payload) % 4:
        raise PTPFormatError("command、response 和 event 的参数区必须按 4 字节对齐")


@dataclass(frozen=True)
class PTPContainer:
    """一个完整 PTP 容器；payload 不含 12 字节头。"""

    container_type: int
    code: int
    transaction_id: int
    payload: bytes = b""

    def __post_init__(self) -> None:
        payload = _as_bytes(self.payload, "payload")
        _validate_container_fields(
            self.container_type, self.code, self.transaction_id, payload
        )
        object.__setattr__(self, "payload", payload)

    @property
    def length(self) -> int:
        return HEADER_SIZE + len(self.payload)

    @property
    def parameters(self) -> tuple[int, ...]:
        """把参数区解释为小端 u32 参数序列；data 容器不允许这样解释。"""
        if self.container_type == CONTAINER_DATA:
            raise PTPFormatError("data 容器没有 PTP 参数序列")
        return struct.unpack(f"<{len(self.payload) // 4}I", self.payload)

    def to_bytes(self) -> bytes:
        return HEADER_STRUCT.pack(
            self.length, self.container_type, self.code, self.transaction_id
        ) + self.payload


def pack_ptp_container(
    container_type: int,
    code: int,
    transaction_id: int,
    payload: bytes | bytearray | memoryview = b"",
) -> bytes:
    """构造一个完整 PTP 容器。"""
    return PTPContainer(
        container_type=container_type,
        code=code,
        transaction_id=transaction_id,
        payload=_as_bytes(payload, "payload"),
    ).to_bytes()


def parse_ptp_container(data: bytes | bytearray | memoryview) -> PTPContainer:
    """严格解析恰好一个 PTP 容器，拒绝截断、尾随数据和非法头字段。"""
    raw = _as_bytes(data, "container")
    if len(raw) < HEADER_SIZE:
        raise PTPFormatError("container 短于 12 字节头")

    length, container_type, code, transaction_id = HEADER_STRUCT.unpack_from(raw)
    if length < HEADER_SIZE:
        raise PTPFormatError("container length 小于头部长度")
    if length != len(raw):
        raise PTPFormatError("container length 与实际字节长度不一致")

    return PTPContainer(
        container_type=container_type,
        code=code,
        transaction_id=transaction_id,
        payload=raw[HEADER_SIZE:],
    )


def build_command(
    code: int, transaction_id: int, parameters: Iterable[int] = ()
) -> bytes:
    """以小端 u32 参数构造 command 容器字节。"""
    try:
        values = tuple(parameters)
    except TypeError as exc:
        raise PTPFormatError("parameters 必须是可迭代对象") from exc
    for value in values:
        _validate_u32(value, "command parameter")
    return pack_ptp_container(
        CONTAINER_COMMAND,
        code,
        transaction_id,
        struct.pack(f"<{len(values)}I", *values),
    )


def open_session(session_id: int, transaction_id: int = 1) -> bytes:
    """构造标准 OpenSession command；SessionID 位于第一个参数。"""
    return build_command(OP_OPEN_SESSION, transaction_id, (session_id,))


def close_session(transaction_id: int = 1) -> bytes:
    """构造标准 CloseSession command。"""
    return build_command(OP_CLOSE_SESSION, transaction_id)
