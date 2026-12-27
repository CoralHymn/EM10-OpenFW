"""确定性 SD 卡模型，不声明真实时序、寄存器或电气行为。"""

from __future__ import annotations

from typing import Iterable

from protocol.block_device import InMemoryBlockDevice, NotReadyError, ReadOnlyError, SDInitError

from .hardware import SdSimulator

__all__ = ["SDCard", "SdSimulator"]


class SDCard(InMemoryBlockDevice):
    """带初始化、写保护和掉电状态的 SD 卡块设备。"""

    def __init__(
        self,
        *,
        block_size: int = 512,
        block_count: int = 81920,
        data: bytes | bytearray | None = None,
        readonly: bool = False,
        write_protect: bool = False,
        present: bool = True,
        bad_card: bool = False,
        bad_blocks: Iterable[int] = (),
        init_failures: int = 0,
    ) -> None:
        super().__init__(
            block_size,
            block_count,
            data=data,
            readonly=readonly,
            bad_blocks=bad_blocks,
        )
        self._base_readonly = readonly
        self.present = present
        self.bad_card = bad_card
        self.init_failures = init_failures
        self.initialized = False
        self.write_protect = write_protect

    def initialize(self) -> None:
        if not self.present or self.bad_card:
            raise SDInitError("SD 卡不存在或已损坏")
        if self.init_failures > 0:
            self.init_failures -= 1
            raise SDInitError("注入 SD 初始化失败")
        self.readonly = self._base_readonly or self.write_protect
        self.clear_power_loss()
        self.initialized = True

    def _require_initialized(self) -> None:
        if not self.initialized:
            raise NotReadyError("SD 卡尚未初始化")
        if not self.present:
            raise NotReadyError("SD 卡已移除")

    def read_blocks(self, lba: int, count: int = 1) -> bytes:
        self._require_initialized()
        return super().read_blocks(lba, count)

    def write_blocks(self, lba: int, data: bytes | bytearray | memoryview) -> None:
        self._require_initialized()
        super().write_blocks(lba, data)

    def erase_blocks(self, lba: int, count: int = 1) -> None:
        self._require_initialized()
        super().erase_blocks(lba, count)

    def flush(self) -> None:
        self._require_initialized()
        super().flush()

    def status(self) -> dict[str, object]:
        state = super().status()
        state.update(
            {
                "kind": "sd-model",
                "ready": self.initialized and self.present and not self._power_lost,
                "initialized": self.initialized,
                "present": self.present,
                "write_protect": self.write_protect,
                "bad_card": self.bad_card,
                "bad_blocks": sorted(self.bad_blocks),
                "power_lost": self._power_lost,
                "hardware_verified": False,
            }
        )
        return state

    @property
    def write_protect(self) -> bool:
        return self._write_protect

    @write_protect.setter
    def write_protect(self, value: bool) -> None:
        self._write_protect = bool(value)
        if self.initialized:
            self.readonly = self._base_readonly or self._write_protect
