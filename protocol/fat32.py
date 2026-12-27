"""最小、确定性的 FAT32 文件系统，运行在抽象块设备之上。"""

from __future__ import annotations

from dataclasses import dataclass
import struct
import threading
from typing import Iterator

from .block_device import (
    BlockDevice,
    BlockDeviceError,
    NoSpaceError,
    ReadOnlyError,
    StorageError,
)


class Fat32Error(StorageError):
    """FAT32 操作失败。"""


class Fat32Corruption(Fat32Error):
    """FAT32 元数据损坏。"""


class Fat32NotFound(Fat32Error):
    """路径不存在。"""


class Fat32Exists(Fat32Error):
    """目标已存在。"""


class Fat32InvalidPath(Fat32Error):
    """路径非法。"""


class Fat32NotDirectory(Fat32Error):
    """路径组件不是目录。"""


class Fat32IsDirectory(Fat32Error):
    """不能把目录当文件操作。"""


class Fat32DirectoryNotEmpty(Fat32Error):
    """目录非空，不能删除。"""


_END_OF_CHAIN = 0x0FFFFFF8
_BAD_CLUSTER = 0x0FFFFFF7
_FAT32_MASK = 0x0FFFFFFF
_DIRECTORY = 0x10
_VOLUME_LABEL = 0x08
_LONG_NAME = 0x0F


def _u16(data: bytes, offset: int) -> int:
    return struct.unpack_from("<H", data, offset)[0]


def _u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def _put_u16(data: bytearray, offset: int, value: int) -> None:
    struct.pack_into("<H", data, offset, value)


def _put_u32(data: bytearray, offset: int, value: int) -> None:
    struct.pack_into("<I", data, offset, value)


def _decode_short_name(entry: bytes) -> tuple[str, bool, bool]:
    raw = entry[:11]
    base = raw[:8].decode("ascii", "replace").rstrip(" ")
    extension = raw[8:].decode("ascii", "replace").rstrip(" ")
    lower_base = bool(entry[12] & 0x08)
    lower_extension = bool(entry[12] & 0x10)
    if lower_base:
        base = base.lower()
    if lower_extension:
        extension = extension.lower()
    return (f"{base}.{extension}" if extension else base, lower_base, lower_extension)


def _short_checksum(short_name: bytes) -> int:
    value = 0
    for byte in short_name:
        value = (((value & 1) << 7) + (value >> 1) + byte) & 0xFF
    return value


def _lfn_piece(name: str, start: int, count: int) -> bytes:
    units = name.encode("utf-16-le")
    payload = bytearray(26)
    source = units[start * 2 : (start + count) * 2]
    payload[: len(source)] = source
    if len(source) < count * 2:
        payload[len(source) : len(source) + 2] = b"\x00\x00"
    return bytes(payload)


def _decode_lfn(entries: list[bytes]) -> str:
    ordered: dict[int, bytes] = {}
    for entry in entries:
        ordinal = entry[0] & 0x1F
        ordered[ordinal] = entry[1:11] + entry[14:26] + entry[28:32]
    if not ordered:
        return ""
    raw = b"".join(ordered[index] for index in sorted(ordered))
    units = [raw[index : index + 2] for index in range(0, len(raw), 2)]
    end = next((index for index, unit in enumerate(units) if unit in (b"\x00\x00", b"\xff\xff")), len(units))
    return b"".join(units[:end]).decode("utf-16-le", "replace")


def _valid_component(name: str) -> bool:
    return bool(name) and name not in (".", "..") and "/" not in name and "\\" not in name and "\x00" not in name


def _normalise_path(path: str) -> list[str]:
    if not isinstance(path, str) or not path:
        raise Fat32InvalidPath("路径必须是非空字符串")
    path = path.replace("\\", "/")
    if path.startswith("/"):
        path = path[1:]
    if path in ("", "/"):
        return []
    parts = [part for part in path.split("/") if part]
    if any(part in (".", "..") for part in parts):
        raise Fat32InvalidPath("路径不能包含 . 或 ..")
    try:
        if len(parts) > 64 or any(len(part.encode("utf-8")) > 255 for part in parts):
            raise Fat32InvalidPath("路径过长")
    except UnicodeError as error:
        raise Fat32InvalidPath("路径包含无效 Unicode") from error
    return parts


