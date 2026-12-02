"""推理任务接口：提交问题、查询任务、查询结果。"""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks
from pydantic import BaseModel

from backend.services import task_service, video_service
from backend.services.model_service import get_model_backend
from backend.utils.logging import get_logger

router = APIRouter(prefix="/api/tasks", tags=["tasks"])
log = get_logger("api.tasks")


class AskRequest(BaseModel):
    question: str
    mode: str = "video"
    timestamp: float | None = None
    frame: str | None = None


@router.post("/{task_id}/questions")
async def ask_question(task_id: str, payload: AskRequest, background: BackgroundTasks):
    record = task_service.submit_question(
        task_id, payload.question, payload.mode, payload.timestamp
    )
    task = task_service.get_task(task_id)
    video = video_service.video_store.get(task.video_id)
    model = get_model_backend()
    duration = video.duration if video else None
    video_path = video.path if video else ""
    background.add_task(
        task_service.run_inference,
        task_id,
        record.question_id,
        model,
        video_path,
        duration,
    )
    return {
        "question_id": record.question_id,
        "task_id": task_id,
        "status": task.status,
    }


@router.get("/{task_id}")
async def get_task(task_id: str):
    task = task_service.get_task(task_id)
    return task.to_status_view()


@router.get("/{task_id}/results")
async def get_task_results(task_id: str):
    task_service.get_task(task_id)
    return {"task_id": task_id, "records": task_service.get_results(task_id)}