"""A/B 槽、双 journal、启动计数、回滚与读回验证。"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
import struct
import zlib

from .nand import ECCError, NandError, NandModel, NandPowerLoss

_JOURNAL_MAGIC = b"EMRJ1"
_JOURNAL_VERSION = 2
_SLOT_MAGIC = b"EMSL1"
_SLOT_A = "A"
_SLOT_B = "B"
_SLOTS = (_SLOT_A, _SLOT_B)


class RecoveryError(RuntimeError):
    """恢复状态机拒绝当前操作。"""


class JournalError(RecoveryError):
    """journal 损坏且没有可用的旧记录。"""


class CandidateTooLarge(RecoveryError):
    """候选镜像超出槽容量。"""


class ReadbackError(RecoveryError):
    """槽读回与候选镜像或元数据不一致。"""


@dataclass(frozen=True)
class SlotInfo:
    slot: str
    length: int
    digest: str
    image_id: str

    def to_dict(self) -> dict[str, object]:
        return {
            "slot": self.slot,
            "length": self.length,
            "sha256": self.digest,
            "image_id": self.image_id,
        }

    @classmethod
    def from_dict(cls, value: dict[str, object]) -> "SlotInfo":
        slot = value.get("slot")
        length = value.get("length")
        digest = value.get("sha256")
        image_id = value.get("image_id")
        if slot not in _SLOTS:
            raise RecoveryError("槽元数据标识无效")
        if isinstance(length, bool) or not isinstance(length, int) or length < 0:
            raise RecoveryError("槽元数据长度无效")
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise RecoveryError("槽元数据摘要无效")
        if not isinstance(image_id, str) or not image_id:
            raise RecoveryError("槽元数据镜像标识无效")
        return cls(slot, length, digest, image_id)


@dataclass(frozen=True)
class BootDecision:
    slot: str
    image_id: str
    attempts: int
    rolled_back: bool
    reason: str

    def to_dict(self) -> dict[str, object]:
        return {
            "slot": self.slot,
            "image_id": self.image_id,
            "attempts": self.attempts,
            "rolled_back": self.rolled_back,
            "reason": self.reason,
        }


class _Journal:
    def __init__(self, nand: NandModel, current_block: int = 0) -> None:
        if nand.page_size < 256:
            raise ValueError("journal 需要至少 256 字节页")
        self.nand = nand
        self.blocks = (0, 1)
        self.current_block = current_block
        self.sequence = 0
        self.state: dict[str, object] = {}

    def load(self, *, allow_empty: bool = False) -> dict[str, object] | None:
        candidates = []
        for block in self.blocks:
            try:
                record = self.nand.read_page(block, 0).data
            except (ECCError, NandError):
                continue
            parsed = self._decode(record)
            if parsed is not None:
                candidates.append((parsed["sequence"], block, parsed))
        if not candidates:
            if allow_empty:
                try:
                    blank = True
                    for block in self.blocks:
                        main, spare = self.nand.read_raw_page(block, 0)
                        if main != b"\xFF" * self.nand.page_size or spare != b"\xFF" * self.nand.spare_size:
                            blank = False
                            break
                except NandError:
                    blank = False
                if blank:
                    return None
            raise JournalError("没有可用的 journal 记录")
        self.sequence, self.current_block, self.state = max(candidates, key=lambda item: item[0])
        return self.state

    def append(self, state: dict[str, object]) -> None:
        target = self.blocks[1] if self.current_block == self.blocks[0] else self.blocks[0]
        sequence = self.sequence + 1
        if "slot_attempts" not in state:
            state = dict(state, slot_attempts=self.state.get("slot_attempts", {_SLOT_A: 0, _SLOT_B: 0}))
        payload = dict(state, version=_JOURNAL_VERSION, sequence=sequence)
        record = self._encode(payload)
        if len(record) > self.nand.page_size:
            raise JournalError("journal 记录超出页容量")
        record = record.ljust(self.nand.page_size, b"\xFF")
        self.nand.erase_block(target)
        self.nand.program_page(target, 0, record)
        # 掉电发生在写入完成后时，新记录已经持久化，重启后必须能看到它。
        self.current_block = target
        self.sequence = sequence
        self.state = payload

    @staticmethod
    def _encode(state: dict[str, object]) -> bytes:
        body = json.dumps(state, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        checksum = zlib.crc32(body) & 0xFFFFFFFF
        return _JOURNAL_MAGIC + struct.pack("<I", checksum) + body

    @staticmethod
    def _decode(record: bytes) -> dict[str, object] | None:
        if len(record) < 13 or not record.startswith(_JOURNAL_MAGIC):
            return None
        checksum = struct.unpack_from("<I", record, 5)[0]
        body = record[9:]
        try:
            value = json.loads(body.rstrip(b"\xFF").decode("utf-8"))
        except (UnicodeError, ValueError):
            return None
        if not isinstance(value, dict) or zlib.crc32(body.rstrip(b"\xFF")) & 0xFFFFFFFF != checksum:
            return None
        if value.get("version") != _JOURNAL_VERSION or isinstance(value.get("sequence"), bool) or not isinstance(value.get("sequence"), int) or value["sequence"] < 0:
            return None
        if not _Journal._valid_state(value):
            return None
        return value

    @staticmethod
    def _valid_state(value: dict[str, object]) -> bool:
        active = value.get("active")
        fallback = value.get("fallback")
        attempts = value.get("attempts")
        maximum = value.get("max_attempts")
        if active is not None and active not in _SLOTS:
            return False
        if fallback is not None and fallback not in _SLOTS:
            return False
        if isinstance(attempts, bool) or not isinstance(attempts, int) or attempts < 0:
            return False
        if isinstance(maximum, bool) or not isinstance(maximum, int) or maximum <= 0:
            return False
        slot_attempts = value.get("slot_attempts")
        if not isinstance(slot_attempts, dict) or set(slot_attempts) != set(_SLOTS):
            return False
        if any(isinstance(count, bool) or not isinstance(count, int) or count < 0 for count in slot_attempts.values()):
            return False
        if not isinstance(value.get("confirmed"), bool) or not isinstance(value.get("phase"), str):
            return False
        return value.get("image_id") is None or isinstance(value.get("image_id"), str)


class RecoveryEngine:
    """在纯软件 NAND 上执行可重复的候选安装与启动恢复。"""

    def __init__(self, nand: NandModel | None = None, *, max_boot_attempts: int = 3) -> None:
        self.nand = nand or NandModel(block_count=4, pages_per_block=8)
        if self.nand.block_count < 4:
            raise ValueError("恢复模型至少需要 4 个块")
        if self.nand.pages_per_block < 4:
            raise ValueError("恢复模型每块至少需要 4 页")
        if isinstance(max_boot_attempts, bool) or not isinstance(max_boot_attempts, int) or max_boot_attempts <= 0:
            raise ValueError("启动尝试上限必须是正整数")
        self.max_boot_attempts = max_boot_attempts
        self.slot_blocks = {_SLOT_A: 2, _SLOT_B: 3}
        self.data_pages = self.nand.pages_per_block - 2
        self.journal = _Journal(self.nand)
        initial = self.journal.load(allow_empty=True)
        if initial is not None:
            self.max_boot_attempts = initial["max_attempts"]
        if initial is None:
            self.journal.append({
                "active": None,
                "fallback": None,
                "attempts": 0,
                "max_attempts": self.max_boot_attempts,
                "confirmed": False,
                "phase": "empty",
                "image_id": None,
            })

    @property
    def capacity(self) -> int:
        return self.data_pages * self.nand.page_size

    def state(self) -> dict[str, object]:
        return deepcopy(self.journal.state)

    def install(self, image: bytes, *, image_id: str = "candidate", preferred_slot: str | None = None) -> dict[str, object]:
        if not isinstance(image, bytes) or not image:
            raise RecoveryError("候选镜像必须是非空字节数据")
        if not isinstance(image_id, str) or not image_id:
            raise RecoveryError("镜像标识不能为空")
        if len(image) > self.capacity:
            raise CandidateTooLarge("候选镜像超出槽容量")
        active = self.journal.state.get("active")
        if preferred_slot is not None:
            if preferred_slot not in _SLOTS or preferred_slot == active:
                raise RecoveryError("安装目标必须是空闲槽")
            target = preferred_slot
        else:
            target = _SLOT_B if active == _SLOT_A else _SLOT_A
        fallback = active if active in _SLOTS else None
        digest = hashlib.sha256(image).hexdigest()
        info = SlotInfo(target, len(image), digest, image_id)
        slot_attempts = dict(self.journal.state.get("slot_attempts", {_SLOT_A: 0, _SLOT_B: 0}))
        slot_attempts[target] = 0
        self.journal.append({
            "active": active,
            "fallback": fallback,
            "attempts": self.journal.state.get("attempts", 0),
            "max_attempts": self.max_boot_attempts,
            "confirmed": False,
            "phase": "prepared",
            "image_id": image_id,
            "slot_attempts": slot_attempts,
        })
        block = self.slot_blocks[target]
        self.nand.erase_block(block)
        padded = image + b"\xFF" * (self.capacity - len(image))
        for page in range(self.data_pages):
            self.nand.program_page(block, page, padded[page * self.nand.page_size : (page + 1) * self.nand.page_size])
        metadata = self._encode_slot(info)
        for page in (self.data_pages, self.data_pages + 1):
            self.nand.program_page(block, page, metadata)
        self.journal.append({
            "active": active,
            "fallback": fallback,
            "attempts": self.journal.state.get("attempts", 0),
            "max_attempts": self.max_boot_attempts,
            "confirmed": False,
            "phase": "staged",
            "image_id": image_id,
            "slot_attempts": slot_attempts,
        })
        self.verify_slot(target, image)
        self.journal.append({
            "active": active,
            "fallback": fallback,
            "attempts": self.journal.state.get("attempts", 0),
            "max_attempts": self.max_boot_attempts,
            "confirmed": False,
            "phase": "verified",
            "image_id": image_id,
            "slot_attempts": slot_attempts,
        })
        self.journal.append({
            "active": target,
            "fallback": fallback,
            "attempts": 0,
            "max_attempts": self.max_boot_attempts,
            "confirmed": False,
            "phase": "committed",
            "image_id": image_id,
            "slot_attempts": slot_attempts,
        })
        return {
            "installed": True,
            "slot": target,
            "fallback": fallback,
            "image_id": image_id,
            "length": len(image),
            "sha256": digest,
            "readback_verified": True,
            "hardware_verified": False,
            "flash_ready": False,
        }

    def verify_slot(self, slot: str, expected: bytes | None = None) -> dict[str, object]:
        if slot not in _SLOTS:
            raise RecoveryError("槽标识无效")
        data, info = self._read_slot(slot)
        if expected is not None:
            if data[: len(expected)] != expected:
                raise ReadbackError("槽数据读回不一致")
            if len(expected) > self.capacity:
                raise ReadbackError("期望数据超出槽容量")
        return dict(info.to_dict(), readback_verified=True)

    def boot_attempt(self) -> BootDecision:
        if self.nand.power_lost:
            raise NandPowerLoss("设备处于掉电状态")
        active = self.journal.state.get("active")
        counts = self._slot_attempts()
        active_valid = active in _SLOTS and self._slot_is_valid(active)
        active_attempts = counts.get(active, 0) if active in _SLOTS else 0
        rolled_back = False
        reason = "normal"
        if not active_valid or active_attempts + 1 > self.max_boot_attempts:
            fallback = self.journal.state.get("fallback")
            if fallback not in _SLOTS or fallback == active or not self._slot_is_valid(fallback):
                raise RecoveryError("活动槽不可用且没有可回滚槽")
            if counts.get(fallback, 0) + 1 > self.max_boot_attempts:
                raise RecoveryError("所有槽启动尝试均已耗尽")
            selected = fallback
            attempts = counts.get(fallback, 0) + 1
            rolled_back = True
            reason = "active-invalid" if not active_valid else "boot-attempts-exceeded"
        else:
            selected = active
            attempts = active_attempts + 1
        counts[selected] = attempts
        _data, info = self._read_slot(selected)
        self.journal.append({
            "active": selected,
            "fallback": (self.journal.state.get("fallback") if not rolled_back else active if active in _SLOTS else None),
            "attempts": attempts,
            "max_attempts": self.max_boot_attempts,
            "confirmed": False,
            "phase": "rolled-back" if rolled_back else "booting",
            "image_id": info.image_id,
            "slot_attempts": counts,
        })
        return BootDecision(selected, info.image_id, attempts, rolled_back, reason)

    def _slot_attempts(self) -> dict[str, int]:
        value = self.journal.state.get("slot_attempts")
        if not isinstance(value, dict) or set(value) != set(_SLOTS):
            raise JournalError("分槽启动计数字段无效")
        if any(isinstance(count, bool) or not isinstance(count, int) or count < 0 for count in value.values()):
            raise JournalError("分槽启动计数字段无效")
        return dict(value)

    def mark_boot_success(self) -> None:
        active = self.journal.state.get("active")
        if active not in _SLOTS or not self._slot_is_valid(active):
            raise RecoveryError("不能确认不可用的槽")
        image_id = self._read_slot(active)[1].image_id
        self.journal.append({
            "active": active,
            "fallback": self.journal.state.get("fallback"),
            "attempts": 0,
            "max_attempts": self.max_boot_attempts,
            "confirmed": True,
            "phase": "booted",
            "image_id": image_id,
            "slot_attempts": {_SLOT_A: 0, _SLOT_B: 0},
        })

    def rollback(self) -> BootDecision:
        active = self.journal.state.get("active")
        fallback = self.journal.state.get("fallback")
        if fallback not in _SLOTS or fallback == active or not self._slot_is_valid(fallback):
            raise RecoveryError("没有可用的回滚槽")
        counts = self._slot_attempts()
        if counts.get(fallback, 0) + 1 > self.max_boot_attempts:
            raise RecoveryError("回滚槽启动尝试均已耗尽")
        attempts = counts.get(fallback, 0) + 1
        counts[fallback] = attempts
        image_id = self._read_slot(fallback)[1].image_id
        self.journal.append({
            "active": fallback,
            "fallback": active if active in _SLOTS else None,
            "attempts": attempts,
            "max_attempts": self.max_boot_attempts,
            "confirmed": False,
            "phase": "rolled-back",
            "image_id": image_id,
            "slot_attempts": counts,
        })
        return BootDecision(fallback, image_id, attempts, True, "manual-rollback")

    def reboot(self) -> None:
        self.nand.power_on()
        self.journal.load()

    def _slot_is_valid(self, slot: str) -> bool:
        try:
            self.verify_slot(slot)
            return True
        except (ECCError, NandError, RecoveryError, ValueError):
            return False

    def _read_slot(self, slot: str) -> tuple[bytes, SlotInfo]:
        block = self.slot_blocks[slot]
        metadata = []
        for page in (self.data_pages, self.data_pages + 1):
            metadata.append(self.nand.read_page(block, page).data)
        if metadata[0] != metadata[1]:
            raise ReadbackError("槽元数据副本不一致")
        info = self._decode_slot(metadata[0])
        if info.slot != slot:
            raise ReadbackError("槽元数据与物理槽不一致")
        padded = b"".join(self.nand.read_page(block, page).data for page in range(self.data_pages))
        data = padded[: info.length]
        if hashlib.sha256(data).hexdigest() != info.digest:
            raise ReadbackError("槽数据摘要不匹配")
        if any(byte != 0xFF for byte in padded[info.length :]):
            raise ReadbackError("槽尾部填充无效")
        return data, info

    def _encode_slot(self, info: SlotInfo) -> bytes:
        body = json.dumps(info.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        checksum = zlib.crc32(body) & 0xFFFFFFFF
        record = _SLOT_MAGIC + struct.pack("<I", checksum) + body
        if len(record) > self.nand.page_size:
            raise RecoveryError("槽元数据超出页容量")
        return record.ljust(self.nand.page_size, b"\xFF")

    def _decode_slot(self, record: bytes) -> SlotInfo:
        if len(record) < 13 or not record.startswith(_SLOT_MAGIC):
            raise ReadbackError("槽元数据魔数错误")
        checksum = struct.unpack_from("<I", record, 5)[0]
        body = record[9:].rstrip(b"\xFF")
        if zlib.crc32(body) & 0xFFFFFFFF != checksum:
            raise ReadbackError("槽元数据 CRC 错误")
        try:
            value = json.loads(body.decode("utf-8"))
        except (UnicodeError, ValueError) as error:
            raise ReadbackError("槽元数据 JSON 错误") from error
        if not isinstance(value, dict):
            raise ReadbackError("槽元数据必须是对象")
        return SlotInfo.from_dict(value)


__all__ = [
    "BootDecision",
    "CandidateTooLarge",
    "JournalError",
    "ReadbackError",
    "RecoveryEngine",
    "RecoveryError",
    "SlotInfo",
]
