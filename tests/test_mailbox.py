"""核间 mailbox FIFO、满队列、超时和关闭语义测试。"""

from __future__ import annotations

import unittest

from emulator.em10.mailbox import (
    MAILBOX_CLOSED,
    MAILBOX_EMPTY,
    MAILBOX_FULL,
    MAILBOX_INVALID,
    MAILBOX_OK,
    MAILBOX_TIMEOUT,
    Mailbox,
)


class MailboxTests(unittest.TestCase):
    def test_send_receive_full_timeout(self) -> None:
        mailbox = Mailbox(capacity=2)
        self.assertEqual(mailbox.try_send(0x11111111, source=1), MAILBOX_OK)
        self.assertEqual(mailbox.try_send(0x22222222, source=2), MAILBOX_OK)
        self.assertEqual(mailbox.try_send(0x33333333, source=0), MAILBOX_FULL)
        self.assertEqual(mailbox.result()["full_rejections"], 1)

        status, first = mailbox.receive()
        self.assertEqual(status, MAILBOX_OK)
        self.assertIsNotNone(first)
        self.assertEqual((first.value, first.source, first.sequence), (0x11111111, 1, 0))
        status, second = mailbox.try_receive()
        self.assertEqual(status, MAILBOX_OK)
        self.assertIsNotNone(second)
        self.assertEqual((second.value, second.source, second.sequence), (0x22222222, 2, 1))
        self.assertEqual(mailbox.try_receive(), (MAILBOX_EMPTY, None))

        self.assertEqual(mailbox.receive(timeout=3), (MAILBOX_TIMEOUT, None))
        self.assertEqual(mailbox.result()["timeouts"], 1)
        self.assertEqual(mailbox.result()["idle_cycles"], 3)

    def test_blocking_send_is_released_by_idle_hook(self) -> None:
        mailbox = Mailbox(capacity=1)
        self.assertEqual(mailbox.try_send(1), MAILBOX_OK)

        def idle(cycles: int) -> None:
            self.assertEqual(cycles, 1)
            status, message = mailbox.try_receive()
            self.assertEqual(status, MAILBOX_OK)
            self.assertIsNotNone(message)
            self.assertEqual(message.value, 1)

        mailbox.set_idle_hook(idle)
        self.assertEqual(mailbox.send(2, source=2, timeout=3), MAILBOX_OK)
        status, message = mailbox.try_receive()
        self.assertEqual(status, MAILBOX_OK)
        self.assertIsNotNone(message)
        self.assertEqual((message.value, message.source), (2, 2))

    def test_external_clock_requires_idle_hook(self) -> None:
        now = [0]
        mailbox = Mailbox(clock=lambda: now[0])
        with self.assertRaisesRegex(ValueError, "idle_hook"):
            mailbox.receive(timeout=1)

        def idle(cycles: int) -> None:
            now[0] += cycles
            if now[0] == 2:
                self.assertEqual(mailbox.try_send(0xCAFE), MAILBOX_OK)

        mailbox.set_idle_hook(idle)
        status, message = mailbox.receive(timeout=5)
        self.assertEqual(status, MAILBOX_OK)
        self.assertIsNotNone(message)
        self.assertEqual(message.value, 0xCAFE)
        self.assertEqual(now[0], 2)

        stalled = Mailbox(clock=lambda: now[0], idle_hook=lambda cycles: None)
        with self.assertRaisesRegex(ValueError, "必须推进周期"):
            stalled.receive(timeout=1)

    def test_close_and_invalid_messages(self) -> None:
        mailbox = Mailbox()
        self.assertEqual(mailbox.try_send(-1), MAILBOX_INVALID)
        self.assertEqual(mailbox.try_send(1, source=256), MAILBOX_INVALID)
        mailbox.close()
        self.assertEqual(mailbox.try_send(1), MAILBOX_CLOSED)
        self.assertEqual(mailbox.receive(), (MAILBOX_CLOSED, None))


if __name__ == "__main__":
    unittest.main()
