"""RGB 帧哈希与 PNG 输出。"""

from __future__ import annotations

from pathlib import Path
import struct
import zlib


def frame_hash(rgb: bytes) -> int:
    if not isinstance(rgb, bytes):
        raise TypeError("rgb 必须是 bytes")
    return zlib.crc32(rgb) & 0xFFFFFFFF


def _chunk(kind: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    )


def write_png(path: Path, width: int, height: int, rgb: bytes) -> None:
    if width <= 0 or height <= 0:
        raise ValueError("帧尺寸必须大于 0")
    if len(rgb) != width * height * 3:
        raise ValueError("RGB 帧长度与尺寸不匹配")
    stride = width * 3
    scanlines = b"".join(
        b"\x00" + rgb[offset : offset + stride] for offset in range(0, len(rgb), stride)
    )
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    payload = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(scanlines, level=6))
        + _chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
