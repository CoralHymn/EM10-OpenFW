"""EMCP/1 拍摄容器打包、严格解析与完整性校验。"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
import math
import struct
from typing import Any, Mapping

MAGIC = b"EMCP"
VERSION = 1
SHA256_SIZE = 32
HEADER_SIZE = 52
MAX_DIMENSION = 0xFFFF
MAX_METADATA_SIZE = 1024 * 1024
MAX_PAYLOAD_SIZE = 256 * 1024 * 1024
MAX_FILE_SIZE = HEADER_SIZE + MAX_METADATA_SIZE + MAX_PAYLOAD_SIZE

PIXEL_FORMATS = {
    "rgb24": 1,
    "rgba32": 2,
    "gray8": 3,
    "yuv422": 4,
}
_PIXEL_FORMAT_NAMES = {code: name for name, code in PIXEL_FORMATS.items()}
_BYTES_PER_PIXEL = {"rgb24": 3, "rgba32": 4, "gray8": 1, "yuv422": 2}
_HEADER = struct.Struct("<4sHHHHII32s")
_ZERO_SHA256 = b"\0" * SHA256_SIZE


class CaptureFormatError(ValueError):
    """拍摄容器格式、边界、元数据或校验失败。"""


@dataclass(frozen=True)
class Capture:
    """已解析的 EMCP/1 拍摄。"""

    width: int
    height: int
    pixel_format: str
    metadata: dict[str, Any]
    payload: bytes
    sha256: str
    magic: bytes = MAGIC
    version: int = VERSION


def _as_bytes(value: bytes | bytearray | memoryview, name: str) -> bytes:
    if not isinstance(value, (bytes, bytearray, memoryview)):
        raise CaptureFormatError(f"{name} 必须是字节数据")
    return bytes(value)


def _validate_dimension(value: int, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise CaptureFormatError(f"{name} 必须是整数")
    if not 1 <= value <= MAX_DIMENSION:
        raise CaptureFormatError(f"{name} 必须在 1 到 {MAX_DIMENSION} 之间")
    return value


def _validate_metadata_value(value: Any) -> None:
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise CaptureFormatError("metadata 不允许 NaN 或无穷值")
        return
    if isinstance(value, list):
        for item in value:
            _validate_metadata_value(item)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise CaptureFormatError("metadata 对象键必须是字符串")
            _validate_metadata_value(item)
        return
    raise CaptureFormatError("metadata 包含非 JSON 类型")


def _valid_filename(filename: Any) -> bool:
    if not isinstance(filename, str) or not filename or filename in {".", ".."}:
        return False
    if any(character in filename for character in ("/", "\\", "\0")):
        return False
    try:
        return len(filename.encode("utf-8")) <= 255
    except UnicodeError:
        return False


def _metadata_bytes(metadata: Mapping[str, Any]) -> tuple[bytes, dict[str, Any]]:
    if not isinstance(metadata, Mapping):
        raise CaptureFormatError("metadata 必须是 JSON 对象")
    copied = dict(metadata)
    _validate_metadata_value(copied)
    filename = copied.get("filename")
    if not isinstance(filename, str) or not filename:
        raise CaptureFormatError("metadata 必须包含非空 filename 字符串")
    if not _valid_filename(filename):
        raise CaptureFormatError("metadata.filename 必须是有效的基本文件名")
    try:
        encoded = json.dumps(
            copied,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError) as error:
        raise CaptureFormatError("metadata 无法编码为 JSON") from error
    if len(encoded) > MAX_METADATA_SIZE:
        raise CaptureFormatError("metadata 超出大小限制")
    return encoded, copied


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise CaptureFormatError(f"metadata JSON 键重复: {key}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise CaptureFormatError(f"metadata JSON 不允许常量: {value}")


def _parse_metadata(raw: bytes) -> dict[str, Any]:
    try:
        text = raw.decode("utf-8")
        metadata = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_json_constant,
        )
    except CaptureFormatError:
        raise
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise CaptureFormatError("metadata JSON 无效") from error
    if not isinstance(metadata, dict):
        raise CaptureFormatError("metadata JSON 顶层必须是对象")
    _validate_metadata_value(metadata)
    filename = metadata.get("filename")
    if not isinstance(filename, str) or not filename:
        raise CaptureFormatError("metadata 必须包含非空 filename 字符串")
    if not _valid_filename(filename):
        raise CaptureFormatError("metadata.filename 必须是有效的基本文件名")
    return metadata


def _payload_size(width: int, height: int, pixel_format: str) -> int:
    if pixel_format == "yuv422" and width % 2:
        raise CaptureFormatError("yuv422 宽度必须为偶数")
    return width * height * _BYTES_PER_PIXEL[pixel_format]


def _container_digest(header: bytes, metadata: bytes, payload: bytes) -> bytes:
    return hashlib.sha256(header + metadata + payload).digest()


def serialize(
    width: int | Capture,
    height: int | None = None,
    pixel_format: str | None = None,
    metadata: Mapping[str, Any] | None = None,
    payload: bytes | bytearray | memoryview | None = None,
    *,
    max_bytes: int | None = None,
) -> bytes:
    """生成确定性的 EMCP/1 容器，也可直接序列化 Capture 对象。"""

    if isinstance(width, Capture):
        if any(value is not None for value in (height, pixel_format, metadata, payload)):
            raise CaptureFormatError("serialize(Capture) 不接受额外字段")
        capture = width
        width, height = capture.width, capture.height
        pixel_format, metadata, payload = capture.pixel_format, capture.metadata, capture.payload

    if height is None or pixel_format is None or metadata is None or payload is None:
        raise CaptureFormatError("serialize 需要 width、height、pixel_format、metadata 和 payload")
    width = _validate_dimension(width, "width")
    height = _validate_dimension(height, "height")
    if not isinstance(pixel_format, str) or pixel_format not in PIXEL_FORMATS:
        raise CaptureFormatError("不支持的 pixel format")
    pixel_bytes = _as_bytes(payload, "payload")
    expected_size = _payload_size(width, height, pixel_format)
    if len(pixel_bytes) != expected_size:
        raise CaptureFormatError(
            f"payload 长度错误: 需要 {expected_size} 字节，实际 {len(pixel_bytes)} 字节"
        )
    if len(pixel_bytes) > MAX_PAYLOAD_SIZE:
        raise CaptureFormatError("payload 超出大小限制")
    metadata_bytes, _copied = _metadata_bytes(metadata)
    file_size = HEADER_SIZE + len(metadata_bytes) + len(pixel_bytes)
    if file_size > MAX_FILE_SIZE:
        raise CaptureFormatError("拍摄容器超出大小限制")
    if max_bytes is not None:
        if not isinstance(max_bytes, int) or isinstance(max_bytes, bool) or max_bytes < 0:
            raise CaptureFormatError("max_bytes 必须是非负整数")
        if file_size > max_bytes:
            raise CaptureFormatError("拍摄容器超出可用写入空间")

    header = _HEADER.pack(
        MAGIC,
        VERSION,
        width,
        height,
        PIXEL_FORMATS[pixel_format],
        len(metadata_bytes),
        len(pixel_bytes),
        _ZERO_SHA256,
    )
    digest = _container_digest(header, metadata_bytes, pixel_bytes)
    return header[:-SHA256_SIZE] + digest + metadata_bytes + pixel_bytes


def parse(data: bytes | bytearray | memoryview) -> Capture:
    """严格解析 EMCP/1 容器并验证 SHA-256。"""

    raw = _as_bytes(data, "拍摄容器")
    if len(raw) < HEADER_SIZE:
        raise CaptureFormatError("拍摄容器短于文件头")
    if len(raw) > MAX_FILE_SIZE:
        raise CaptureFormatError("拍摄容器超出大小限制")

    (
        magic,
        version,
        width,
        height,
        format_code,
        metadata_size,
        payload_size,
        stored_digest,
    ) = _HEADER.unpack_from(raw, 0)
    if magic != MAGIC:
        raise CaptureFormatError("拍摄容器魔数错误")
    if version != VERSION:
        raise CaptureFormatError("拍摄容器版本不受支持")
    _validate_dimension(width, "width")
    _validate_dimension(height, "height")
    if format_code not in _PIXEL_FORMAT_NAMES:
        raise CaptureFormatError("不支持的 pixel format")
    if payload_size > MAX_PAYLOAD_SIZE:
        raise CaptureFormatError("payload 超出大小限制")
    if metadata_size > MAX_METADATA_SIZE:
        raise CaptureFormatError("metadata 超出大小限制")
    pixel_format = _PIXEL_FORMAT_NAMES[format_code]
    expected_payload_size = _payload_size(width, height, pixel_format)
    if payload_size != expected_payload_size:
        raise CaptureFormatError("payload_size 与尺寸和像素格式不一致")

    expected_file_size = HEADER_SIZE + metadata_size + payload_size
    if len(raw) != expected_file_size:
        if len(raw) < expected_file_size:
            raise CaptureFormatError("拍摄容器被截断")
        raise CaptureFormatError("拍摄容器包含未声明数据")

    metadata_end = HEADER_SIZE + metadata_size
    metadata_bytes = raw[HEADER_SIZE:metadata_end]
    pixel_bytes = raw[metadata_end:]
    metadata = _parse_metadata(metadata_bytes)
    digest_input = raw[: HEADER_SIZE - SHA256_SIZE] + _ZERO_SHA256 + raw[HEADER_SIZE:]
    if not hmac.compare_digest(stored_digest, hashlib.sha256(digest_input).digest()):
        raise CaptureFormatError("SHA-256 校验失败")
    return Capture(
        width=width,
        height=height,
        pixel_format=pixel_format,
        metadata=metadata,
        payload=pixel_bytes,
        sha256=stored_digest.hex(),
    )


def verify(data: bytes | bytearray | memoryview) -> bool:
    """返回容器是否通过严格解析和完整性校验。"""

    try:
        parse(data)
    except CaptureFormatError:
        return False
    return True


def capture_digest(data: bytes | bytearray | memoryview | Capture) -> str:
    """返回已验证容器完整文件的 SHA-256 十六进制摘要。"""

    if isinstance(data, Capture):
        raw = serialize(data)
    else:
        raw = _as_bytes(data, "拍摄容器")
        parse(raw)
    return hashlib.sha256(raw).hexdigest()
