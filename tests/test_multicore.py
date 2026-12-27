"""三核独立启动、心跳、屏障、mailbox 和共享内存测试。"""

from __future__ import annotations

import unittest

from emulator.em10.mailbox import MAILBOX_OK
from emulator.em10.memory import Memory
from emulator.em10.multicore import (
    CoreBarrier,
    CoreConfig,
    CoreState,
    MulticoreDeadlockError,
    MulticoreSystem,
)
from emulator.em10.reset import ResetCause


class MulticoreTests(unittest.TestCase):
    def make_system(self) -> MulticoreSystem:
        memory = Memory()
        code = bytes.fromhex("40 CB")
        memory.map_region(0x1000, code, writable=False, name="code")
        memory.map_region(0x2000, bytes(0x3000), name="stacks")
        memory.map_region(0x6000, bytes(0x1000), name="shared")
        configs = [
            CoreConfig(0, 0x1000, 0x2800, ResetCause.COLD),
            CoreConfig(1, 0x1000, 0x3800, ResetCause.WARM),
            CoreConfig(2, 0x1000, 0x4800, ResetCause.WATCHDOG),
        ]
        return MulticoreSystem(memory, configs)

    def test_three_core_startup(self) -> None:
        system = self.make_system()
        self.assertTrue(all(core.state is CoreState.RESET for core in system.cores.values()))
        system.cores[0].cpu.d[0] = 10
        system.cores[1].cpu.d[0] = 20
        system.cores[2].cpu.d[0] = 30
        system.release_all()
        self.assertEqual(system.step([2, 0, 1]), 3)
        self.assertEqual([system.cores[index].cpu.d[0] for index in range(3)], [11, 21, 31])
        self.assertEqual([system.cores[index].cpu.sp for index in range(3)], [0x2800, 0x3800, 0x4800])
        self.assertEqual([system.cores[index].cpu.instructions for index in range(3)], [1, 1, 1])
        system.halt(0, 0)
        system.halt(1, 7)
        system.halt(2, 0)
        result = system.result()
        self.assertEqual([core["state"] for core in result["cores"]], ["halted"] * 3)
        self.assertEqual([core["halt_result"] for core in result["cores"]], [0, 7, 0])
        self.assertEqual(system.step(), 0)

    def test_heartbeat_timeout(self) -> None:
        system = self.make_system()
        system.release_all()
        system.heartbeat(0)
        system.heartbeat(1)
        system.tick(5)
        system.heartbeat(2)
        system.check_heartbeats(4)
        self.assertEqual(system.cores[0].state, CoreState.FAULTED)
        self.assertEqual(system.cores[1].state, CoreState.FAULTED)
        self.assertEqual(system.cores[2].state, CoreState.RUNNING)
        self.assertEqual(len(system.result()["heartbeat_faults"]), 2)
        self.assertIn("heartbeat-timeout", system.cores[0].fault)

    def test_barrier_and_deadlock(self) -> None:
        barrier = CoreBarrier([0, 1, 2])
        self.assertFalse(barrier.arrive(0, 0))
        self.assertFalse(barrier.arrive(1, 1))
        barrier.check_timeout(3, 5)
        self.assertTrue(barrier.arrive(2, 2))
        self.assertEqual(barrier.generation, 1)
        self.assertFalse(barrier.arrive(0, 3))
        self.assertFalse(barrier.arrive(1, 4))
        self.assertTrue(barrier.arrive(2, 5))
        self.assertEqual(barrier.generation, 2)
        self.assertEqual(len(barrier.result()["releases"]), 2)

        blocked = CoreBarrier([0, 1])
        self.assertFalse(blocked.arrive(0, 0))
        with self.assertRaisesRegex(MulticoreDeadlockError, "缺核 \\[1\\]"):
            blocked.check_timeout(6, 5)

    def test_shared_memory_stress_and_mailbox(self) -> None:
        system = self.make_system()
        address = 0x6000
        system.memory.write(address, 4, 0)
        for cycle in range(100):
            system.shared_increment(cycle % 3, address)
        self.assertEqual(system.memory.read(address, 4), 100)

        self.assertEqual(system.send(0, 1, 0x11111111), MAILBOX_OK)
        self.assertEqual(system.send(2, 1, 0x22222222), MAILBOX_OK)
        status, first = system.receive(1)
        self.assertEqual(status, MAILBOX_OK)
        self.assertIsNotNone(first)
        self.assertEqual((first.value, first.source), (0x11111111, 0))
        status, second = system.receive(1)
        self.assertEqual(status, MAILBOX_OK)
        self.assertIsNotNone(second)
        self.assertEqual((second.value, second.source), (0x22222222, 2))
        self.assertEqual(system.result()["mailboxes"]["1"]["depth"], 0)

    def test_reset_restores_core_contract(self) -> None:
        system = self.make_system()
        system.release(1)
        system.cores[1].cpu.d[0] = 0x12345678
        system.halt(1, 9)
        system.reset(1, ResetCause.COLD)
        core = system.cores[1]
        self.assertEqual(core.state, CoreState.RESET)
        self.assertEqual(core.cpu.d[0], int(ResetCause.COLD))
        self.assertEqual(core.cpu.sp, 0x3800)
        self.assertIsNone(core.halt_result)


if __name__ == "__main__":
    unittest.main()
