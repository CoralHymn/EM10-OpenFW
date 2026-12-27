"""USB PTP 与 BCM43362 Wi-Fi 静态协议模型测试。

证据来源：docs/32-usb-ptp-mtp.md 第 32.3 节及 docs/27-wifi-olnet-http.md
第 27.3、27.4 节。测试只验证公开字节布局与拒绝路径，不验证硬件驱动能力。
"""

from __future__ import annotations

import struct
import unittest

from protocol.usb import (
    CONTAINER_COMMAND,
    CONTAINER_DATA,
    CONTAINER_EVENT,
    CONTAINER_RESPONSE,
    HEADER_SIZE,
    PTPContainer,
    PTPFormatError,
    build_command,
    close_session,
    open_session,
    pack_ptp_container,
    parse_ptp_container,
)
from protocol.wifi import (
    BAND_11G,
    BAND_11N,
    BROADCAST_BSSID,
    JOIN_PARAMS_SIZE,
    SCAN_BLOCK_SIZE,
    SCAN_ENTRY_SIZE,
    SECURITY_WPA2,
    WiFiFormatError,
    build_join_params,
    parse_scan_block,
)


class UsbPtpTests(unittest.TestCase):
    def test_all_container_types_round_trip(self) -> None:
        payloads = {
            CONTAINER_COMMAND: struct.pack("<II", 1, 0x12345678),
            CONTAINER_DATA: b"\x00\xff\x10\x80binary",
            CONTAINER_RESPONSE: struct.pack("<I", 0),
            CONTAINER_EVENT: struct.pack("<I", 0x4002),
        }
        for container_type, payload in payloads.items():
            with self.subTest(container_type=container_type):
                raw = pack_ptp_container(container_type, 0x1001, 7, payload)
                parsed = parse_ptp_container(raw)
                self.assertEqual(parsed.length, HEADER_SIZE + len(payload))
                self.assertEqual(parsed.container_type, container_type)
                self.assertEqual(parsed.code, 0x1001)
                self.assertEqual(parsed.transaction_id, 7)
                self.assertEqual(parsed.payload, payload)
                self.assertEqual(parsed.to_bytes(), raw)

    def test_little_endian_header_and_parameters(self) -> None:
        raw = build_command(0x1002, 0x01020304, (0xAABBCCDD,))
        self.assertEqual(
            struct.unpack("<IHHI", raw[:HEADER_SIZE]),
            (16, CONTAINER_COMMAND, 0x1002, 0x01020304),
        )
        parsed = parse_ptp_container(raw)
        self.assertEqual(parsed.parameters, (0xAABBCCDD,))

    def test_session_helpers(self) -> None:
        opened = parse_ptp_container(open_session(0x1234))
        self.assertEqual((opened.code, opened.transaction_id), (0x1002, 1))
        self.assertEqual(opened.parameters, (0x1234,))
        closed = parse_ptp_container(close_session(2))
        self.assertEqual((closed.code, closed.transaction_id), (0x1003, 2))
        self.assertEqual(closed.payload, b"")

    def test_rejects_truncated_or_trailing_bytes(self) -> None:
        raw = build_command(0x1001, 1, (2,))
        for broken in (raw[:11], raw[:-1], raw + b"\0"):
            with self.subTest(size=len(broken)):
                with self.assertRaises(PTPFormatError):
                    parse_ptp_container(broken)

    def test_rejects_bad_length(self) -> None:
        raw = bytearray(build_command(0x1001, 1))
        for length in (0, 11, 13, 0xFFFFFFFF):
            with self.subTest(length=length):
                struct.pack_into("<I", raw, 0, length)
                with self.assertRaises(PTPFormatError):
                    parse_ptp_container(raw)

    def test_rejects_bad_type_and_code(self) -> None:
        for container_type in (0, 5, 0xFFFF):
            with self.subTest(container_type=container_type):
                with self.assertRaises(PTPFormatError):
                    pack_ptp_container(container_type, 0x1001, 1)
        with self.assertRaises(PTPFormatError):
            pack_ptp_container(CONTAINER_COMMAND, 0, 1)

    def test_rejects_misaligned_parameters(self) -> None:
        for container_type in (
            CONTAINER_COMMAND,
            CONTAINER_RESPONSE,
            CONTAINER_EVENT,
        ):
            with self.subTest(container_type=container_type):
                with self.assertRaises(PTPFormatError):
                    pack_ptp_container(container_type, 0x1001, 1, b"x")
        raw = pack_ptp_container(CONTAINER_DATA, 0x1001, 1, b"x")
        with self.assertRaises(PTPFormatError):
            parse_ptp_container(raw).parameters

    def test_rejects_out_of_range_builder_values(self) -> None:
        invalid_calls = (
            (0x1001, -1, ()),
            (0x1001, 0x100000000, ()),
            (0x10000, 1, ()),
            (0x1001, 1, (-1,)),
            (0x1001, 1, (0x100000000,)),
            (0x1001, True, ()),
        )
        for args in invalid_calls:
            with self.subTest(args=args):
                with self.assertRaises(PTPFormatError):
                    build_command(*args)
        with self.assertRaises(PTPFormatError):
            PTPContainer(CONTAINER_DATA, 0x1001, 1, "not bytes")


