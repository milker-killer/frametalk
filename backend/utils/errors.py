"""统一错误体与业务异常。"""
from __future__ import annotations

from typing import Any


class AppError(Exception):
    """带错误码与 HTTP 状态码的业务异常。"""

    def __init__(
        self,
        error_code: str,
        message: str,
        http_status: int = 400,
        detail: Any = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.http_status = http_status
        self.detail = detail

    def to_dict(self) -> dict[str, Any]:
        body: dict[str, Any] = {"error_code": self.error_code, "message": self.message}
        if self.detail is not None:
            body["detail"] = self.detail
        return body


class ModelNotReadyError(AppError):
    def __init__(self, message: str, detail: Any = None) -> None:
        super().__init__("MODEL_NOT_READY", message, 503, detail)


class TaskNotFoundError(AppError):
    def __init__(self, task_id: str) -> None:
        super().__init__("TASK_NOT_FOUND", "任务不存在或已过期", 404, {"task_id": task_id})


class TaskBusyError(AppError):
    def __init__(self, task_id: str) -> None:
        super().__init__("TASK_BUSY", "任务正在处理中，请勿重复提交", 409, {"task_id": task_id})


def unsupported_format(detail: Any = None) -> AppError:
    return AppError(
        "UNSUPPORTED_FORMAT",
        "不支持的文件格式，请上传 MP4 / MOV / WebM 视频",
        415,
        detail,
    )


def file_too_large(detail: Any = None) -> AppError:
    return AppError("FILE_TOO_LARGE", "文件过大，超出上传上限", 413, detail)


def upload_failed(detail: Any = None) -> AppError:
    return AppError("UPLOAD_FAILED", "上传失败，请重试", 400, detail)


def storage_error(detail: Any = None) -> AppError:
    return AppError("STORAGE_ERROR", "服务器保存失败，请重试", 500, detail)


def empty_question() -> AppError:
    return AppError("EMPTY_QUESTION", "问题不能为空", 400)


def invalid_frame(detail: Any = None) -> AppError:
    return AppError("INVALID_FRAME", "当前帧数据无效，请重新锁定帧", 400, detail)


def invalid_mode(detail: Any = None) -> AppError:
    return AppError("INVALID_MODE", "问答模式必须为 video 或 frame", 400, detail)