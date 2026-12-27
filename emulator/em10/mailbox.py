"""确定性核间 mailbox 模型。

主机侧调用按显式顺序串行化，时钟与空闲 hook 可注入，因此多核竞争
结果可复现。该模型不声明任何未证实的 MN103S 核间寄存器。
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from enum import IntEnum


class MailboxStatus(IntEnum):
    OK = 0
    FULL = 1
    EMPTY = 2
    TIMEOUT = 3
    INVALID = 4
    CLOSED = 5


MAILBOX_OK = MailboxStatus.OK
MAILBOX_FULL = MailboxStatus.FULL
MAILBOX_EMPTY = MailboxStatus.EMPTY
MAILBOX_TIMEOUT = MailboxStatus.TIMEOUT
MAILBOX_INVALID = MailboxStatus.INVALID
MAILBOX_CLOSED = MailboxStatus.CLOSED


@dataclass(frozen=True)
class MailboxMessage:
    value: int
    source: int
    sequence: int


class Mailbox:
    """固定容量 FIFO，发送和接收均支持零等待与周期超时。"""

    def __init__(
        self,
        capacity: int = 4,
        *,
        clock: Callable[[], int] | None = None,
        idle_hook: Callable[[int], None] | None = None,
    ) -> None:
        if not isinstance(capacity, int) or isinstance(capacity, bool) or not 1 <= capacity <= 256:
            raise ValueError("mailbox 容量必须在 1..256 之间")
        if clock is not None and not callable(clock):
            raise ValueError("mailbox clock 必须可调用")
        if idle_hook is not None and not callable(idle_hook):
            raise ValueError("mailbox idle_hook 必须可调用")
        self.capacity = capacity
        self._clock = clock
        self._idle_hook = idle_hook
        self._cycles = 0
        self._queue: deque[MailboxMessage] = deque()
        self._next_sequence = 0
        self._closed = False
        self._timeouts = 0
        self._full_rejections = 0
        self._empty_rejections = 0
        self._idle_cycles = 0

    @property
    def now(self) -> int:
        return self._clock() if self._clock is not None else self._cycles

    @property
    def full(self) -> bool:
        return len(self._queue) >= self.capacity

    @property
    def empty(self) -> bool:
        return not self._queue

    @property
    def closed(self) -> bool:
        return self._closed

    def tick(self, cycles: int = 1) -> None:
        if not isinstance(cycles, int) or isinstance(cycles, bool) or cycles < 0:
            raise ValueError("mailbox 周期必须是非负整数")
        if self._clock is None:
            self._cycles += cycles
        else:
            if cycles:
                raise ValueError("外部 clock 必须由 idle_hook 推进")

    def set_idle_hook(self, hook: Callable[[int], None] | None) -> None:
        if hook is not None and not callable(hook):
            raise ValueError("mailbox idle_hook 必须可调用")
        self._idle_hook = hook

    def close(self) -> None:
        self._closed = True

    def try_send(self, value: int, *, source: int = 0) -> MailboxStatus:
        if self._closed:
            return MAILBOX_CLOSED
        if not self._valid_message(value, source):
            return MAILBOX_INVALID
        if self.full:
            self._full_rejections += 1
            return MAILBOX_FULL
        self._queue.append(
            MailboxMessage(value=value & 0xFFFFFFFF, source=source, sequence=self._next_sequence)
        )
        self._next_sequence += 1
        return MAILBOX_OK

    def send(self, value: int, *, source: int = 0, timeout: int = 0) -> MailboxStatus:
        timeout = self._validate_timeout(timeout)
        if self._closed:
            return MAILBOX_CLOSED
        if not self._valid_message(value, source):
            return MAILBOX_INVALID
        if timeout == 0:
            return self.try_send(value, source=source)
        deadline = self.now + timeout
        while True:
            status = self.try_send(value, source=source)
            if status != MAILBOX_FULL:
                return status
            remaining = deadline - self.now
            if remaining <= 0:
                self._timeouts += 1
                return MAILBOX_TIMEOUT
            self._wait(min(remaining, 1))

    def try_receive(self) -> tuple[MailboxStatus, MailboxMessage | None]:
        if self._closed:
            return MAILBOX_CLOSED, None
        if self.empty:
            self._empty_rejections += 1
            return MAILBOX_EMPTY, None
        return MAILBOX_OK, self._queue.popleft()

    def receive(self, *, timeout: int = 0) -> tuple[MailboxStatus, MailboxMessage | None]:
        timeout = self._validate_timeout(timeout)
        if self._closed:
            return MAILBOX_CLOSED, None
        if timeout == 0:
            return self.try_receive()
        deadline = self.now + timeout
        while True:
            status, message = self.try_receive()
            if status != MAILBOX_EMPTY:
                return status, message
            remaining = deadline - self.now
            if remaining <= 0:
                self._timeouts += 1
                return MAILBOX_TIMEOUT, None
            self._wait(min(remaining, 1))

    def snapshot(self) -> tuple[MailboxMessage, ...]:
        return tuple(self._queue)

    def result(self) -> dict[str, object]:
        return {
            "capacity": self.capacity,
            "depth": len(self._queue),
            "cycles": self.now,
            "closed": self._closed,
            "timeouts": self._timeouts,
            "full_rejections": self._full_rejections,
            "empty_rejections": self._empty_rejections,
            "idle_cycles": self._idle_cycles,
            "messages": [
                {"value": message.value, "source": message.source, "sequence": message.sequence}
                for message in self._queue
            ],
        }

    def _wait(self, cycles: int) -> None:
        before = self.now
        self._idle_cycles += cycles
        if self._idle_hook is not None:
            self._idle_hook(cycles)
        if self._clock is None:
            self.tick(cycles)
        elif self._idle_hook is None:
            raise ValueError("外部 clock 需要 idle_hook 推进周期")
        elif self.now == before:
            raise ValueError("外部 clock 的 idle_hook 必须推进周期")

    @staticmethod
    def _validate_timeout(timeout: int) -> int:
        if not isinstance(timeout, int) or isinstance(timeout, bool) or timeout < 0:
            raise ValueError("mailbox 超时必须是非负整数")
        return timeout

    @staticmethod
    def _valid_message(value: int, source: int) -> bool:
        return (
            isinstance(value, int)
            and not isinstance(value, bool)
            and 0 <= value <= 0xFFFFFFFF
            and isinstance(source, int)
            and not isinstance(source, bool)
            and 0 <= source <= 0xFF
        )
