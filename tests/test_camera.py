"""合成相机设备测试。"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from emulator.em10.camera import (
    CAMERA_BASE,
    CAMERA_CAPTURE_STATUS,
    CAMERA_CONTROL,
    CAMERA_DEBUG,
    CAMERA_FRAME_COUNT,
    CAMERA_KEY_CODE,
    CAMERA_KEY_STATUS,
    CAMERA_LAST_CAPTURE_HASH,
    CAMERA_STATE,
    CAMERA_STORAGE_STATUS,
    CTRL_CAPTURE,
    CTRL_ENABLE,
    CTRL_PREVIEW,
    DCON_BASE,
    DISPLAY_HEIGHT,
    DISPLAY_WIDTH,
    FE_BASE,
    FE_VD,
    KEY_STATUS_PENDING,
    KEY_STATUS_PRESSED,
    OSD_ADDRESS,
    OSD_STRIDE,
    PICTURE_ADDRESS,
    PICTURE_PITCH,
    CameraDevice,
    CameraState,
)
from emulator.em10.errors import DeviceFault
from emulator.em10.frame import write_png
from emulator.em10.memory import Memory
from emulator.em10.scenario import (
    KEY_PLAYBACK,
    KEY_SHUTTER,
    CameraScenario,
    KeyEvent,
    ScenarioError,
)


class CameraTests(unittest.TestCase):
    def make_camera(self, scenario: CameraScenario | None = None) -> tuple[Memory, CameraDevice]:
        memory = Memory()
        memory.map_region(
            PICTURE_ADDRESS,
            bytes(PICTURE_PITCH * DISPLAY_HEIGHT),
            name="picture",
        )
        memory.map_region(
            OSD_ADDRESS,
            bytes(OSD_STRIDE * DISPLAY_HEIGHT),
            name="osd",
        )
        camera = CameraDevice(scenario)
        camera.bind(memory)
        return memory, camera

    def test_preview_produces_frame_and_vsync_status(self) -> None:
        _memory, camera = self.make_camera(
            CameraScenario(frame_interval=1_000, focus_cycles=10, capture_cycles=20)
        )
        camera.write(CAMERA_BASE + CAMERA_CONTROL, 4, CTRL_ENABLE | CTRL_PREVIEW)
        camera.advance(1_000)
        self.assertEqual(camera.state, CameraState.PREVIEW)
        self.assertEqual(camera.read(CAMERA_BASE + CAMERA_FRAME_COUNT, 4), 1)
        self.assertEqual(camera.read(DCON_BASE + 0x014, 4) & 1, 1)
        self.assertEqual(camera.read(FE_BASE + 0x004, 4) & FE_VD, FE_VD)
        self.assertIsNotNone(camera.current_rgb)
        self.assertEqual(len(camera.current_rgb or b""), DISPLAY_WIDTH * DISPLAY_HEIGHT * 3)
        self.assertNotEqual(camera.frame_hash_value, 0)
        self.assertIn("preview", camera.snapshots)

    def test_key_queue_preserves_order(self) -> None:
        _memory, camera = self.make_camera()
        camera.inject_key(KEY_SHUTTER)
        camera.inject_key(KEY_PLAYBACK)
        self.assertEqual(
            camera.read(CAMERA_BASE + CAMERA_KEY_STATUS, 4),
            KEY_STATUS_PENDING | KEY_STATUS_PRESSED,
        )
        self.assertEqual(camera.read(CAMERA_BASE + CAMERA_KEY_CODE, 4), KEY_SHUTTER)
        self.assertEqual(camera.read(CAMERA_BASE + CAMERA_KEY_CODE, 4), KEY_PLAYBACK)
        self.assertEqual(camera.read(CAMERA_BASE + CAMERA_KEY_STATUS, 4), 0)

    def test_scenario_events_fire_on_cycle(self) -> None:
        _memory, camera = self.make_camera(
            CameraScenario(
                events=(KeyEvent(5, KEY_SHUTTER),),
                frame_interval=1_000,
            )
        )
        camera.advance(4)
        self.assertEqual(camera.read(CAMERA_BASE + CAMERA_KEY_STATUS, 4), 0)
        camera.advance(1)
        self.assertEqual(camera.read(CAMERA_BASE + CAMERA_KEY_CODE, 4), KEY_SHUTTER)

    def test_capture_focuses_then_finishes(self) -> None:
        _memory, camera = self.make_camera(
            CameraScenario(frame_interval=1_000, focus_cycles=10, capture_cycles=20)
        )
        camera.write(CAMERA_BASE + CAMERA_CONTROL, 4, CTRL_ENABLE | CTRL_PREVIEW)
        camera.write(CAMERA_BASE + CAMERA_CONTROL, 4, CTRL_ENABLE | CTRL_CAPTURE)
        self.assertEqual(camera.state, CameraState.FOCUSING)
        camera.advance(10)
        self.assertEqual(camera.state, CameraState.CAPTURING)
        camera.advance(20)
        self.assertEqual(camera.state, CameraState.PLAYBACK)
        self.assertEqual(camera.capture_count, 1)
        self.assertEqual(camera.read(CAMERA_BASE + CAMERA_CAPTURE_STATUS, 4), 2)
        self.assertNotEqual(camera.read(CAMERA_BASE + CAMERA_LAST_CAPTURE_HASH, 4), 0)
        self.assertIn("capture", camera.snapshots)

    def test_debug_register_saves_overlay_preview(self) -> None:
        _memory, camera = self.make_camera(
            CameraScenario(frame_interval=1_000, focus_cycles=10, capture_cycles=20)
        )
        camera.write(CAMERA_BASE + CAMERA_CONTROL, 4, CTRL_ENABLE | CTRL_PREVIEW)
        camera.write(CAMERA_BASE + CAMERA_DEBUG, 4, 1)
        self.assertEqual(camera.read(CAMERA_BASE + CAMERA_DEBUG, 4), 1)
        self.assertIn("preview", camera.snapshots)

    def test_capture_composition_excludes_osd(self) -> None:
        memory, camera = self.make_camera(
            CameraScenario(frame_interval=1_000, focus_cycles=10, capture_cycles=20)
        )
        camera.write(CAMERA_BASE + CAMERA_CONTROL, 4, CTRL_ENABLE | CTRL_PREVIEW)
        camera.advance(1_000)
        memory.write_block(OSD_ADDRESS, b"\x01")
        camera._compose_frame(include_osd=True)
        with_osd = camera.frame_hash_value
        camera._compose_frame(include_osd=False)
        self.assertNotEqual(camera.frame_hash_value, with_osd)

    def test_dcon_status_is_write_one_to_clear(self) -> None:
        _memory, camera = self.make_camera(
            CameraScenario(frame_interval=1_000, focus_cycles=10, capture_cycles=20)
        )
        camera.write(CAMERA_BASE + CAMERA_CONTROL, 4, CTRL_ENABLE | CTRL_PREVIEW)
        camera.advance(1_000)
        self.assertEqual(camera.read(DCON_BASE + 0x014, 4) & 1, 1)
        camera.write(DCON_BASE + 0x014, 4, 1)
        self.assertEqual(camera.read(DCON_BASE + 0x014, 4) & 1, 0)

    def test_invalid_register_access_fails(self) -> None:
        _memory, camera = self.make_camera()
        with self.assertRaises(DeviceFault):
            camera.read(CAMERA_BASE + 0x300, 4)
        with self.assertRaises(DeviceFault):
            camera.write(CAMERA_BASE + CAMERA_STATE, 4, 1)
        with self.assertRaises(DeviceFault):
            camera.read(DCON_BASE + 0x300, 4)
        with self.assertRaises(DeviceFault):
            camera.write(FE_BASE + 0x300, 4, 1)

    def test_storage_is_not_ready_without_storage_model(self) -> None:
        _memory, camera = self.make_camera()
        self.assertEqual(camera.read(CAMERA_BASE + CAMERA_STORAGE_STATUS, 4), 0)

    def test_scenario_rejects_bad_events_and_ranges(self) -> None:
        with self.assertRaises(ScenarioError):
            CameraScenario(
                events=(
                    KeyEvent(2, KEY_SHUTTER),
                    KeyEvent(1, KEY_PLAYBACK),
                )
            )
        with self.assertRaises(ScenarioError):
            CameraScenario(events=(KeyEvent(0, 99),))
        with self.assertRaises(ScenarioError):
            CameraScenario(exposure=101)

    def test_png_output_has_signature(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "frame.png"
            write_png(path, 1, 1, b"\x01\x02\x03")
            self.assertEqual(path.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")


if __name__ == "__main__":
    unittest.main()
