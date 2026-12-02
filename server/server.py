#!/usr/bin/env python3
import json
import os
import sys
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib import error, request

try:
    sys.stdout.reconfigure(errors='replace')
    sys.stderr.reconfigure(errors='replace')
except Exception:
    pass

ROOT = Path(__file__).resolve().parent
DIST = ROOT.parent / 'dist'
MAX_BODY = 8 * 1024 * 1024
DEFAULT_BASE_URL = 'https://dashscope.aliyuncs.com/compatible-mode/v1'
DEFAULT_MODEL = 'qwen-vl-max-latest'


def load_env():
    for path in (ROOT.parent / '.env', ROOT / '.env'):
        if not path.is_file():
            continue
        try:
            lines = path.read_text(encoding='utf-8-sig').splitlines()
        except OSError:
            continue
        for raw in lines:
            line = raw.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, _, value = line.partition('=')
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


def settings():
    base_url = os.environ.get('VLM_BASE_URL') or DEFAULT_BASE_URL
    return {
        'key': os.environ.get('VLM_API_KEY') or os.environ.get('DASHSCOPE_API_KEY') or '',
        'base_url': base_url.rstrip('/'),
        'model': os.environ.get('VLM_MODEL') or DEFAULT_MODEL,
    }


def build_prompt(payload):
    question = str(payload.get('question') or '').strip()
    stamp = payload.get('video_time')
    duration = payload.get('duration')
    lines = ['你是视频画面问答助手。下面这张图是用户上传视频中的一帧。']
    if isinstance(stamp, (int, float)):
        minutes = int(stamp // 60)
        seconds = stamp - minutes * 60
        lines.append(f'这一帧位于视频的 {minutes:02d}:{seconds:04.1f}。')
    if isinstance(duration, (int, float)) and duration > 0:
        lines.append(f'视频总长度约 {duration:.1f} 秒。')
    lines.append('只依据这一帧可见的内容作答；看不清或无法判断时直接说明，不要编造细节。用中文回答，控制在 120 字以内。')
    lines.append('')
    lines.append(f'用户问题：{question}')
    return '\n'.join(lines)


def call_model(cfg, payload):
    question = str(payload.get('question') or '').strip()
    if not question:
        raise ValueError('缺少 question 字段')
    frame = payload.get('frame')
    if not isinstance(frame, str) or not frame.startswith('data:image/'):
        raise ValueError('缺少有效的 frame（需要 data:image/... 的图片数据）')

    body = {
        'model': cfg['model'],
        'messages': [
            {
                'role': 'user',
                'content': [
                    {'type': 'image_url', 'image_url': {'url': frame}},
                    {'type': 'text', 'text': build_prompt(payload)},
                ],
            }
        ],
        'max_tokens': 800,
        'temperature': 0.2,
    }
    req = request.Request(
        cfg['base_url'] + '/chat/completions',
        data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
        headers={
            'Content-Type': 'application/json',
            'Authorization': 'Bearer ' + cfg['key'],
        },
        method='POST',
    )
    with request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode('utf-8'))

    choices = data.get('choices') or []
    message = choices[0].get('message', {}) if choices else {}
    content = message.get('content')
    if isinstance(content, list):
        content = ''.join(
            str(part.get('text', '')) for part in content if isinstance(part, dict)
        )
    if not content or not str(content).strip():
        raise RuntimeError('上游接口返回了空内容')
    return str(content).strip()


class Handler(SimpleHTTPRequestHandler):
    server_version = 'FrameTalk/1.0'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DIST), **kwargs)

    def log_message(self, fmt, *args):
        sys.stderr.write('[%s] %s\n' % (self.log_date_time_string(), fmt % args))

    def cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def send_json(self, status, payload):
        raw = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.cors()
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_GET(self):
        if self.path.split('?')[0] == '/api/health':
            cfg = settings()
            self.send_json(200, {
                'ok': True,
                'configured': bool(cfg['key']),
                'model': cfg['model'],
                'provider': cfg['base_url'],
                'hint': '' if cfg['key'] else '未配置 VLM_API_KEY，页面会自动使用 Mock 回答',
            })
            return
        super().do_GET()

    def do_POST(self):
        if self.path.split('?')[0] != '/api/ask':
            self.send_json(404, {'error': '接口不存在'})
            return
        length = int(self.headers.get('Content-Length') or 0)
        if length <= 0 or length > MAX_BODY:
            self.send_json(413, {'error': '请求体为空或过大'})
            return
        try:
            payload = json.loads(self.rfile.read(length).decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_json(400, {'error': '请求体不是合法 JSON'})
            return

        cfg = settings()
        if not cfg['key']:
            self.send_json(503, {'error': '服务端未配置 VLM_API_KEY'})
            return

        started = time.time()
        try:
            answer = call_model(cfg, payload)
        except error.HTTPError as exc:
            detail = exc.read().decode('utf-8', 'replace')[:500]
            self.send_json(502, {'error': f'上游接口返回 {exc.code}', 'detail': detail})
            return
        except error.URLError as exc:
            self.send_json(504, {'error': f'无法连接上游接口：{exc.reason}'})
            return
        except ValueError as exc:
            self.send_json(400, {'error': str(exc)})
            return
        except Exception as exc:
            self.send_json(500, {'error': str(exc) or '推理失败'})
            return

        self.send_json(200, {
            'answer': answer,
            'model': cfg['model'],
            'elapsed': round(time.time() - started, 2),
        })


def main():
    load_env()
    port = int(os.environ.get('PORT') or 8000)
    cfg = settings()
    print('FrameTalk 推理代理')
    print('  静态目录:', DIST, '(存在)' if DIST.is_dir() else '(缺失, 请先运行 sync-dist.ps1)')
    print('  上游地址:', cfg['base_url'])
    print('  模型    :', cfg['model'])
    print('  API Key :', '已配置' if cfg['key'] else '未配置 (页面将回退 Mock)')
    print('  访问地址: http://127.0.0.1:%d' % port)
    ThreadingHTTPServer(('0.0.0.0', port), Handler).serve_forever()


if __name__ == '__main__':
    main()