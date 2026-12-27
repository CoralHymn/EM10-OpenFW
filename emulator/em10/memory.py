"""稀疏内存、地址别名和 MMIO 分发。"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Callable

from .errors import DeviceFault, MemoryFault

DRAM_CACHED_BASE = 0x60000000
DRAM_CACHED_END = 0x80000000
DRAM_UNCACHED_BASE = 0xA0000000
DRAM_UNCACHED_END = 0xC0000000
ALIAS_OFFSET = 0x40000000


@dataclass
class Region:
    base: int
    data: bytearray
    writable: bool
    name: str

    @property
    def end(self) -> int:
        return self.base + len(self.data)


@dataclass(frozen=True)
class MemoryAccessFault:
    """在普通内存访问中注入一次确定性位翻转。"""

    address: int
    size: int
    operation: str
    mask: int = 0xFFFFFFFF

    def __post_init__(self) -> None:
        if not isinstance(self.address, int) or isinstance(self.address, bool) or not 0 <= self.address <= 0xFFFFFFFF:
            raise MemoryFault("故障地址必须是 32 位整数")
        if self.size not in (1, 2, 4):
            raise MemoryFault("故障访问宽度必须是 1、2 或 4 字节")
        if self.address % self.size:
            raise MemoryFault("故障访问地址未对齐")
        if self.operation not in ("read", "write"):
            raise MemoryFault("故障操作必须是 read 或 write")
        if not isinstance(self.mask, int) or isinstance(self.mask, bool) or self.mask < 0:
            raise MemoryFault("故障掩码必须是非负整数")
        maximum = (1 << (self.size * 8)) - 1
        if self.mask > maximum:
            raise MemoryFault("故障掩码超出访问宽度")


class MmioDevice:
    """MMIO 设备接口。"""

    def read(self, address: int, size: int) -> int:
        raise DeviceFault(f"设备 {type(self).__name__} 不支持读取")

    def write(self, address: int, size: int, value: int) -> None:
        raise DeviceFault(f"设备 {type(self).__name__} 不支持写入")

    def advance(self, cycles: int) -> None:
        return None


class Memory:
    """按需分配的内存模型。"""

    def __init__(self) -> None:
        self._regions: list[Region] = []
        self._mmio: list[tuple[int, int, MmioDevice]] = []
        self._access_faults: deque[MemoryAccessFault] = deque()
        self._access_faults_taken = 0

    def inject_access_fault(self, fault: MemoryAccessFault) -> None:
        if not isinstance(fault, MemoryAccessFault):
            raise MemoryFault("故障注入必须是 MemoryAccessFault")
        self._access_faults.append(
            MemoryAccessFault(
                address=self._canonical(fault.address),
                size=fault.size,
                operation=fault.operation,
                mask=fault.mask,
            )
        )

    def clear_access_faults(self) -> None:
        self._access_faults.clear()

    def fault_result(self) -> dict[str, int]:
        return {
            "pending": len(self._access_faults),
            "taken": self._access_faults_taken,
        }

    def _apply_access_fault(self, address: int, size: int, operation: str, value: int) -> int:
        if not self._access_faults:
            return value
        fault = self._access_faults[0]
        if (fault.address, fault.size, fault.operation) != (address, size, operation):
            return value
        self._access_faults.popleft()
        self._access_faults_taken += 1
        return value ^ fault.mask

    def map_region(
        self,
        base: int,
        data: bytes | bytearray,
        *,
        memsz: int | None = None,
        writable: bool = True,
        name: str = "ram",
    ) -> None:
        base = self._canonical(base)
        size = len(data) if memsz is None else memsz
        self._validate_range(base, size)
        if size < len(data):
            raise MemoryFault("memsz 小于区域数据长度")
        for region in self._regions:
            if base < region.end and region.base < base + size:
                raise MemoryFault(f"区域 {name} 与 {region.name} 重叠")
        for mmio_base, mmio_size, _device in self._mmio:
            if base < mmio_base + mmio_size and mmio_base < base + size:
                raise MemoryFault(f"区域 {name} 与 MMIO 重叠")
        storage = bytearray(size)
        storage[: len(data)] = data
        self._regions.append(Region(base, storage, writable, name))

    def map_mmio(self, base: int, size: int, device: MmioDevice) -> None:
        base = self._canonical(base)
        self._validate_range(base, size)
        if size <= 0:
            raise MemoryFault("MMIO 大小必须大于 0")
        for region in self._regions:
            if base < region.end and region.base < base + size:
                raise MemoryFault("MMIO 与普通内存重叠")
        for mmio_base, mmio_size, _other in self._mmio:
            if base < mmio_base + mmio_size and mmio_base < base + size:
                raise MemoryFault("MMIO 范围重叠")
        self._mmio.append((base, size, device))

    def read(self, address: int, size: int) -> int:
        self._validate_access(address, size)
        canonical = self._canonical(address)
        for mmio_base, mmio_size, device in self._mmio:
            if mmio_base <= canonical < mmio_base + mmio_size:
                if canonical + size > mmio_base + mmio_size:
                    raise DeviceFault("MMIO 访问越界")
                return device.read(canonical, size) & ((1 << (size * 8)) - 1)
        for region in self._regions:
            if region.base <= canonical and canonical + size <= region.end:
                offset = canonical - region.base
                value = int.from_bytes(region.data[offset : offset + size], "little")
                return self._apply_access_fault(canonical, size, "read", value)
        raise MemoryFault(f"未映射读取 0x{address:08X}")

    def write(self, address: int, size: int, value: int) -> None:
        self._validate_access(address, size)
        canonical = self._canonical(address)
        mask = (1 << (size * 8)) - 1
        value &= mask
        for mmio_base, mmio_size, device in self._mmio:
            if mmio_base <= canonical < mmio_base + mmio_size:
                if canonical + size > mmio_base + mmio_size:
                    raise DeviceFault("MMIO 访问越界")
                device.write(canonical, size, value)
                return
        for region in self._regions:
            if region.base <= canonical and canonical + size <= region.end:
                if not region.writable:
                    raise MemoryFault(f"区域 {region.name} 只读")
                offset = canonical - region.base
                value = self._apply_access_fault(canonical, size, "write", value)
                region.data[offset : offset + size] = value.to_bytes(size, "little")
                return
        raise MemoryFault(f"未映射写入 0x{address:08X}")

    def read_block(self, address: int, size: int) -> bytes:
        """读取一段连续普通内存，供显示和 DMA 设备使用。"""
        self._validate_block(address, size)
        canonical = self._canonical(address)
        for region in self._regions:
            if region.base <= canonical and canonical + size <= region.end:
                offset = canonical - region.base
                return bytes(region.data[offset : offset + size])
        raise MemoryFault(f"未映射块读取 0x{address:08X}")

    def write_block(self, address: int, data: bytes | bytearray) -> None:
        """写入一段连续普通内存，供显示和 DMA 设备使用。"""
        if not isinstance(data, (bytes, bytearray)):
            raise MemoryFault("块写入数据必须是字节数据")
        self._validate_block(address, len(data))
        canonical = self._canonical(address)
        for region in self._regions:
            if region.base <= canonical and canonical + len(data) <= region.end:
                if not region.writable:
                    raise MemoryFault(f"区域 {region.name} 只读")
                offset = canonical - region.base
                region.data[offset : offset + len(data)] = data
                return
        raise MemoryFault(f"未映射块写入 0x{address:08X}")

    def advance(self, cycles: int) -> None:
        if cycles < 0:
            raise ValueError("cycles 不能为负数")
        advanced: set[int] = set()
        for _base, _size, device in self._mmio:
            identity = id(device)
            if identity in advanced:
                continue
            advanced.add(identity)
            device.advance(cycles)

    def _validate_block(self, address: int, size: int) -> None:
        if not isinstance(address, int) or not 0 <= address <= 0xFFFFFFFF:
            raise MemoryFault("地址超出 32 位范围")
        if size < 0:
            raise MemoryFault("块大小不能为负数")
        self._validate_range(address, size)

    def _validate_access(self, address: int, size: int) -> None:
        if not isinstance(address, int) or not 0 <= address <= 0xFFFFFFFF:
            raise MemoryFault("地址超出 32 位范围")
        if size not in (1, 2, 4):
            raise MemoryFault("内存访问宽度必须是 1、2 或 4 字节")
        if size > 1 and address % size:
            raise MemoryFault(f"未对齐{size * 8}位访问 0x{address:08X}")
        self._validate_range(address, size)

    @staticmethod
    def _validate_range(address: int, size: int) -> None:
        if address < 0 or size < 0 or address + size > 0x100000000:
            raise MemoryFault("内存范围溢出")

    @staticmethod
    def _canonical(address: int) -> int:
        if DRAM_UNCACHED_BASE <= address < DRAM_UNCACHED_END:
            return address - ALIAS_OFFSET
        return address
