# FrameTalk — 视频理解问答（FastAPI + OneStreamer 适配）

FrameTalk 是一个前后端分离的视频理解问答系统：前端保留原有原生 JS 单页界面（视频播放、帧锁定、对话），后端使用 FastAPI 提供视频上传、任务管理与模型推理服务，支持 MOCK / REAL 两种运行模式。

> 当前 OneStreamer-4B 官方权重尚未取得，系统默认运行在 **MOCK 模式**。REAL 模式已预留官方推理程序调用入口与 JSONL 输出解析，取得权重并按官方 README 配置后即可切换。

## 目录结构

```
front-end_presentation_innterface/
├── index.html / styles.css / app.js / config.js / api.js   # 前端（零构建静态站点）
├── dist/                                                    # 前端构建产物副本（静态部署用）
├── backend/                                                 # FastAPI 后端
│   ├── main.py                # 应用入口、CORS、异常处理、路由注册
│   ├── config.py              # 环境变量配置
│   ├── api/                   # videos.py / tasks.py / health.py
│   ├── services/              # video_service / task_service / model_service
│   ├── utils/                 # logging / paths / errors
│   ├── requirements.txt
│   └── .env.example
├── uploads/                   # 上传视频（运行时生成，已忽略）
├── outputs/                   # 推理输出（运行时生成，已忽略）
└── selftest_backend.py        # 后端服务层冒烟测试
```

## 运行模式（MOCK / REAL）

由环境变量 `MODEL_MODE` 控制：

- `MODEL_MODE=mock`（默认）：后端 `MockModelBackend` 生成模拟回答，结果 `source=mock`，界面明确标注「MOCK 模式」。
- `MODEL_MODE=real`：后端 `OneStreamerBackend` 通过子进程调用官方推理程序，解析其 JSONL/JSON 输出。未取得权重或未配置官方入口时，健康检查返回 `model_loaded=false` 并给出原因，真实提问返回明确错误，**不会伪造真实推理**。

MOCK 与 REAL 使用完全一致的对外接口契约，结果中始终带 `source` 字段以杜绝混淆。

## 快速开始

### 1. 启动后端

```bash
# 建议 Python 3.10+；本项目在 Python 3.14 环境验证服务层逻辑
python -m pip install -r backend/requirements.txt

# 复制环境变量示例（按需修改）
copy backend\.env.example .env   # Windows
# cp backend/.env.example .env    # Linux/macOS

# 以 MOCK 模式启动
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

健康检查：`GET http://127.0.0.1:8000/api/health` → `{ ok, model_loaded, mode, model, reason }`。

> 说明：在当前受限沙箱环境中，回环网络被禁用（WinError 10051），无法本地起服务联调；服务层逻辑已通过 `python selftest_backend.py` 全覆盖验证。在正常机器上可直接启动。

### 2. 打开前端

前端为纯静态页面：
- 将 `config.js` 中 `apiBase` 指向后端地址（如 `http://127.0.0.1:8000` 或 GPU 云服务器地址）。
- 直接打开 `index.html`，或用任意静态服务器托管（`dist/` 可直接部署到 Netlify）。

## 环境变量（backend/.env.example）

| 变量 | 说明 | 默认 |
|------|------|------|
| `MODEL_MODE` | `mock` / `real` | `mock` |
| `UPLOAD_MAX_MB` | 上传大小上限（MB） | `500` |
| `TASK_TIMEOUT_SEC` | REAL 推理超时（秒） | `300` |
| `CORS_ORIGINS` | 允许跨域来源（逗号分隔） | 本地 + Netlify 域名 |
| `ONESTREAMER_CMD` | 官方推理命令模板（REAL） | 空 |
| `ONESTREAMER_WORKDIR` | 官方推理工作目录 | 空 |
| `ONESTREAMER_WEIGHTS` | 模型权重路径（REAL） | 空 |
| `UPLOAD_DIR` / `OUTPUT_DIR` | 存储目录 | `./uploads` / `./outputs` |

`ONESTREAMER_CMD` 支持占位符：`{video}` `{question}` `{output}` `{mode}` `{timestamp}` `{frame}`。

## API 一览

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/health` | 服务状态、`model_loaded`、`mode` |
| POST | `/api/videos` | 上传视频（multipart `file`，可选 `create_task`） |
| POST | `/api/tasks/{task_id}/questions` | 提交问题（`question`、`mode=video/frame`、可选 `timestamp`/`frame`） |
| GET | `/api/tasks/{task_id}` | 查询任务状态/进度/错误/结果 |
| GET | `/api/tasks/{task_id}/results` | 查询问答记录 |

任务状态：`pending → processing → completed / failed`（同一任务可发起新一轮问答或失败重试）。错误体统一为 `{ error_code, message, detail? }`。

## 前端交互

- **完整视频问答（模式 B）**：选择视频 → 自动上传后端并创建任务 → 针对整段视频提问 → 轮询任务状态 → 展示真实/模拟回答。
- **当前帧问答（模式 A）**：暂停并锁定当前帧 → 提交问题（携带帧图像与时间戳）→ 轮询展示结果。
- 展示上传进度、任务状态（Pending / Processing / Completed / Failed）、推理耗时与结果来源（MOCK / REAL）。
- 处理中禁止重复提交；失败展示错误并允许重试；历史只追加不清除。

## 切换到 REAL 模式（取得权重后）

1. 按 OneStreamer 官方 README 部署环境（PyTorch / CUDA / FlashAttention-2 等），**不要修改官方模型架构与推理参数**。
2. 确认官方 `Inference/inference.py` 的输入参数与 JSONL 输出字段。
3. 在 `.env` 配置 `MODEL_MODE=real`、`ONESTREAMER_CMD`、`ONESTREAMER_WORKDIR`、`ONESTREAMER_WEIGHTS`。
4. 重启后端，健康检查应返回 `mode=real`、`model_loaded=true`。
5. 若官方输出字段与 `JsonlResultParser` 预期不同，仅调整 `model_service.py` 中的解析器，不改变上层接口。

## 测试

```bash
python selftest_backend.py
```

覆盖：路由注册、健康状态、格式校验、上传落盘、任务状态机、提交/重复提交、MOCK 推理、结果查询、非法帧/空问题、任务不存在、非法状态迁移、REAL 未就绪、JSONL 解析。

## 安全与版本管理

- `.env`、`uploads/`、`outputs/`、模型权重（`*.pt/*.bin/*.safetensors` 等）均已加入 `.gitignore`，禁止提交。
- 上传执行格式白名单与大小校验；存储路径经 `safe_join` 防路径穿越；CORS 由 `CORS_ORIGINS` 白名单控制。

## 非本次范围

YOLO 目标检测、ByteTrack 跟踪、精确个体轨迹、群体轨迹分析、复杂行为识别、多模态融合、多路并发与实时视频流均不在本版本内。