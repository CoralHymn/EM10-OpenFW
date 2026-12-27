"""EM10 开发相机模型。

DCON、FE 和 Timer/GPIO 的地址与状态位取自项目逆向资料；传感器像素、
AF、JPEG 和镜头动作是确定性的合成模型，不代表实机时序或图像科学。
"""

from __future__ import annotations

from enum import IntEnum
from pathlib import Path

from .errors import DeviceFault, MemoryFault
from .frame import frame_hash, write_png
from .memory import Memory, MmioDevice
from .scenario import CameraScenario, key_name
from .text import render_text

DCON_BASE = 0x9C000000
FE_BASE = 0x9B000000
CAMERA_BASE = 0x9F000000
CAMERA_MMIO_SIZE = 0x1000

DISPLAY_WIDTH = 720
DISPLAY_HEIGHT = 480
OSD_STRIDE = 896
PICTURE_PITCH = 1600
PICTURE_ADDRESS = 0xBDB00000
OSD_ADDRESS = 0xBDA00000

CAMERA_CONTROL = 0x00
CAMERA_STATUS = 0x04
CAMERA_KEY_STATUS = 0x08
CAMERA_KEY_CODE = 0x0C
CAMERA_FRAME_COUNT = 0x10
CAMERA_CAPTURE_COUNT = 0x14
CAMERA_WIDTH = 0x18
CAMERA_HEIGHT = 0x1C
CAMERA_EXPOSURE = 0x20
CAMERA_FOCUS = 0x24
CAMERA_SCENE = 0x28
CAMERA_FRAME_HASH = 0x2C
CAMERA_LAST_CAPTURE_HASH = 0x30
CAMERA_PICTURE_ADDRESS = 0x34
CAMERA_OSD_ADDRESS = 0x38
CAMERA_STATE = 0x3C
CAMERA_CYCLES = 0x40
CAMERA_VERSION = 0x44
CAMERA_FOCUS_STATUS = 0x48
CAMERA_CAPTURE_STATUS = 0x4C
CAMERA_STORAGE_STATUS = 0x50
CAMERA_BATTERY = 0x54
CAMERA_LAST_KEY = 0x58
CAMERA_FRAME_RATE = 0x5C
CAMERA_PICTURE_FORMAT = 0x60
CAMERA_OSD_FORMAT = 0x64
CAMERA_FRAME_READY = 0x68
CAMERA_CAPTURE_READY = 0x6C
CAMERA_DEBUG = 0x70

DCON_REGISTERS = {0x00C, 0x014, 0x030, 0x038, 0x03C, 0x044, 0x048, 0x04C, 0x0A4, 0x0AC}
FE_REGISTERS = {0x004, 0x010, 0x060, 0x0C4, 0x5A0}

CTRL_ENABLE = 0x00000001
CTRL_PREVIEW = 0x00000002
CTRL_CAPTURE = 0x00000004
CTRL_PLAYBACK = 0x00000008
CTRL_STOP = 0x80000000

STATUS_READY = 0x00000001
STATUS_PREVIEW = 0x00000002
STATUS_FOCUSING = 0x00000004
STATUS_CAPTURING = 0x00000008
STATUS_PLAYBACK = 0x00000010
STATUS_ERROR = 0x80000000

KEY_STATUS_PENDING = 0x00000001
KEY_STATUS_PRESSED = 0x00000002

FOCUS_IDLE = 0
FOCUS_BUSY = 1
FOCUS_LOCKED = 2
CAPTURE_IDLE = 0
CAPTURE_BUSY = 1
CAPTURE_DONE = 2

STORAGE_READY = 0x00000001
STORAGE_ERROR = 0x80000000

FE_VD = 1 << 25
CAMERA_ABI_VERSION = 0x00020000
PICTURE_FORMAT_YUV422 = 0x0302
OSD_FORMAT_INDEXED8 = 1


