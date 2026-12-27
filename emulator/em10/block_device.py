"""块设备模拟实现的兼容入口。"""

from protocol.block_device import (
    BadBlockError,
    BlockDevice,
    BlockDeviceError,
    BlockRangeError,
    InMemoryBlockDevice,
    NoSpaceError,
    NotReadyError,
    PowerLossError,
    ReadOnlyError,
    SDInitError,
    StorageError,
)

__all__ = [
    "BadBlockError",
    "BlockDevice",
    "BlockDeviceError",
    "BlockRangeError",
    "InMemoryBlockDevice",
    "NoSpaceError",
    "NotReadyError",
    "PowerLossError",
    "ReadOnlyError",
    "SDInitError",
    "StorageError",
]
