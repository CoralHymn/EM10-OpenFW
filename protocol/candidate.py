"""未实机验证的恢复候选包格式与严格校验。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
from typing import Any

from protocol.emfw import ImageFormatError, TARGET_ID, parse_image
from recovery.engine import RecoveryEngine

SCHEMA_VERSION = "1.0"
PACKAGE_TYPE = "em10-recovery-candidate"
WARNING = "未实机验证，不建议刷写"
BOARD = "E113"
MODEL = "Olympus OM-D E-M10 Mark I"
ARCHITECTURE = "MN103S"
RECOVERY_FORMAT = "em10-ab-journal-v1"
PAYLOAD_NAME = "payload.efw"
MANIFEST_NAME = "candidate.json"
SUMS_NAME = "SHA256SUMS"
SIMULATION_NAME = "simulation.json"
WARNING_NAME = "WARNING.txt"
_PACKAGE_FILES = {PAYLOAD_NAME, MANIFEST_NAME, SIMULATION_NAME, WARNING_NAME}


class CandidateFormatError(ValueError):
    """候选包格式、兼容性或摘要无效。"""


def _canonical(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_name(name: str) -> str:
    if not isinstance(name, str) or not name or "\\" in name:
        raise CandidateFormatError("包内文件名无效")
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or len(path.parts) != 1:
        raise CandidateFormatError("包内文件必须是单层相对路径")
    return name


def _check_plain_file(root: Path, name: str) -> None:
    path = root / name
    try:
        if path.is_symlink() or not path.is_file() or path.resolve().parent != root.resolve():
            raise CandidateFormatError(f"候选包文件必须是目录内的普通文件：{name}")
    except OSError as error:
        raise CandidateFormatError(f"无法检查候选包文件：{name}") from error


def _check_output_dir(output: Path) -> None:
    if not output.exists():
        return
    if output.is_symlink() or not output.is_dir():
        raise CandidateFormatError("候选输出路径必须是普通目录")
    try:
        entries = list(output.iterdir())
    except OSError as error:
        raise CandidateFormatError(f"无法读取候选输出目录：{error}") from error
    allowed = _PACKAGE_FILES | {SUMS_NAME}
    for entry in entries:
        if entry.name not in allowed:
            raise CandidateFormatError(f"候选输出目录包含未声明文件：{entry.name}")
        _check_plain_file(output, entry.name)


def build_package(
    firmware_path: str | Path,
    output_dir: str | Path,
    *,
    package_id: str | None = None,
) -> dict[str, Any]:
    """从 EMFW/1 镜像生成仅用于开发验证的候选包。"""

    source = Path(firmware_path)
    output = Path(output_dir)
    _check_output_dir(output)
    firmware = source.read_bytes()
    try:
        image = parse_image(firmware)
    except ImageFormatError as error:
        raise CandidateFormatError(f"候选镜像无效：{error}") from error
    digest = _sha256(firmware)
    identifier = package_id or f"em10-{digest[:16]}"
    if not isinstance(identifier, str) or not identifier or len(identifier) > 80:
        raise CandidateFormatError("候选包标识无效")

    engine = RecoveryEngine()
    installation = engine.install(firmware, image_id=identifier)
    boot = engine.boot_attempt()
    engine.mark_boot_success()
    simulation = {
        "schema_version": SCHEMA_VERSION,
        "version": "0.1.0-dev",
        "profile": "recovery",
        "passed": True,
        "model": "deterministic-software-only",
        "installation": installation,
        "boot": boot.to_dict(),
        "final_state": engine.state(),
        "hardware_verified": False,
        "flash_ready": False,
        "real_device_accessed": False,
    }
    manifest: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "package_type": PACKAGE_TYPE,
        "package_id": identifier,
        "version": "0.1.0-dev",
        "device": {"model": MODEL, "board": BOARD},
        "compatibility": {
            "board": BOARD,
            "architecture": ARCHITECTURE,
            "emfw_target": TARGET_ID.rstrip(b"\0").decode("ascii"),
            "recovery_format": RECOVERY_FORMAT,
        },
        "target": {
            "preferred_slot": installation["slot"],
            "allowed_slots": ["A", "B"],
            "install_requires_explicit_authorization": True,
        },
        "image": {
            "file": PAYLOAD_NAME,
            "format": "EMFW/1",
            "size": len(firmware),
            "sha256": digest,
            "entry": image.entry,
            "crc32": image.crc32,
        },
        "simulation": {
            "file": SIMULATION_NAME,
            "result": "passed",
            "scope": "software-nand-only",
        },
        "safety": {
            "warning": WARNING,
            "hardware_verified": False,
            "flash_ready": False,
            "flashing_authorized": False,
            "real_device_accessed": False,
        },
        "install_state": "simulated-only",
    }
    validate_manifest(manifest, firmware=firmware)

    output.mkdir(parents=True, exist_ok=True)
    payload = output / PAYLOAD_NAME
    payload.write_bytes(firmware)
    (output / SIMULATION_NAME).write_text(json.dumps(simulation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output / MANIFEST_NAME).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output / WARNING_NAME).write_text(WARNING + "\n", encoding="utf-8")
    files = (PAYLOAD_NAME, MANIFEST_NAME, SIMULATION_NAME, WARNING_NAME)
    sums = "".join(f"{_sha256((output / name).read_bytes())}  {name}\n" for name in files)
    (output / SUMS_NAME).write_text(sums, encoding="utf-8")
    return manifest


def validate_manifest(manifest: object, *, firmware: bytes | None = None) -> dict[str, Any]:
    """验证候选包的安全门、兼容性、镜像声明和摘要。"""

    if not isinstance(manifest, dict):
        raise CandidateFormatError("候选清单必须是对象")
    if manifest.get("schema_version") != SCHEMA_VERSION or manifest.get("package_type") != PACKAGE_TYPE:
        raise CandidateFormatError("候选包类型或版本不受支持")
    if not isinstance(manifest.get("package_id"), str) or not manifest["package_id"] or len(manifest["package_id"]) > 80:
        raise CandidateFormatError("候选包标识缺失或过长")
    if manifest.get("version") != "0.1.0-dev":
        raise CandidateFormatError("候选包版本不匹配")
    device = manifest.get("device")
    if device != {"model": MODEL, "board": BOARD}:
        raise CandidateFormatError("候选包设备不匹配")
    compatibility = manifest.get("compatibility")
    expected_compatibility = {
        "board": BOARD,
        "architecture": ARCHITECTURE,
        "emfw_target": TARGET_ID.rstrip(b"\0").decode("ascii"),
        "recovery_format": RECOVERY_FORMAT,
    }
    if compatibility != expected_compatibility:
        raise CandidateFormatError("候选包兼容性不匹配")
    target = manifest.get("target")
    if not isinstance(target, dict) or target.get("preferred_slot") not in {"A", "B"}:
        raise CandidateFormatError("候选包目标槽无效")
    if target.get("allowed_slots") != ["A", "B"] or target.get("install_requires_explicit_authorization") is not True:
        raise CandidateFormatError("候选包安装授权边界无效")
    image = manifest.get("image")
    if not isinstance(image, dict) or image.get("file") != PAYLOAD_NAME or image.get("format") != "EMFW/1":
        raise CandidateFormatError("候选镜像声明无效")
    size = image.get("size")
    digest = image.get("sha256")
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        raise CandidateFormatError("候选镜像长度无效")
    if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise CandidateFormatError("候选镜像摘要无效")
    if firmware is not None:
        if len(firmware) != size or _sha256(firmware) != digest:
            raise CandidateFormatError("候选镜像摘要或长度不匹配")
        try:
            parsed = parse_image(firmware)
        except ImageFormatError as error:
            raise CandidateFormatError(f"候选镜像无效：{error}") from error
        if parsed.entry != image.get("entry") or parsed.crc32 != image.get("crc32"):
            raise CandidateFormatError("候选镜像头信息不匹配")
    safety = manifest.get("safety")
    expected_safety = {
        "warning": WARNING,
        "hardware_verified": False,
        "flash_ready": False,
        "flashing_authorized": False,
        "real_device_accessed": False,
    }
    if not isinstance(safety, dict) or set(safety) != set(expected_safety):
        raise CandidateFormatError("候选包安全字段不完整")
    if safety.get("warning") != WARNING:
        raise CandidateFormatError("候选包警告缺失")
    for field in ("hardware_verified", "flash_ready", "flashing_authorized", "real_device_accessed"):
        if safety.get(field) is not False:
            raise CandidateFormatError("候选包必须明确未实机验证且不允许刷写")
    if manifest.get("install_state") != "simulated-only":
        raise CandidateFormatError("候选包安装状态无效")
    simulation = manifest.get("simulation")
    if simulation != {"file": SIMULATION_NAME, "result": "passed", "scope": "software-nand-only"}:
        raise CandidateFormatError("候选包仿真声明无效")
    return manifest


def load_package(package_dir: str | Path) -> tuple[dict[str, Any], bytes]:
    """读取并验证候选目录中所有声明文件。"""

    root = Path(package_dir)
    if root.is_symlink() or not root.is_dir():
        raise CandidateFormatError("候选包路径必须是普通目录")
    try:
        entries = list(root.iterdir())
    except OSError as error:
        raise CandidateFormatError(f"无法读取候选包目录：{error}") from error
    expected_files = _PACKAGE_FILES | {SUMS_NAME}
    if {entry.name for entry in entries} != expected_files or len(entries) != len(expected_files):
        raise CandidateFormatError("候选包目录文件集合不完整或包含未声明文件")
    for name in expected_files:
        _check_plain_file(root, name)
    try:
        manifest = json.loads((root / MANIFEST_NAME).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as error:
        raise CandidateFormatError(f"无法读取候选清单：{error}") from error
    validate_manifest(manifest)
    sums: dict[str, str] = {}
    try:
        lines = (root / SUMS_NAME).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as error:
        raise CandidateFormatError(f"无法读取摘要清单：{error}") from error
    for line in lines:
        parts = line.split("  ", 1)
        if len(parts) != 2:
            raise CandidateFormatError("摘要清单格式错误")
        digest, name = parts
        _safe_name(name)
        if name in sums:
            raise CandidateFormatError("摘要清单包含重复文件")
        sums[name] = digest
    if set(sums) != _PACKAGE_FILES:
        raise CandidateFormatError("摘要清单文件集合不完整")
    firmware: bytes | None = None
    for name, digest in sums.items():
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise CandidateFormatError("摘要清单包含无效摘要")
        try:
            data = (root / name).read_bytes()
        except OSError as error:
            raise CandidateFormatError(f"候选包文件缺失：{name}") from error
        if _sha256(data) != digest:
            raise CandidateFormatError(f"候选包文件摘要不匹配：{name}")
        if name == PAYLOAD_NAME:
            firmware = data
    if firmware is None:
        raise CandidateFormatError("候选包缺少镜像")
    validate_manifest(manifest, firmware=firmware)
    try:
        warning = (root / WARNING_NAME).read_text(encoding="utf-8").strip()
        simulation = json.loads((root / SIMULATION_NAME).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as error:
        raise CandidateFormatError(f"无法读取候选包附属文件：{error}") from error
    if warning != WARNING:
        raise CandidateFormatError("候选包警告缺失")
    if not isinstance(simulation, dict) or simulation.get("hardware_verified") is not False or simulation.get("flash_ready") is not False:
        raise CandidateFormatError("候选包仿真安全门无效")
    installation = simulation.get("installation")
    boot = simulation.get("boot")
    if not isinstance(installation, dict) or installation.get("readback_verified") is not True:
        raise CandidateFormatError("候选包缺少读回验证")
    if installation.get("sha256") != manifest["image"]["sha256"] or installation.get("length") != manifest["image"]["size"]:
        raise CandidateFormatError("候选包仿真摘要不一致")
    if installation.get("slot") != manifest["target"]["preferred_slot"]:
        raise CandidateFormatError("候选包仿真槽位不一致")
    if simulation.get("real_device_accessed") is not False or installation.get("hardware_verified") is not False or installation.get("flash_ready") is not False:
        raise CandidateFormatError("候选包仿真越界")
    if not isinstance(boot, dict) or boot.get("slot") != manifest["target"]["preferred_slot"] or boot.get("rolled_back") is not False:
        raise CandidateFormatError("候选包仿真启动结果无效")
    return manifest, firmware


__all__ = [
    "BOARD",
    "CandidateFormatError",
    "MANIFEST_NAME",
    "PACKAGE_TYPE",
    "PAYLOAD_NAME",
    "SCHEMA_VERSION",
    "SUMS_NAME",
    "WARNING",
    "build_package",
    "load_package",
    "validate_manifest",
]
