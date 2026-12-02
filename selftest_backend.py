import io

from backend.main import app
from backend.services import model_service, task_service, video_service
from backend.utils import errors


def check(cond, msg):
    print(("PASS" if cond else "FAIL"), msg)
    if not cond:
        raise SystemExit(1)


class FakeUpload:
    def __init__(self, filename, data):
        self.filename = filename
        self.file = io.BytesIO(data)


# 1. 路由已注册
paths = list(app.openapi().get("paths", {}).keys())
print("routes", paths)
for expected in [
    "/api/health",
    "/api/videos",
    "/api/tasks/{task_id}",
    "/api/tasks/{task_id}/questions",
    "/api/tasks/{task_id}/results",
]:
    check(expected in paths, f"route {expected}")

# 2. 健康状态：MOCK 模式
status = model_service.get_model_status()
print("model status", status)
check(status["mode"] == "mock", "mode mock")
check(status["model_loaded"] is False, "mock model_loaded false")

# 3. 非法格式
try:
    video_service.save_upload(FakeUpload("bad.txt", b"hello"))
    check(False, "unsupported format should raise")
except errors.AppError as exc:
    check(exc.error_code == "UNSUPPORTED_FORMAT", "unsupported format raised")

# 4. 合法上传
fake_mp4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 2048
video = video_service.save_upload(FakeUpload("sample.mp4", fake_mp4))
print("video", video.to_dict())
check(video.format == "MP4", "video format")
check(video.size == len(fake_mp4), "video size")

# 5. 创建任务
task = task_service.create_task(video.video_id)
check(task.status == "pending", "task pending")

# 6. 提交完整视频问题
record = task_service.submit_question(task.task_id, "视频里发生了什么？", "video")
check(record.status == "pending", "record pending")
task = task_service.get_task(task.task_id)
check(task.status == "processing", "task processing after submit")

# 7. 处理中重复提交 -> TASK_BUSY
try:
    task_service.submit_question(task.task_id, "再问一个", "video")
    check(False, "busy should raise")
except errors.AppError as exc:
    check(exc.error_code == "TASK_BUSY", "task busy raised")

# 8. 执行推理（MOCK）
model = model_service.get_model_backend()
task_service.run_inference(task.task_id, record.question_id, model, video.path, video.duration)
task = task_service.get_task(task.task_id)
print("task final", task.to_status_view())
check(task.status == "completed", "task completed")
rec = task.records[0]
check(bool(rec.answer), "answer present")
check(rec.source == "mock", "source mock")
check(rec.answer_time is not None, "answer_time present")

# 9. frame 模式缺 timestamp -> INVALID_FRAME
try:
    task_service.submit_question(task.task_id, "这一帧？", "frame")
    check(False, "invalid frame should raise")
except errors.AppError as exc:
    check(exc.error_code == "INVALID_FRAME", "invalid frame raised")

# 10. 空问题
try:
    task_service.submit_question(task.task_id, "   ", "video")
    check(False, "empty question should raise")
except errors.AppError as exc:
    check(exc.error_code == "EMPTY_QUESTION", "empty question raised")

# 11. frame 模式正常提交（带 timestamp）
rec2 = task_service.submit_question(task.task_id, "这一帧有什么？", "frame", 1.0)
task_service.run_inference(task.task_id, rec2.question_id, model, video.path, video.duration)
task = task_service.get_task(task.task_id)
check(task.status == "completed", "frame task completed")

# 12. 任务不存在
try:
    task_service.get_task("nope")
    check(False, "task not found should raise")
except errors.AppError as exc:
    check(exc.error_code == "TASK_NOT_FOUND", "task not found raised")

# 13. 非法状态迁移
try:
    task_service.transition(task, "pending")
    check(False, "illegal transition should raise")
except errors.AppError as exc:
    check(exc.error_code == "INVALID_STATE", "illegal transition raised")

# 14. REAL 未就绪
real = model_service.OneStreamerBackend()
real.load()
ready, reason = real.is_ready()
print("real ready", ready, reason)
check(ready is False, "real not ready without cmd")
try:
    real.infer(model_service.ModelRequest(video_path=video.path, question="q", mode="video"))
    check(False, "real infer should raise")
except errors.ModelNotReadyError as exc:
    check(exc.error_code == "MODEL_NOT_READY" or exc.error_code == "MODEL_NOT_READY", "model not ready raised")

# 15. JSONL 解析器
parser = model_service.JsonlResultParser()
parsed = parser.parse('{"answer": "有 3 个人在走动", "timestamp": 12.5}')
check(parsed.answer == "有 3 个人在走动", "jsonl answer parsed")
check(parsed.timestamp == 12.5, "jsonl timestamp parsed")
check(parsed.source == "real", "jsonl source real")

print("ALL SERVICE TESTS PASSED")