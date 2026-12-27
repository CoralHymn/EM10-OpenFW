"""确定性三核启动、mailbox、心跳和同步屏障模型。

该模块只描述 OpenFW 的软件契约。次级核释放寄存器、缓存维护和真实
核间中断时序尚未取得受控硬件证据，因此这里不访问或臆造硅片寄存器。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Iterable

from .cpu import CPU
from .interrupt import InterruptController
from .mailbox import Mailbox, MailboxMessage, MailboxStatus
from .memory import Memory
from .reset import ResetCause


class CoreState(str, Enum):
    RESET = "reset"
    RUNNING = "running"
    HALTED = "halted"
    FAULTED = "faulted"


class MulticoreError(RuntimeError):
    """三核模型无法继续执行。"""


class MulticoreDeadlockError(MulticoreError):
    """屏障或心跳检测到确定性死锁。"""


@dataclass(frozen=True)
class CoreConfig:
    core_id: int
    entry: int
    stack_top: int
    reset_cause: ResetCause | str | int = ResetCause.COLD

    def __post_init__(self) -> None:
        if not isinstance(self.core_id, int) or isinstance(self.core_id, bool) or not 0 <= self.core_id <= 2:
            raise ValueError("core_id 必须是 0、1 或 2")
        if not isinstance(self.entry, int) or isinstance(self.entry, bool) or not 0 <= self.entry <= 0xFFFFFFFF:
            raise ValueError("核入口必须是 32 位地址")
        if (
            not isinstance(self.stack_top, int)
            or isinstance(self.stack_top, bool)
            or not 0 <= self.stack_top <= 0xFFFFFFFF
            or self.stack_top & 7
        ):
            raise ValueError("核栈顶必须是 8 字节对齐的 32 位地址")
        object.__setattr__(self, "reset_cause", ResetCause.from_value(self.reset_cause))


@dataclass
class MulticoreCore:
    config: CoreConfig
    cpu: CPU
    interrupts: InterruptController
    state: CoreState = CoreState.RESET
    heartbeat_cycle: int = 0
    halt_result: int | None = None
    fault: str | None = None

    @property
    def core_id(self) -> int:
        return self.config.core_id


class CoreBarrier:
    """可重复使用的确定性屏障，参与核到达后同时释放。"""

    def __init__(self, participants: Iterable[int]) -> None:
        self.participants = frozenset(participants)
        if (
            not self.participants
            or not self.participants <= {0, 1, 2}
            or any(not isinstance(core_id, int) or isinstance(core_id, bool) for core_id in self.participants)
        ):
            raise ValueError("屏障参与者必须是 0、1、2 的非空子集")
        self.generation = 0
        self._arrived: set[int] = set()
        self._first_arrival: int | None = None
        self._releases: list[dict[str, object]] = []

    def arrive(self, core_id: int, cycle: int) -> bool:
        self._validate_arrival(core_id, cycle)
        if core_id in self._arrived:
            return False
        if self._first_arrival is None:
            self._first_arrival = cycle
        self._arrived.add(core_id)
        if self._arrived != self.participants:
            return False
        self._releases.append(
            {
                "generation": self.generation,
                "cycle": cycle,
                "participants": sorted(self.participants),
            }
        )
        self.generation += 1
        self._arrived.clear()
        self._first_arrival = None
        return True

    def check_timeout(self, cycle: int, timeout: int) -> None:
        if not isinstance(cycle, int) or isinstance(cycle, bool) or cycle < 0:
            raise ValueError("cycle 必须是非负整数")
        if not isinstance(timeout, int) or isinstance(timeout, bool) or timeout < 0:
            raise ValueError("屏障超时必须是非负整数")
        if self._first_arrival is None or cycle - self._first_arrival <= timeout:
            return
        missing = sorted(self.participants - self._arrived)
        raise MulticoreDeadlockError(
            f"屏障超时：缺核 {missing}，已等待 {cycle - self._first_arrival} 周期"
        )

    def result(self) -> dict[str, object]:
        return {
            "participants": sorted(self.participants),
            "generation": self.generation,
            "arrived": sorted(self._arrived),
            "releases": [dict(item) for item in self._releases],
        }

    def _validate_arrival(self, core_id: int, cycle: int) -> None:
        if core_id not in self.participants:
            raise ValueError(f"核 {core_id} 不是屏障参与者")
        if not isinstance(cycle, int) or isinstance(cycle, bool) or cycle < 0:
            raise ValueError("cycle 必须是非负整数")


class MulticoreSystem:
    """共享内存上的三核确定性调度器。"""

    def __init__(self, memory: Memory, configs: Iterable[CoreConfig]) -> None:
        config_tuple = tuple(configs)
        identifiers = [config.core_id for config in config_tuple]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("核配置 id 重复")
        if not identifiers:
            raise ValueError("至少需要一个核配置")
        self.memory = memory
        self.cycle = 0
        self.cores: dict[int, MulticoreCore] = {}
        self.mailboxes: dict[int, Mailbox] = {}
        self._lock_owner: int | None = None
        self._lock_contentions = 0
        self._heartbeat_faults: list[dict[str, object]] = []
        for config in config_tuple:
            interrupts = InterruptController()
            cpu = CPU(
                memory,
                config.entry,
                interrupts,
                core_id=config.core_id,
                initial_d0=int(config.reset_cause),
            )
            cpu.sp = config.stack_top
            self.cores[config.core_id] = MulticoreCore(config, cpu, interrupts)
            self.mailboxes[config.core_id] = Mailbox(
                clock=lambda: self.cycle,
                idle_hook=lambda cycles: self.tick(cycles),
            )

    def release(self, core_id: int) -> None:
        core = self._core(core_id)
        if core.state is not CoreState.RESET:
            raise MulticoreError(f"核 {core_id} 当前状态为 {core.state.value}，不能释放")
        core.state = CoreState.RUNNING
        core.heartbeat_cycle = self.cycle
        core.fault = None

    def release_all(self) -> None:
        for core_id in sorted(self.cores):
            if self.cores[core_id].state is CoreState.RESET:
                self.release(core_id)

    def reset(self, core_id: int, cause: ResetCause | str | int = ResetCause.COLD) -> None:
        core = self._core(core_id)
        config = CoreConfig(core_id, core.config.entry, core.config.stack_top, cause)
        core.config = config
        core.interrupts = InterruptController()
        core.cpu = CPU(
            self.memory,
            config.entry,
            core.interrupts,
            core_id=core_id,
            initial_d0=int(config.reset_cause),
        )
        core.cpu.sp = config.stack_top
        core.state = CoreState.RESET
        core.heartbeat_cycle = self.cycle
        core.halt_result = None
        core.fault = None

    def halt(self, core_id: int, result: int = 0) -> None:
        core = self._core(core_id)
        if core.state is CoreState.FAULTED:
            raise MulticoreError(f"核 {core_id} 已进入 fault 状态")
        if not isinstance(result, int) or isinstance(result, bool) or not 0 <= result <= 0xFFFFFFFF:
            raise ValueError("停机结果必须是 32 位整数")
        core.state = CoreState.HALTED
        core.halt_result = result

    def heartbeat(self, core_id: int) -> None:
        core = self._core(core_id)
        if core.state is not CoreState.RUNNING:
            raise MulticoreError(f"核 {core_id} 未运行，不能更新心跳")
        core.heartbeat_cycle = self.cycle

    def tick(self, cycles: int = 1) -> None:
        if not isinstance(cycles, int) or isinstance(cycles, bool) or cycles < 0:
            raise ValueError("周期必须是非负整数")
        self.cycle += cycles

    def check_heartbeats(self, timeout: int) -> None:
        if not isinstance(timeout, int) or isinstance(timeout, bool) or timeout < 0:
            raise ValueError("心跳超时必须是非负整数")
        for core_id, core in sorted(self.cores.items()):
            if core.state is not CoreState.RUNNING:
                continue
            elapsed = self.cycle - core.heartbeat_cycle
            if elapsed <= timeout:
                continue
            core.state = CoreState.FAULTED
            core.fault = f"heartbeat-timeout:{elapsed}"
            self._heartbeat_faults.append(
                {"core": core_id, "cycle": self.cycle, "elapsed": elapsed, "timeout": timeout}
            )

    def step(self, order: Iterable[int] | None = None) -> int:
        schedule = tuple(sorted(self.cores) if order is None else order)
        if len(schedule) != len(set(schedule)):
            raise ValueError("步进顺序包含重复核")
        stepped = 0
        for core_id in schedule:
            core = self._core(core_id)
            if core.state is not CoreState.RUNNING:
                continue
            core.cpu.step()
            stepped += 1
        self.tick(1)
        return stepped

    def run(self, max_cycles: int, order: Iterable[int] | None = None) -> None:
        if not isinstance(max_cycles, int) or isinstance(max_cycles, bool) or max_cycles < 0:
            raise ValueError("max_cycles 必须是非负整数")
        for _ in range(max_cycles):
            if not any(core.state is CoreState.RUNNING for core in self.cores.values()):
                return
            self.step(order)

    def send(self, source: int, target: int, value: int, *, timeout: int = 0) -> MailboxStatus:
        self._core(source)
        self._core(target)
        return self.mailboxes[target].send(value, source=source, timeout=timeout)

    def try_send(self, source: int, target: int, value: int) -> MailboxStatus:
        self._core(source)
        self._core(target)
        return self.mailboxes[target].try_send(value, source=source)

    def receive(self, target: int, *, timeout: int = 0) -> tuple[MailboxStatus, MailboxMessage | None]:
        self._core(target)
        return self.mailboxes[target].receive(timeout=timeout)

    def try_receive(self, target: int) -> tuple[MailboxStatus, MailboxMessage | None]:
        self._core(target)
        return self.mailboxes[target].try_receive()

    def shared_increment(self, core_id: int, address: int) -> int:
        """在确定性锁下更新共享 32 位计数，返回新值。"""

        self._core(core_id)
        if self._lock_owner is not None and self._lock_owner != core_id:
            self._lock_contentions += 1
            raise MulticoreError(f"共享锁由核 {self._lock_owner} 持有")
        self._lock_owner = core_id
        try:
            value = (self.memory.read(address, 4) + 1) & 0xFFFFFFFF
            self.memory.write(address, 4, value)
            return value
        finally:
            self._lock_owner = None

    def result(self) -> dict[str, object]:
        return {
            "cycle": self.cycle,
            "cores": [
                {
                    "core": core_id,
                    "state": core.state.value,
                    "pc": f"0x{core.cpu.pc:08X}",
                    "sp": f"0x{core.cpu.sp:08X}",
                    "instructions": core.cpu.instructions,
                    "heartbeat_cycle": core.heartbeat_cycle,
                    "halt_result": core.halt_result,
                    "fault": core.fault,
                }
                for core_id, core in sorted(self.cores.items())
            ],
            "mailboxes": {
                str(core_id): mailbox.result() for core_id, mailbox in sorted(self.mailboxes.items())
            },
            "heartbeat_faults": [dict(item) for item in self._heartbeat_faults],
            "shared_lock_contentions": self._lock_contentions,
        }

    def _core(self, core_id: int) -> MulticoreCore:
        try:
            return self.cores[core_id]
        except KeyError as error:
            raise MulticoreError(f"未配置核 {core_id}") from error
