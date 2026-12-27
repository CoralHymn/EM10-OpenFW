"""Hardware 驱动证据门禁、模拟后端与 blocked 行为测试。"""

from __future__ import annotations

import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

from emulator.em10.hardware import (
    AF_BASE,
    ISP_BASE,
    JPEG_BASE,
    LENS_BASE,
    NAND_BASE,
    SENSOR_BASE,
    AfSimulator,
    BackendMode,
    DriverId,
    DriverState,
    EvidenceMissing,
    HardwareBackend,
    HardwareDriver,
    HardwareMmio,
    LensSimulator,
    NandSimulator,
    SdSimulator,
    SensorSimulator,
    UsbSimulator,
    WifiSimulator,
    pack_bayer12_row,
    raw12_to_yuv422,
    unpack_bayer12_row,
)
from emulator.em10.errors import DeviceFault, MemoryFault
from emulator.em10.memory import Memory

ROOT = Path(__file__).resolve().parents[1]


class HardwareDriverTests(unittest.TestCase):
    def test_sd_controller_evidence_missing(self) -> None:
        result = HardwareDriver(DriverId.SD, BackendMode.REAL).init()
        self.assertEqual(result.state, DriverState.BLOCKED)
        self.assertEqual(result.code, "evidence-missing")
        self.assertIn("controller", result.detail)

    def test_sensor_evidence_missing(self) -> None:
        result = HardwareDriver(DriverId.SENSOR, BackendMode.REAL).init()
        self.assertEqual(result.code, "evidence-missing")
        self.assertIn("Sensor model", result.detail)

    def test_isp_evidence_missing(self) -> None:
        result = HardwareDriver(DriverId.ISP, BackendMode.REAL).init()
        self.assertEqual(result.code, "evidence-missing")
        self.assertIn("pipeline", result.detail)

    def test_af_evidence_missing(self) -> None:
        result = HardwareDriver(DriverId.AF, BackendMode.REAL).init()
        self.assertEqual(result.code, "evidence-missing")
        self.assertIn("Metric", result.detail)

    def test_jpeg_evidence_missing(self) -> None:
        result = HardwareDriver(DriverId.JPEG, BackendMode.REAL).init()
        self.assertEqual(result.code, "evidence-missing")
        self.assertIn("encoder", result.detail)

    def test_lens_evidence_missing(self) -> None:
        result = HardwareDriver(DriverId.LENS, BackendMode.REAL).init()
        self.assertEqual(result.code, "evidence-missing")
        self.assertIn("pulse", result.detail)

    def test_usb_evidence_missing(self) -> None:
        result = HardwareDriver(DriverId.USB, BackendMode.REAL).init()
        self.assertEqual(result.code, "evidence-missing")
        self.assertIn("descriptors", result.detail)

    def test_wifi_evidence_missing(self) -> None:
        result = HardwareDriver(DriverId.WIFI, BackendMode.REAL).init()
        self.assertEqual(result.code, "evidence-missing")
        self.assertIn("SDIO", result.detail)

    def test_nand_controller_evidence_missing(self) -> None:
        result = HardwareDriver(DriverId.NAND, BackendMode.REAL).init()
        self.assertEqual(result.code, "evidence-missing")
        self.assertIn("ECC", result.detail)

    def test_real_backend_never_exposes_simulated_success(self) -> None:
        backend = HardwareBackend(BackendMode.REAL)
        self.assertTrue(all(result.code == "evidence-missing" for result in backend.results.values()))
        report = backend.report()
        self.assertFalse(report.hardware_verified)
        self.assertFalse(report.flash_ready)
        self.assertTrue(all(state == "blocked" for state in report.drivers.values()))
        self.assertIsNone(backend.sd)
        self.assertIsNone(backend.nand)
        with self.assertRaises(EvidenceMissing):
            backend.capture()
        with self.assertRaises(EvidenceMissing):
            backend.move_lens(1)
        with self.assertRaises(EvidenceMissing):
            backend.encode_jpeg(b"frame")
        with self.assertRaises(EvidenceMissing):
            backend.sd_read(0)
        with self.assertRaises(EvidenceMissing):
            backend.nand_read_page(0, 0)
        with self.assertRaises(EvidenceMissing):
            backend.init_usb()
        with self.assertRaises(EvidenceMissing):
            backend.wifi_scan()

    def test_simulated_backend_is_explicitly_not_hardware_verified(self) -> None:
        backend = HardwareBackend()
        self.assertTrue(all(result.state == DriverState.SIMULATED for result in backend.results.values()))
        report = backend.report()
        self.assertFalse(report.hardware_verified)
        self.assertFalse(report.flash_ready)
        self.assertTrue(all(state == "simulated" for state in report.drivers.values()))

    def test_backend_mode_cannot_change_after_construction(self) -> None:
        backend = HardwareBackend()
        with self.assertRaises(AttributeError):
            backend.mode = BackendMode.REAL
        self.assertEqual(backend.mode, BackendMode.SIMULATED)
        self.assertEqual(len(backend.sd_read(0)), 512)

    def test_unknown_register_and_width_are_rejected(self) -> None:
        driver = HardwareDriver(DriverId.SENSOR)
        driver.init()
        with self.assertRaises(EvidenceMissing):
            driver.read_register(SENSOR_BASE + 0x300)
        with self.assertRaises(EvidenceMissing):
            driver.read_register(SENSOR_BASE + 0x004, size=1)
        with self.assertRaises(EvidenceMissing):
            driver.write_register(SENSOR_BASE + 0x600, 1)

    def test_real_register_access_is_blocked_before_io(self) -> None:
        driver = HardwareDriver(DriverId.SENSOR, BackendMode.REAL)
        driver.init()
        with self.assertRaises(EvidenceMissing):
            driver.read_register(SENSOR_BASE + 0x004)
        with self.assertRaises(EvidenceMissing):
            driver.write_register(SENSOR_BASE + 0x008, 1)

    def test_simulated_register_access_requires_init(self) -> None:
        driver = HardwareDriver(DriverId.SENSOR)
        with self.assertRaises(EvidenceMissing):
            driver.read_register(SENSOR_BASE + 0x004)
        with self.assertRaises(EvidenceMissing):
            driver.write_register(SENSOR_BASE + 0x008, 1)
        self.assertEqual(driver.registers, {})

    def test_sensor_status_is_write_one_to_clear(self) -> None:
        driver = HardwareDriver(DriverId.SENSOR)
        driver.init()
        driver.registers[0x004] = 0xFFFFFFFF
        driver.write_register(SENSOR_BASE + 0x004, 1 << 25)
        self.assertEqual(driver.read_register(SENSOR_BASE + 0x004), 0xFFFFFFFF & ~(1 << 25))

    def test_lens_and_nand_writes_are_disabled_in_simulation(self) -> None:
        for driver_id, base in ((DriverId.LENS, LENS_BASE), (DriverId.NAND, NAND_BASE)):
            with self.subTest(driver=driver_id):
                driver = HardwareDriver(driver_id)
                driver.init()
                with self.assertRaises(EvidenceMissing):
                    driver.write_register(base + 0x00C, 1)

    def test_hardware_mmio_rejects_unmapped_regions(self) -> None:
        memory = Memory()
        device = HardwareMmio((DriverId.SENSOR, DriverId.USB))
        for base, size in device.mmio_regions():
            if base == SENSOR_BASE:
                memory.map_mmio(base, size, device)
        with self.assertRaises(MemoryFault):
            memory.read(0x98F01000, 4)


