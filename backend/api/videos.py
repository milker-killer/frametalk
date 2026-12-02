"""视频上传接口。"""
from __future__ import annotations

from fastapi import APIRouter, File, Form, UploadFile

from backend.services import task_service, video_service
from backend.utils.logging import get_logger

router = APIRouter(prefix="/api", tags=["videos"])
log = get_logger("api.videos")


@router.post("/videos")
async def upload_video(
    file: UploadFile = File(...),
    create_task: bool = Form(True),
):
    video = video_service.save_upload(file)
    task_id = None
    if create_task:
        task = task_service.create_task(video.video_id)
        task_id = task.task_id
    log.info("upload_ok video_id=%s task_id=%s", video.video_id, task_id)
    return {
        "video_id": video.video_id,
        "task_id": task_id,
        "status": "pending" if task_id else "uploaded",
        "file_name": video.file_name,
        "format": video.format,
        "size": video.size,
        "duration": video.duration,
    }