class CameraState(IntEnum):
    OFF = 0
    IDLE = 1
    PREVIEW = 2
    FOCUSING = 3
    CAPTURING = 4
    PLAYBACK = 5
    ERROR = 0x80000000


PALETTE: tuple[tuple[int, int, int, int], ...] = (
    (0, 0, 0, 0),
    (255, 255, 255, 255),
    (0, 0, 0, 255),
    (0, 255, 0, 255),
    (255, 165, 0, 255),
    (0, 128, 255, 255),
    (160, 80, 255, 255),
    (255, 0, 0, 255),
    (128, 128, 128, 255),
    (32, 32, 32, 255),
    (0, 0, 0, 255),
    (0, 0, 0, 255),
    (0, 0, 0, 255),
    (0, 0, 0, 255),
    (0, 0, 0, 255),
    (0, 0, 0, 255),
) + tuple((index * 2, index * 2, index * 2, 255) for index in range(16, 128))


def _clamp(value: int) -> int:
    return 0 if value < 0 else 255 if value > 255 else value


def _rgb_to_yuv(red: int, green: int, blue: int) -> tuple[int, int, int]:
    y = (77 * red + 150 * green + 29 * blue + 128) >> 8
    cb = ((-43 * red - 85 * green + 128 * blue + 128) >> 8) + 128
    cr = ((128 * red - 107 * green - 21 * blue + 128) >> 8) + 128
    return _clamp(y), _clamp(cb), _clamp(cr)


def _yuv_to_rgb(y: int, cb: int, cr: int) -> tuple[int, int, int]:
    cb -= 128
    cr -= 128
    red = y + ((cr * 1402) >> 10)
    green = y - ((cb * 344 + cr * 714) >> 10)
    blue = y + ((cb * 1772) >> 10)
    return _clamp(red), _clamp(green), _clamp(blue)


