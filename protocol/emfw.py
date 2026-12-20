"""EMFW/1 固件镜像打包与解析。"""

from __future__ import annotations

from dataclasses import dataclass
import struct
import zlib
from typing import Iterable

MAGIC = b"EMF1"
VERSION = 1
HEADER_SIZE = 64
SEGMENT_SIZE = 16
TARGET_ID = b"MN103S/EM10/1".ljust(16, b"\0")
MAX_SEGMENTS = 16

FLAG_EXECUTABLE = 0x00000001
SEGMENT_PROGBITS = 1
SEG_READ = 0x1
SEG_WRITE = 0x2
SEG_EXECUTE = 0x4

_HEADER = struct.Struct("<4sHHIIHHIII16s16s")
_SEGMENT = struct.Struct("<BBHIII")
_ZERO_CRC = b"\0\0\0\0"


class ImageFormatError(ValueError):
    """镜像格式、边界或校验失败。"""


@dataclass(frozen=True)
class Segment:
    """一个可加载段。"""

    vaddr: int
    data: bytes
    memsz: int | None = None
    flags: int = SEG_READ | SEG_EXECUTE

    def __post_init__(self) -> None:
        if self.memsz is None:
            object.__setattr__(self, "memsz", len(self.data))
        _validate_u32(self.vaddr, "vaddr")
        _validate_u32(len(self.data), "filesz")
        _validate_u32(self.memsz, "memsz")
        if self.memsz < len(self.data):
            raise ImageFormatError("memsz 小于 filesz")
        if self.flags & ~(SEG_READ | SEG_WRITE | SEG_EXECUTE):
            raise ImageFormatError("段标志包含未知位")
        if not self.data and self.memsz == 0:
            raise ImageFormatError("空段必须声明非零 memsz")


@dataclass(frozen=True)
class FirmwareImage:
    """已解析的 EMFW/1 镜像。"""

    entry: int
    segments: tuple[Segment, ...]
    crc32: int
    raw: bytes


def _validate_u32(value: int, name: str) -> None:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ImageFormatError(f"{name} 必须是整数")
    if not 0 <= value <= 0xFFFFFFFF:
        raise ImageFormatError(f"{name} 超出 32 位范围")


def _crc32(data: bytes) -> int:
    return zlib.crc32(data) & 0xFFFFFFFF


def pack_image(entry: int, segments: Iterable[Segment]) -> bytes:
    """生成 EMFW/1 镜像。"""

    _validate_u32(entry, "entry")
    items = tuple(segments)
    if not 1 <= len(items) <= MAX_SEGMENTS:
        raise ImageFormatError(f"段数量必须在 1 到 {MAX_SEGMENTS} 之间")
    if len({segment.vaddr for segment in items}) != len(items):
        raise ImageFormatError("段起始地址重复")

    ordered = sorted(items, key=lambda segment: segment.vaddr)
    for left, right in zip(ordered, ordered[1:]):
        if left.vaddr + left.memsz > right.vaddr:
            raise ImageFormatError("段地址范围重叠")
    if not any(
        segment.flags & SEG_EXECUTE
        and segment.vaddr <= entry < segment.vaddr + len(segment.data)
        for segment in items
    ):
        raise ImageFormatError("入口不在可执行段内")

    payload = b"".join(segment.data for segment in items)
    descriptors = b"".join(
        _SEGMENT.pack(
            SEGMENT_PROGBITS,
            segment.flags,
            0,
            segment.vaddr,
            len(segment.data),
            segment.memsz,
        )
        for segment in items
    )
    image_size = HEADER_SIZE + len(descriptors) + len(payload)
    _validate_u32(image_size, "image_size")
    _validate_u32(len(payload), "payload_size")
    header = _HEADER.pack(
        MAGIC,
        VERSION,
        HEADER_SIZE,
        FLAG_EXECUTABLE,
        entry,
        len(items),
        0,
        image_size,
        len(payload),
        0,
        TARGET_ID,
        b"\0" * 16,
    )
    body = header + descriptors + payload
    crc = _crc32(body)
    return body[:28] + struct.pack("<I", crc) + body[32:]


