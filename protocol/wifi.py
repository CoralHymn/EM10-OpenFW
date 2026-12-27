"""BCM43362 scan block 与 wl_join_params 的静态字节模型。

证据来源：E:\\code\\CNB\\EM10固件逆向\\docs\\27-wifi-olnet-http.md 第 27.3、
27.4 节（502 字节 scan block、52 字节 packed join params、SSID 长度限制）。

scan entry 的 50 字节按文档顺序排放：mode:u8、ssid_len:u8、ssid[32]、
bssid[6]、chanspec:u16、11b/g/n 标志:u8、RSSI:s8、安全标志:u8、cipher:u8，
余下 4 字节原样保留，不对文档未命名的位作解释。文档的 count byte + 10×50
算术上为 501 字节，但同时明确记录总长 502 字节；模型因此保留 entry 区后的
1 字节未解释尾填充，并要求输入恰好 502 字节。本模块不实现 ioctl、射频或
驱动状态机，也不代表这些记录已形成可用的硬件驱动。
"""

from __future__ import annotations

from dataclasses import dataclass
import struct

SCAN_BLOCK_SIZE = 502
SCAN_ENTRY_COUNT = 10
SCAN_ENTRY_SIZE = 50
JOIN_PARAMS_SIZE = 52
SSID_MAX_LENGTH = 32

SCAN_STRUCT = struct.Struct("<BB32s6sHBbBB4s")
JOIN_PREFIX_STRUCT = struct.Struct("<I32s6sHi")

BAND_11B = 0x01
BAND_11G = 0x02
BAND_11N = 0x04
SECURITY_WEP = 0x01
SECURITY_WPA = 0x02
SECURITY_WPA2 = 0x04
SECURITY_WPS = 0x08

BROADCAST_BSSID = b"\xff" * 6


class WiFiFormatError(ValueError):
    """Wi-Fi 记录长度、字段或边界无效。"""


@dataclass(frozen=True)
class ScanEntry:
    """一个 50 字节 BCM43362 scan entry。"""

    mode: int
    ssid: bytes
    bssid: bytes
    chanspec: int
    bands: int
    rssi: int
    security: int
    cipher: int
    reserved: bytes = b"\0" * 4


def _as_bytes(data: bytes | bytearray | memoryview, name: str) -> bytes:
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise WiFiFormatError(f"{name} 必须是字节数据")
    return bytes(data)


def parse_scan_block(data: bytes | bytearray | memoryview) -> tuple[ScanEntry, ...]:
    """严格解析 count + 10×50 字节 scan block，并返回 count 个 entry。"""
    raw = _as_bytes(data, "scan block")
    if len(raw) != SCAN_BLOCK_SIZE:
        raise WiFiFormatError("scan block 必须恰好为 502 字节")
    count = raw[0]
    if count > SCAN_ENTRY_COUNT:
        raise WiFiFormatError("scan count 不能超过 10")

    entries: list[ScanEntry] = []
    for index in range(count):
        offset = 1 + index * SCAN_ENTRY_SIZE
        (
            mode,
            ssid_length,
            ssid_padded,
            bssid,
            chanspec,
            bands,
            rssi,
            security,
            cipher,
            reserved,
        ) = SCAN_STRUCT.unpack_from(raw, offset)
        if ssid_length > SSID_MAX_LENGTH:
            raise WiFiFormatError(f"scan entry {index} 的 SSID 长度超过 32")
        entries.append(
            ScanEntry(
                mode=mode,
                ssid=ssid_padded[:ssid_length],
                bssid=bssid,
                chanspec=chanspec,
                bands=bands,
                rssi=rssi,
                security=security,
                cipher=cipher,
                reserved=reserved,
            )
        )
    return tuple(entries)


def build_join_params(
    ssid: bytes | bytearray | memoryview,
    bssid: bytes | bytearray | memoryview = BROADCAST_BSSID,
    chanspec_num: int = 0,
    *,
    chanspec: int | None = None,
    bssid_cnt: int = 1,
) -> bytes:
    """构造固定的 52 字节 packed wl_join_params。

    packed 布局（全部偏移相对结构起点）：
      +0x00 ssid_len   u32
      +0x04 ssid       u8[32]（SSID 后的空间补零）
      +0x24 bssid      u8[6]
      +0x2a bssid_cnt  u16
      +0x2c chanspec_num s32
      +0x30 chanspec   u16（chanspec_num 为 1 时有效）
      +0x32 pad        u16（固定为零）

    固定记录只能容纳一个 chanspec，因此 chanspec_num 只接受 0 或 1。
    bssid_cnt 同样受固定 bssid[6] 布局限制，只接受 0 或 1。
    """
    ssid_bytes = _as_bytes(ssid, "ssid")
    bssid_bytes = _as_bytes(bssid, "bssid")
    if not 1 <= len(ssid_bytes) <= SSID_MAX_LENGTH:
        raise WiFiFormatError("SSID 长度必须在 1 到 32 字节之间")
    if len(bssid_bytes) != 6:
        raise WiFiFormatError("BSSID 必须恰好为 6 字节")
    if not isinstance(chanspec_num, int) or isinstance(chanspec_num, bool):
        raise WiFiFormatError("chanspec_num 必须是整数")
    if chanspec_num not in (0, 1):
        raise WiFiFormatError("固定 52 字节记录的 chanspec_num 只能为 0 或 1")
    if not isinstance(bssid_cnt, int) or isinstance(bssid_cnt, bool):
        raise WiFiFormatError("bssid_cnt 必须是整数")
    if bssid_cnt not in (0, 1):
        raise WiFiFormatError("固定 52 字节记录的 bssid_cnt 只能为 0 或 1")

    if chanspec_num == 0:
        if chanspec is not None:
            raise WiFiFormatError("chanspec_num 为 0 时不能提供 chanspec")
        chanspec_value = 0
    else:
        if chanspec is None:
            raise WiFiFormatError("chanspec_num 为 1 时必须提供 chanspec")
        if (
            not isinstance(chanspec, int)
            or isinstance(chanspec, bool)
            or not 0 <= chanspec <= 0xFFFF
        ):
            raise WiFiFormatError("chanspec 必须是无符号 16 位整数")
        chanspec_value = chanspec

    prefix = JOIN_PREFIX_STRUCT.pack(
        len(ssid_bytes),
        ssid_bytes.ljust(SSID_MAX_LENGTH, b"\0"),
        bssid_bytes,
        bssid_cnt,
        chanspec_num,
    )
    result = prefix + struct.pack("<HH", chanspec_value, 0)
    assert len(result) == JOIN_PARAMS_SIZE
    return result
