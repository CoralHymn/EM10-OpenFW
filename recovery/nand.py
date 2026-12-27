"""NAND 页、坏块、SECDED ECC 和确定性掉电模型。

几何参数是软件模型配置，不代表 Olympus E-M10 的实物器件参数。ECC 是用于
验证恢复逻辑的扩展汉明码，不是任何真实 NAND 控制器的 ECC 算法。
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib


class NandError(RuntimeError):
    """NAND 模型操作失败。"""


class ECCError(NandError):
    """页数据存在无法可靠纠正的错误。"""


class NandPowerLoss(NandError):
    """模拟电源在持久化操作边界中断。"""


@dataclass(frozen=True)
class ReadResult:
    data: bytes
    corrected_bits: int = 0
    digest: str = ""

    @property
    def corrected(self) -> bool:
        return self.corrected_bits != 0


def _parity(value: int) -> int:
    return value.bit_count() & 1


def _data_positions(bit_count: int) -> list[int]:
    positions = []
    position = 1
    while len(positions) < bit_count:
        if position & (position - 1):
            positions.append(position)
        position += 1
    return positions


def _parity_mask(index: int) -> int:
    mask = 0
    for position in range(1, 1 << 15):
        if position & (1 << index):
            mask |= 1 << (position - 1)
    return mask


_PARITY_MASKS = tuple(_parity_mask(index) for index in range(15))


def encode_ecc(data: bytes) -> bytes:
    """为页数据生成 15 位汉明校验加 1 位总校验。"""

    bit_count = len(data) * 8
    if not 1 <= bit_count <= 16384:
        raise ValueError("SECDED 模型每页支持 1 到 16384 个数据位")
    positions = _data_positions(bit_count)
    encoded = 0
    for offset, source in enumerate(data):
        for bit in range(8):
            if source & (1 << bit):
                encoded |= 1 << (positions[offset * 8 + bit] - 1)
    parity = 0
    for index, mask in enumerate(_PARITY_MASKS):
        if _parity(encoded & mask & ~(1 << index)):
            parity |= 1 << index
    overall = _parity(encoded) ^ _parity(parity)
    return parity.to_bytes(2, "little") + bytes([overall, 0])


def decode_ecc(data: bytes, stored: bytes, *, correct: bool = True) -> tuple[bytes, int]:
    """校验页数据；可纠正单位翻转，并检测双位翻转。"""

    if len(stored) != 4:
        raise ECCError("ECC 长度错误")
    bit_count = len(data) * 8
    if not 1 <= bit_count <= 16384:
        raise ECCError("SECDED 模型每页支持 1 到 16384 个数据位")
    positions = _data_positions(bit_count)
    corrected = bytearray(data)
    raw_parity = int.from_bytes(stored[:2], "little")
    if stored[3] != 0 or stored[2] & 0xFE or raw_parity & 0x8000:
        raise ECCError("ECC 保留位必须为零")
    packed_parity = raw_parity & 0x7FFF
    encoded = 0
    for index in range(15):
        if packed_parity & (1 << index):
            encoded |= 1 << ((1 << index) - 1)
    for offset, source in enumerate(corrected):
        for bit in range(8):
            if source & (1 << bit):
                encoded |= 1 << (positions[offset * 8 + bit] - 1)
    syndrome = 0
    for index, mask in enumerate(_PARITY_MASKS):
        if _parity(encoded & mask):
            syndrome |= 1 << index
    overall = _parity(encoded) ^ (stored[2] & 1)
    if syndrome == 0:
        if overall:
            raise ECCError("检测到双位或无法定位的 ECC 错误")
        return bytes(corrected), 0
    if not overall:
        raise ECCError("检测到多位 ECC 错误")
    position = syndrome
    if position >= (1 << 15):
        raise ECCError("ECC 指向无效位置")
    if not correct:
        raise ECCError("检测到单位翻转，严格模式拒绝自动纠正")
    if position & (position - 1) == 0:
        # 校验位自身损坏不影响页数据。
        return bytes(corrected), 1
    try:
        data_index = positions.index(position)
    except ValueError as error:
        raise ECCError("ECC 指向无效数据位") from error
    byte_index, bit_index = divmod(data_index, 8)
    corrected[byte_index] ^= 1 << bit_index
    return bytes(corrected), 1


class NandModel:
    """稀疏页模型，支持 1→0 编程、坏块、ECC 和持久化边界掉电。"""

    def __init__(
        self,
        *,
        page_size: int = 2048,
        spare_size: int = 128,
        pages_per_block: int = 64,
        block_count: int = 2048,
    ) -> None:
        values = (page_size, spare_size, pages_per_block, block_count)
        if any(isinstance(value, bool) or not isinstance(value, int) or value <= 0 for value in values):
            raise ValueError("NAND 几何参数必须是正整数")
        if page_size * 8 > 16384 or spare_size < 4:
            raise ValueError("几何参数超出软件 ECC 模型范围")
        self.page_size = page_size
        self.spare_size = spare_size
        self.pages_per_block = pages_per_block
        self.block_count = block_count
        self._pages: dict[int, bytearray] = {}
        self._erased: set[int] = set()
        self.bad_blocks: set[int] = set()
        self._operations = 0
        self._cut_after: int | None = None
        self._power_lost = False
        self._fail_next: str | None = None

    @property
    def power_lost(self) -> bool:
        return self._power_lost

    @property
    def erased_blocks(self) -> frozenset[int]:
        return frozenset(self._erased)

    def mark_bad_block(self, block: int) -> None:
        self._validate_block(block)
        self.bad_blocks.add(block)

    def inject_bit_flip(self, block: int, page: int, bit: int) -> None:
        self._validate_page(block, page)
        if isinstance(bit, bool) or not isinstance(bit, int) or not 0 <= bit < self.page_size * 8:
            raise ValueError("位号超出页数据范围")
        raw = self._page(block, page)
        raw[bit // 8] ^= 1 << (bit % 8)

    def inject_io_error(self, operation: str = "write") -> None:
        if operation not in {"read", "write", "erase"}:
            raise ValueError("未知故障操作")
        self._fail_next = operation

    def arm_power_loss(self, after_operations: int = 1) -> None:
        if isinstance(after_operations, int) is False or isinstance(after_operations, bool) or after_operations <= 0:
            raise ValueError("掉电操作数必须是正整数")
        self._cut_after = after_operations
        self._operations = 0

    def power_on(self) -> None:
        self._cut_after = None
        self._power_lost = False
        self._fail_next = None
        self._operations = 0

    def read_page(self, block: int, page: int, *, strict_ecc: bool = False) -> ReadResult:
        self._validate_page(block, page)
        self._before_operation("read")
        raw = self._page(block, page)
        data, ecc = bytes(raw[: self.page_size]), bytes(raw[self.page_size : self.page_size + 4])
        if data == b"\xFF" * self.page_size and ecc == b"\xFF" * 4:
            return ReadResult(data, 0, hashlib.sha256(data).hexdigest())
        decoded, corrected = decode_ecc(data, ecc, correct=not strict_ecc)
        digest = hashlib.sha256(decoded).hexdigest()
        return ReadResult(decoded, corrected, digest)

    def read_raw_page(self, block: int, page: int) -> tuple[bytes, bytes]:
        self._validate_page(block, page)
        self._before_operation("read")
        raw = self._page(block, page)
        return bytes(raw[: self.page_size]), bytes(raw[self.page_size :])

    def program_page(self, block: int, page: int, data: bytes, spare: bytes = b"") -> None:
        self._validate_page(block, page)
        if not isinstance(data, bytes) or len(data) != self.page_size:
            raise NandError("页数据长度错误")
        if not isinstance(spare, bytes) or len(spare) > self.spare_size - 4:
            raise NandError("备用区长度错误")
        if block not in self._erased:
            raise NandError("块尚未擦除")
        self._before_operation("write")
        raw = self._page(block, page)
        main = bytes(left & right for left, right in zip(raw[: self.page_size], data))
        payload = encode_ecc(main)
        raw[: self.page_size] = main
        # ECC 由软件模型按当前页内容重算，不参与 NAND 主区的 1→0 编程。
        raw[self.page_size : self.page_size + 4] = payload
        if spare:
            start = self.page_size + 4
            raw[start : start + len(spare)] = bytes(left & right for left, right in zip(raw[start : start + len(spare)], spare))
        self._after_operation()

    def erase_block(self, block: int) -> None:
        self._validate_block(block)
        self._before_operation("erase")
        for page in range(self.pages_per_block):
            self._pages[block * self.pages_per_block + page] = bytearray(b"\xFF" * (self.page_size + self.spare_size))
        self._erased.add(block)
        self._after_operation()

    def snapshot(self) -> bytes:
        if self._power_lost:
            raise NandPowerLoss("设备处于掉电状态")
        return b"".join(bytes(self._page(block, page)) for block in range(self.block_count) for page in range(self.pages_per_block))

    def _validate_block(self, block: int) -> None:
        if isinstance(block, bool) or not isinstance(block, int) or not 0 <= block < self.block_count:
            raise NandError("块号超出范围")
        if block in self.bad_blocks:
            raise NandError("访问坏块")

    def _validate_page(self, block: int, page: int) -> None:
        self._validate_block(block)
        if isinstance(page, bool) or not isinstance(page, int) or not 0 <= page < self.pages_per_block:
            raise NandError("页号超出范围")

    def _page(self, block: int, page: int) -> bytearray:
        index = block * self.pages_per_block + page
        page_data = self._pages.get(index)
        if page_data is None:
            page_data = bytearray(b"\xFF" * (self.page_size + self.spare_size))
            self._pages[index] = page_data
        return page_data

    def _before_operation(self, operation: str) -> None:
        if self._power_lost:
            raise NandPowerLoss("设备处于掉电状态")
        if self._fail_next == operation:
            self._fail_next = None
            raise NandError(f"注入 {operation} I/O 错误")

    def _after_operation(self) -> None:
        self._operations += 1
        if self._cut_after == self._operations:
            self._power_lost = True
            self._cut_after = None
            raise NandPowerLoss("模拟掉电中断持久化操作")


__all__ = ["ECCError", "NandError", "NandModel", "NandPowerLoss", "ReadResult"]
