"""EM10-OpenFW 固件镜像与存储协议。"""

from .block_device import BlockDevice, InMemoryBlockDevice
from .capture import (
    Capture,
    capture_digest,
    parse as parse_capture,
    serialize as serialize_capture,
    verify as verify_capture,
)
from .fat32 import Fat32Volume, format_fat32
from .emfw import (
    HEADER_SIZE,
    MAGIC,
    SEGMENT_SIZE,
    TARGET_ID,
    ImageFormatError,
    Segment,
    pack_image,
    parse_image,
)

__all__ = [
    "BlockDevice",
    "Capture",
    "Fat32Volume",
    "InMemoryBlockDevice",
    "capture_digest",
    "format_fat32",
    "parse_capture",
    "serialize_capture",
    "verify_capture",
    "HEADER_SIZE",
    "MAGIC",
    "SEGMENT_SIZE",
    "TARGET_ID",
    "ImageFormatError",
    "Segment",
    "pack_image",
    "parse_image",
]
