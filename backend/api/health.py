"""健康检查接口。"""
from __future__ import annotations

from fastapi import APIRouter

from backend.services.model_service import get_model_status
from backend.utils.logging import get_logger

router = APIRouter(prefix="/api", tags=["health"])
log = get_logger("api.health")


@router.get("/health")
async def health():
    try:
        status = get_model_status()
        return {
            "ok": True,
            "model_loaded": status["model_loaded"],
            "mode": status["mode"],
            "model": status["model"],
            "reason": status["reason"],
        }
    except Exception as exc:  # noqa: BLE001 - 探活降级
        log.error("health_check_failed error=%s", exc)
        return {
            "ok": False,
            "model_loaded": False,
            "mode": "unknown",
            "model": None,
            "reason": str(exc) or "服务内部异常",
        }