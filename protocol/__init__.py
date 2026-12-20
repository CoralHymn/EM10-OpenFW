"""EM10-OpenFW 固件镜像协议。"""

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
    "HEADER_SIZE",
    "MAGIC",
    "SEGMENT_SIZE",
    "TARGET_ID",
    "ImageFormatError",
    "Segment",
    "pack_image",
    "parse_image",
]