def _make_short_name(name: str, used: set[str]) -> tuple[bytes, bool]:
    if not _valid_component(name):
        raise Fat32InvalidPath("文件名非法")
    ascii_name = name.encode("ascii", "ignore").decode("ascii")
    upper = ascii_name.upper()
    forbidden = set('"*+,/:;<=>?[\\]|')
    cleaned = "".join("_" if char in forbidden or ord(char) < 32 else char for char in upper).strip()
    if not cleaned:
        cleaned = "_"
    if "." in cleaned:
        base, extension = cleaned.rsplit(".", 1)
    else:
        base, extension = cleaned, ""
    simple = bool(
        base
        and len(base) <= 8
        and len(extension) <= 3
        and upper == name
        and not forbidden.intersection(name)
    )
    base = base[:8].rstrip()
    extension = extension[:3].rstrip()
    if simple:
        raw = f"{base:<8}{extension:<3}".encode("ascii")
    else:
        stem = "".join(char if char not in forbidden and ord(char) >= 32 else "_" for char in base)
        stem = stem[:7].rstrip() or "_"
        suffix = 1
        while True:
            tail = f"~{suffix}"
            candidate_base = (stem[: 8 - len(tail)] + tail).upper()
            candidate = f"{candidate_base:<8}{extension:<3}".encode("ascii")
            decoded = candidate.decode("ascii")
            if decoded.casefold() not in used:
                raw = candidate
                break
            suffix += 1
            if suffix > 999999:
                raise Fat32Exists("短文件名空间已耗尽")
    decoded = raw.decode("ascii")
    if decoded.casefold() in used:
        raise Fat32Exists(f"文件名已存在：{name}")
    return raw, simple and upper == name


@dataclass(frozen=True)
class Fat32Stat:
    name: str
    size: int
    directory: bool
    short_name: str
    cluster: int


@dataclass(frozen=True)
class _Entry:
    name: str
    short_name: str
    attr: int
    cluster: int
    size: int
    offset: int
    span: int