class HardwareSimulationTests(unittest.TestCase):
    def test_sensor_isp_af_jpeg_pipeline_is_deterministic(self) -> None:
        backend = HardwareBackend()
        first = backend.capture(4, 4)
        second = backend.capture(4, 4)
        self.assertEqual(first.format, "bayer12-packed")
        self.assertEqual(first.cfa_phase, "synthetic-unknown")
        self.assertEqual(len(first.data), 64)
        self.assertNotEqual(first.data, second.data)
        yuv = backend.process(first)
        self.assertEqual(len(yuv), 4 * 4 * 2)
        af = backend.autofocus(yuv, 4, 4, first.frame_id)
        self.assertEqual(af.frame_id, first.frame_id)
        jpeg = backend.encode_jpeg(yuv)
        self.assertEqual(jpeg.encoding, "synthetic-non-decodable")
        self.assertTrue(jpeg.payload.startswith(b"\xff\xd8"))
        self.assertTrue(jpeg.payload.endswith(b"\xff\xd9"))
        self.assertEqual(backend.encode_jpeg(yuv).payload, jpeg.payload)

    def test_bayer12_known_answer_and_padding(self) -> None:
        samples = tuple(range(10))
        packed = pack_bayer12_row(samples, 10)
        self.assertEqual(len(packed), 16)
        self.assertEqual(unpack_bayer12_row(packed, 10), samples)
        self.assertEqual(pack_bayer12_row((1, 2, 3), 3)[6:], bytes(10))
        with self.assertRaises(ValueError):
            pack_bayer12_row((4096,), 1)
        with self.assertRaises(ValueError):
            unpack_bayer12_row(bytes(16), 11)

    def test_af_metric_uses_luma_and_threshold(self) -> None:
        flat = bytes((16, 128, 16, 128)) * 2
        contrast = bytes((16, 128, 235, 128, 235, 128, 16, 128))
        simulator = AfSimulator(threshold=10)
        self.assertFalse(simulator.evaluate(flat, 2, 2, 1).locked)
        self.assertTrue(simulator.evaluate(contrast, 2, 2, 2).locked)
        self.assertTrue(simulator.evaluate(contrast, 4, 1, 3).locked)
        with self.assertRaises(ValueError):
            simulator.evaluate(b"", 2, 2, 3)

    def test_lens_position_is_bounded_and_not_a_hardware_unit(self) -> None:
        lens = LensSimulator(-10, 10)
        self.assertEqual(lens.move(100), 10)
        self.assertEqual(lens.move(-200), -10)
        self.assertEqual(lens.stop(), -10)

    def test_usb_endpoint_queue_requires_simulated_init(self) -> None:
        usb = UsbSimulator()
        with self.assertRaises(ValueError):
            usb.queue(0x01, b"x")
        usb.init()
        usb.queue(0x01, b"out")
        usb.queue(0x82, b"in")
        self.assertEqual(usb.complete(0x01), b"out")
        self.assertEqual(usb.complete(0x82), b"in")
        with self.assertRaises(ValueError):
            usb.complete(0x82)

    def test_usb_ums_identity_does_not_expose_mtp_endpoints(self) -> None:
        usb = UsbSimulator()
        usb.init(product_id=0x012E)
        self.assertEqual(usb.endpoints, {})
        with self.assertRaises(ValueError):
            usb.queue(0x01, b"ptp")

    def test_wifi_ap_scan_and_open_station_model(self) -> None:
        wifi = WifiSimulator()
        wifi.open_ap("EM10-SIM", 6)
        self.assertEqual(wifi.ap, ("EM10-SIM", 6))
        self.assertEqual(wifi.scan(), ())
        wifi.open_station("OpenAP")
        self.assertEqual(wifi.station, "OpenAP")
        with self.assertRaises(ValueError):
            wifi.open_station("SecureAP", "secret")
        wifi.disconnect()
        self.assertIsNone(wifi.station)

    def test_sd_read_write_bounds_readonly_and_media_removal(self) -> None:
        sd = SdSimulator(sector_count=4)
        payload = bytes(range(256)) * 2
        sd.write(1, payload)
        self.assertEqual(sd.read(1), payload)
        self.assertEqual(sd.read(0), bytes(512))
        with self.assertRaises(DeviceFault):
            sd.read(4)
        with self.assertRaises(DeviceFault):
            sd.write(1, b"short")
        sd.read_only = True
        with self.assertRaises(DeviceFault):
            sd.write(0, bytes(512))
        sd.present = False
        with self.assertRaises(DeviceFault):
            sd.read(0)
        with self.assertRaises(DeviceFault):
            sd.flush()

    def test_sd_io_failure_is_injected_once(self) -> None:
        sd = SdSimulator(sector_count=1)
        sd.fail_next = "io"
        with self.assertRaisesRegex(DeviceFault, "io"):
            sd.read(0)
        self.assertEqual(sd.read(0), bytes(512))

    def test_sd_rejects_non_integer_lba_and_sector_count(self) -> None:
        sd = SdSimulator(sector_count=2)
        with self.assertRaisesRegex(DeviceFault, "invalid-lba"):
            sd.write(0.5, bytes(512))
        with self.assertRaisesRegex(DeviceFault, "invalid-lba"):
            sd.read(0, 1.5)
        self.assertEqual(sd._sectors, {})

    def test_nand_erase_program_and_one_to_zero_semantics(self) -> None:
        nand = NandSimulator()
        nand.erase_block(0)
        nand.write_page(0, 0, bytes(2048), bytes([0xF0]) + bytes(127))
        main, spare = nand.read_page(0, 0)
        self.assertEqual(main, bytes(2048))
        self.assertEqual(spare[0], 0xF0)
        nand.write_page(0, 0, bytes([0x0F]) + bytes(2047), bytes([0xA0]) + bytes(127))
        main, spare = nand.read_page(0, 0)
        self.assertEqual(main[0], 0x00)  # 1→0 programming cannot restore a cleared bit
        self.assertEqual(spare[0], 0xA0)
        with self.assertRaises(DeviceFault):
            NandSimulator().write_page(0, 0, bytes(2048), bytes(128))

    def test_nand_bad_block_and_bounds(self) -> None:
        nand = NandSimulator()
        nand.bad_blocks.add(3)
        with self.assertRaisesRegex(DeviceFault, "bad-block"):
            nand.read_page(3, 0)
        with self.assertRaisesRegex(DeviceFault, "out-of-range"):
            nand.erase_block(2048)

    def test_nand_rejects_non_integer_indices(self) -> None:
        nand = NandSimulator()
        with self.assertRaisesRegex(DeviceFault, "invalid-index"):
            nand.erase_block(0.5)
        with self.assertRaisesRegex(DeviceFault, "invalid-index"):
            nand.read_page(0, 1.5)
        self.assertEqual(nand.erased_blocks, set())
        self.assertEqual(nand._pages, {})

    def test_sensor_simulator_rejects_bad_geometry(self) -> None:
        with self.assertRaises(ValueError):
            SensorSimulator().capture(0, 4)


