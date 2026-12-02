"""推理任务管理与状态机：任务/问答记录、合法状态流转、后台推理调度。"""
from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from backend.services.model_service import InferenceResult, ModelRequest
from backend.utils import errors
from backend.utils.logging import get_logger

log = get_logger("task")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class TaskStatus(str, Enum):
    pending = "pending"
    processing = "processing"
    completed = "completed"
    failed = "failed"


class QaMode(str, Enum):
    video = "video"
    frame = "frame"


@dataclass
class QARecord:
    question_id: str
    task_id: str
    question: str
    mode: str
    timestamp: float | None = None
    answer: str | None = None
    answer_time: str | None = None
    elapsed: float | None = None
    source: str = "mock"
    status: str = "pending"

    def to_view(self) -> dict[str, Any]:
        return {
            "question_id": self.question_id,
            "question": self.question,
            "mode": self.mode,
            "answer": self.answer,
            "timestamp": self.timestamp,
            "answer_time": self.answer_time,
            "elapsed": self.elapsed,
            "source": self.source,
            "status": self.status,
        }


@dataclass
class InferenceTask:
    task_id: str
    video_id: str
    mode: str = "video"
    status: str = "pending"
    progress: int | None = None
    error: str | None = None
    created_at: str = field(default_factory=now_iso)
    records: list[QARecord] = field(default_factory=list)

    def to_status_view(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "video_id": self.video_id,
            "mode": self.mode,
            "status": self.status,
            "progress": self.progress,
            "error": self.error,
            "created_at": self.created_at,
            "results": [record.to_view() for record in self.records],
        }


class TaskStore:
    """内存任务存储，预留持久化替换接口。"""

    def __init__(self) -> None:
        self._tasks: dict[str, InferenceTask] = {}
        self._lock = threading.RLock()

    def create(self, task: InferenceTask) -> InferenceTask:
        with self._lock:
            self._tasks[task.task_id] = task
        return task

    def get(self, task_id: str) -> InferenceTask | None:
        with self._lock:
            return self._tasks.get(task_id)

    @property
    def lock(self) -> threading.RLock:
        return self._lock


task_store = TaskStore()

# 合法迁移表。processing -> completed/failed 为轮内终态；
# completed/failed -> processing 表示同一任务发起新一轮问答或重试（新一轮，非对既有结果的逆向）。
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    TaskStatus.pending.value: {TaskStatus.processing.value},
    TaskStatus.processing.value: {TaskStatus.completed.value, TaskStatus.failed.value},
    TaskStatus.completed.value: {TaskStatus.processing.value},
    TaskStatus.failed.value: {TaskStatus.processing.value},
}


def transition(task: InferenceTask, next_status: str) -> bool:
    with task_store.lock:
        current = task.status
        if next_status == current:
            return True
        if next_status not in ALLOWED_TRANSITIONS.get(current, set()):
            log.warning(
                "illegal_transition task_id=%s from=%s to=%s", task.task_id, current, next_status
            )
            raise errors.AppError(
                "INVALID_STATE", f"非法状态变更：{current} → {next_status}", 409
            )
        task.status = next_status
        return True


def create_task(video_id: str) -> InferenceTask:
    task = InferenceTask(task_id=uuid.uuid4().hex, video_id=video_id)
    task_store.create(task)
    log.info("task_created task_id=%s video_id=%s", task.task_id, video_id)
    return task


def get_task(task_id: str) -> InferenceTask:
    task = task_store.get(task_id)
    if task is None:
        raise errors.TaskNotFoundError(task_id)
    return task


def submit_question(
    task_id: str,
    question: str,
    mode: str = "video",
    timestamp: float | None = None,
) -> QARecord:
    question = (question or "").strip()
    if not question:
        raise errors.empty_question()
    if mode not in (QaMode.video.value, QaMode.frame.value):
        raise errors.invalid_mode({"mode": mode})
    if mode == QaMode.frame.value and timestamp is None:
        raise errors.invalid_frame({"reason": "mode=frame 需要 timestamp"})

    with task_store.lock:
        task = get_task(task_id)
        if task.status == TaskStatus.processing.value:
            raise errors.TaskBusyError(task_id)
        record = QARecord(
            question_id=uuid.uuid4().hex,
            task_id=task_id,
            question=question,
            mode=mode,
            timestamp=timestamp,
        )
        task.records.append(record)
        task.mode = mode
        task.error = None
        task.progress = 0
        transition(task, TaskStatus.processing.value)
        log.info(
            "question_accepted task_id=%s question_id=%s mode=%s",
            task_id,
            record.question_id,
            mode,
        )
        return record


def run_inference(
    task_id: str,
    question_id: str,
    model: Any,
    video_path: str,
    duration: float | None = None,
) -> None:
    """后台推理执行体，供 FastAPI BackgroundTasks 调用。"""
    with task_store.lock:
        task = task_store.get(task_id)
        record = None
        if task is not None:
            record = next((r for r in task.records if r.question_id == question_id), None)
    if task is None or record is None:
        log.warning("run_inference_missing task_id=%s question_id=%s", task_id, question_id)
        return

    try:
        request = ModelRequest(
            video_path=video_path,
            question=record.question,
            mode=record.mode,
            timestamp=record.timestamp,
            duration=duration,
        )
        result: InferenceResult = model.infer(request)
        with task_store.lock:
            record.answer = result.answer
            record.answer_time = now_iso()
            record.elapsed = result.elapsed
            record.source = result.source
            if result.timestamp is not None:
                record.timestamp = result.timestamp
            record.status = "completed"
            task.progress = 100
            transition(task, TaskStatus.completed.value)
        log.info(
            "task_completed task_id=%s question_id=%s elapsed=%s",
            task_id,
            question_id,
            result.elapsed,
        )
    except Exception as exc:  # noqa: BLE001 - 统一收敛为 failed
        with task_store.lock:
            record.status = "failed"
            task.error = str(exc) or "推理失败"
            try:
                transition(task, TaskStatus.failed.value)
            except errors.AppError:
                task.status = TaskStatus.failed.value
            task.progress = None
        log.error("task_failed task_id=%s error=%s", task_id, exc)


def get_results(task_id: str) -> list[dict[str, Any]]:
    task = get_task(task_id)
    return [record.to_view() for record in task.records]