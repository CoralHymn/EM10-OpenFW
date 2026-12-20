"""MN10300 ELF32 可加载段解析。"""

from __future__ import annotations

from dataclasses import dataclass
import struct


EM_MN10300 = 89
ET_EXEC = 2
PT_LOAD = 1
PF_R = 4
PF_W = 2
PF_X = 1

_ELF_HEADER = struct.Struct("<16sHHIIIIIHHHHHH")
_PROGRAM_HEADER = struct.Struct("<IIIIIIII")


class ElfFormatError(ValueError):
    """ELF 文件格式或边界错误。"""


@dataclass(frozen=True)
class ElfSegment:
    offset: int
    vaddr: int
    paddr: int
    data: bytes
    memsz: int
    flags: int


@dataclass(frozen=True)
class ElfImage:
    entry: int
    segments: tuple[ElfSegment, ...]
    raw: bytes


def parse_elf(data: bytes) -> ElfImage:
    """解析 MN10300 ELF32 小端可执行文件。"""

    if len(data) < _ELF_HEADER.size:
        raise ElfFormatError("ELF 文件头被截断")
    (
        ident,
        e_type,
        machine,
        version,
        entry,
        phoff,
        shoff,
        flags,
        ehsize,
        phentsize,
        phnum,
        shentsize,
        shnum,
        shstrndx,
    ) = _ELF_HEADER.unpack_from(data, 0)
    if ident[:4] != b"\x7fELF":
        raise ElfFormatError("ELF 魔数错误")
    if ident[4] != 1 or ident[5] != 1:
        raise ElfFormatError("只支持 ELF32 小端文件")
    if ident[6] != 1:
        raise ElfFormatError("ELF 版本错误")
    if e_type != ET_EXEC:
        raise ElfFormatError("只支持 ET_EXEC")
    if machine != EM_MN10300:
        raise ElfFormatError("ELF 目标不是 MN10300")
    if version != 1 or ehsize != _ELF_HEADER.size:
        raise ElfFormatError("ELF 头版本或长度错误")
    if phentsize != _PROGRAM_HEADER.size or phnum == 0:
        raise ElfFormatError("程序头长度或数量错误")
    if phoff + phnum * phentsize > len(data):
        raise ElfFormatError("程序头表被截断")

    segments: list[ElfSegment] = []
    for index in range(phnum):
        (
            p_type,
            p_offset,
            p_vaddr,
            p_paddr,
            p_filesz,
            p_memsz,
            p_flags,
            p_align,
        ) = _PROGRAM_HEADER.unpack_from(data, phoff + index * phentsize)
        if p_type != PT_LOAD:
            continue
        if p_filesz > p_memsz:
            raise ElfFormatError(f"段 {index} filesz 大于 memsz")
        if p_offset + p_filesz > len(data):
            raise ElfFormatError(f"段 {index} 数据被截断")
        if p_vaddr + p_memsz > 0x100000000:
            raise ElfFormatError(f"段 {index} 地址溢出")
        if p_flags & ~(PF_R | PF_W | PF_X):
            raise ElfFormatError(f"段 {index} 标志错误")
        if p_align not in (0, 1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096):
            raise ElfFormatError(f"段 {index} 对齐值错误")
        segments.append(
            ElfSegment(
                offset=p_offset,
                vaddr=p_vaddr,
                paddr=p_paddr,
                data=data[p_offset : p_offset + p_filesz],
                memsz=p_memsz,
                flags=p_flags,
            )
        )

    if not segments:
        raise ElfFormatError("ELF 不包含可加载段")
    if not any(segment.flags & PF_X and segment.vaddr <= entry < segment.vaddr + len(segment.data) for segment in segments):
        raise ElfFormatError("ELF 入口不在可执行段内")

    ordered = sorted(segments, key=lambda segment: segment.vaddr)
    for left, right in zip(ordered, ordered[1:]):
        if left.vaddr + left.memsz > right.vaddr:
            raise ElfFormatError("ELF 可加载段重叠")

    return ElfImage(entry=entry, segments=tuple(segments), raw=data)
