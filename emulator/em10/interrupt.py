"""MN103S 中断控制器与 Timer1 开发模型。"""

from __future__ import annotations

from collections.abc import Callable

from .errors import DeviceFault
from .memory import MmioDevice

IVAR_BASE = 0x8000
IVAR_COUNT = 7
IVAR_VECTOR_BASE = 0x801C
CORE_ID = 0x8050
GICR_BASE = 0x8900
GICR_COUNT = 64
IAGR = 0x8A00
CPU0_BLOCK = 0x99200000
NIRQ = 122

TIMER_BASE = 0x98900000
TIMER_COUNTDOWN = TIMER_BASE + 0x50
TIMER_IEN = TIMER_BASE + 0x78
TIMER_IST = TIMER_BASE + 0x7C
TIMER_RUN = 0x80
TIMER_RESET = 0x40


class InterruptController(MmioDevice):
    """IVAR、GxICR、IAGR 和 CPU0 中断路由。"""

    def __init__(self) -> None:
        self.ivar = [0] * IVAR_COUNT
        self.vector_base = 0
        self.gicr = [0] * GICR_COUNT
        self.routes = [0] * NIRQ
        self.lines = [False] * NIRQ
        self.mailbox = 0
        self.taken: list[dict[str, int]] = []

    @staticmethod
    def mmio_regions() -> tuple[tuple[int, int], ...]:
        return (
            (IVAR_BASE, IVAR_COUNT * 4),
            (IVAR_VECTOR_BASE, 4),
            (CORE_ID, 4),
            (GICR_BASE, GICR_COUNT * 4),
            (IAGR, 4),
            (CPU0_BLOCK, 0x1000),
        )

    def read(self, address: int, size: int) -> int:
        if size not in (2, 4):
            raise DeviceFault("中断寄存器只支持 16 位或 32 位访问")
        if IVAR_BASE <= address < IVAR_BASE + IVAR_COUNT * 4:
            offset = address - IVAR_BASE
            if offset & 3:
                raise DeviceFault("IVAR 访问未按 4 字节对齐")
            return self.ivar[offset // 4] & 0xFFFF
        if address == IVAR_VECTOR_BASE:
            return self.vector_base
        if address == CORE_ID:
            return 0
        if GICR_BASE <= address < GICR_BASE + GICR_COUNT * 4:
            offset = address - GICR_BASE
            if offset & 3:
                raise DeviceFault("GxICR 访问未按 4 字节对齐")
            return self.gicr[offset // 4] & 0xFFFF
        if address == IAGR:
            pending = self.best_pending()
            return 0 if pending is None else pending[1] * 4
        if CPU0_BLOCK <= address < CPU0_BLOCK + 0x1000:
            return self._read_cpu_block(address - CPU0_BLOCK)
        raise DeviceFault(f"地址 0x{address:08X} 不属于中断控制器")

    def write(self, address: int, size: int, value: int) -> None:
        if size not in (2, 4):
            raise DeviceFault("中断寄存器只支持 16 位或 32 位访问")
        value &= 0xFFFFFFFF
        if IVAR_BASE <= address < IVAR_BASE + IVAR_COUNT * 4:
            offset = address - IVAR_BASE
            if offset & 3:
                raise DeviceFault("IVAR 访问未按 4 字节对齐")
            self.ivar[offset // 4] = value & 0xFFFF
            return
        if address == IVAR_VECTOR_BASE:
            self.vector_base = value & 0xFFFF0000
            return
        if address == CORE_ID:
            raise DeviceFault("core ID 是只读寄存器")
        if GICR_BASE <= address < GICR_BASE + GICR_COUNT * 4:
            offset = address - GICR_BASE
            if offset & 3:
                raise DeviceFault("GxICR 访问未按 4 字节对齐")
            self._write_gicr(offset // 4, value & 0xFFFF)
            return
        if address == IAGR:
            raise DeviceFault("IAGR 是只读寄存器")
        if CPU0_BLOCK <= address < CPU0_BLOCK + 0x1000:
            self._write_cpu_block(address - CPU0_BLOCK, value)
            return
        raise DeviceFault(f"地址 0x{address:08X} 不属于中断控制器")

    def set_irq(self, irq: int, asserted: bool) -> None:
        if not 0 <= irq < NIRQ:
            raise DeviceFault(f"IRQ 编号越界 {irq}")
        if self.lines[irq] == asserted:
            return
        self.lines[irq] = asserted
        if not asserted:
            return
        route = self.routes[irq]
        if route and route & (route - 1) == 0 and route < 1 << 7:
            level = route.bit_length() - 1
            self.gicr[16 + level] |= 0x10

    def best_pending(self) -> tuple[int, int] | None:
        best_level = 7
        best_group = 0
        for group, value in enumerate(self.gicr):
            level = (value >> 12) & 7
            if ((value >> 4) & (value >> 8) & 0x0F) and level < best_level:
                best_level = level
                best_group = group
        if best_level == 7:
            return None
        return best_level, best_group

    def vector(self, level: int) -> int:
        if not 0 <= level < IVAR_COUNT:
            raise DeviceFault(f"中断级别越界 {level}")
        return (self.vector_base | self.ivar[level]) & 0xFFFFFFFF

    def record_take(self, level: int, group: int, vector: int, instructions: int) -> None:
        self.taken.append(
            {
                "instructions": instructions,
                "level": level,
                "group": group,
                "vector": vector,
            }
        )

    def result(self) -> dict[str, object]:
        pending = self.best_pending()
        return {
            "pending": None if pending is None else {"level": pending[0], "group": pending[1]},
            "taken": len(self.taken),
            "last": None if not self.taken else dict(self.taken[-1]),
            "routes": [
                {"irq": irq, "level": route.bit_length() - 1}
                for irq, route in enumerate(self.routes)
                if route
            ],
            "mailbox": self.mailbox,
        }

    def _write_gicr(self, group: int, value: int) -> None:
        if not 0 <= group < GICR_COUNT:
            raise DeviceFault(f"GxICR 编号越界 {group}")
        old = self.gicr[group]
        level = (value >> 12) & 7
        enable = (value >> 8) & 0x0F
        requested = (value >> 4) & 0x0F
        mask = value & 0x0F
        pending = ((old >> 4) & 0x0F & ~mask) | (requested & mask)
        self.gicr[group] = (level << 12) | (enable << 8) | (pending << 4)

    def _read_cpu_block(self, offset: int) -> int:
        if offset < NIRQ * 4:
            if offset & 3:
                raise DeviceFault("中断路由访问未按 4 字节对齐")
            return self.routes[offset // 4]
        if 0x200 <= offset < 0x200 + 7 * 4:
            if offset & 3:
                raise DeviceFault("pending 访问未按 4 字节对齐")
            level = (offset - 0x200) // 4
            for irq, route in enumerate(self.routes):
                if route == 1 << level and self.lines[irq]:
                    return (irq + 1) * 4
            return 0
        if offset == 0x308:
            return self.mailbox
        raise DeviceFault(f"不支持的 CPU0 中断寄存器 0x{offset:03X}")

    def _write_cpu_block(self, offset: int, value: int) -> None:
        if offset < NIRQ * 4:
            if offset & 3:
                raise DeviceFault("中断路由访问未按 4 字节对齐")
            irq = offset // 4
            old = self.routes[irq]
            self.routes[irq] = value
            if old and old != value and self.lines[irq] and old < 1 << 7 and old & (old - 1) == 0:
                self.gicr[16 + old.bit_length() - 1] &= ~0x10
            if value and self.lines[irq] and value < 1 << 7 and value & (value - 1) == 0:
                self.gicr[16 + value.bit_length() - 1] |= 0x10
            return
        if offset == 0x308:
            self.mailbox |= value
            return
        if offset == 0x30C:
            self.mailbox &= ~value
            return
        if offset == 0x310:
            self.mailbox |= value
            return
        raise DeviceFault(f"不支持的 CPU0 中断寄存器 0x{offset:03X}")


class TimerDevice(MmioDevice):
    """Timer1 十通道倒计时模型，保留 channel 0 轮询兼容行为。"""

    def __init__(
        self,
        countdown: int = 0xFFFFFFFF,
        irq_callback: Callable[[int, bool], None] | None = None,
    ) -> None:
        if not 0 <= countdown <= 0xFFFFFFFF:
            raise ValueError("倒计时超出 32 位范围")
        self.countdowns = [countdown] + [0] * 9
        self.compare = [0] * 10
        self.control = [0] * 10
        self.ien = 0
        self.ist = 0
        self._irq_callback = irq_callback
        self._irq_state = [False] * 9

    @property
    def countdown(self) -> int:
        return self.countdowns[0]

    @countdown.setter
    def countdown(self, value: int) -> None:
        self.countdowns[0] = value & 0xFFFFFFFF

    def read(self, address: int, size: int) -> int:
        if size != 4:
            raise DeviceFault("Timer1 只支持 32 位访问")
        offset = address - TIMER_BASE
        if 0 <= offset < 0x28:
            if offset & 3:
                raise DeviceFault("Timer1 control 访问未对齐")
            return self.control[offset // 4]
        if 0x28 <= offset < 0x50:
            if offset & 3:
                raise DeviceFault("Timer1 compare 访问未对齐")
            return self.compare[(offset - 0x28) // 4]
        if 0x50 <= offset < 0x78:
            if offset & 3:
                raise DeviceFault("Timer1 countdown 访问未对齐")
            return self.countdowns[(offset - 0x50) // 4]
        if offset == 0x78:
            return self.ien
        if offset == 0x7C:
            return self.ist
        raise DeviceFault(f"不支持的 Timer1 寄存器 0x{offset:03X}")

    def write(self, address: int, size: int, value: int) -> None:
        if size != 4:
            raise DeviceFault("Timer1 只支持 32 位访问")
        value &= 0xFFFFFFFF
        offset = address - TIMER_BASE
        if 0 <= offset < 0x28:
            if offset & 3:
                raise DeviceFault("Timer1 control 访问未对齐")
            channel = offset // 4
            self.control[channel] = value
            if value & TIMER_RESET:
                self.countdowns[channel] = self.compare[channel]
            self._update_irq()
            return
        if 0x28 <= offset < 0x50:
            if offset & 3:
                raise DeviceFault("Timer1 compare 访问未对齐")
            self.compare[(offset - 0x28) // 4] = value
            return
        if 0x50 <= offset < 0x78:
            if offset & 3:
                raise DeviceFault("Timer1 countdown 访问未对齐")
            self.countdowns[(offset - 0x50) // 4] = value
            return
        if offset == 0x78:
            self.ien = value
            self._update_irq()
            return
        if offset == 0x7C:
            self.ist &= ~value
            self._update_irq()
            return
        raise DeviceFault(f"不支持的 Timer1 寄存器 0x{offset:03X}")

    def advance(self, cycles: int) -> None:
        if cycles < 0:
            raise ValueError("cycles 不能为负数")
        if self.control[0] & TIMER_RUN:
            period = self.compare[0] + 1
            if period > 0:
                remaining = self.countdowns[0] - cycles
                if remaining >= 0:
                    self.countdowns[0] = remaining
                else:
                    elapsed = cycles - self.countdowns[0] - 1
                    self.countdowns[0] = period - (elapsed % period)
        else:
            self.countdowns[0] = max(0, self.countdowns[0] - cycles)
        for channel in range(1, 10):
            if not self.control[channel] & TIMER_RUN:
                continue
            period = self.compare[channel] + 1
            if period <= 0:
                continue
            remaining = self.countdowns[channel] - cycles
            if remaining >= 0:
                self.countdowns[channel] = remaining
                continue
            elapsed = cycles - self.countdowns[channel] - 1
            wraps = elapsed // period + 1
            self.countdowns[channel] = period - (elapsed % period)
            if wraps and self.ien & (1 << (channel - 1)):
                self.ist |= 1 << (channel - 1)
        self._update_irq()

    def _update_irq(self) -> None:
        if self._irq_callback is None:
            return
        for channel in range(1, 10):
            bit = 1 << (channel - 1)
            asserted = bool(self.ist & self.ien & bit)
            if asserted == self._irq_state[channel - 1]:
                continue
            self._irq_state[channel - 1] = asserted
            self._irq_callback(57 + channel, asserted)
