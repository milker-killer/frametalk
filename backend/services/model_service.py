"""模型服务层：统一推理入口，MOCK / REAL 可切换，与 FastAPI 路由解耦。

约束：
- REAL 模式通过子进程调用 OneStreamer 官方推理程序，不自行模拟模型结果。
- 官方输出以 JSONL/JSON 解析并归一化为 InferenceResult。
- 未取得权重或未配置官方入口时 is_ready() 返回 False 并携带原因，REAL 推理返回明确错误。
"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import tempfile
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from backend.config import settings
from backend.utils.errors import ModelNotReadyError
from backend.utils.logging import get_logger

log = get_logger("model")


@dataclass
class ModelRequest:
    video_path: str
    question: str
    mode: str = "video"
    timestamp: float | None = None
    duration: float | None = None
    frame_data_url: str | None = None


@dataclass
class InferenceResult:
    answer: str
    timestamp: float | None = None
    elapsed: float = 0.0
    source: str = "mock"
    raw_summary: str = ""


class ResultParser(ABC):
    """官方原始输出解析协议。"""

    @abstractmethod
    def parse(self, raw_text: str, task_timestamp: float | None = None) -> InferenceResult:
        ...


class JsonlResultParser(ResultParser):
    """解析 OneStreamer 官方 JSONL/JSON 输出，归一化为 InferenceResult。"""

    ANSWER_KEYS = ("answer", "response", "text", "output", "prediction", "result")
    TIME_KEYS = ("timestamp", "time", "start", "start_time")

    def parse(self, raw_text: str, task_timestamp: float | None = None) -> InferenceResult:
        answers: list[str] = []
        ts = task_timestamp
        for raw in raw_text.splitlines():
            line = raw.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue
            for key in self.ANSWER_KEYS:
                value = obj.get(key)
                if isinstance(value, str) and value.strip():
                    answers.append(value.strip())
                    break
                if isinstance(value, dict):
                    inner = value.get("answer") or value.get("text")
                    if isinstance(inner, str) and inner.strip():
                        answers.append(inner.strip())
                        break
            for key in self.TIME_KEYS:
                if isinstance(obj.get(key), (int, float)):
                    ts = float(obj[key])
                    break
        return InferenceResult(
            answer="\n".join(answers).strip(),
            timestamp=ts,
            elapsed=0.0,
            source="real",
            raw_summary=raw_text.strip()[:500],
        )


class ModelBackend(ABC):
    mode: str = "mock"
    model_name: str = "unknown"

    @abstractmethod
    def load(self) -> None:
        ...

    @abstractmethod
    def is_ready(self) -> tuple[bool, str]:
        ...

    @abstractmethod
    def infer(self, request: ModelRequest) -> InferenceResult:
        ...


class MockModelBackend(ModelBackend):
    """MOCK 后端：基于问题关键词生成模拟回答，明确标注 MOCK，禁止伪装真实推理。"""

    mode = "mock"
    model_name = "mock-onestreamer"

    def load(self) -> None:  # noqa: D401 - 无需加载
        return None

    def is_ready(self) -> tuple[bool, str]:
        return True, ""

    def infer(self, request: ModelRequest) -> InferenceResult:
        started = time.time()
        answer = self._compose(request)
        return InferenceResult(
            answer=answer,
            timestamp=request.timestamp,
            elapsed=round(time.time() - started, 2),
            source="mock",
            raw_summary="mock",
        )

    def _compose(self, request: ModelRequest) -> str:
        question = request.question or ""
        scope = "整段视频" if request.mode == "video" else "当前锁定帧"
        stamp = ""
        if request.mode == "frame" and request.timestamp is not None:
            stamp = f"（约 {self._fmt_time(request.timestamp)}）"
        duration = f"视频时长约 {request.duration:.1f} 秒。" if request.duration else ""

        has = lambda *keys: any(k in question for k in keys)  # noqa: E731
        if has("人", "谁", "人物", "做什么", "干什么", "行为"):
            points = [
                "可见主体：画面中央区域存在活动对象，动作具有连续性。",
                "行为推断：更像是在进行某项操作或移动，而非静止。",
                "建议：如需精确人数与轨迹，请提供更清晰的片段或后续接入视觉感知模块。",
            ]
            lead = f"这是一段关于{scope}{stamp}的模拟理解结果。"
        elif has("车", "车辆", "移动", "穿过", "经过"):
            points = [
                "场景判断：画面中存在横向移动的物体。",
                "运动方向：大致沿画面对角线方向移动。",
                "说明：以上为基于问题关键词的模拟描述。",
            ]
            lead = f"针对{scope}{stamp}的车辆/移动问题，模拟回答如下。"
        elif has("最后", "几秒", "10 秒", "结尾"):
            points = [
                "时间线：最后一段画面动作密度较高的区域集中在片段中后段。",
                "事件概括：主体持续出现在画面内，未见明显静止。",
                "说明：以上为模拟结果，非真实推理。",
            ]
            lead = f"关于{scope}结尾片段的模拟总结。"
        else:
            points = [
                "整体场景：画面主体清晰，构图稳定，环境信息可辨识。",
                "主要活动：主体在画面中持续存在并有小幅位移。",
                "说明：以上为模拟结果，仅用于前后端联调演示。",
            ]
            lead = f"这是针对{scope}{stamp}的模拟视频理解结果。{duration}"

        body = "\n".join(f"· {p}" for p in points)
        tail = "\n\n[MOCK] 当前为 MOCK 模式输出，未调用 OneStreamer 真实模型。接入权重并切换到 REAL 模式后将返回真实推理结果。"
        return f"{lead}\n\n{body}{tail}"

    @staticmethod
    def _fmt_time(sec: float) -> str:
        value = max(0.0, float(sec))
        minutes = int(value // 60)
        seconds = value - minutes * 60
        return f"{minutes:02d}:{seconds:04.1f}"


class OneStreamerBackend(ModelBackend):
    """REAL 后端：通过子进程调用 OneStreamer 官方推理程序，解析其 JSONL/JSON 输出。"""

    mode = "real"
    model_name = "OneStreamer-4B"

    def __init__(self) -> None:
        self._ready = False
        self._reason = "未初始化"
        self._parser: ResultParser = JsonlResultParser()

    def load(self) -> None:
        cmd = (settings.onestreamer_cmd or "").strip()
        if not cmd:
            self._ready = False
            self._reason = "未配置 ONESTREAMER_CMD（OneStreamer 官方推理程序入口）"
            return
        weights = (settings.onestreamer_weights or "").strip()
        if weights and not Path(weights).exists():
            self._ready = False
            self._reason = f"未找到模型权重：{weights}"
            return
        self._ready = True
        self._reason = ""

    def is_ready(self) -> tuple[bool, str]:
        return self._ready, self._reason

    def _build_command(self, request: ModelRequest, out_path: Path) -> list[str]:
        template = settings.onestreamer_cmd
        mapping = {
            "video": request.video_path,
            "question": request.question,
            "output": str(out_path),
            "mode": request.mode,
            "timestamp": "" if request.timestamp is None else f"{request.timestamp}",
            "frame": request.frame_data_url or "",
        }
        rendered = template
        for key, value in mapping.items():
            rendered = rendered.replace("{" + key + "}", str(value))
        return shlex.split(rendered, posix=os.name != "nt")

    def infer(self, request: ModelRequest) -> InferenceResult:
        if not self._ready:
            raise ModelNotReadyError(
                "真实模型不可用，请稍后重试或切换 MOCK 模式", self._reason
            )

        started = time.time()
        workdir = (settings.onestreamer_workdir or "").strip() or None
        tmp_dir = Path(tempfile.mkdtemp(prefix="onestreamer_"))
        out_path = tmp_dir / "result.jsonl"
        command = self._build_command(request, out_path)
        log.info("onestreamer_invoke cmd=%s", " ".join(command[:4]))

        try:
            proc = subprocess.run(
                command,
                cwd=workdir,
                capture_output=True,
                text=True,
                timeout=settings.task_timeout_sec,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("推理超时") from exc
        except OSError as exc:
            raise RuntimeError(f"无法启动 OneStreamer 推理程序：{exc}") from exc

        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()[:300]
            raise RuntimeError(f"OneStreamer 推理失败（退出码 {proc.returncode}）：{detail}")

        raw = ""
        if out_path.exists():
            raw = out_path.read_text(encoding="utf-8", errors="replace")
        if not raw:
            raw = proc.stdout or ""

        result = self._parser.parse(raw, request.timestamp)
        result.elapsed = round(time.time() - started, 2)
        if not result.answer:
            raise RuntimeError("模型未返回有效回答")
        return result


_backend: ModelBackend | None = None


def create_model_backend(mode: str) -> ModelBackend:
    backend: ModelBackend = OneStreamerBackend() if mode == "real" else MockModelBackend()
    backend.load()
    return backend


def get_model_backend() -> ModelBackend:
    global _backend
    if _backend is None:
        _backend = create_model_backend(settings.model_mode)
    return _backend


def get_model_status() -> dict[str, Any]:
    backend = get_model_backend()
    ready, reason = backend.is_ready()
    model_loaded = bool(ready) if backend.mode == "real" else False
    return {
        "mode": backend.mode,
        "model_loaded": model_loaded,
        "model": backend.model_name,
        "reason": reason or None,
    }