class Fat32Volume:
    """FAT32 挂载点。所有公共操作经同一锁串行化。"""

    def __init__(self, device: BlockDevice, *, readonly: bool = False) -> None:
        self.device = device
        self.block_size = device.block_size
        if self.block_size not in (512, 1024, 2048, 4096):
            raise Fat32Corruption("不支持的 FAT 扇区大小")
        boot = self._read_sector(0)
        self._parse_boot(boot)
        self.readonly = bool(readonly or device.readonly)
        self._lock = threading.RLock()
        self._closed = False
        self._validate_fat()

    @classmethod
    def mount(cls, device: BlockDevice, *, readonly: bool = False) -> "Fat32Volume":
        return cls(device, readonly=readonly)

    def _read_sector(self, sector: int) -> bytes:
        try:
            return self.device.read_blocks(sector, 1)
        except BlockDeviceError as error:
            raise Fat32Corruption(f"无法读取 FAT32 扇区 {sector}：{error}") from error

    def _write_sector(self, sector: int, data: bytes) -> None:
        self._require_writable()
        if len(data) != self.block_size:
            raise Fat32Error("FAT32 扇区写入长度错误")
        try:
            self.device.write_blocks(sector, data)
        except BlockDeviceError as error:
            raise Fat32Error(f"无法写入 FAT32 扇区 {sector}：{error}") from error

    def _parse_boot(self, boot: bytes) -> None:
        if len(boot) != self.block_size or boot[510:512] != b"\x55\xaa":
            raise Fat32Corruption("FAT32 引导签名无效")
        self.bytes_per_sector = _u16(boot, 11)
        self.sectors_per_cluster = boot[13]
        self.reserved_sectors = _u16(boot, 14)
        self.fat_count = boot[16]
        self.root_cluster = _u32(boot, 44)
        self.fs_info_sector = _u16(boot, 48)
        self.backup_boot_sector = _u16(boot, 50)
        total = _u16(boot, 19) or _u32(boot, 32)
        self.total_sectors = total
        self.sectors_per_fat = _u16(boot, 22) or _u32(boot, 36)
        if self.bytes_per_sector != self.block_size:
            raise Fat32Corruption("FAT32 扇区大小与块设备不一致")
        if self.sectors_per_cluster == 0 or self.sectors_per_cluster & (self.sectors_per_cluster - 1):
            raise Fat32Corruption("FAT32 每簇扇区数不是 2 的幂")
        if self.reserved_sectors < 1 or self.fat_count < 1 or self.sectors_per_fat < 1:
            raise Fat32Corruption("FAT32 BPB 字段无效")
        data_sectors = total - self.reserved_sectors - self.fat_count * self.sectors_per_fat
        if data_sectors < self.sectors_per_cluster:
            raise Fat32Corruption("FAT32 数据区为空")
        self.cluster_count = data_sectors // self.sectors_per_cluster
        self.data_start = self.reserved_sectors + self.fat_count * self.sectors_per_fat
        if self.cluster_count < 1 or self.cluster_count + 2 > _BAD_CLUSTER:
            raise Fat32Corruption("FAT32 簇数超出范围")
        if not 2 <= self.root_cluster < self.cluster_count + 2:
            raise Fat32Corruption("FAT32 根目录簇无效")
        self.volume_label = boot[71:82].decode("ascii", "replace").rstrip()
        self.free_clusters = self._count_free_clusters()
        self._validate_fat()

    def _validate_fat(self) -> None:
        first = self._read_sector(self.reserved_sectors)
        if len(first) < 12 or (_u32(first, 0) & _FAT32_MASK) < 0x0FFFFFF8:
            raise Fat32Corruption("FAT32 FAT 首项无效")
        if (_u32(first, 4) & _FAT32_MASK) < _END_OF_CHAIN:
            raise Fat32Corruption("FAT32 FAT 第二项无效")
        self._read_chain(self.root_cluster)

    def _count_free_clusters(self) -> int:
        free = 0
        fat_sectors = self.sectors_per_fat
        entries_per_sector = self.block_size // 4
        for sector_index in range(fat_sectors):
            data = self._read_sector(self.reserved_sectors + sector_index)
            for index in range(entries_per_sector):
                cluster = sector_index * entries_per_sector + index
                if 2 <= cluster < self.cluster_count + 2 and _u32(data, index * 4) & _FAT32_MASK == 0:
                    free += 1
        return free

    def _require_open(self) -> None:
        if self._closed:
            raise Fat32Error("FAT32 卷已关闭")

    def _require_writable(self) -> None:
        self._require_open()
        if self.readonly:
            raise ReadOnlyError("FAT32 卷只读")

    def _fat_offset(self, cluster: int) -> tuple[int, int]:
        if not 2 <= cluster < self.cluster_count + 2:
            raise Fat32Corruption(f"FAT32 簇号越界：{cluster}")
        offset = cluster * 4
        return self.reserved_sectors + offset // self.block_size, offset % self.block_size

    def _read_fat(self, cluster: int) -> int:
        sector, offset = self._fat_offset(cluster)
        data = self._read_sector(sector)
        return _u32(data, offset) & _FAT32_MASK

    def _write_fat(self, cluster: int, value: int) -> None:
        self._require_writable()
        for copy in range(self.fat_count):
            sector, offset = self._fat_offset(cluster)
            sector += copy * self.sectors_per_fat
            data = bytearray(self._read_sector(sector))
            _put_u32(data, offset, (_u32(data, offset) & 0xF0000000) | (value & _FAT32_MASK))
            self._write_sector(sector, bytes(data))

    def _read_chain(self, cluster: int) -> list[int]:
        chain: list[int] = []
        seen: set[int] = set()
        current = cluster
        while True:
            if current in seen:
                raise Fat32Corruption("FAT32 簇链存在环")
            if not 2 <= current < self.cluster_count + 2:
                raise Fat32Corruption(f"FAT32 簇链指向越界簇 {current}")
            seen.add(current)
            chain.append(current)
            value = self._read_fat(current)
            if value >= _END_OF_CHAIN:
                return chain
            if value == _BAD_CLUSTER or value < 2:
                raise Fat32Corruption("FAT32 簇链损坏")
            current = value

    def _cluster_sector(self, cluster: int) -> int:
        if not 2 <= cluster < self.cluster_count + 2:
            raise Fat32Corruption(f"FAT32 簇号越界：{cluster}")
        return self.data_start + (cluster - 2) * self.sectors_per_cluster

    def _read_cluster(self, cluster: int) -> bytes:
        return b"".join(
            self._read_sector(self._cluster_sector(cluster) + index)
            for index in range(self.sectors_per_cluster)
        )

    def _write_cluster(self, cluster: int, data: bytes) -> None:
        expected = self.block_size * self.sectors_per_cluster
        if len(data) != expected:
            raise Fat32Error("FAT32 簇写入长度错误")
        for index in range(self.sectors_per_cluster):
            self._write_sector(
                self._cluster_sector(cluster) + index,
                data[index * self.block_size : (index + 1) * self.block_size],
            )

    def _write_fsinfo(self) -> None:
        if not self.fs_info_sector or self.fs_info_sector >= self.reserved_sectors:
            return
        data = bytearray(self._read_sector(self.fs_info_sector))
        _put_u32(data, 488, max(0, min(self.free_clusters, 0xFFFFFFFF)))
        _put_u32(data, 492, 0xFFFFFFFF)
        _put_u32(data, 508, 0xAA550000)
        self._write_sector(self.fs_info_sector, bytes(data))

    def _allocate_cluster(self) -> int:
        self._require_writable()
        if self.free_clusters <= 0:
            raise NoSpaceError("FAT32 没有空闲簇")
        fat_sectors = self.sectors_per_fat
        entries_per_sector = self.block_size // 4
        for sector_index in range(fat_sectors):
            data = self._read_sector(self.reserved_sectors + sector_index)
            for index in range(entries_per_sector):
                cluster = sector_index * entries_per_sector + index
                if 2 <= cluster < self.cluster_count + 2 and (_u32(data, index * 4) & _FAT32_MASK) == 0:
                    self._write_cluster(cluster, bytes(self.block_size * self.sectors_per_cluster))
                    self._write_fat(cluster, _END_OF_CHAIN)
                    self.free_clusters -= 1
                    self._write_fsinfo()
                    return cluster
        raise NoSpaceError("FAT32 没有空闲簇")

    def _free_chain(self, cluster: int) -> None:
        if not cluster:
            return
        self._require_writable()
        for item in self._read_chain(cluster):
            self._write_fat(item, 0)
            self.free_clusters += 1
        self._write_fsinfo()

    def _append_cluster(self, chain: list[int]) -> int:
        cluster = self._allocate_cluster()
        try:
            if chain:
                self._write_fat(chain[-1], cluster)
        except Exception:
            self._write_fat(cluster, 0)
            self.free_clusters += 1
            self._write_fsinfo()
            raise
        chain.append(cluster)
        return cluster

    def _load_directory(self, cluster: int) -> bytes:
        return b"".join(self._read_cluster(item) for item in self._read_chain(cluster))

    def _store_directory(self, cluster: int, data: bytes) -> None:
        self._require_writable()
        chain = self._read_chain(cluster)
        required = (len(data) + self.block_size * self.sectors_per_cluster - 1) // (
            self.block_size * self.sectors_per_cluster
        )
        while len(chain) < required:
            self._append_cluster(chain)
        cluster_size = self.block_size * self.sectors_per_cluster
        padded = data + bytes(len(chain) * cluster_size - len(data))
        for index, item in enumerate(chain):
            self._write_cluster(item, padded[index * cluster_size : (index + 1) * cluster_size])

    def _entries(self, cluster: int) -> list[_Entry]:
        raw = self._load_directory(cluster)
        result: list[_Entry] = []
        lfn: list[bytes] = []
        for offset in range(0, len(raw), 32):
            entry = raw[offset : offset + 32]
            if entry[0] == 0:
                break
            if entry[0] == 0xE5:
                lfn = []
                continue
            attr = entry[11]
            if attr == _LONG_NAME:
                lfn.append(entry)
                continue
            if attr & _VOLUME_LABEL:
                lfn = []
                continue
            short, _lower_base, _lower_ext = _decode_short_name(entry)
            if lfn:
                expected_checksum = _short_checksum(entry[:11])
                if any(item[13] != expected_checksum for item in lfn):
                    raise Fat32Corruption("FAT32 长文件名校验和不匹配")
                ordinals = [item[0] & 0x1F for item in lfn]
                if ordinals != list(range(len(lfn), 0, -1)):
                    raise Fat32Corruption("FAT32 长文件名序号无效")
            name = _decode_lfn(lfn) if lfn else short
            span = (len(lfn) + 1) * 32
            start_cluster = (_u16(entry, 20) << 16) | _u16(entry, 26)
            result.append(
                _Entry(
                    name=name,
                    short_name=short,
                    attr=attr,
                    cluster=start_cluster,
                    size=_u32(entry, 28),
                    offset=offset,
                    span=span,
                )
            )
            lfn = []
        return result

    def _lookup_component(self, directory: int, name: str) -> _Entry:
        folded = name.casefold()
        for entry in self._entries(directory):
            if entry.name.casefold() == folded or entry.short_name.casefold() == folded:
                return entry
        raise Fat32NotFound(f"路径不存在：{name}")

    def _lookup(self, path: str) -> _Entry:
        parts = _normalise_path(path)
        if not parts:
            return _Entry("", "", _DIRECTORY, self.root_cluster, 0, 0, 0)
        current = self.root_cluster
        for index, part in enumerate(parts):
            entry = self._lookup_component(current, part)
            if index + 1 < len(parts):
                if not entry.attr & _DIRECTORY:
                    raise Fat32NotDirectory(f"路径组件不是目录：{part}")
                current = entry.cluster
        return entry

    def _parent(self, path: str) -> tuple[int, str, list[_Entry]]:
        parts = _normalise_path(path)
        if not parts:
            raise Fat32InvalidPath("根目录没有父目录")
        parent = self.root_cluster
        for part in parts[:-1]:
            entry = self._lookup_component(parent, part)
            if not entry.attr & _DIRECTORY:
                raise Fat32NotDirectory(f"路径组件不是目录：{part}")
            parent = entry.cluster
        return parent, parts[-1], self._entries(parent)

    def _encode_entry(
        self,
        name: str,
        attr: int,
        cluster: int,
        size: int,
        used: set[str],
    ) -> tuple[bytes, str]:
        short, _simple = _make_short_name(name, used)
        short_text = short.decode("ascii")
        used.add(short_text)
        lfn_count = 0 if _simple else (len(name.encode("utf-16-le")) // 2 + 12) // 13
        records: list[bytearray] = []
        checksum = _short_checksum(short)
        for ordinal in range(lfn_count, 0, -1):
            record = bytearray(32)
            record[0] = ordinal | (0x40 if ordinal == lfn_count else 0)
            record[11] = _LONG_NAME
            record[13] = checksum
            piece = _lfn_piece(name, (ordinal - 1) * 13, 13)
            record[1:11] = piece[:10]
            record[14:26] = piece[10:22]
            record[28:32] = piece[22:26]
            records.append(record)
        record = bytearray(32)
        record[:11] = short
        record[11] = attr
        _put_u16(record, 20, (cluster >> 16) & 0xFFFF)
        _put_u16(record, 26, cluster & 0xFFFF)
        _put_u32(record, 28, size)
        records.append(record)
        return b"".join(records), short_text

    def _find_slots(self, raw: bytes, count: int) -> int | None:
        run = 0
        for offset in range(0, len(raw), 32):
            value = raw[offset]
            if value in (0, 0xE5):
                run += 1
                if run == count:
                    return offset - (count - 1) * 32
            else:
                run = 0
        return None

    def _add_directory_entry(
        self,
        parent: int,
        name: str,
        attr: int,
        cluster: int,
        size: int,
    ) -> tuple[int, str, int]:
        self._require_writable()
        entries = self._entries(parent)
        if any(entry.name.casefold() == name.casefold() for entry in entries):
            raise Fat32Exists(f"文件名已存在：{name}")
        used = {entry.short_name.casefold() for entry in entries}
        encoded, short = self._encode_entry(name, attr, cluster, size, used)
        raw = bytearray(self._load_directory(parent))
        slot = self._find_slots(raw, len(encoded) // 32)
        if slot is None:
            cluster_size = self.block_size * self.sectors_per_cluster
            slot = (len(raw) // 32) * 32
            raw.extend(bytes(slot + len(encoded) - len(raw)))
        raw[slot : slot + len(encoded)] = encoded
        self._store_directory(parent, bytes(raw))
        return slot + len(encoded) - 32, short, len(encoded) // 32

    def _update_directory_entry(self, parent: int, entry: _Entry, *, cluster: int, size: int) -> None:
        self._require_writable()
        raw = bytearray(self._load_directory(parent))
        _put_u16(raw, entry.offset + 20, (cluster >> 16) & 0xFFFF)
        _put_u16(raw, entry.offset + 26, cluster & 0xFFFF)
        _put_u32(raw, entry.offset + 28, size)
        self._store_directory(parent, bytes(raw))

    def _remove_directory_entry(self, parent: int, entry: _Entry) -> None:
        self._require_writable()
        raw = bytearray(self._load_directory(parent))
        start = max(0, entry.offset - (entry.span - 32))
        for offset in range(start, entry.offset + 32, 32):
            raw[offset] = 0xE5
        self._store_directory(parent, bytes(raw))

    def open(self, path: str, mode: str = "rb") -> "Fat32File":
        self._require_open()
        if mode not in {"rb", "rb+", "r+b", "wb", "wb+", "w+b", "ab", "ab+", "a+b"}:
            raise ValueError("不支持的 FAT32 文件模式")
        writing = any(flag in mode for flag in ("w", "a", "+"))
        if writing:
            self._require_writable()
        with self._lock:
            try:
                entry = self._lookup(path)
            except Fat32NotFound:
                if not writing:
                    raise
                parent, name, _entries_value = self._parent(path)
                slot, _short, span = self._add_directory_entry(parent, name, 0x20, 0, 0)
                entry = _Entry(name, _short, 0x20, 0, 0, slot, span)
                parent_cluster = parent
            else:
                parent_cluster = self._parent(path)[0] if _normalise_path(path) else self.root_cluster
            if entry.attr & _DIRECTORY:
                raise Fat32IsDirectory(f"路径是目录：{path}")
            if mode.startswith("w"):
                self._free_chain(entry.cluster)
                entry = _Entry(entry.name, entry.short_name, entry.attr, 0, 0, entry.offset, entry.span)
                self._update_directory_entry(parent_cluster, entry, cluster=0, size=0)
            return Fat32File(self, entry, parent_cluster, mode)

    def stat(self, path: str) -> Fat32Stat:
        self._require_open()
        with self._lock:
            entry = self._lookup(path)
            return Fat32Stat(
                name=entry.name,
                size=entry.size,
                directory=bool(entry.attr & _DIRECTORY),
                short_name=entry.short_name,
                cluster=entry.cluster,
            )

    def exists(self, path: str) -> bool:
        try:
            self.stat(path)
            return True
        except Fat32NotFound:
            return False

    def read_bytes(self, path: str) -> bytes:
        with self.open(path, "rb") as handle:
            return handle.read()

    def write_bytes(self, path: str, data: bytes) -> None:
        with self.open(path, "wb") as handle:
            handle.write(data)

    def mkdir(self, path: str) -> None:
        self._require_writable()
        with self._lock:
            if self.exists(path):
                raise Fat32Exists(f"目录已存在：{path}")
            parent, name, _entries_value = self._parent(path)
            cluster = self._allocate_cluster()
            try:
                self._write_cluster(cluster, bytes(self.block_size * self.sectors_per_cluster))
                self._add_directory_entry(parent, name, _DIRECTORY, cluster, 0)
            except Exception:
                self._free_chain(cluster)
                raise

    def unlink(self, path: str) -> None:
        self._require_writable()
        with self._lock:
            entry = self._lookup(path)
            if entry.attr & _DIRECTORY:
                children = [item for item in self._entries(entry.cluster) if item.name not in (".", "..")]
                if children:
                    raise Fat32DirectoryNotEmpty(f"目录非空：{path}")
            parent, _name, _entries_value = self._parent(path)
            self._remove_directory_entry(parent, entry)
            self._free_chain(entry.cluster)

    def rename(self, old_path: str, new_path: str) -> None:
        self._require_writable()
        with self._lock:
            old = self._lookup(old_path)
            old_parent, _old_name, _ = self._parent(old_path)
            new_parent, new_name, entries = self._parent(new_path)
            if old_parent != new_parent:
                raise Fat32InvalidPath("最小 FAT32 模型只支持同目录重命名")
            if self.exists(new_path):
                raise Fat32Exists(f"目标已存在：{new_path}")
            used = {entry.short_name.casefold() for entry in entries if entry.offset != old.offset}
            encoded, short = self._encode_entry(
                new_name,
                old.attr,
                old.cluster,
                old.size,
                used,
            )
            self._remove_directory_entry(old_parent, old)
            raw = bytearray(self._load_directory(new_parent))
            slot = self._find_slots(raw, len(encoded) // 32)
            if slot is None:
                slot = (len(raw) // 32) * 32
                raw.extend(bytes(slot + len(encoded) - len(raw)))
            raw[slot : slot + len(encoded)] = encoded
            self._store_directory(new_parent, bytes(raw))

    def listdir(self, path: str = "/") -> list[Fat32Stat]:
        self._require_open()
        with self._lock:
            entry = self._lookup(path)
            if not entry.attr & _DIRECTORY:
                raise Fat32NotDirectory(f"路径不是目录：{path}")
            values = [
                Fat32Stat(item.name, item.size, bool(item.attr & _DIRECTORY), item.short_name, item.cluster)
                for item in self._entries(entry.cluster)
                if item.name not in (".", "..")
            ]
            return sorted(values, key=lambda item: (item.name.casefold(), item.name))

    def opendir(self, path: str = "/") -> "Fat32Directory":
        return Fat32Directory(self, self.listdir(path))

    def readdir(self, path: str = "/") -> Iterator[Fat32Stat]:
        yield from self.listdir(path)

    def sync(self) -> None:
        self._require_open()
        with self._lock:
            self.device.flush()

    def close(self) -> None:
        self._require_open()
        with self._lock:
            self.sync()
            self._closed = True

    def __enter__(self) -> "Fat32Volume":
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()


class Fat32Directory:
    def __init__(self, volume: Fat32Volume, entries: list[Fat32Stat]) -> None:
        self._volume = volume
        self._entries = entries
        self._index = 0

    def __iter__(self) -> "Fat32Directory":
        return self

    def __next__(self) -> Fat32Stat:
        if self._index >= len(self._entries):
            raise StopIteration
        value = self._entries[self._index]
        self._index += 1
        return value

    def close(self) -> None:
        return None

    def __enter__(self) -> "Fat32Directory":
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()


class Fat32File:
    def __init__(self, volume: Fat32Volume, entry: _Entry, parent: int, mode: str) -> None:
        self.volume = volume
        self.entry = entry
        self.parent = parent
        self.mode = mode
        self.position = entry.size if mode.startswith("a") else 0
        self.size = entry.size
        self.cluster = entry.cluster
        self.closed = False

    def _require_open(self) -> None:
        if self.closed:
            raise ValueError("FAT32 文件已关闭")

    def _chain(self) -> list[int]:
        return self.volume._read_chain(self.cluster) if self.cluster else []

    def _ensure_clusters(self, required: int) -> None:
        if required <= 0:
            return
        chain = self._chain()
        needed = (required + self.volume.block_size * self.volume.sectors_per_cluster - 1) // (
            self.volume.block_size * self.volume.sectors_per_cluster
        )
        while len(chain) < needed:
            self.volume._append_cluster(chain)
            self.cluster = chain[0]
        if not chain:
            raise Fat32Corruption("非空文件没有簇链")

    def _read_range(self, offset: int, length: int) -> bytes:
        if length <= 0:
            return b""
        if offset < 0 or offset + length > self.size:
            raise Fat32Error("文件读取越界")
        chain = self._chain()
        cluster_size = self.volume.block_size * self.volume.sectors_per_cluster
        result = bytearray()
        while length:
            index, inner = divmod(offset, cluster_size)
            if index >= len(chain):
                raise Fat32Corruption("文件簇链短于文件长度")
            data = self.volume._read_cluster(chain[index])
            take = min(length, cluster_size - inner)
            result.extend(data[inner : inner + take])
            offset += take
            length -= take
        return bytes(result)

    def read(self, size: int = -1) -> bytes:
        self._require_open()
        if size is None:
            size = -1
        if not isinstance(size, int) or isinstance(size, bool) or size < -1:
            raise ValueError("读取大小必须是非负整数或 -1")
        with self.volume._lock:
            if size < 0:
                size = self.size - self.position
            else:
                size = min(size, self.size - self.position)
            data = self._read_range(self.position, size)
            self.position += len(data)
            return data

    def _write_zeros(self, offset: int, length: int) -> None:
        if length <= 0:
            return
        chain = self._chain()
        cluster_size = self.volume.block_size * self.volume.sectors_per_cluster
        cursor = offset
        remaining = length
        while remaining:
            index, inner = divmod(cursor, cluster_size)
            if index >= len(chain):
                raise Fat32Corruption("文件零填充簇链不足")
            data = bytearray(self.volume._read_cluster(chain[index]))
            take = min(remaining, cluster_size - inner)
            data[inner : inner + take] = bytes(take)
            self.volume._write_cluster(chain[index], bytes(data))
            cursor += take
            remaining -= take

    def write(self, data: bytes | bytearray | memoryview) -> int:
        self._require_open()
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise TypeError("文件写入必须是字节数据")
        view = memoryview(data).cast("B")
        if not any(flag in self.mode for flag in ("w", "a", "+")):
            raise ValueError("文件以只读模式打开")
        self.volume._require_writable()
        with self.volume._lock:
            if not view:
                return 0
            offset = self.size if self.mode.startswith("a") else self.position
            end = offset + len(view)
            old_size = self.size
            old_cluster = self.cluster
            old_position = self.position
            old_chain = self._chain()
            try:
                self._ensure_clusters(end)
                if offset > old_size:
                    self._write_zeros(old_size, offset - old_size)
                chain = self._chain()
                cluster_size = self.volume.block_size * self.volume.sectors_per_cluster
                source = 0
                cursor = offset
                while source < len(view):
                    index, inner = divmod(cursor, cluster_size)
                    if index >= len(chain):
                        raise Fat32Corruption("文件写入簇链不足")
                    cluster_data = bytearray(self.volume._read_cluster(chain[index]))
                    take = min(len(view) - source, cluster_size - inner)
                    cluster_data[inner : inner + take] = view[source : source + take]
                    self.volume._write_cluster(chain[index], bytes(cluster_data))
                    source += take
                    cursor += take
                if end > old_size:
                    self.size = end
                self.position = end
                self.volume._update_directory_entry(self.parent, self.entry, cluster=self.cluster, size=self.size)
            except Exception:
                try:
                    chain = self._chain() if self.cluster else []
                    if old_chain:
                        keep = len(old_chain)
                        if len(chain) > keep:
                            self.volume._write_fat(old_chain[-1], _END_OF_CHAIN)
                            self.volume._free_chain(chain[keep])
                    elif self.cluster:
                        self.volume._free_chain(self.cluster)
                    self.cluster = old_cluster
                    self.size = old_size
                    self.position = old_position
                    self.volume._update_directory_entry(self.parent, self.entry, cluster=old_cluster, size=old_size)
                except Exception:
                    pass
                raise
            return len(view)

    def seek(self, offset: int, whence: int = 0) -> int:
        self._require_open()
        if not isinstance(offset, int) or isinstance(offset, bool) or not isinstance(whence, int):
            raise ValueError("seek 参数必须是整数")
        if whence == 0:
            position = offset
        elif whence == 1:
            position = self.position + offset
        elif whence == 2:
            position = self.size + offset
        else:
            raise ValueError("seek whence 必须是 0、1 或 2")
        if position < 0:
            raise ValueError("文件位置不能为负数")
        self.position = position
        return position

    def tell(self) -> int:
        self._require_open()
        return self.position

    def truncate(self, size: int | None = None) -> None:
        self._require_open()
        if not any(flag in self.mode for flag in ("w", "a", "+")):
            raise ValueError("文件以只读模式打开")
        if size is None:
            size = self.position
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise ValueError("截断大小必须是非负整数")
        self.volume._require_writable()
        with self.volume._lock:
            if size == self.size:
                return
            if size < self.size:
                chain = self._chain()
                cluster_size = self.volume.block_size * self.volume.sectors_per_cluster
                keep = (size + cluster_size - 1) // cluster_size
                for cluster in chain[keep:]:
                    self.volume._write_fat(cluster, 0)
                    self.volume.free_clusters += 1
                if keep:
                    self.volume._write_fat(chain[keep - 1], _END_OF_CHAIN)
                    self.cluster = chain[0]
                else:
                    self.cluster = 0
                self.volume._write_fsinfo()
            else:
                old_size = self.size
                self._ensure_clusters(size)
                self._write_zeros(old_size, size - old_size)
            self.size = size
            self.volume._update_directory_entry(self.parent, self.entry, cluster=self.cluster, size=size)

    def flush(self) -> None:
        self._require_open()
        with self.volume._lock:
            self.volume.sync()

    def close(self) -> None:
        if not self.closed:
            self.flush()
            self.closed = True

    def __enter__(self) -> "Fat32File":
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def __iter__(self) -> "Fat32File":
        return self

    def __next__(self) -> bytes:
        line = self.readline()
        if line == b"":
            raise StopIteration
        return line

    def readline(self, size: int = -1) -> bytes:
        data = bytearray()
        while size < 0 or len(data) < size:
            byte = self.read(1)
            if not byte:
                break
            data.extend(byte)
            if byte == b"\n":
                break
        return bytes(data)


def format_fat32(
    device: BlockDevice,
    *,
    volume_label: str = "EM10",
    volume_id: int = 0x454D3130,
    sectors_per_cluster: int = 1,
) -> None:
    """在空块设备上创建确定性 FAT32 镜像。"""
    if device.readonly:
        raise ReadOnlyError("块设备只读，不能格式化")
    if device.block_size not in (512, 1024, 2048, 4096):
        raise Fat32Error("不支持的 FAT 扇区大小")
    if sectors_per_cluster <= 0 or sectors_per_cluster & (sectors_per_cluster - 1):
        raise Fat32Error("sectors_per_cluster 必须是 2 的幂")
    if not 0 <= volume_id <= 0xFFFFFFFF:
        raise ValueError("volume_id 必须在 32 位范围内")
    label = volume_label.encode("ascii", "replace").upper()[:11].ljust(11)
    reserved = 32
    fat_count = 2
    total = device.block_count
    if total <= reserved + 2:
        raise Fat32Error("块设备太小，无法创建 FAT32")
    fat_sectors = 1
    while True:
        data_sectors = total - reserved - fat_count * fat_sectors
        cluster_count = data_sectors // sectors_per_cluster
        if cluster_count < 1:
            raise Fat32Error("块设备太小，无法创建 FAT32")
        needed = ((cluster_count + 2) * 4 + device.block_size - 1) // device.block_size
        if needed <= fat_sectors:
            break
        fat_sectors = needed
    if cluster_count + 2 > _BAD_CLUSTER:
        raise Fat32Error("FAT32 簇数超出范围")
    boot = bytearray(device.block_size)
    boot[0:3] = b"\xeb\x58\x90"
    boot[3:11] = b"EM10FAT "
    _put_u16(boot, 11, device.block_size)
    boot[13] = sectors_per_cluster
    _put_u16(boot, 14, reserved)
    boot[16] = fat_count
    _put_u16(boot, 17, 0)
    _put_u16(boot, 19, 0)
    boot[21] = 0xF8
    _put_u16(boot, 22, 0)
    _put_u16(boot, 24, 0)
    _put_u16(boot, 26, 0)
    _put_u32(boot, 28, 0)
    _put_u32(boot, 32, total)
    _put_u32(boot, 36, fat_sectors)
    _put_u16(boot, 40, 0)
    _put_u16(boot, 42, 0)
    _put_u32(boot, 44, 2)
    _put_u16(boot, 48, 1)
    _put_u16(boot, 50, 6)
    boot[64] = 0x80
    boot[66] = 0x29
    _put_u32(boot, 67, volume_id)
    boot[71:82] = label
    boot[82:90] = b"FAT32   "
    boot[510:512] = b"\x55\xaa"
    device.write_blocks(0, bytes(boot))
    if 6 < reserved:
        device.write_blocks(6, bytes(boot))
    for copy in range(fat_count):
        first = bytearray(device.block_size)
        _put_u32(first, 0, 0x0FFFFFF8)
        _put_u32(first, 4, 0x0FFFFFFF)
        _put_u32(first, 8, _END_OF_CHAIN)
        device.write_blocks(reserved + copy * fat_sectors, bytes(first))
        for sector in range(1, fat_sectors):
            device.write_blocks(reserved + copy * fat_sectors + sector, bytes(device.block_size))
    fsinfo = bytearray(device.block_size)
    _put_u32(fsinfo, 0, 0x41615252)
    _put_u32(fsinfo, 484, 0x61417272)
    _put_u32(fsinfo, 488, max(0, cluster_count - 1))
    _put_u32(fsinfo, 492, 0xFFFFFFFF)
    _put_u32(fsinfo, 508, 0xAA550000)
    device.write_blocks(1, bytes(fsinfo))
    data_start = reserved + fat_count * fat_sectors
    for sector in range(data_start, data_start + sectors_per_cluster):
        device.write_blocks(sector, bytes(device.block_size))
    device.flush()


__all__ = [
    "Fat32Directory",
    "Fat32DirectoryNotEmpty",
    "Fat32Error",
    "Fat32Exists",
    "Fat32File",
    "Fat32InvalidPath",
    "Fat32IsDirectory",
    "Fat32Corruption",
    "Fat32NotDirectory",
    "Fat32NotFound",
    "Fat32Stat",
    "Fat32Volume",
    "format_fat32",
]
