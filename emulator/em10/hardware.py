"""Hardware 驱动接口、证据门禁与确定性模拟后端。

证据映射见 ``docs/hardware-evidence.md``。MMIO 偏移只来自
``E:\\code\\CNB\\EM10固件逆向`` 的社区静态/实机记录；模拟帧、AF 分数、
JPEG 载荷、USB 端点、Wi-Fi 扫描和 SD/NAND 内容均不是实机结果。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import hashlib
from typing import Iterable

from .errors import DeviceFault
from .memory import MmioDevice


class DriverId(str, Enum):
    SD = "sd"
    SENSOR = "sensor"
    ISP = "isp"
    AF = "af"
    JPEG = "jpeg"
    LENS = "lens"
    USB = "usb"
    WIFI = "wifi"
    NAND = "nand"


class BackendMode(str, Enum):
    SIMULATED = "simulated"
    REAL = "real"


class DriverState(str, Enum):
    BLOCKED = "blocked"
    SIMULATED = "simulated"


class EvidenceStrength(str, Enum):
    PUBLIC = "public-spec"
    COMMUNITY = "community-record"
    STATIC = "static-observation"
    DERIVED = "derived"
    MISSING = "missing"


@dataclass(frozen=True)
class Evidence:
    source: str
    strength: EvidenceStrength
    coverage: str
    limitation: str


EVIDENCE: dict[DriverId, Evidence] = {
    DriverId.SD: Evidence(
        "docs/01-hardware-baseline.md; docs/07-storage-usb-network.md",
        EvidenceStrength.PUBLIC,
        "SD/SDHC/SDXC and FAT32 product requirements",
        "No controller registers, timing, DMA or electrical evidence",
    ),
    DriverId.SENSOR: Evidence(
        "docs/31-lens-sensor-mechanics.md 31.2; docs/22-isp-engine-registers.md 22.5",
        EvidenceStrength.STATIC,
        "Sensor FE status, masks, VD, line counter and frame length",
        "Sensor model, sensor registers, CFA and output timing missing",
    ),
    DriverId.ISP: Evidence(
        "docs/22-isp-engine-registers.md 22.2-22.7",
        EvidenceStrength.STATIC,
        "IPU top-level registers, transfer status and JPEG decode DMA",
        "Complete module MMIO, descriptors and pipeline semantics missing",
    ),
    DriverId.AF: Evidence(
        "docs/31-lens-sensor-mechanics.md 31.6",
        EvidenceStrength.STATIC,
        "AF evaluator request/status/enable and IRQ 13",
        "Metric, thresholds, result meanings and timing missing",
    ),
    DriverId.JPEG: Evidence(
        "docs/22-isp-engine-registers.md 22.4",
        EvidenceStrength.STATIC,
        "Stream codec event, byte count, pointer and pitch registers",
        "Complete encoder configuration and real bitstream missing",
    ),
    DriverId.LENS: Evidence(
        "docs/31-lens-sensor-mechanics.md 31.4-31.5",
        EvidenceStrength.STATIC,
        "Lens request/reply records and TX packer MMIO fields",
        "Bus electricals, pulse units, limits and calibration missing",
    ),
    DriverId.USB: Evidence(
        "docs/32-usb-ptp-mtp.md 32.1-32.3",
        EvidenceStrength.STATIC,
        "VID/PID, MTP endpoints, PTP container and controller range",
        "Controller registers, descriptors, PHY and timing missing",
    ),
    DriverId.WIFI: Evidence(
        "docs/27-wifi-olnet-http.md 27.1-27.5",
        EvidenceStrength.STATIC,
        "BCM43362 identity, ioctl/iovar entries, scan and join records",
        "SDIO, firmware loading, calibration, power and stable control missing",
    ),
    DriverId.NAND: Evidence(
        "docs/29-nand-storage-update.md 29.2-29.5",
        EvidenceStrength.STATIC,
        "Geometry, Denali windows, physical routines and init sequence",
        "NAND model, manual semantics, ECC, BBM and recovery missing",
    ),
}


class RegisterAccess(Enum):
    READ = "read"
    WRITE = "write"
    READ_WRITE = "read-write"
    WRITE_ONE_TO_CLEAR = "write-one-to-clear"


@dataclass(frozen=True)
class RegisterSpec:
    offset: int
    access: RegisterAccess
    source: str


SENSOR_BASE = 0x9B000000
ISP_BASE = 0x9E000000
AF_BASE = 0x9B401000
JPEG_BASE = 0x99900000
LENS_BASE = 0x9BB00000
NAND_BASE = 0x98D00000
USB_BASE = 0x98F01000


def _specs(access: RegisterAccess, offsets: Iterable[int], source: str) -> tuple[RegisterSpec, ...]:
    return tuple(RegisterSpec(offset, access, source) for offset in offsets)


SENSOR_REGISTERS = (
    _specs(RegisterAccess.WRITE_ONE_TO_CLEAR, (0x004, 0x060), "31.2")
    + _specs(
        RegisterAccess.READ_WRITE,
        (0x008, 0x00C, 0x010, 0x014, 0x064, 0x068, 0x06C, 0x070),
        "31.2",
    )
    + _specs(
        RegisterAccess.READ,
        (
            0x600, 0x604, 0x3C8, 0x0E0, 0x0E4, 0x0EC, 0x0F0,
            0x468, 0x46C, 0x2C8, 0x2C4, 0x5A0, 0x0C4, 0x13C,
            0x158, 0x15C, 0x160, 0x164, 0x168, 0x16C,
            0x140, 0x144, 0x148, 0x14C, 0x150, 0x154,
            0x298, 0x29C, 0x2A0, 0x2A4,
        ),
        "31.2",
    )
)

ISP_REGISTERS = _specs(
    RegisterAccess.READ_WRITE,
    (
        0x000, 0x004, 0x008, 0x00C, 0x010, 0x014, 0x018, 0x01C,
        0x048, 0x050, 0x058, 0x05C, 0x078, 0x07C, 0x090, 0x094,
        0x098, 0x09C, 0x0A8, 0x0AC, 0x0B8, 0x0BC, 0x0C8, 0x0CC,
        0x0D8, 0x0DC, 0x0E8, 0x0EC, 0x9C20, 0xA020, 0x2700,
        0x2704, 0x2710, 0x2580, 0x258C, 0x2590, 0x2598,
    ),
    "22.2-22.3",
) + _specs(
    RegisterAccess.WRITE_ONE_TO_CLEAR,
    (0x068, 0x06C, 0x070, 0x074, 0x9C24, 0xA024),
    "22.2",
) + _specs(RegisterAccess.READ, (0x2540,), "22.3")

AF_REGISTERS = _specs(RegisterAccess.READ, (0x010, 0x0C0, 0x0C4, 0x0C8, 0x0CC, 0x0D0, 0x0D4, 0x0D8, 0x0DC, 0x0E0), "31.6") + _specs(
    RegisterAccess.WRITE_ONE_TO_CLEAR, (0x018,), "31.6"
) + _specs(RegisterAccess.READ_WRITE, (0x414,), "31.6")

JPEG_REGISTERS = _specs(RegisterAccess.WRITE, (0x000,), "22.4") + _specs(
    RegisterAccess.READ_WRITE,
    (
        0x004, 0x008, 0x1000, 0x1004, 0x100C, 0x1014, 0x1028,
        0x102C, 0x1060, 0x1064, 0x1068, 0x1070, 0x1074, 0x1078,
    ),
    "22.4",
) + _specs(RegisterAccess.WRITE_ONE_TO_CLEAR, (0x1008,), "22.4") + _specs(
    RegisterAccess.READ, (0x1020, 0x1024, 0x1058, 0x105C), "22.4"
)

LENS_REGISTERS = _specs(
    RegisterAccess.READ,
    (0x00C, 0x038, 0x044, 0x050, 0x158, 0x168, 0x16C, 0x180),
    "31.5",
)

NAND_REGISTERS = _specs(
    RegisterAccess.READ,
    (
        0x0018, 0x0038, 0x003C, 0x004C, 0x0054, 0x0058, 0x005C,
        0x0060, 0x0064, 0x006C, 0x007C, 0x0080, 0x0084, 0x0088,
        0x008C, 0x0094, 0x00A8, 0x0104, 0x0108, 0x1104, 0x1114,
        0x1124, 0x1134, 0x1800, 0x1804,
    ),
    "29.3",
)


@dataclass(frozen=True)
class DriverRegion:
    driver: DriverId
    base: int
    size: int
    registers: tuple[RegisterSpec, ...]


REGIONS: dict[DriverId, DriverRegion] = {
    DriverId.SENSOR: DriverRegion(DriverId.SENSOR, SENSOR_BASE, 0x1000, SENSOR_REGISTERS),
    DriverId.ISP: DriverRegion(DriverId.ISP, ISP_BASE, 0x10000, ISP_REGISTERS),
    DriverId.AF: DriverRegion(DriverId.AF, AF_BASE, 0x1000, AF_REGISTERS),
    DriverId.JPEG: DriverRegion(DriverId.JPEG, JPEG_BASE, 0x2000, JPEG_REGISTERS),
    DriverId.LENS: DriverRegion(DriverId.LENS, LENS_BASE, 0x1000, LENS_REGISTERS),
    DriverId.NAND: DriverRegion(DriverId.NAND, NAND_BASE, 0x1800, NAND_REGISTERS),
}

CAPABILITIES: dict[DriverId, int] = {
    DriverId.SD: 0x00000001,
    DriverId.SENSOR: 0x00000002,
    DriverId.ISP: 0x00000004,
    DriverId.AF: 0x00000008,
    DriverId.JPEG: 0x00000010,
    DriverId.LENS: 0x00000020,
    DriverId.USB: 0x00000040,
    DriverId.WIFI: 0x00000080,
    DriverId.NAND: 0x00000100,
}


@dataclass(frozen=True)
class DriverResult:
    state: DriverState
    code: str
    detail: str
    actual: int = 0

    @property
    def ok(self) -> bool:
        return self.state == DriverState.SIMULATED


class EvidenceMissing(DeviceFault):
    """真实后端缺少证据或被安全策略阻塞。"""


class HardwareDriver:
    """统一驱动门禁。真实后端永不调用注入的 MMIO 回调。"""

    def __init__(self, driver: DriverId, mode: BackendMode = BackendMode.SIMULATED) -> None:
        self.driver = driver
        self.mode = mode
        self.state = DriverState.BLOCKED
        self.detail = "not initialized"
        self.registers: dict[int, int] = {}

    def init(self) -> DriverResult:
        if self.mode == BackendMode.REAL:
            self.state = DriverState.BLOCKED
            self.detail = EVIDENCE[self.driver].limitation
            return DriverResult(self.state, "evidence-missing", self.detail)
        self.state = DriverState.SIMULATED
        self.detail = "deterministic simulation only"
        return DriverResult(self.state, "simulated", self.detail)

    def read_register(self, address: int, size: int = 4) -> int:
        if self.mode == BackendMode.REAL:
            raise EvidenceMissing(EVIDENCE[self.driver].limitation)
        if self.state != DriverState.SIMULATED:
            raise EvidenceMissing("driver is not initialized")
        region = REGIONS.get(self.driver)
        if region is None:
            raise EvidenceMissing(f"{self.driver.value} has no evidenced register map")
        if size != 4:
            raise EvidenceMissing("only evidenced 32-bit register accesses are allowed")
        if not region.base <= address < region.base + region.size:
            raise EvidenceMissing(f"address 0x{address:08X} is outside {self.driver.value}")
        offset = address - region.base
        spec = next((item for item in region.registers if item.offset == offset), None)
        if spec is None or spec.access == RegisterAccess.WRITE:
            raise EvidenceMissing(f"unevidenced or write-only offset 0x{offset:03X}")
        return self.registers.get(offset, 0)

    def write_register(self, address: int, value: int, size: int = 4) -> None:
        if self.mode == BackendMode.REAL:
            raise EvidenceMissing(EVIDENCE[self.driver].limitation)
        if self.state != DriverState.SIMULATED:
            raise EvidenceMissing("driver is not initialized")
        region = REGIONS.get(self.driver)
        if region is None:
            raise EvidenceMissing(f"{self.driver.value} has no evidenced register map")
        if size != 4 or not 0 <= value <= 0xFFFFFFFF:
            raise EvidenceMissing("register writes require a 32-bit value")
        if not region.base <= address < region.base + region.size:
            raise EvidenceMissing(f"address 0x{address:08X} is outside {self.driver.value}")
        offset = address - region.base
        spec = next((item for item in region.registers if item.offset == offset), None)
        if spec is None or spec.access == RegisterAccess.READ:
            raise EvidenceMissing(f"unevidenced or read-only offset 0x{offset:03X}")
        if self.driver in (DriverId.LENS, DriverId.NAND):
            raise EvidenceMissing("actuator and NAND writes are disabled by the safety policy")
        if spec.access == RegisterAccess.WRITE_ONE_TO_CLEAR:
            self.registers[offset] = self.registers.get(offset, 0) & ~value
        else:
            self.registers[offset] = value


class HardwareMmio(MmioDevice):
    """把已证据化的寄存器区域接入开发模拟器 Memory。"""

    def __init__(self, drivers: Iterable[DriverId] = tuple(REGIONS)) -> None:
        self.drivers = {driver: HardwareDriver(driver) for driver in drivers}
        for driver in self.drivers.values():
            driver.init()

    def mmio_regions(self) -> tuple[tuple[int, int], ...]:
        return tuple(
            (REGIONS[driver].base, REGIONS[driver].size)
            for driver in self.drivers
            if driver in REGIONS
        )

    def _locate(self, address: int, size: int) -> tuple[HardwareDriver, int]:
        if size != 4:
            raise DeviceFault("hardware MMIO only supports evidenced 32-bit accesses")
        for driver in self.drivers.values():
            region = REGIONS.get(driver.driver)
            if region is not None and region.base <= address < region.base + region.size:
                return driver, address - region.base
        raise DeviceFault(f"未映射 hardware MMIO 0x{address:08X}")

    def read(self, address: int, size: int) -> int:
        driver, _offset = self._locate(address, size)
        return driver.read_register(address, size)

    def write(self, address: int, size: int, value: int) -> None:
        driver, _offset = self._locate(address, size)
        driver.write_register(address, value, size)


def pack_bayer12_row(samples: Iterable[int], width: int) -> bytes:
    """按资料中的 10 photosites/16 bytes 布局打包一行 12-bit 样本。"""
    values = list(samples)
    if width <= 0 or len(values) != width:
        raise ValueError("sample count must equal positive width")
    if any(not 0 <= value <= 0xFFF for value in values):
        raise ValueError("12-bit samples must be in 0..4095")
    result = bytearray()
    for start in range(0, width, 10):
        group = values[start : start + 10]
        for index in range(0, len(group), 2):
            first = group[index]
            second = group[index + 1] if index + 1 < len(group) else 0
            result.extend((first & 0xFF, ((first >> 8) & 0x0F) | ((second & 0x0F) << 4), (second >> 4) & 0xFF))
        result.extend(b"\0" * (16 - len(result) % 16))
    return bytes(result)


def unpack_bayer12_row(data: bytes, width: int) -> tuple[int, ...]:
    if width <= 0 or len(data) != ((width + 9) // 10) * 16:
        raise ValueError("packed row length does not match width")
    values: list[int] = []
    for group_start in range(0, len(data), 16):
        for pair in range(0, 15, 3):
            b0, b1, b2 = data[group_start + pair : group_start + pair + 3]
            values.append(b0 | ((b1 & 0x0F) << 8))
            values.append((b1 >> 4) | (b2 << 4))
    return tuple(values[:width])


@dataclass(frozen=True)
class SyntheticFrame:
    frame_id: int
    width: int
    height: int
    format: str
    cfa_phase: str
    data: bytes


class SensorSimulator:
    def __init__(self) -> None:
        self.frame_id = 0

    def capture(self, width: int = 4, height: int = 4) -> SyntheticFrame:
        if not 1 <= width <= 4096 or not 1 <= height <= 4096:
            raise ValueError("synthetic frame dimensions are out of range")
        self.frame_id += 1
        rows = []
        for y in range(height):
            samples = ((x * 257 + y * 131 + self.frame_id * 17) & 0xFFF for x in range(width))
            rows.append(pack_bayer12_row(samples, width))
        return SyntheticFrame(
            self.frame_id,
            width,
            height,
            "bayer12-packed",
            "synthetic-unknown",
            b"".join(rows),
        )


def raw12_to_yuv422(frame: SyntheticFrame) -> bytes:
    """确定性合成 RAW→YUV422，不声称复现 TruePic 色彩科学。"""
    if frame.format != "bayer12-packed":
        raise ValueError("only synthetic packed Bayer12 is supported")
    if frame.width % 2:
        raise ValueError("synthetic YUV422 conversion requires even width")
    row_bytes = ((frame.width + 9) // 10) * 16
    if len(frame.data) != row_bytes * frame.height:
        raise ValueError("frame size does not match geometry")
    output = bytearray()
    for y in range(frame.height):
        row = unpack_bayer12_row(frame.data[y * row_bytes : (y + 1) * row_bytes], frame.width)
        for x in range(0, frame.width, 2):
            y0 = 16 + ((row[x] * 219) // 4095)
            y1 = 16 + ((row[x + 1] * 219) // 4095) if x + 1 < frame.width else y0
            output.extend((y0, 128, y1, 128))
    return bytes(output)


@dataclass(frozen=True)
class AfResult:
    score: int
    locked: bool
    frame_id: int


class AfSimulator:
    def __init__(self, threshold: int = 128) -> None:
        if not 0 <= threshold <= 0xFFFF:
            raise ValueError("AF threshold is out of range")
        self.threshold = threshold

    def evaluate(self, yuv422: bytes, width: int, height: int, frame_id: int) -> AfResult:
        if width <= 0 or height <= 0 or len(yuv422) != width * height * 2:
            raise ValueError("YUV422 size does not match geometry")
        luma = []
        for index in range(width * height):
            row, column = divmod(index, width)
            offset = row * width * 2 + (column // 2) * 4 + (column & 1) * 2
            luma.append(yuv422[offset])
        mean = sum(luma) // len(luma)
        variance = sum((value - mean) ** 2 for value in luma) // len(luma)
        score = min(0xFFFF, variance)
        return AfResult(score, score >= self.threshold, frame_id)


@dataclass(frozen=True)
class JpegResult:
    payload: bytes
    quality: int
    encoding: str


class JpegSimulator:
    def encode(self, data: bytes, quality: int = 90) -> JpegResult:
        if not isinstance(data, bytes) or not data:
            raise ValueError("JPEG input must be non-empty bytes")
        if not 1 <= quality <= 100:
            raise ValueError("JPEG quality must be in 1..100")
        digest = hashlib.sha256(bytes((quality,)) + data).digest()
        payload = b"\xff\xd8EM10SIMJPEG" + digest + b"\xff\xd9"
        return JpegResult(payload, quality, "synthetic-non-decodable")


class LensSimulator:
    """抽象位置模型；steps 不是硬件脉冲或物理距离。"""

    def __init__(self, minimum: int = -1000, maximum: int = 1000) -> None:
        if minimum > maximum:
            raise ValueError("lens simulation bounds are invalid")
        self.minimum = minimum
        self.maximum = maximum
        self.position = 0

    def move(self, steps: int) -> int:
        if not isinstance(steps, int) or isinstance(steps, bool):
            raise ValueError("lens steps must be an integer")
        self.position = max(self.minimum, min(self.maximum, self.position + steps))
        return self.position

    def stop(self) -> int:
        return self.position


class UsbSimulator:
    def __init__(self) -> None:
        self.endpoints: dict[int, list[bytes]] = {}
        self.configured = False
        self.product_id: int | None = None

    def init(self, vendor_id: int = 0x07B4, product_id: int = 0x012F) -> None:
        if vendor_id != 0x07B4 or product_id not in (0x012E, 0x012F):
            raise ValueError("unsupported simulated USB identity")
        self.configured = True
        self.product_id = product_id
        self.endpoints = {0x01: [], 0x82: []} if product_id == 0x012F else {}

    def queue(self, endpoint: int, data: bytes) -> None:
        if not self.configured or endpoint not in self.endpoints:
            raise ValueError("USB endpoint is not configured")
        if not isinstance(data, bytes):
            raise ValueError("USB transfer data must be bytes")
        self.endpoints[endpoint].append(data)

    def complete(self, endpoint: int) -> bytes:
        if endpoint not in self.endpoints or not self.endpoints[endpoint]:
            raise ValueError("USB endpoint has no queued transfer")
        return self.endpoints[endpoint].pop(0)


class WifiSimulator:
    def __init__(self) -> None:
        self.ap: tuple[str, int] | None = None
        self.station: str | None = None
        self.scan_results: tuple[tuple[str, bytes, int, int], ...] = ()

    def open_ap(self, ssid: str, channel: int = 6) -> None:
        if not 1 <= len(ssid.encode("utf-8")) <= 32 or not 1 <= channel <= 14:
            raise ValueError("invalid simulated AP configuration")
        self.ap = (ssid, channel)

    def scan(self) -> tuple[tuple[str, bytes, int, int], ...]:
        return self.scan_results

    def open_station(self, ssid: str, passphrase: str | None = None) -> None:
        if not 1 <= len(ssid.encode("utf-8")) <= 32:
            raise ValueError("invalid simulated station SSID")
        if passphrase is not None:
            raise ValueError("WPA/WPA2 station behavior is not simulated")
        self.station = ssid

    def disconnect(self) -> None:
        self.station = None


class SdSimulator:
    SECTOR_SIZE = 512

    def __init__(self, sector_count: int = 65536, *, read_only: bool = False) -> None:
        if sector_count <= 0:
            raise ValueError("sector count must be positive")
        self.sector_count = sector_count
        self.read_only = read_only
        self._sectors: dict[int, bytes] = {}
        self.present = True
        self.fail_next: str | None = None

    def _check(self, lba: int, sectors: int, *, write: bool = False) -> None:
        if not self.present:
            raise DeviceFault("no-media")
        if (
            isinstance(lba, bool)
            or not isinstance(lba, int)
            or isinstance(sectors, bool)
            or not isinstance(sectors, int)
        ):
            raise DeviceFault("invalid-lba")
        if sectors <= 0 or lba < 0 or lba + sectors > self.sector_count:
            raise DeviceFault("out-of-range")
        if write and self.read_only:
            raise DeviceFault("read-only")
        if self.fail_next == "io":
            self.fail_next = None
            raise DeviceFault("io")

    def read(self, lba: int, sectors: int = 1) -> bytes:
        self._check(lba, sectors)
        return b"".join(self._sectors.get(index, bytes(self.SECTOR_SIZE)) for index in range(lba, lba + sectors))

    def write(self, lba: int, data: bytes) -> None:
        if len(data) % self.SECTOR_SIZE:
            raise DeviceFault("unaligned write")
        sectors = len(data) // self.SECTOR_SIZE
        self._check(lba, sectors, write=True)
        for index in range(sectors):
            self._sectors[lba + index] = data[index * self.SECTOR_SIZE : (index + 1) * self.SECTOR_SIZE]

    def flush(self) -> None:
        if not self.present:
            raise DeviceFault("no-media")


class NandSimulator:
    PAGE_SIZE = 2048
    SPARE_SIZE = 128
    PAGE_STRIDE = PAGE_SIZE + SPARE_SIZE
    PAGES_PER_BLOCK = 64
    BLOCK_SIZE = PAGE_SIZE * PAGES_PER_BLOCK
    BLOCK_COUNT = 2048

    def __init__(self) -> None:
        self._pages: dict[int, bytearray] = {}
        self.bad_blocks: set[int] = set()
        self.erased_blocks: set[int] = set()

    def _index(self, block: int, page: int) -> int:
        if (
            isinstance(block, bool)
            or not isinstance(block, int)
            or isinstance(page, bool)
            or not isinstance(page, int)
        ):
            raise DeviceFault("invalid-index")
        if not 0 <= block < self.BLOCK_COUNT or not 0 <= page < self.PAGES_PER_BLOCK:
            raise DeviceFault("out-of-range")
        if block in self.bad_blocks:
            raise DeviceFault("bad-block")
        return block * self.PAGES_PER_BLOCK + page

    def _page(self, index: int) -> bytearray:
        page = self._pages.get(index)
        if page is None:
            page = bytearray(b"\xFF" * self.PAGE_STRIDE)
            self._pages[index] = page
        return page

    def read_page(self, block: int, page: int) -> tuple[bytes, bytes]:
        index = self._index(block, page)
        raw = self._page(index)
        return bytes(raw[: self.PAGE_SIZE]), bytes(raw[self.PAGE_SIZE :])

    def write_page(self, block: int, page: int, main: bytes, spare: bytes) -> None:
        index = self._index(block, page)
        if len(main) != self.PAGE_SIZE or len(spare) != self.SPARE_SIZE:
            raise DeviceFault("invalid-page-size")
        if block not in self.erased_blocks:
            raise DeviceFault("block-not-erased")
        raw = self._page(index)
        raw[: self.PAGE_SIZE] = bytes(left & right for left, right in zip(raw[: self.PAGE_SIZE], main))
        raw[self.PAGE_SIZE :] = bytes(left & right for left, right in zip(raw[self.PAGE_SIZE :], spare))

    def erase_block(self, block: int) -> None:
        if isinstance(block, bool) or not isinstance(block, int):
            raise DeviceFault("invalid-index")
        if not 0 <= block < self.BLOCK_COUNT:
            raise DeviceFault("out-of-range")
        if block in self.bad_blocks:
            raise DeviceFault("bad-block")
        for page in range(self.PAGES_PER_BLOCK):
            self._pages[block * self.PAGES_PER_BLOCK + page] = bytearray(b"\xFF" * self.PAGE_STRIDE)
        self.erased_blocks.add(block)


@dataclass(frozen=True)
class BackendReport:
    drivers: dict[str, str]
    hardware_verified: bool
    flash_ready: bool


class HardwareBackend:
    """组合模拟后端；真实模式只返回 blocked/evidence-missing。"""

    def __init__(self, mode: BackendMode = BackendMode.SIMULATED) -> None:
        self._mode = mode
        self.drivers = {driver: HardwareDriver(driver, mode) for driver in DriverId}
        self.results = {driver: driver_obj.init() for driver, driver_obj in self.drivers.items()}
        if mode == BackendMode.SIMULATED:
            self.sensor = SensorSimulator()
            self.af = AfSimulator()
            self.jpeg = JpegSimulator()
            self.lens = LensSimulator()
            self.usb = UsbSimulator()
            self.wifi = WifiSimulator()
            self.sd = SdSimulator()
            self.nand = NandSimulator()
        else:
            self.sensor = None
            self.af = None
            self.jpeg = None
            self.lens = None
            self.usb = None
            self.wifi = None
            self.sd = None
            self.nand = None

    @property
    def mode(self) -> BackendMode:
        return self._mode

    def require_simulated(self, driver: DriverId) -> None:
        result = self.results[driver]
        if self.mode != BackendMode.SIMULATED or self.drivers[driver].mode != self.mode:
            raise EvidenceMissing(EVIDENCE[driver].limitation)
        if not result.ok:
            raise EvidenceMissing(result.detail)

    def capture(self, width: int = 4, height: int = 4) -> SyntheticFrame:
        self.require_simulated(DriverId.SENSOR)
        return self.sensor.capture(width, height)

    def process(self, frame: SyntheticFrame) -> bytes:
        self.require_simulated(DriverId.ISP)
        return raw12_to_yuv422(frame)

    def autofocus(self, yuv422: bytes, width: int, height: int, frame_id: int) -> AfResult:
        self.require_simulated(DriverId.AF)
        return self.af.evaluate(yuv422, width, height, frame_id)

    def encode_jpeg(self, data: bytes, quality: int = 90) -> JpegResult:
        self.require_simulated(DriverId.JPEG)
        return self.jpeg.encode(data, quality)

    def move_lens(self, steps: int) -> int:
        self.require_simulated(DriverId.LENS)
        return self.lens.move(steps)

    def init_usb(self, vendor_id: int = 0x07B4, product_id: int = 0x012F) -> None:
        self.require_simulated(DriverId.USB)
        self.usb.init(vendor_id, product_id)

    def usb_queue(self, endpoint: int, data: bytes) -> None:
        self.require_simulated(DriverId.USB)
        self.usb.queue(endpoint, data)

    def usb_complete(self, endpoint: int) -> bytes:
        self.require_simulated(DriverId.USB)
        return self.usb.complete(endpoint)

    def wifi_open_ap(self, ssid: str, channel: int = 6) -> None:
        self.require_simulated(DriverId.WIFI)
        self.wifi.open_ap(ssid, channel)

    def wifi_scan(self) -> tuple[tuple[str, bytes, int, int], ...]:
        self.require_simulated(DriverId.WIFI)
        return self.wifi.scan()

    def wifi_open_station(self, ssid: str, passphrase: str | None = None) -> None:
        self.require_simulated(DriverId.WIFI)
        self.wifi.open_station(ssid, passphrase)

    def sd_read(self, lba: int, sectors: int = 1) -> bytes:
        self.require_simulated(DriverId.SD)
        return self.sd.read(lba, sectors)

    def sd_write(self, lba: int, data: bytes) -> None:
        self.require_simulated(DriverId.SD)
        self.sd.write(lba, data)

    def nand_read_page(self, block: int, page: int) -> tuple[bytes, bytes]:
        self.require_simulated(DriverId.NAND)
        return self.nand.read_page(block, page)

    def nand_write_page(self, block: int, page: int, main: bytes, spare: bytes) -> None:
        self.require_simulated(DriverId.NAND)
        self.nand.write_page(block, page, main, spare)

    def nand_erase_block(self, block: int) -> None:
        self.require_simulated(DriverId.NAND)
        self.nand.erase_block(block)

    def report(self) -> BackendReport:
        return BackendReport(
            {driver.value: result.state.value for driver, result in self.results.items()},
            hardware_verified=False,
            flash_ready=False,
        )
