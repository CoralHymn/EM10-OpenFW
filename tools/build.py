"""构建最小固件并生成 EMFW/1 镜像。"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from protocol.emfw import SEG_EXECUTE, SEG_READ, SEG_WRITE, Segment, pack_image
from tools.capabilities import existing_build_targets, validate_contract
from tools.elf_image import PF_R, PF_W, PF_X, parse_elf


class BuildError(RuntimeError):
    """构建失败。"""


CONTRACT = validate_contract()
VERSION = CONTRACT["version"]


def _firmware_targets() -> dict[str, dict[str, object]]:
    return {
        target["profile"]: target
        for _identifier, target in existing_build_targets(CONTRACT)
        if target["kind"] == "firmware"
    }


def profile_artifacts(profile: str) -> dict[str, str]:
    target = _firmware_targets().get(profile)
    if target is None:
        raise BuildError(f"未知构建 profile {profile}")
    outputs = target["outputs"]
    image = next((value for value in outputs if value.endswith(".efw")), None)
    manifest = next(
        (value for value in outputs if Path(value).name.startswith("manifest") and value.endswith(".json")),
        None,
    )
    if image is None or manifest is None:
        raise BuildError(f"profile {profile} 缺少镜像或清单输出声明")
    return {"image": image, "manifest": manifest}


PROFILE_VERSIONS = {profile: VERSION for profile in _firmware_targets()}
PROFILE_SUFFIXES = {
    profile: Path(profile_artifacts(profile)["image"]).stem.removeprefix("firmware")
    for profile in PROFILE_VERSIONS
}
PROFILE_MANIFESTS = {
    profile: Path(profile_artifacts(profile)["manifest"]).name
    for profile in PROFILE_VERSIONS
}
DEFAULT_PREFIX = "/mnt/d/EM10-firmware/em10-fw/xbin/bin/mn10300-elf-"


def _wsl_path(path: Path) -> str:
    absolute = path.resolve()
    drive = absolute.drive.lower().replace(":", "")
    return f"/mnt/{drive}/{absolute.as_posix().split('/', 1)[1]}"


def _run(command: list[str]) -> None:
    result = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    )
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    if result.returncode != 0:
        raise BuildError(f"命令失败，退出码 {result.returncode}")


def _tool_command(tool: str, arguments: list[str], prefix: str) -> list[str]:
    if os.name == "nt":
        script = " ".join(shlex.quote(item) for item in [prefix + tool, *arguments])
        return ["wsl", "-d", "Ubuntu", "--", "bash", "-lc", script]
    return [prefix + tool, *arguments]


def _toolchain_command(arguments: list[str], prefix: str) -> list[str]:
    return _tool_command("gcc", arguments, prefix)


def _check_toolchain(prefix: str) -> dict[str, str]:
    machine = subprocess.run(
        _toolchain_command(["-dumpmachine"], prefix),
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if machine.returncode != 0 or machine.stdout.strip() != "mn10300-elf":
        raise BuildError("MN103S 工具链不可用或目标不正确")
    version = subprocess.run(
        _toolchain_command(["--version"], prefix),
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    first_line = version.stdout.splitlines()[0] if version.stdout else ""
    if "14.3.0" not in first_line:
        raise BuildError("要求 MN10300 GCC 14.3.0")
    binutils = subprocess.run(
        _tool_command("objdump", ["--version"], prefix),
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    binutils_line = binutils.stdout.splitlines()[0] if binutils.stdout else ""
    if binutils.returncode != 0 or re.search(r"\b2\.45\b", binutils_line) is None:
        raise BuildError("要求 GNU Binutils 2.45")
    return {
        "machine": machine.stdout.strip(),
        "gcc": first_line,
        "binutils": binutils_line,
    }


def _make_command(clean: bool, prefix: str, profile: str = "selftest") -> list[str]:
    firmware = _wsl_path(ROOT / "firmware") if os.name == "nt" else str(ROOT / "firmware")
    command = f"make -C {shlex.quote(firmware)} X={shlex.quote(prefix)} PROFILE={profile}"
    if clean:
        command += " clean"
    command += " all"
    if os.name == "nt":
        return ["wsl", "-d", "Ubuntu", "--", "bash", "-lc", command]
    return ["bash", "-lc", command]


def _check_isa(elf_path: Path, prefix: str) -> str:
    elf_argument = _wsl_path(elf_path) if os.name == "nt" else str(elf_path)
    outputs: list[str] = []
    for machine in ("mn10300", "am33-2"):
        result = subprocess.run(
            _tool_command("objdump", ["-d", "-m", machine, elf_argument], prefix),
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            check=False,
        )
        if result.returncode != 0:
            raise BuildError(f"objdump {machine} 执行失败")
        outputs.append(result.stdout)
    if outputs[0] != outputs[1]:
        raise BuildError("检测到 AM33 扩展指令或反汇编差异")
    return "pass"


def _to_protocol_segment(segment) -> Segment:
    flags = SEG_READ
    if segment.flags & PF_W:
        flags |= SEG_WRITE
    if segment.flags & PF_X:
        flags |= SEG_EXECUTE
    return Segment(
        vaddr=segment.vaddr,
        data=segment.data,
        memsz=segment.memsz,
        flags=flags,
    )


def build(clean: bool = True, prefix: str | None = None, profile: str = "selftest") -> dict[str, object]:
    if profile not in PROFILE_VERSIONS:
        raise BuildError(f"未知构建 profile {profile}")
    if prefix is None:
        prefix = os.environ.get("MN10300_PREFIX", DEFAULT_PREFIX)
    version = PROFILE_VERSIONS[profile]
    toolchain = _check_toolchain(prefix)
    _run(_make_command(clean, prefix, profile))

    firmware_build = ROOT / "firmware" / "build"
    elf_path = firmware_build / "firmware.elf"
    map_path = firmware_build / "firmware.map"
    if not elf_path.is_file() or not map_path.is_file():
        raise BuildError("交叉编译未生成预期产物")

    elf = parse_elf(elf_path.read_bytes())
    isa_audit = _check_isa(elf_path, prefix)
    image = pack_image(
        elf.entry,
        [_to_protocol_segment(segment) for segment in elf.segments],
    )

    artifacts = profile_artifacts(profile)
    image_output = ROOT / artifacts["image"]
    manifest_output = ROOT / artifacts["manifest"]
    output = image_output.parent
    output.mkdir(parents=True, exist_ok=True)
    manifest_output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(elf_path, image_output.with_suffix(".elf"))
    shutil.copy2(map_path, image_output.with_suffix(".map"))
    image_output.write_bytes(image)

    manifest = {
        "version": version,
        "profile": profile,
        "protocol": "EMFW/1",
        "entry": f"0x{elf.entry:08X}",
        "image_bytes": len(image),
        "image_sha256": hashlib.sha256(image).hexdigest(),
        "elf_sha256": hashlib.sha256(elf.raw).hexdigest(),
        "toolchain": toolchain,
        "isa_audit": isa_audit,
    }
    manifest_output.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="构建 EM10-OpenFW 开发固件")
    parser.add_argument("--profile", choices=tuple(PROFILE_VERSIONS), default="selftest")
    parser.add_argument("--no-clean", action="store_true", help="保留已有对象文件")
    parser.add_argument(
        "--prefix",
        default=os.environ.get("MN10300_PREFIX", DEFAULT_PREFIX),
        help="MN10300 工具链前缀",
    )
    args = parser.parse_args()
    try:
        manifest = build(clean=not args.no_clean, prefix=args.prefix, profile=args.profile)
    except (BuildError, OSError, ValueError) as error:
        print(f"构建失败：{error}", file=sys.stderr)
        return 1
    print(f"构建完成：{manifest['version']}，{manifest['image_bytes']} 字节")
    print(f"SHA-256：{manifest['image_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
