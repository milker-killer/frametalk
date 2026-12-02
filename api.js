(function (global) {
  'use strict';

  const cfg = {
    apiBase: '',
    requestTimeoutMs: 320000,
    healthTimeoutMs: 4000,
    pollIntervalMs: 1500,
    uploadMaxMb: 500,
    ...(global.FRAMETALK_CONFIG || {}),
  };

  const API_BASE = String(cfg.apiBase || '').replace(/\/+$/, '');

  const ERROR_MESSAGES = {
    UNSUPPORTED_FORMAT: '不支持的文件格式，请上传 MP4 / MOV / WebM 视频',
    FILE_TOO_LARGE: '文件过大，超出上传上限',
    UPLOAD_FAILED: '上传失败，请重试',
    STORAGE_ERROR: '服务器保存失败，请重试',
    TASK_NOT_FOUND: '任务不存在或已过期',
    TASK_BUSY: '任务正在处理中，请勿重复提交',
    INVALID_FRAME: '当前帧数据无效，请重新锁定帧',
    EMPTY_QUESTION: '问题不能为空',
    INVALID_MODE: '问答模式无效',
    MODEL_NOT_READY: '真实模型不可用，请稍后重试或切换 MOCK 模式',
    VALIDATION_ERROR: '请求参数校验失败',
    NETWORK_ERROR: '无法连接后端服务',
    TIMEOUT: '请求超时',
  };

  function url(path) {
    return API_BASE + path;
  }

  function humanize(code, message) {
    if (code && ERROR_MESSAGES[code]) return ERROR_MESSAGES[code];
    return message || '请求失败';
  }

  class ApiError extends Error {
    constructor(code, message, status, detail) {
      super(humanize(code, message));
      this.name = 'ApiError';
      this.code = code || 'UNKNOWN';
      this.status = status || 0;
      this.detail = detail;
    }
  }

  async function requestJSON(path, options, timeoutMs) {
    const controller = new AbortController();
    const timer = timeoutMs ? setTimeout(() => controller.abort(), timeoutMs) : null;
    try {
      const res = await fetch(url(path), {
        cache: 'no-store',
        headers: { 'Content-Type': 'application/json', ...((options && options.headers) || {}) },
        signal: controller.signal,
        ...(options || {}),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new ApiError(data.error_code, data.message || data.error, res.status, data.detail);
      }
      return data;
    } catch (err) {
      if (err instanceof ApiError) throw err;
      if (err.name === 'AbortError') throw new ApiError('TIMEOUT', '请求超时');
      throw new ApiError('NETWORK_ERROR', err.message);
    } finally {
      if (timer) clearTimeout(timer);
    }
  }

  function uploadVideo(file, opts) {
    const options = opts || {};
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', url('/api/videos'));
      xhr.timeout = options.timeoutMs || 0;
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && typeof options.onProgress === 'function') {
          options.onProgress(Math.round((event.loaded / event.total) * 100));
        }
      };
      xhr.onload = () => {
        let data = {};
        try {
          data = JSON.parse(xhr.responseText || '{}');
        } catch (e) {
          data = {};
        }
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(data);
        } else {
          reject(new ApiError(data.error_code, data.message || data.error, xhr.status, data.detail));
        }
      };
      xhr.onerror = () => reject(new ApiError('NETWORK_ERROR', '上传失败，请检查网络或后端服务'));
      xhr.ontimeout = () => reject(new ApiError('TIMEOUT', '上传超时'));
      const form = new FormData();
      form.append('file', file);
      form.append('create_task', 'true');
      xhr.send(form);
    });
  }

  function submitQuestion(taskId, payload) {
    return requestJSON(
      '/api/tasks/' + encodeURIComponent(taskId) + '/questions',
      {
        method: 'POST',
        body: JSON.stringify({
          question: payload.question,
          mode: payload.mode || 'video',
          timestamp: payload.timestamp === undefined ? null : payload.timestamp,
          frame: payload.frame === undefined ? null : payload.frame,
        }),
      },
    );
  }

  function getTask(taskId) {
    return requestJSON('/api/tasks/' + encodeURIComponent(taskId), {});
  }

  function getResults(taskId) {
    return requestJSON('/api/tasks/' + encodeURIComponent(taskId) + '/results', {});
  }

  function health(opts) {
    const options = opts || {};
    return requestJSON('/api/health', {}, options.timeoutMs || cfg.healthTimeoutMs);
  }

  const TERMINAL = { completed: true, failed: true };

  function pollTask(taskId, opts) {
    const options = opts || {};
    const interval = Math.min(5000, Math.max(1000, options.intervalMs || cfg.pollIntervalMs));
    const timeoutMs = options.timeoutMs || 0;
    const startedAt = Date.now();

    return new Promise((resolve, reject) => {
      let settled = false;
      const finish = (fn, value) => {
        if (settled) return;
        settled = true;
        fn(value);
      };
      const tick = async () => {
        if (settled) return;
        try {
          const task = await getTask(taskId);
          if (typeof options.onState === 'function') options.onState(task);
          if (TERMINAL[task.status]) {
            finish(resolve, task);
            return;
          }
        } catch (err) {
          finish(reject, err);
          return;
        }
        if (timeoutMs && Date.now() - startedAt > timeoutMs) {
          finish(reject, new ApiError('TIMEOUT', '等待推理结果超时'));
          return;
        }
        setTimeout(tick, interval);
      };
      tick();
    });
  }

  global.FrameTalkApi = {
    config: cfg,
    API_BASE: API_BASE,
    ERROR_MESSAGES: ERROR_MESSAGES,
    ApiError: ApiError,
    uploadVideo: uploadVideo,
    submitQuestion: submitQuestion,
    getTask: getTask,
    getResults: getResults,
    health: health,
    pollTask: pollTask,
  };
})(window);