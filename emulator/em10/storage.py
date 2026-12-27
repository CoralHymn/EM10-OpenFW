"""拍摄容器在 FAT32 上的落盘、读回和失败语义。"""

from __future__ import annotations

from dataclasses import dataclass

from protocol.block_device import NoSpaceError, StorageError
from protocol.capture import Capture, capture_digest, parse, serialize
from protocol.fat32 import Fat32Exists, Fat32InvalidPath, Fat32Volume


@dataclass(frozen=True)
class CaptureReceipt:
    filename: str
    path: str
    size: int
    sha256: str
    capture_sha256: str


class CaptureStorage:
    """把拍摄容器写入 FAT32，并在返回成功前完整读回验证。"""

    def __init__(self, volume: Fat32Volume, *, directory: str = "/DCIM") -> None:
        if not isinstance(directory, str) or not directory:
            raise ValueError("directory 必须是非空路径")
        self.volume = volume
        self.directory = directory.rstrip("/") or "/"

    @staticmethod
    def _filename(filename: str) -> str:
        if not isinstance(filename, str) or not filename or filename in (".", ".."):
            raise Fat32InvalidPath("拍摄文件名非法")
        if any(character in filename for character in ("/", "\\", "\x00")):
            raise Fat32InvalidPath("拍摄文件名不能包含路径分隔符")
        if len(filename.encode("utf-8")) > 255:
            raise Fat32InvalidPath("拍摄文件名过长")
        return filename

    def _path(self, filename: str) -> str:
        filename = self._filename(filename)
        if self.directory == "/":
            return "/" + filename
        return self.directory + "/" + filename

    @property
    def available_bytes(self) -> int:
        return self.volume.free_clusters * self.volume.block_size * self.volume.sectors_per_cluster

    def save(
        self,
        capture: Capture | bytes,
        filename: str | None = None,
        *,
        overwrite: bool = False,
    ) -> CaptureReceipt:
        filename = self._filename(filename or (capture.metadata.get("filename") if isinstance(capture, Capture) else ""))
        if isinstance(capture, Capture):
            metadata = dict(capture.metadata)
            metadata["filename"] = filename
            capture = Capture(
                width=capture.width,
                height=capture.height,
                pixel_format=capture.pixel_format,
                metadata=metadata,
                payload=capture.payload,
                sha256=capture.sha256,
                magic=capture.magic,
                version=capture.version,
            )
            raw = serialize(capture)
        else:
            parsed = parse(capture)
            metadata = dict(parsed.metadata)
            metadata["filename"] = filename
            capture = Capture(
                width=parsed.width,
                height=parsed.height,
                pixel_format=parsed.pixel_format,
                metadata=metadata,
                payload=parsed.payload,
                sha256=parsed.sha256,
                magic=parsed.magic,
                version=parsed.version,
            )
            raw = serialize(capture)
        if len(raw) > self.available_bytes:
            raise NoSpaceError("FAT32 剩余空间不足以保存拍摄文件")
        path = self._path(filename)
        if self.volume.exists(path) and not overwrite:
            raise Fat32Exists(f"拍摄文件已存在：{path}")
        created = not self.volume.exists(path)
        previous = self.volume.read_bytes(path) if not created else None
        try:
            self.volume.write_bytes(path, raw)
            read_back = self.volume.read_bytes(path)
            verified = parse(read_back)
            if verified.metadata.get("filename") != filename:
                raise StorageError("拍摄文件与元数据文件名不一致")
            if capture_digest(read_back) != capture_digest(raw):
                raise StorageError("拍摄文件读回摘要不一致")
        except Exception:
            try:
                if created:
                    self.volume.unlink(path)
                elif previous is not None:
                    self.volume.write_bytes(path, previous)
            except Exception:
                pass
            raise
        return CaptureReceipt(
            filename=filename,
            path=path,
            size=len(raw),
            sha256=capture_digest(raw),
            capture_sha256=capture_digest(read_back),
        )

    def save_rgb(
        self,
        rgb: bytes,
        width: int,
        height: int,
        *,
        filename: str,
        metadata: dict[str, object] | None = None,
        overwrite: bool = False,
    ) -> CaptureReceipt:
        values = dict(metadata or {})
        values["filename"] = filename
        capture = Capture(
            width=width,
            height=height,
            pixel_format="rgb24",
            metadata=values,
            payload=rgb,
            sha256="",
        )
        return self.save(capture, filename, overwrite=overwrite)

    def load(self, filename: str) -> Capture:
        path = self._path(filename)
        capture = parse(self.volume.read_bytes(path))
        if capture.metadata.get("filename") != filename:
            raise StorageError("拍摄文件与元数据文件名不一致")
        return capture

    def verify(self, filename: str) -> str:
        return capture_digest(self.load(filename))


__all__ = ["CaptureReceipt", "CaptureStorage"]