@unittest.skipUnless(
    shutil.which("cc") or shutil.which("gcc") or shutil.which("wsl"),
    "host or WSL C compiler unavailable",
)
class HardwareCTests(unittest.TestCase):
    @staticmethod
    def _wsl_path(path: Path) -> str:
        resolved = path.resolve()
        drive = resolved.drive.rstrip(":").lower()
        parts = resolved.parts[1:]
        return "/mnt/" + drive + "/" + "/".join(parts)

    def test_c_sources_compile_and_register_io_is_used(self) -> None:
        compiler = shutil.which("cc") or shutil.which("gcc")
        sources = [
            ROOT / "firmware/src/hardware.c",
            ROOT / "firmware/src/sd_controller.c",
            ROOT / "firmware/src/usb.c",
            ROOT / "firmware/src/wifi.c",
            ROOT / "firmware/src/nand_controller.c",
        ]
        harness = r'''
#include "hardware.h"
#include "sd_controller.h"
#include "usb.h"
#include "wifi.h"
#include "nand_controller.h"
#include <string.h>

static uint32_t read_value;
static uint32_t written_address;
static uint32_t written_value;
static unsigned writes;

static uint32_t read32(void *ctx, uint32_t address)
{
    (void)ctx;
    return address == 0x9B000004u ? 0x02000000u : read_value;
}

static hw_status_t write32(void *ctx, uint32_t address, uint32_t value)
{
    (void)ctx;
    written_address = address;
    written_value = value;
    ++writes;
    return HW_OK;
}

int main(void)
{
    hw_register_io_t io;
    hw_caps_t caps;
    hw_sensor_status_t sensor;
    hw_block_caps_t sd;
    hw_usb_config_t usb;
    hw_wifi_caps_t wifi;
    hw_nand_geometry_t nand;
    uint32_t value = 0;
    const char *detail = NULL;

    memset(&io, 0, sizeof(io));
    io.read32 = read32;
    io.write32 = write32;
    if (hw_driver_init(HW_DRIVER_SENSOR, &io) != HW_ERR_EVIDENCE_MISSING) return 1;
    if (hw_driver_read_reg(HW_DRIVER_SENSOR, 0x9B000004u, &value) != HW_OK) return 2;
    if (value != 0x02000000u) return 3;
    if (hw_driver_write_reg(HW_DRIVER_SENSOR, 0x9B000008u, 1u) != HW_ERR_BLOCKED) return 4;
    if (hw_driver_write_reg(HW_DRIVER_ISP, 0x9E000058u, 0x300000u) != HW_ERR_BLOCKED) return 5;
    if (writes != 0u || written_address != 0u || written_value != 0u) return 6;
    if (hw_driver_write_reg(HW_DRIVER_LENS, 0x9BB0000Cu, 1u) != HW_ERR_BLOCKED) return 7;
    if (writes != 0u) return 8;
    if (hw_driver_get_caps(HW_DRIVER_SENSOR, &caps) != HW_OK || caps.api_version != HW_API_VERSION) return 8;
    if (hw_driver_last_error(HW_DRIVER_SENSOR, &detail) != HW_OK || detail == NULL) return 9;
    if (hw_sensor_read_status(HW_DRIVER_SENSOR, &sensor) != HW_ERR_BLOCKED) return 10;
    if (hw_sd_open(&sd) != HW_ERR_BLOCKED) return 11;
    memset(&usb, 0, sizeof(usb));
    if (hw_usb_device_init(&usb) != HW_ERR_BLOCKED) return 12;
    if (hw_wifi_get_caps(&wifi) != HW_OK || wifi.capabilities != 0u) return 13;
    if (hw_nand_get_geometry(&nand) != HW_OK || nand.block_count != 2048u) return 14;
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as temporary:
            temp = Path(temporary)
            harness_path = temp / "harness.c"
            executable = temp / ("harness.exe" if os.name == "nt" else "harness")
            harness_path.write_text(harness, encoding="utf-8")
            if compiler is not None:
                command = [
                    compiler,
                    "-std=c99",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-I",
                    str(ROOT / "firmware/include"),
                    str(harness_path),
                    *(str(source) for source in sources),
                    "-o",
                    str(executable),
                ]
                run_command = [str(executable)]
            else:
                wsl = shutil.which("wsl")
                assert wsl is not None
                root_wsl = self._wsl_path(ROOT)
                harness_wsl = self._wsl_path(harness_path)
                executable_wsl = self._wsl_path(executable)
                source_paths = " ".join(shlex.quote(self._wsl_path(source)) for source in sources)
                shell = (
                    f"cd {shlex.quote(root_wsl)} && gcc -std=c99 -Wall -Wextra -Werror "
                    f"-I firmware/include {shlex.quote(harness_wsl)} {source_paths} "
                    f"-o {shlex.quote(executable_wsl)}"
                )
                command = [wsl, "bash", "-lc", shell]
                run_command = [wsl, executable_wsl]
            completed = subprocess.run(command, capture_output=True, text=True, timeout=60)
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            completed = subprocess.run(run_command, capture_output=True, text=True, timeout=10)
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)


if __name__ == "__main__":
    unittest.main()