class WifiProtocolTests(unittest.TestCase):
    def test_scan_block_fields(self) -> None:
        ssid = b"Olympus"
        bssid = b"\x78\x4b\x87\x00\x00\x01"
        entry = struct.pack(
            "<BB32s6sHBbBB4s",
            0,
            len(ssid),
            ssid.ljust(32, b"\0"),
            bssid,
            0x1806,
            BAND_11G | BAND_11N,
            -47,
            SECURITY_WPA2,
            2,
            b"\0" * 4,
        )
        self.assertEqual(len(entry), SCAN_ENTRY_SIZE)
        raw = bytes([1]) + entry + bytes(9 * SCAN_ENTRY_SIZE) + b"\0"
        self.assertEqual(len(raw), SCAN_BLOCK_SIZE)
        parsed = parse_scan_block(raw)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].ssid, ssid)
        self.assertEqual(parsed[0].bssid, bssid)
        self.assertEqual(parsed[0].chanspec, 0x1806)
        self.assertEqual(parsed[0].rssi, -47)
        self.assertEqual(parsed[0].security, SECURITY_WPA2)

    def test_scan_count_zero(self) -> None:
        self.assertEqual(parse_scan_block(bytes(SCAN_BLOCK_SIZE)), ())

    def test_scan_rejects_wrong_length_and_count(self) -> None:
        for raw in (bytes(SCAN_BLOCK_SIZE - 1), bytes(SCAN_BLOCK_SIZE + 1)):
            with self.subTest(size=len(raw)):
                with self.assertRaises(WiFiFormatError):
                    parse_scan_block(raw)
        for count in (11, 255):
            with self.subTest(count=count):
                with self.assertRaisesRegex(WiFiFormatError, "count"):
                    parse_scan_block(bytes([count]) + bytes(SCAN_BLOCK_SIZE - 1))

    def test_scan_rejects_ssid_overflow(self) -> None:
        entry = bytearray(SCAN_ENTRY_SIZE)
        entry[1] = 33
        with self.assertRaisesRegex(WiFiFormatError, "SSID"):
            parse_scan_block(b"\x01" + entry + bytes(9 * SCAN_ENTRY_SIZE) + b"\0")

    def test_join_layout_without_chanspec(self) -> None:
        raw = build_join_params(b"OpenAP")
        self.assertEqual(len(raw), JOIN_PARAMS_SIZE)
        self.assertEqual(struct.unpack_from("<I", raw, 0), (len(b"OpenAP"),))
        self.assertEqual(raw[4:36], b"OpenAP".ljust(32, b"\0"))
        self.assertEqual(raw[36:42], BROADCAST_BSSID)
        self.assertEqual(struct.unpack_from("<H", raw, 42), (1,))
        self.assertEqual(struct.unpack_from("<i", raw, 44), (0,))
        self.assertEqual(raw[48:52], b"\0" * 4)

    def test_join_layout_with_chanspec(self) -> None:
        bssid = b"\x78\x4b\x87\x00\x00\x02"
        raw = build_join_params(b"A" * 32, bssid, 1, chanspec=0x1806)
        self.assertEqual(len(raw), 52)
        self.assertEqual(raw[4:36], b"A" * 32)
        self.assertEqual(raw[36:42], bssid)
        self.assertEqual(struct.unpack_from("<H", raw, 42), (1,))
        self.assertEqual(struct.unpack_from("<i", raw, 44), (1,))
        self.assertEqual(struct.unpack_from("<HH", raw, 48), (0x1806, 0))

    def test_join_rejects_bad_ssid_and_bssid(self) -> None:
        for ssid in (b"", b"A" * 33):
            with self.subTest(ssid_length=len(ssid)):
                with self.assertRaisesRegex(WiFiFormatError, "SSID"):
                    build_join_params(ssid)
        for bssid in (b"", b"12345", b"1234567"):
            with self.subTest(bssid_length=len(bssid)):
                with self.assertRaisesRegex(WiFiFormatError, "BSSID"):
                    build_join_params(b"AP", bssid)

    def test_join_rejects_bad_chanspec_count(self) -> None:
        for count in (-1, 2, 0x80000000):
            with self.subTest(count=count):
                with self.assertRaisesRegex(WiFiFormatError, "chanspec_num"):
                    build_join_params(b"AP", chanspec_num=count)
        for count in (True, 1.0):
            with self.subTest(count=count):
                with self.assertRaisesRegex(WiFiFormatError, "chanspec_num"):
                    build_join_params(b"AP", chanspec_num=count)

    def test_join_rejects_inconsistent_or_invalid_chanspec(self) -> None:
        with self.assertRaisesRegex(WiFiFormatError, "不能提供"):
            build_join_params(b"AP", chanspec_num=0, chanspec=6)
        with self.assertRaisesRegex(WiFiFormatError, "必须提供"):
            build_join_params(b"AP", chanspec_num=1)
        for chanspec in (-1, 0x10000, True):
            with self.subTest(chanspec=chanspec):
                with self.assertRaisesRegex(WiFiFormatError, "chanspec"):
                    build_join_params(b"AP", chanspec_num=1, chanspec=chanspec)

    def test_join_rejects_invalid_bssid_count(self) -> None:
        for count in (-1, 2, True):
            with self.subTest(count=count):
                with self.assertRaisesRegex(WiFiFormatError, "bssid_cnt"):
                    build_join_params(b"AP", bssid_cnt=count)


if __name__ == "__main__":
    unittest.main()
