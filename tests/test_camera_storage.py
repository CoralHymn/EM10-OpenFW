"""相机文本 OSD 与拍摄落盘联动测试。"""

from __future__ import annotations

import unittest

from emulator.em10.camera import (
    CAMERA_BASE,
    CAMERA_CONTROL,
    CAMERA_STORAGE_STATUS,
    CTRL_CAPTURE,
    CTRL_ENABLE,
    CTRL_PREVIEW,
    DCON_BASE,
    DISPLAY_HEIGHT,
    DISPLAY_WIDTH,
    OSD_ADDRESS,
    OSD_STRIDE,
    PICTURE_ADDRESS,
    PICTURE_PITCH,
    CameraDevice,
    CameraState,
    STORAGE_ERROR,
    STORAGE_READY,
)
from emulator.em10.memory import Memory
from emulator.em10.scenario import CameraScenario
from emulator.em10.storage import CaptureStorage
from protocol.block_device import InMemoryBlockDevice, NoSpaceError
from protocol.fat32 import Fat32Volume, format_fat32


class _RecordingStorage:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[tuple[bytes, int, int, str, dict[str, object]]] = []

    def save_rgb(self, rgb: bytes, width: int, height: int, *, filename: str, metadata: dict[str, object]):
        if self.fail:
            raise NoSpaceError("注入满盘")
        self.calls.append((rgb, width, height, filename, metadata))
        return type("Receipt", (), {"path": "/DCIM/" + filename})()


class CameraStorageTests(unittest.TestCase):
    def make_camera(self, storage=None) -> tuple[Memory, CameraDevice]:
        memory = Memory()
        memory.map_region(PICTURE_ADDRESS, bytes(PICTURE_PITCH * DISPLAY_HEIGHT), name="picture")
        memory.map_region(OSD_ADDRESS, bytes(OSD_STRIDE * DISPLAY_HEIGHT), name="osd")
        camera = CameraDevice(
            CameraScenario(frame_interval=1_000, focus_cycles=2, capture_cycles=3),
            storage=storage,
        )
        camera.bind(memory)
        return memory, camera

    def test_text_updates_preview_but_not_capture(self) -> None:
        _memory, camera = self.make_camera()
        camera.write(CAMERA_BASE + CAMERA_CONTROL, 4, CTRL_ENABLE | CTRL_PREVIEW)
        camera.advance(1_000)
        before = camera.frame_hash_value
        camera.draw_text("EM10 READY", x=20, y=30, color=1)
        self.assertNotEqual(camera.frame_hash_value, before)
        self.assertTrue(any(camera._memory.read_block(OSD_ADDRESS + 30 * OSD_STRIDE, DISPLAY_WIDTH)))
        camera.write(CAMERA_BASE + CAMERA_CONTROL, 4, CTRL_ENABLE | CTRL_CAPTURE)
        camera.advance(2)
        camera.advance(3)
        self.assertEqual(camera.state, CameraState.PLAYBACK)
        self.assertEqual(camera.snapshots["capture"], camera._last_capture_rgb)
        camera.advance(1_000)
        self.assertNotEqual(camera.last_capture_hash, camera.frame_hash_value)

    def test_capture_storage_success_and_failure(self) -> None:
        storage = _RecordingStorage()
        _memory, camera = self.make_camera(storage)
        self.assertEqual(camera.read(CAMERA_BASE + CAMERA_STORAGE_STATUS, 4), STORAGE_READY)
        camera.write(CAMERA_BASE + CAMERA_CONTROL, 4, CTRL_ENABLE | CTRL_PREVIEW)
        camera.write(CAMERA_BASE + CAMERA_CONTROL, 4, CTRL_ENABLE | CTRL_CAPTURE)
        camera.advance(2)
        camera.advance(3)
        self.assertEqual(camera.capture_count, 1)
        self.assertEqual(len(storage.calls), 1)
        rgb, width, height, filename, metadata = storage.calls[0]
        self.assertEqual((width, height), (DISPLAY_WIDTH, DISPLAY_HEIGHT))
        self.assertEqual(rgb, camera.snapshots["capture"])
        self.assertEqual(filename, "IMG_0001.EMC")
        self.assertEqual(metadata["frame_id"], camera.frame_count + 1)
        self.assertEqual(camera.last_capture_file, "/DCIM/" + filename)

        failed = _RecordingStorage(fail=True)
        _memory, camera = self.make_camera(failed)
        camera.write(CAMERA_BASE + CAMERA_CONTROL, 4, CTRL_ENABLE | CTRL_PREVIEW)
        camera.write(CAMERA_BASE + CAMERA_CONTROL, 4, CTRL_ENABLE | CTRL_CAPTURE)
        camera.advance(2)
        camera.advance(3)
        self.assertEqual(camera.state, CameraState.ERROR)
        self.assertEqual(camera.capture_count, 0)
        self.assertEqual(camera.read(CAMERA_BASE + CAMERA_STORAGE_STATUS, 4), STORAGE_ERROR)
        self.assertIsNotNone(camera.storage_error)

    def test_capture_storage_fat32_roundtrip(self) -> None:
        device = InMemoryBlockDevice(512, 4096)
        format_fat32(device)
        with Fat32Volume.mount(device) as volume:
            volume.mkdir("/DCIM")
            _memory, camera = self.make_camera(CaptureStorage(volume))
            camera.write(CAMERA_BASE + CAMERA_CONTROL, 4, CTRL_ENABLE | CTRL_PREVIEW)
            camera.write(CAMERA_BASE + CAMERA_CONTROL, 4, CTRL_ENABLE | CTRL_CAPTURE)
            camera.advance(2)
            camera.advance(3)
            loaded = camera.storage.load("IMG_0001.EMC")
            self.assertEqual(loaded.payload, camera.snapshots["capture"])
            self.assertEqual(loaded.metadata["filename"], "IMG_0001.EMC")


if __name__ == "__main__":
    unittest.main()