def parse_image(data: bytes) -> FirmwareImage:
    """严格解析 EMFW/1 镜像。"""

    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise ImageFormatError("镜像必须是字节数据")
    raw = bytes(data)
    if len(raw) < HEADER_SIZE:
        raise ImageFormatError("镜像短于文件头")

    (
        magic,
        version,
        header_size,
        flags,
        entry,
        segment_count,
        reserved,
        image_size,
        payload_size,
        stored_crc,
        target,
        header_reserved,
    ) = _HEADER.unpack_from(raw, 0)

    if magic != MAGIC:
        raise ImageFormatError("镜像魔数错误")
    if version != VERSION:
        raise ImageFormatError("镜像版本不受支持")
    if header_size != HEADER_SIZE:
        raise ImageFormatError("文件头长度错误")
    if flags != FLAG_EXECUTABLE:
        raise ImageFormatError("镜像标志错误")
    if reserved != 0 or header_reserved != b"\0" * 16:
        raise ImageFormatError("保留字段必须为零")
    if target != TARGET_ID:
        raise ImageFormatError("目标标识错误")
    if image_size != len(raw):
        raise ImageFormatError("image_size 与文件长度不一致")
    if not 1 <= segment_count <= MAX_SEGMENTS:
        raise ImageFormatError("段数量超出范围")

    descriptors_end = HEADER_SIZE + segment_count * SEGMENT_SIZE
    if descriptors_end > len(raw):
        raise ImageFormatError("段描述表被截断")
    expected_payload_size = len(raw) - descriptors_end
    if payload_size != expected_payload_size:
        raise ImageFormatError("payload_size 与段长度不一致")

    crc_input = raw[:28] + _ZERO_CRC + raw[32:]
    if _crc32(crc_input) != stored_crc:
        raise ImageFormatError("CRC32 校验失败")

    segments: list[Segment] = []
    payload_offset = descriptors_end
    for index in range(segment_count):
        offset = HEADER_SIZE + index * SEGMENT_SIZE
        load_type, seg_flags, seg_reserved, vaddr, filesz, memsz = _SEGMENT.unpack_from(
            raw, offset
        )
        if load_type != SEGMENT_PROGBITS:
            raise ImageFormatError(f"段 {index} 类型错误")
        if seg_reserved != 0:
            raise ImageFormatError(f"段 {index} 保留字段必须为零")
        if seg_flags & ~(SEG_READ | SEG_WRITE | SEG_EXECUTE):
            raise ImageFormatError(f"段 {index} 标志错误")
        if filesz > memsz or memsz == 0:
            raise ImageFormatError(f"段 {index} 长度错误")
        if vaddr & 3:
            raise ImageFormatError(f"段 {index} 起始地址未按 4 字节对齐")
        if vaddr + memsz > 0x100000000:
            raise ImageFormatError(f"段 {index} 地址溢出")
        if payload_offset + filesz > len(raw):
            raise ImageFormatError(f"段 {index} 数据被截断")
        segments.append(
            Segment(
                vaddr=vaddr,
                data=raw[payload_offset : payload_offset + filesz],
                memsz=memsz,
                flags=seg_flags,
            )
        )
        payload_offset += filesz

    if payload_offset != len(raw):
        raise ImageFormatError("镜像包含未声明数据")

    ordered = sorted(segments, key=lambda segment: segment.vaddr)
    for left, right in zip(ordered, ordered[1:]):
        if left.vaddr + left.memsz > right.vaddr:
            raise ImageFormatError("段地址范围重叠")

    if not any(
        segment.flags & SEG_EXECUTE
        and segment.vaddr <= entry < segment.vaddr + len(segment.data)
        for segment in segments
    ):
        raise ImageFormatError("入口不在可执行段内")

    return FirmwareImage(
        entry=entry,
        segments=tuple(segments),
        crc32=stored_crc,
        raw=raw,
    )
