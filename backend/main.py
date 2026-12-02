"""FrameTalk FastAPI 后端入口。"""
from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):  # 支持 python backend/main.py 直接运行
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.api import health, tasks, videos
from backend.config import settings
from backend.services import model_service
from backend.utils.errors import AppError
from backend.utils.logging import get_logger, setup_logging
from backend.utils.paths import ensure_dirs

setup_logging()
log = get_logger("main")

app = FastAPI(title="FrameTalk Backend", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins) or ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def on_startup() -> None:
    ensure_dirs()
    backend = model_service.get_model_backend()
    ready, reason = backend.is_ready()
    log.info(
        "startup mode=%s model=%s ready=%s reason=%s",
        backend.mode,
        backend.model_name,
        ready,
        reason or "",
    )


@app.exception_handler(AppError)
async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(status_code=exc.http_status, content=exc.to_dict())


@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "error_code": "VALIDATION_ERROR",
            "message": "请求参数校验失败",
            "detail": exc.errors(),
        },
    )


app.include_router(health.router)
app.include_router(videos.router)
app.include_router(tasks.router)


@app.get("/")
async def root():
    return {
        "service": "FrameTalk Backend",
        "mode": settings.model_mode,
        "docs": "/docs",
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=False)