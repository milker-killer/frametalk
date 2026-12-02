"""存储目录隔离与安全路径拼接，防止路径穿越。"""
from __future__ import annotations

from pathlib import Path

from backend.config import settings


def ensure_dirs() -> None:
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    settings.output_dir.mkdir(parents=True, exist_ok=True)


def safe_join(base: Path, *parts: str) -> Path:
    """在 base 目录内安全拼接路径，越界则拒绝。"""
    base_resolved = base.resolve()
    candidate = base_resolved.joinpath(*parts).resolve()
    try:
        candidate.relative_to(base_resolved)
    except ValueError as exc:
        raise ValueError("非法路径，拒绝访问") from exc
    return candidate


def video_path(video_id: str, ext: str) -> Path:
    suffix = ext if ext.startswith(".") else f".{ext}"
    return safe_join(settings.upload_dir, f"{video_id}{suffix.lower()}")


def output_path(task_id: str, suffix: str = ".jsonl") -> Path:
    return safe_join(settings.output_dir, f"{task_id}{suffix}")