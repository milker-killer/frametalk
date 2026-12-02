"""应用配置：集中读取环境变量，禁止在代码中硬编码地址、路径与运行模式。"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent


def _load_env_files() -> None:
    """依次加载项目根目录与 backend 目录下的 .env（不覆盖已存在的环境变量）。"""
    for path in (PROJECT_ROOT / ".env", BACKEND_DIR / ".env"):
        if not path.is_file():
            continue
        try:
            lines = path.read_text(encoding="utf-8-sig").splitlines()
        except OSError:
            continue
        for raw in lines:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


_load_env_files()


def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name)
    return default if value is None else value


def _env_int(name: str, default: int) -> int:
    try:
        return int(str(os.environ.get(name, default)).strip())
    except (TypeError, ValueError):
        return default


def _env_list(name: str, default: list[str]) -> list[str]:
    raw = os.environ.get(name)
    if not raw:
        return list(default)
    items = [item.strip() for item in raw.split(",") if item.strip()]
    return items or list(default)


@dataclass(frozen=True)
class Settings:
    model_mode: str
    upload_max_mb: int
    task_timeout_sec: int
    cors_origins: tuple[str, ...]
    onestreamer_cmd: str
    onestreamer_workdir: str
    onestreamer_weights: str
    upload_dir: Path
    output_dir: Path

    @property
    def upload_max_bytes(self) -> int:
        return self.upload_max_mb * 1024 * 1024


def load_settings() -> Settings:
    mode = _env("MODEL_MODE", "mock").strip().lower()
    if mode not in ("mock", "real"):
        mode = "mock"

    upload_dir = Path(_env("UPLOAD_DIR", str(PROJECT_ROOT / "uploads"))).resolve()
    output_dir = Path(_env("OUTPUT_DIR", str(PROJECT_ROOT / "outputs"))).resolve()

    cors = _env_list(
        "CORS_ORIGINS",
        [
            "http://localhost:8000",
            "http://127.0.0.1:8000",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "https://incomparable-genie-56c85c.netlify.app",
        ],
    )

    return Settings(
        model_mode=mode,
        upload_max_mb=_env_int("UPLOAD_MAX_MB", 500),
        task_timeout_sec=_env_int("TASK_TIMEOUT_SEC", 300),
        cors_origins=tuple(cors),
        onestreamer_cmd=_env("ONESTREAMER_CMD", ""),
        onestreamer_workdir=_env("ONESTREAMER_WORKDIR", ""),
        onestreamer_weights=_env("ONESTREAMER_WEIGHTS", ""),
        upload_dir=upload_dir,
        output_dir=output_dir,
    )


settings = load_settings()