class CameraDevice(MmioDevice):
    """DCON + FE + 项目自定义相机控制块的开发模型。"""

    def __init__(self, scenario: CameraScenario | None = None, *, storage: object | None = None) -> None:
        self.scenario = scenario or CameraScenario()
        self.storage = storage
        self._memory: Memory | None = None
        self._dcon: dict[int, int] = {}
        self._fe: dict[int, int] = {}
        self._control = 0
        self._key_queue: list[tuple[int, bool]] = []
        self._last_key = 0
        self._event_index = 0
        self._event_log: list[dict[str, object]] = []
        self._transitions: list[dict[str, object]] = []
        self._next_frame = self.scenario.frame_interval
        self._capture_due: int | None = None
        self._overlay_ready = False
        self._preview_overlay_saved = False
        self._base_scenes: dict[int, bytes] = {}
        self._last_capture_yuv: bytes | None = None
        self._last_capture_rgb: bytes | None = None
        self.current_rgb: bytes | None = None
        self.snapshots: dict[str, bytes] = {}
        self.cycles = 0
        self.frame_count = 0
        self.capture_count = 0
        self.state = CameraState.OFF
        self.enabled = False
        self.error = False
        self.exposure = self.scenario.exposure
        self.focus = self.scenario.focus
        self.scene = self.scenario.scene
        self.picture_address = PICTURE_ADDRESS
        self.osd_address = OSD_ADDRESS
        self.frame_hash_value = 0
        self.last_capture_hash = 0
        self.focus_status = FOCUS_IDLE
        self.capture_status = CAPTURE_IDLE
        self.last_capture_file: str | None = None
        self.storage_error: str | None = None

    @staticmethod
    def mmio_regions() -> tuple[tuple[int, int], ...]:
        return (
            (DCON_BASE, CAMERA_MMIO_SIZE),
            (FE_BASE, CAMERA_MMIO_SIZE),
            (CAMERA_BASE, CAMERA_MMIO_SIZE),
        )

    def bind(self, memory: Memory) -> None:
        self._memory = memory
        try:
            memory.read_block(self.picture_address, PICTURE_PITCH * DISPLAY_HEIGHT)
            memory.read_block(self.osd_address, OSD_STRIDE * DISPLAY_HEIGHT)
        except MemoryFault as error:
            raise DeviceFault(f"相机帧缓冲未映射：{error}") from error
        self._dcon = {
            0x030: 0,
            0x038: 0,
            0x03C: self.picture_address,
            0x044: self.osd_address,
            0x048: 0,
            0x04C: 0,
            0x0A4: DISPLAY_WIDTH,
            0x0AC: DISPLAY_HEIGHT,
            0x00C: 0,
            0x014: 0,
        }
        self._fe = {0x004: 0, 0x060: 0, 0x010: 0, 0x0C4: DISPLAY_HEIGHT - 1}

    def read(self, address: int, size: int) -> int:
        if size != 4:
            raise DeviceFault("相机设备只支持 32 位访问")
        if DCON_BASE <= address < DCON_BASE + CAMERA_MMIO_SIZE:
            offset = address - DCON_BASE
            if offset not in DCON_REGISTERS:
                raise DeviceFault(f"不支持的 DCON 寄存器 0x{offset:03X}")
            return self._dcon.get(offset, 0)
        if FE_BASE <= address < FE_BASE + CAMERA_MMIO_SIZE:
            offset = address - FE_BASE
            if offset not in FE_REGISTERS:
                raise DeviceFault(f"不支持的 FE 寄存器 0x{offset:03X}")
            if offset == 0x5A0:
                return self._fe_line()
            return self._fe.get(offset, 0)
        if CAMERA_BASE <= address < CAMERA_BASE + CAMERA_MMIO_SIZE:
            return self._read_camera(address - CAMERA_BASE)
        raise DeviceFault(f"地址 0x{address:08X} 不属于相机设备")

    def write(self, address: int, size: int, value: int) -> None:
        if size != 4:
            raise DeviceFault("相机设备只支持 32 位访问")
        value &= 0xFFFFFFFF
        if DCON_BASE <= address < DCON_BASE + CAMERA_MMIO_SIZE:
            offset = address - DCON_BASE
            if offset not in DCON_REGISTERS:
                raise DeviceFault(f"不支持的 DCON 寄存器 0x{offset:03X}")
            if offset == 0x014:
                self._dcon[offset] = self._dcon.get(offset, 0) & ~value
            else:
                self._dcon[offset] = value
            return
        if FE_BASE <= address < FE_BASE + CAMERA_MMIO_SIZE:
            offset = address - FE_BASE
            if offset not in FE_REGISTERS:
                raise DeviceFault(f"不支持的 FE 寄存器 0x{offset:03X}")
            if offset in (0x004, 0x060):
                self._fe[offset] = self._fe.get(offset, 0) & ~value
            else:
                self._fe[offset] = value
            return
        if CAMERA_BASE <= address < CAMERA_BASE + CAMERA_MMIO_SIZE:
            self._write_camera(address - CAMERA_BASE, value)
            return
        raise DeviceFault(f"地址 0x{address:08X} 不属于相机设备")

    def advance(self, cycles: int) -> None:
        if cycles < 0:
            raise ValueError("cycles 不能为负数")
        self.cycles += cycles
        self._process_events()
        if self._capture_due is not None and self.cycles >= self._capture_due:
            if self.state == CameraState.FOCUSING:
                self.focus_status = FOCUS_LOCKED
                self._set_state(CameraState.CAPTURING)
                self._capture_due = self.cycles + self.scenario.capture_cycles
            elif self.state == CameraState.CAPTURING:
                self._complete_capture()
        while self.cycles >= self._next_frame:
            self._next_frame += self.scenario.frame_interval
            self._frame_tick()

    def inject_key(self, code: int, pressed: bool = True) -> None:
        key_name(code)
        self._key_queue.append((code, pressed))
        self._last_key = code
        self._event_log.append(
            {"cycle": self.cycles, "code": code, "key": key_name(code), "pressed": pressed}
        )

    def draw_text(
        self,
        text: str,
        *,
        x: int = 8,
        y: int = 8,
        color: int = 1,
        scale: int = 1,
    ) -> None:
        """把项目最小字体合成到 OSD，不改写拍摄用 picture plane。"""
        if self._memory is None:
            raise DeviceFault("相机设备未绑定内存")
        pixels = render_text(
            text,
            DISPLAY_WIDTH,
            DISPLAY_HEIGHT,
            x=x,
            y=y,
            color=color,
            scale=scale,
        )
        for row in range(DISPLAY_HEIGHT):
            start = row * DISPLAY_WIDTH
            visible = pixels[start : start + DISPLAY_WIDTH]
            if not any(visible):
                continue
            current = bytearray(
                self._memory.read_block(self.osd_address + row * OSD_STRIDE, DISPLAY_WIDTH)
            )
            for column, value in enumerate(visible):
                if value:
                    current[column] = value
            self._memory.write_block(
                self.osd_address + row * OSD_STRIDE,
                bytes(current[:DISPLAY_WIDTH]),
            )
        self._overlay_ready = True
        if self.state == CameraState.PREVIEW:
            self._compose_frame()
            self.snapshots["preview"] = self.current_rgb or b""
            self._preview_overlay_saved = True

    def export_snapshots(self, directory: Path) -> dict[str, str]:
        directory.mkdir(parents=True, exist_ok=True)
        exported: dict[str, str] = {}
        for label, rgb in sorted(self.snapshots.items()):
            path = directory / f"{label}.png"
            write_png(path, DISPLAY_WIDTH, DISPLAY_HEIGHT, rgb)
            exported[label] = path.name
        return exported

    def result(self) -> dict[str, object]:
        return {
            "enabled": self.enabled,
            "state": self.state.name.lower(),
            "cycles": self.cycles,
            "frames": self.frame_count,
            "captures": self.capture_count,
            "frame_hash": f"0x{self.frame_hash_value:08X}",
            "last_capture_hash": f"0x{self.last_capture_hash:08X}",
            "focus_status": self.focus_status,
            "capture_status": self.capture_status,
            "exposure": self.exposure,
            "focus": self.focus,
            "scene": self.scene,
            "keys": list(self._event_log),
            "transitions": list(self._transitions),
            "snapshots": {
                label: f"0x{frame_hash(rgb):08X}" for label, rgb in sorted(self.snapshots.items())
            },
            "storage": {
                "attached": self.storage is not None,
                "status": self.read(CAMERA_BASE + CAMERA_STORAGE_STATUS, 4),
                "last_file": self.last_capture_file,
                "error": self.storage_error,
            },
            "display": {
                "width": DISPLAY_WIDTH,
                "height": DISPLAY_HEIGHT,
                "picture_format": "Y0 Cb Y1 Cr",
                "picture_pitch": PICTURE_PITCH,
                "osd_format": "indexed8",
                "osd_stride": OSD_STRIDE,
            },
        }

    def _read_camera(self, offset: int) -> int:
        if offset == CAMERA_CONTROL:
            return self._control
        if offset == CAMERA_STATUS:
            return self._status()
        if offset == CAMERA_KEY_STATUS:
            if not self._key_queue:
                return 0
            value = KEY_STATUS_PENDING
            if self._key_queue[0][1]:
                value |= KEY_STATUS_PRESSED
            return value
        if offset == CAMERA_KEY_CODE:
            if not self._key_queue:
                return 0
            return self._key_queue.pop(0)[0]
        if offset == CAMERA_FRAME_COUNT:
            return self.frame_count
        if offset == CAMERA_CAPTURE_COUNT:
            return self.capture_count
        if offset == CAMERA_WIDTH:
            return DISPLAY_WIDTH
        if offset == CAMERA_HEIGHT:
            return DISPLAY_HEIGHT
        if offset == CAMERA_EXPOSURE:
            return self.exposure
        if offset == CAMERA_FOCUS:
            return self.focus
        if offset == CAMERA_SCENE:
            return self.scene
        if offset == CAMERA_FRAME_HASH:
            return self.frame_hash_value
        if offset == CAMERA_LAST_CAPTURE_HASH:
            return self.last_capture_hash
        if offset == CAMERA_PICTURE_ADDRESS:
            return self.picture_address
        if offset == CAMERA_OSD_ADDRESS:
            return self.osd_address
        if offset == CAMERA_STATE:
            return int(self.state)
        if offset == CAMERA_CYCLES:
            return self.cycles & 0xFFFFFFFF
        if offset == CAMERA_VERSION:
            return CAMERA_ABI_VERSION
        if offset == CAMERA_FOCUS_STATUS:
            return self.focus_status
        if offset == CAMERA_CAPTURE_STATUS:
            return self.capture_status
        if offset == CAMERA_STORAGE_STATUS:
            if self.storage is None:
                return 0
            return STORAGE_ERROR if self.storage_error else STORAGE_READY
        if offset == CAMERA_BATTERY:
            return 87
        if offset == CAMERA_LAST_KEY:
            return self._last_key
        if offset == CAMERA_FRAME_RATE:
            return 60
        if offset == CAMERA_PICTURE_FORMAT:
            return PICTURE_FORMAT_YUV422
        if offset == CAMERA_OSD_FORMAT:
            return OSD_FORMAT_INDEXED8
        if offset == CAMERA_FRAME_READY:
            return int(self.frame_count > 0)
        if offset == CAMERA_CAPTURE_READY:
            return int(self.capture_count > 0)
        if offset == CAMERA_DEBUG:
            return int(self._overlay_ready)
        raise DeviceFault(f"不支持的相机寄存器 0x{offset:03X}")

    def _write_camera(self, offset: int, value: int) -> None:
        if offset == CAMERA_CONTROL:
            self._control = value
            if value & CTRL_STOP:
                self.enabled = False
                self.error = False
                self._capture_due = None
                self._set_state(CameraState.OFF)
            elif value & CTRL_ENABLE:
                self.enabled = True
                self.error = False
                if value & CTRL_CAPTURE:
                    self._start_capture()
                elif value & CTRL_PLAYBACK:
                    if self.capture_count:
                        self.capture_status = CAPTURE_DONE
                        self._set_state(CameraState.PLAYBACK)
                    else:
                        self._set_state(CameraState.ERROR)
                elif value & CTRL_PREVIEW:
                    self.focus_status = FOCUS_IDLE
                    self.capture_status = CAPTURE_IDLE
                    self._set_state(CameraState.PREVIEW)
                else:
                    self._set_state(CameraState.IDLE)
                self._sync_dcon()
            return
        if offset == CAMERA_KEY_STATUS:
            if not value:
                self._key_queue.clear()
            return
        if offset == CAMERA_EXPOSURE:
            self._set_range("exposure", value, 0, 100)
            self.exposure = value
            return
        if offset == CAMERA_FOCUS:
            self._set_range("focus", value, 0, 100)
            self.focus = value
            return
        if offset == CAMERA_SCENE:
            self._set_range("scene", value, 1, 3)
            self.scene = value
            return
        if offset == CAMERA_PICTURE_ADDRESS:
            if value & 3:
                raise DeviceFault("picture plane 地址必须按 4 字节对齐")
            self.picture_address = value
            self._sync_dcon()
            return
        if offset == CAMERA_OSD_ADDRESS:
            if value & 3:
                raise DeviceFault("OSD 地址必须按 4 字节对齐")
            self.osd_address = value
            self._sync_dcon()
            return
        if offset == CAMERA_DEBUG:
            self._overlay_ready = bool(value & 1)
            if self._overlay_ready and self.state == CameraState.PREVIEW and self._memory is not None:
                self._compose_frame()
                self.snapshots["preview"] = self.current_rgb or b""
                self._preview_overlay_saved = True
            return
        raise DeviceFault(f"不支持写入相机寄存器 0x{offset:03X}")

    @staticmethod
    def _set_range(name: str, value: int, minimum: int, maximum: int) -> None:
        if not minimum <= value <= maximum:
            raise DeviceFault(f"{name} 必须在 {minimum} 到 {maximum} 之间")

    def _status(self) -> int:
        value = STATUS_READY if self.enabled else 0
        if self.state == CameraState.PREVIEW:
            value |= STATUS_PREVIEW
        elif self.state == CameraState.FOCUSING:
            value |= STATUS_FOCUSING
        elif self.state == CameraState.CAPTURING:
            value |= STATUS_CAPTURING
        elif self.state == CameraState.PLAYBACK:
            value |= STATUS_PLAYBACK
        elif self.state == CameraState.ERROR or self.error:
            value |= STATUS_ERROR
        return value

    def _set_state(self, state: CameraState) -> None:
        if self.state == state:
            return
        self.state = state
        self._overlay_ready = False
        self._transitions.append({"cycle": self.cycles, "state": state.name.lower()})

    def _start_capture(self) -> None:
        if self.state in (CameraState.FOCUSING, CameraState.CAPTURING):
            return
        self.focus_status = FOCUS_BUSY
        self.capture_status = CAPTURE_BUSY
        self._capture_due = self.cycles + self.scenario.focus_cycles
        self._set_state(CameraState.FOCUSING)

    def _sync_dcon(self) -> None:
        self._dcon[0x030] = 0x11
        self._dcon[0x03C] = self.picture_address
        self._dcon[0x044] = self.osd_address
        self._dcon[0x0A4] = DISPLAY_WIDTH
        self._dcon[0x0AC] = DISPLAY_HEIGHT
        self._fe[0x010] = self._fe.get(0x010, 0) | FE_VD

    def _process_events(self) -> None:
        events = self.scenario.events
        while self._event_index < len(events) and events[self._event_index].cycle <= self.cycles:
            event = events[self._event_index]
            self.inject_key(event.code, event.pressed)
            self._event_index += 1

    def _frame_tick(self) -> None:
        self.frame_count += 1
        self._dcon[0x014] = self._dcon.get(0x014, 0) | 1
        self._fe[0x004] = self._fe.get(0x004, 0) | FE_VD
        if not self.enabled or self._memory is None:
            return
        if self.state == CameraState.PLAYBACK and self._last_capture_yuv is not None:
            yuv = self._last_capture_yuv
        else:
            yuv = self._live_yuv(self.frame_count)
        self._memory.write_block(self.picture_address, yuv)
        self._compose_frame()
        if self.state == CameraState.PREVIEW:
            if "preview" not in self.snapshots:
                self.snapshots["preview"] = self.current_rgb or b""
            elif self._overlay_ready and not self._preview_overlay_saved:
                self.snapshots["preview"] = self.current_rgb or b""
                self._preview_overlay_saved = True
        elif self.state == CameraState.FOCUSING and "focus" not in self.snapshots:
            self.snapshots["focus"] = self.current_rgb or b""
        elif self.state == CameraState.PLAYBACK and "playback" not in self.snapshots:
            self.snapshots["playback"] = self.current_rgb or b""

    def _complete_capture(self) -> None:
        self._capture_due = None
        if self._memory is not None:
            yuv = self._live_yuv(self.frame_count + 1)
            self._last_capture_yuv = yuv
            self._memory.write_block(self.picture_address, yuv)
            self._compose_frame(include_osd=False)
            self._last_capture_rgb = self.current_rgb
            self.last_capture_hash = frame_hash(self.current_rgb or b"")
            if self.storage is not None:
                filename = f"IMG_{self.capture_count + 1:04d}.EMC"
                try:
                    receipt = self.storage.save_rgb(
                        self.current_rgb or b"",
                        DISPLAY_WIDTH,
                        DISPLAY_HEIGHT,
                        filename=filename,
                        metadata={
                            "exposure": self.exposure,
                            "focus": self.focus,
                            "scene": self.scene,
                            "frame_id": self.frame_count + 1,
                            "cycles": self.cycles,
                        },
                    )
                except Exception as error:
                    self.storage_error = f"{type(error).__name__}: {error}"
                    self.error = True
                    self.capture_status = CAPTURE_IDLE
                    self.last_capture_hash = 0
                    self._last_capture_rgb = None
                    self._last_capture_yuv = None
                    self.snapshots.pop("capture", None)
                    self._set_state(CameraState.ERROR)
                    return
                self.last_capture_file = receipt.path
                self.storage_error = None
            self.snapshots["capture"] = self.current_rgb or b""
        self.capture_count += 1
        self.capture_status = CAPTURE_DONE
        self._set_state(CameraState.PLAYBACK)

    def _fe_line(self) -> int:
        interval = self.scenario.frame_interval
        return ((self.cycles % interval) * DISPLAY_HEIGHT // interval) % DISPLAY_HEIGHT

    def _live_yuv(self, frame_index: int) -> bytes:
        yuv = bytearray(self._base_scene(self.scene))
        subject_width = 120
        subject_height = 150
        subject_x = (frame_index * 9) % (DISPLAY_WIDTH + subject_width) - subject_width
        subject_y = 250
        color = (245, 245, 245) if self.scene != 3 else (255, 210, 90)
        for y in range(subject_y, subject_y + subject_height):
            row = y * PICTURE_PITCH
            for x in range(0, DISPLAY_WIDTH, 2):
                first = subject_x <= x < subject_x + subject_width
                second = x + 1 < DISPLAY_WIDTH and subject_x <= x + 1 < subject_x + subject_width
                if not first and not second:
                    continue
                offset = row + (x // 2) * 4
                base_y0, base_cb, base_y1, base_cr = yuv[offset : offset + 4]
                if first:
                    red, green, blue = color
                    if 20 <= x - subject_x < subject_width - 20 and 20 <= y - subject_y < subject_height - 20:
                        red, green, blue = 40, 40, 40
                    y0, cb0, cr0 = _rgb_to_yuv(red, green, blue)
                else:
                    y0, cb0, cr0 = base_y0, base_cb, base_cr
                if second:
                    red, green, blue = color
                    if 20 <= x + 1 - subject_x < subject_width - 20 and 20 <= y - subject_y < subject_height - 20:
                        red, green, blue = 40, 40, 40
                    y1, cb1, cr1 = _rgb_to_yuv(red, green, blue)
                else:
                    y1, cb1, cr1 = base_y1, base_cb, base_cr
                yuv[offset] = y0
                yuv[offset + 1] = (cb0 + cb1 + 1) // 2
                yuv[offset + 2] = y1
                yuv[offset + 3] = (cr0 + cr1 + 1) // 2
        return bytes(yuv)

    def _base_scene(self, scene: int) -> bytes:
        cached = self._base_scenes.get(scene)
        if cached is not None:
            return cached
        yuv = bytearray(PICTURE_PITCH * DISPLAY_HEIGHT)
        palettes = {
            1: ((70, 150, 220), (35, 120, 70), (90, 75, 55)),
            2: ((120, 90, 180), (150, 110, 60), (70, 55, 45)),
            3: ((45, 70, 110), (120, 90, 50), (55, 45, 35)),
        }
        sky, ground, mountain = palettes[scene]
        for y in range(DISPLAY_HEIGHT):
            for x in range(0, DISPLAY_WIDTH, 2):
                colors = [self._scene_pixel(x, y, sky, ground, mountain)]
                if x + 1 < DISPLAY_WIDTH:
                    colors.append(self._scene_pixel(x + 1, y, sky, ground, mountain))
                y0, cb0, cr0 = _rgb_to_yuv(*colors[0])
                if len(colors) > 1:
                    y1, cb1, cr1 = _rgb_to_yuv(*colors[1])
                else:
                    y1, cb1, cr1 = y0, cb0, cr0
                offset = y * PICTURE_PITCH + (x // 2) * 4
                yuv[offset] = y0
                yuv[offset + 1] = (cb0 + cb1 + 1) // 2
                yuv[offset + 2] = y1
                yuv[offset + 3] = (cr0 + cr1 + 1) // 2
        result = bytes(yuv)
        self._base_scenes[scene] = result
        return result

    @staticmethod
    def _scene_pixel(
        x: int,
        y: int,
        sky: tuple[int, int, int],
        ground: tuple[int, int, int],
        mountain: tuple[int, int, int],
    ) -> tuple[int, int, int]:
        horizon = 300
        if y < horizon:
            ratio = y / horizon
            red = int(sky[0] * (1 - ratio) + 180 * ratio)
            green = int(sky[1] * (1 - ratio) + 205 * ratio)
            blue = int(sky[2] * (1 - ratio) + 225 * ratio)
        else:
            ratio = (y - horizon) / (DISPLAY_HEIGHT - horizon)
            red = int(ground[0] * (1 - ratio) + 25 * ratio)
            green = int(ground[1] * (1 - ratio) + 20 * ratio)
            blue = int(ground[2] * (1 - ratio) + 15 * ratio)
        if 210 < y < horizon:
            if abs(x - 180) < (horizon - y) * 1.2:
                return mountain
            if abs(x - 520) < (horizon - y) * 0.8:
                return tuple(min(255, channel + 15) for channel in mountain)
        if (x - 560) ** 2 + (y - 95) ** 2 < 38**2:
            return 255, 240, 170
        return red, green, blue

    def _compose_frame(self, *, include_osd: bool = True) -> None:
        if self._memory is None:
            raise DeviceFault("相机设备未绑定内存")
        rgb = bytearray(DISPLAY_WIDTH * DISPLAY_HEIGHT * 3)
        brightness = 0.5 + self.exposure / 100.0
        contrast = 0.45 + self.focus / 100.0
        for y in range(DISPLAY_HEIGHT):
            picture = self._memory.read_block(
                self.picture_address + y * PICTURE_PITCH, PICTURE_PITCH
            )
            osd = self._memory.read_block(self.osd_address + y * OSD_STRIDE, DISPLAY_WIDTH)
            row_offset = y * DISPLAY_WIDTH * 3
            for x in range(DISPLAY_WIDTH):
                pair = (x // 2) * 4
                luma = picture[pair + 2] if x & 1 else picture[pair]
                red, green, blue = _yuv_to_rgb(luma, picture[pair + 1], picture[pair + 3])
                red = _clamp(int((128 + (red - 128) * contrast) * brightness))
                green = _clamp(int((128 + (green - 128) * contrast) * brightness))
                blue = _clamp(int((128 + (blue - 128) * contrast) * brightness))
                if include_osd:
                    pr, pg, pb, alpha = PALETTE[osd[x] & 0x7F]
                    if alpha:
                        red = (pr * alpha + red * (255 - alpha)) // 255
                        green = (pg * alpha + green * (255 - alpha)) // 255
                        blue = (pb * alpha + blue * (255 - alpha)) // 255
                offset = row_offset + x * 3
                rgb[offset] = red
                rgb[offset + 1] = green
                rgb[offset + 2] = blue
        self.current_rgb = bytes(rgb)
        self.frame_hash_value = frame_hash(self.current_rgb)
