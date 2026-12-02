"""视频上传、格式/大小校验、落盘隔离与元数据解析。"""
from __future__ import annotations

import shutil
import subprocess
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.config import settings
from backend.utils import errors
from backend.utils.logging import get_logger
from backend.utils.paths import ensure_dirs, video_path

log = get_logger("video")

SUPPORTED_EXTS = {".mp4", ".mov", ".webm", ".m4v"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Video:
    video_id: str
    file_name: str
    format: str
    size: int
    duration: float | None
    path: str
    upload_status: str = "uploaded"
    created_at: str = field(default_factory=_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "video_id": self.video_id,
            "file_name": self.file_name,
            "format": self.format,
            "size": self.size,
            "duration": self.duration,
            "upload_status": self.upload_status,
            "created_at": self.created_at,
        }


class VideoStore:
    """内存视频记录存储，预留持久化替换点。"""

    def __init__(self) -> None:
        self._items: dict[str, Video] = {}
        self._lock = threading.RLock()

    def create(self, video: Video) -> Video:
        with self._lock:
            self._items[video.video_id] = video
        return video

    def get(self, video_id: str) -> Video | None:
        with self._lock:
            return self._items.get(video_id)


video_store = VideoStore()


def validate_format(file_name: str) -> str:
    ext = Path(file_name or "").suffix.lower()
    if ext not in SUPPORTED_EXTS:
        raise errors.unsupported_format(
            {"file_name": file_name, "supported": sorted(x.lstrip(".") for x in SUPPORTED_EXTS)}
        )
    return ext


def _ffprobe_duration(path: Path) -> float | None:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    try:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return round(float(proc.stdout.strip()), 3)
    except (ValueError, OSError, subprocess.SubprocessError):
        return None
    return None


def parse_metadata(path: Path) -> float | None:
    """尽量解析视频时长；OpenCV 不可用时回退 FFprobe，仍失败返回 None。"""
    duration: float | None = None
    try:
        import cv2  # type: ignore

        cap = cv2.VideoCapture(str(path))
        if cap.isOpened():
            fps = cap.get(cv2.CAP_PROP_FPS) or 0
            frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
            if fps > 0 and frames > 0:
                duration = round(float(frames) / float(fps), 3)
            cap.release()
    except Exception as exc:  # noqa: BLE001 - OpenCV 可选
        log.warning("opencv_metadata_failed error=%s", exc)
    if duration is None:
        duration = _ffprobe_duration(path)
    return duration


def save_upload(upload_file: Any) -> Video:
    """流式接收上传文件，先写 .part 再原子重命名，保证落盘原子性与大小上限。"""
    ensure_dirs()
    file_name = getattr(upload_file, "filename", None) or "video"
    ext = validate_format(file_name)
    video_id = uuid.uuid4().hex
    dest = video_path(video_id, ext)
    part = dest.with_suffix(dest.suffix + ".part")
    max_bytes = settings.upload_max_bytes
    size = 0

    try:
        stream = upload_file.file
        with open(part, "wb") as out:
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    raise errors.file_too_large({"limit_mb": settings.upload_max_mb})
                out.write(chunk)
        if size == 0:
            part.unlink(missing_ok=True)
            raise errors.upload_failed({"reason": "empty file"})
        part.replace(dest)
    except errors.AppError:
        part.unlink(missing_ok=True)
        raise
    except OSError as exc:
        part.unlink(missing_ok=True)
        raise errors.storage_error(str(exc)) from exc

    duration = parse_metadata(dest)
    fmt = ext.lstrip(".").upper()
    video = Video(
        video_id=video_id,
        file_name=file_name,
        format=fmt,
        size=size,
        duration=duration,
        path=str(dest),
    )
    video_store.create(video)
    log.info("video_saved video_id=%s size=%s duration=%s", video_id, size, duration)
    return video