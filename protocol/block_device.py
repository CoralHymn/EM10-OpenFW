"""块设备抽象与确定性存储故障模型。"""

from __future__ import annotations

from abc import ABC, abstractmethod
import hashlib
from typing import Iterable


class StorageError(RuntimeError):
    """存储操作失败。"""


class BlockDeviceError(StorageError):
    """块设备返回一般 I/O 错误。"""


class BlockRangeError(BlockDeviceError):
    """块号或块数超出设备范围。"""


class ReadOnlyError(BlockDeviceError):
    """设备或文件系统只读。"""


class BadBlockError(BlockDeviceError):
    """访问被标记为坏块的存储区。"""


class NotReadyError(BlockDeviceError):
    """设备尚未初始化或已掉电。"""


class PowerLossError(BlockDeviceError):
    """模拟电源在块操作边界中断。"""


class NoSpaceError(StorageError):
    """文件系统没有足够的空闲簇。"""


class SDInitError(NotReadyError):
    """SD 卡初始化失败。"""


class BlockDevice(ABC):
    """以固定大小块为单位读写、擦除和查询状态的设备接口。"""

    def __init__(
        self,
        block_size: int,
        block_count: int,
        *,
        readonly: bool = False,
    ) -> None:
        if isinstance(block_size, bool) or not isinstance(block_size, int) or block_size <= 0:
            raise ValueError("block_size 必须是正整数")
        if isinstance(block_count, bool) or not isinstance(block_count, int) or block_count <= 0:
            raise ValueError("block_count 必须是正整数")
        self.block_size = block_size
        self.block_count = block_count
        self.readonly = readonly
        self.removable = True

    @property
    def sector_size(self) -> int:
        return self.block_size

    @property
    def sector_count(self) -> int:
        return self.block_count

    @property
    def read_only(self) -> bool:
        return self.readonly

    def read_blocks(self, lba: int, count: int = 1) -> bytes:
        self._validate_access(lba, count, writing=False)
        if count == 0:
            return b""
        return self._read_blocks(lba, count)

    def read(self, lba: int, count: int = 1) -> bytes:
        return self.read_blocks(lba, count)

    def write_blocks(self, lba: int, data: bytes | bytearray | memoryview) -> None:
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise BlockDeviceError("块写入数据必须是字节数据")
        view = memoryview(data).cast("B")
        if len(view) == 0 or len(view) % self.block_size:
            raise BlockDeviceError("块写入长度必须是块大小的正整数倍")
        self._validate_access(lba, len(view) // self.block_size, writing=True)
        self._write_blocks(lba, view)

    def write(self, lba: int, data: bytes | bytearray | memoryview) -> None:
        self.write_blocks(lba, data)

    def erase_blocks(self, lba: int, count: int = 1) -> None:
        self._validate_access(lba, count, writing=True)
        if count:
            self._erase_blocks(lba, count)

    def erase(self, lba: int, count: int = 1) -> None:
        self.erase_blocks(lba, count)

    def flush(self) -> None:
        """提交已完成的块写入；内存模型没有延迟缓存。"""

    def status(self) -> dict[str, object]:
        return {
            "ready": True,
            "readonly": self.readonly,
            "read_only": self.readonly,
            "removable": self.removable,
            "sector_size": self.block_size,
            "sector_count": self.block_count,
            "block_size": self.block_size,
            "block_count": self.block_count,
            "bytes": self.block_size * self.block_count,
            "hardware_verified": False,
        }

    def _validate_access(self, lba: int, count: int, *, writing: bool) -> None:
        if isinstance(lba, bool) or not isinstance(lba, int) or lba < 0:
            raise BlockRangeError("lba 必须是非负整数")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise BlockRangeError("块数必须是非负整数")
        if lba + count > self.block_count:
            raise BlockRangeError("块访问超出设备范围")
        if writing and self.readonly:
            raise ReadOnlyError("块设备只读")

    @abstractmethod
    def _read_blocks(self, lba: int, count: int) -> bytes:
        raise NotImplementedError

    @abstractmethod
    def _write_blocks(self, lba: int, data: memoryview) -> None:
        raise NotImplementedError

    @abstractmethod
    def _erase_blocks(self, lba: int, count: int) -> None:
        raise NotImplementedError


class InMemoryBlockDevice(BlockDevice):
    """字节数组块设备，可注入只读、坏块、I/O 错误和掉电。"""

    def __init__(
        self,
        block_size: int = 512,
        block_count: int = 1,
        *,
        data: bytes | bytearray | None = None,
        readonly: bool = False,
        bad_blocks: Iterable[int] = (),
    ) -> None:
        if data is not None:
            if not isinstance(data, (bytes, bytearray)):
                raise ValueError("data 必须是字节数据")
            if len(data) == 0 or len(data) % block_size:
                raise ValueError("data 长度必须是块大小的正整数倍")
            block_count = len(data) // block_size
        super().__init__(block_size, block_count, readonly=readonly)
        self._data = bytearray(block_size * block_count) if data is None else bytearray(data)
        self.bad_blocks = set(bad_blocks)
        if any(isinstance(block, bool) or not isinstance(block, int) or not 0 <= block < block_count for block in self.bad_blocks):
            raise ValueError("坏块编号超出设备范围")
        self.fail_read_block: int | None = None
        self.fail_write_block: int | None = None
        self._power_loss_after: int | None = None
        self._writes_since_arm = 0
        self._power_lost = False

    def snapshot(self) -> bytes:
        self._check_ready()
        return bytes(self._data)

    def digest(self) -> str:
        self._check_ready()
        return hashlib.sha256(self._data).hexdigest()

    def flush(self) -> None:
        self._check_ready()

    def status(self) -> dict[str, object]:
        state = super().status()
        state.update(
            {
                "ready": not self._power_lost,
                "power_lost": self._power_lost,
                "bad_blocks": sorted(self.bad_blocks),
            }
        )
        return state

    def arm_power_loss(self, after_writes: int = 1) -> None:
        if isinstance(after_writes, bool) or not isinstance(after_writes, int) or after_writes <= 0:
            raise ValueError("after_writes 必须是正整数")
        self._power_loss_after = after_writes
        self._writes_since_arm = 0

    def clear_power_loss(self) -> None:
        self._power_loss_after = None
        self._writes_since_arm = 0
        self._power_lost = False

    def _check_ready(self) -> None:
        if self._power_lost:
            raise NotReadyError("设备处于掉电状态")

    def _check_bad_blocks(self, first: int, count: int) -> None:
        bad = self.bad_blocks.intersection(range(first, first + count))
        if bad:
            raise BadBlockError(f"访问坏块 {min(bad)}")

    def _after_write(self) -> None:
        self._writes_since_arm += 1
        if self._power_loss_after == self._writes_since_arm:
            self._power_lost = True
            self._power_loss_after = None
            raise PowerLossError("模拟掉电中断块写入")

    def _read_blocks(self, lba: int, count: int) -> bytes:
        self._check_ready()
        self._check_bad_blocks(lba, count)
        if self.fail_read_block is not None and lba <= self.fail_read_block < lba + count:
            block = self.fail_read_block
            self.fail_read_block = None
            raise BlockDeviceError(f"注入读取失败块 {block}")
        start = lba * self.block_size
        return bytes(self._data[start : start + count * self.block_size])

    def _write_blocks(self, lba: int, data: memoryview) -> None:
        self._check_ready()
        self._check_bad_blocks(lba, data.nbytes // self.block_size)
        if self.fail_write_block is not None and lba <= self.fail_write_block < lba + data.nbytes // self.block_size:
            block = self.fail_write_block
            self.fail_write_block = None
            raise BlockDeviceError(f"注入写入失败块 {block}")
        start = lba * self.block_size
        self._data[start : start + data.nbytes] = data
        self._after_write()

    def _erase_blocks(self, lba: int, count: int) -> None:
        self._check_ready()
        self._check_bad_blocks(lba, count)
        start = lba * self.block_size
        self._data[start : start + count * self.block_size] = bytes(count * self.block_size)
        self._after_write()
