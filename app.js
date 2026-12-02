const $ = (sel, root = document) => root.querySelector(sel);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const CONFIG = {
  apiBase: '',
  mockFallback: true,
  requestTimeoutMs: 320000,
  healthTimeoutMs: 4000,
  pollIntervalMs: 1500,
  uploadMaxMb: 500,
  ...(window.FRAMETALK_CONFIG || {}),
};
const API_BASE = String(CONFIG.apiBase || '').replace(/\/+$/, '');
const backend = { online: false, model: '', modelLoaded: false, mode: 'mock', probed: false };
let answerSource = 'mock';
const api = () => window.FrameTalkApi || null;

const ICON_PLAY = '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8.6 5.5a1 1 0 0 1 1.53-.85l9 6.4a1 1 0 0 1 0 1.7l-9 6.4A1 1 0 0 1 8.6 18.4z"/></svg>';
const ICON_PAUSE = '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="7.2" y="5" width="3.4" height="14" rx="1.2"/><rect x="13.4" y="5" width="3.4" height="14" rx="1.2"/></svg>';
const ICON_REPLAY = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 1 0-2.35 5.6"/><path d="M20 4.6V11h-6.2"/></svg>';

const el = {
  dropzone: $('#dropzone'),
  fileInput: $('#fileInput'),
  btnPick: $('#btnPick'),
  urlInput: $('#urlInput'),
  btnReplace: $('#btnReplace'),
  workspace: $('#workspace'),
  playerPanel: $('#playerPanel'),
  videoShell: $('#videoShell'),
  video: $('#video'),
  videoVeil: $('#videoVeil'),
  pausedBadge: $('#pausedBadge'),
  playBtn: $('#playBtn'),
  track: $('#track'),
  trackFill: $('#trackFill'),
  trackThumb: $('#trackThumb'),
  trackMarks: $('#trackMarks'),
  trackTip: $('#trackTip'),
  timeNow: $('#timeNow'),
  timeTotal: $('#timeTotal'),
  muteBtn: $('#muteBtn'),
  fullBtn: $('#fullBtn'),
  hintBar: $('.player-hint'),
  hintText: $('#hintText'),
  chatSub: $('#chatSub'),
  ctxStrip: $('#ctxStrip'),
  ctxThumb: $('#ctxThumb'),
  ctxTime: $('#ctxTime'),
  ctxClear: $('#ctxClear'),
  messages: $('#messages'),
  composer: $('#composer'),
  askInput: $('#askInput'),
  sendBtn: $('#sendBtn'),
  composerState: $('#composerState'),
  btnClear: $('#btnClear'),
  uploadBar: $('#uploadBar'),
  uploadFill: $('#uploadFill'),
  uploadText: $('#uploadText'),
  modeSwitch: $('#modeSwitch'),
  modeBadge: $('#modeBadge'),
  canvas: $('#frameCanvas'),
  toastHost: $('#toastHost'),
};

const state = {
  loaded: false,
  busy: false,
  fileName: '',
  objectUrl: null,
  lockedFrame: null,
  marks: [],
  answerCount: 0,
  dragging: false,
  dragDepth: 0,
  qaMode: 'video',
  videoId: null,
  taskId: null,
  uploadStatus: 'idle',
};

function formatTime(sec) {
  const value = Number.isFinite(sec) ? Math.max(0, sec) : 0;
  const minutes = Math.floor(value / 60);
  const seconds = value - minutes * 60;
  return `${String(minutes).padStart(2, '0')}:${seconds.toFixed(1).padStart(4, '0')}`;
}

function toast(text) {
  const node = document.createElement('div');
  node.className = 'toast';
  node.textContent = text;
  el.toastHost.appendChild(node);
  setTimeout(() => {
    node.classList.add('is-out');
    setTimeout(() => node.remove(), 300);
  }, 2600);
}

function setHint(parts, warn = false) {
  el.hintBar.classList.toggle('is-warn', warn);
  el.hintText.textContent = '';
  parts.forEach((part) => {
    if (typeof part === 'string') {
      el.hintText.append(part);
      return;
    }
    const key = document.createElement('kbd');
    key.textContent = part.key;
    el.hintText.append(key);
  });
}

function scrollMessages() {
  el.messages.scrollTop = el.messages.scrollHeight;
}

function autoGrow() {
  el.askInput.style.height = 'auto';
  el.askInput.style.height = `${Math.min(el.askInput.scrollHeight, 124)}px`;
}

function captureFrame() {
  const video = el.video;
  if (!video.videoWidth || !video.videoHeight) return null;
  const width = 480;
  const height = Math.max(1, Math.round((width * video.videoHeight) / video.videoWidth));
  el.canvas.width = width;
  el.canvas.height = height;
  const ctx = el.canvas.getContext('2d');
  try {
    ctx.drawImage(video, 0, 0, width, height);
    return el.canvas.toDataURL('image/jpeg', 0.72);
  } catch (err) {
    return null;
  }
}

function lockFrame(animate = true) {
  const dataUrl = captureFrame();
  if (!dataUrl) return;
  state.lockedFrame = { dataUrl, time: el.video.currentTime };
  el.ctxThumb.src = dataUrl;
  el.ctxTime.textContent = formatTime(el.video.currentTime);
  el.ctxStrip.hidden = false;
  updateChatSub();
  if (animate) {
    el.videoShell.classList.add('snap');
    setTimeout(() => el.videoShell.classList.remove('snap'), 420);
  }
  updateComposer();
}

function updateChatSub() {
  if (state.qaMode === 'video') {
    el.chatSub.textContent = '完整视频问答 · 基于整段已上传视频';
    return;
  }
  if (state.lockedFrame) {
    el.chatSub.textContent = `引用帧 ${formatTime(state.lockedFrame.time)}`;
  } else {
    el.chatSub.textContent = '当前帧问答 · 请暂停并锁定帧';
  }
}

function syncContext() {
  if (state.lockedFrame) {
    el.ctxThumb.src = state.lockedFrame.dataUrl;
    el.ctxTime.textContent = formatTime(state.lockedFrame.time);
    el.ctxStrip.hidden = false;
  } else {
    el.ctxStrip.hidden = true;
  }
  updateChatSub();
  updateComposer();
}

function updateProgress() {
  const video = el.video;
  const duration = video.duration || 0;
  const ratio = duration ? (video.currentTime / duration) * 100 : 0;
  el.trackFill.style.width = `${ratio}%`;
  el.trackThumb.style.left = `${ratio}%`;
  el.track.setAttribute('aria-valuenow', String(Math.round(ratio)));
  el.timeNow.textContent = formatTime(video.currentTime);
  el.timeTotal.textContent = formatTime(duration);
}

function renderMarks() {
  const duration = el.video.duration || 0;
  el.trackMarks.textContent = '';
  if (!duration) return;
  state.marks.forEach((time) => {
    const mark = document.createElement('span');
    mark.className = 'track-mark';
    mark.style.left = `${(time / duration) * 100}%`;
    el.trackMarks.appendChild(mark);
  });
}

function updateComposer() {
  const video = el.video;
  const ready = state.loaded && video.readyState >= 1;
  const paused = video.paused || video.ended;
  const backendReady = state.uploadStatus === 'ready' && !!state.taskId;
  const canFallbackMock = !backendReady && state.uploadStatus !== 'uploading' && CONFIG.mockFallback;
  const baseReady = ready && !state.busy && (backendReady || canFallbackMock);

  let canAsk;
  if (state.qaMode === 'frame') {
    canAsk = baseReady && paused && !!state.lockedFrame;
  } else {
    canAsk = baseReady;
  }

  el.askInput.disabled = !canAsk;
  el.sendBtn.disabled = !canAsk;
  document.body.classList.toggle('can-ask', canAsk);

  if (!state.loaded) {
    el.askInput.placeholder = '先载入一段视频…';
    el.composerState.textContent = '载入视频后开始';
  } else if (state.uploadStatus === 'uploading') {
    el.askInput.placeholder = '视频正在上传…';
    el.composerState.textContent = '正在上传视频';
  } else if (state.busy) {
    el.askInput.placeholder = '模型正在推理…';
    el.composerState.textContent = 'Processing · 模型正在推理';
  } else if (canAsk) {
    if (state.qaMode === 'frame') {
      el.askInput.placeholder = `就 ${formatTime(state.lockedFrame.time)} 这一帧提问…`;
      el.composerState.textContent = `当前帧问答 · 已引用帧 ${formatTime(state.lockedFrame.time)}`;
    } else {
      el.askInput.placeholder = '针对整段视频提问…';
      el.composerState.textContent = '完整视频问答模式';
    }
  } else if (state.qaMode === 'frame') {
    el.askInput.placeholder = '暂停并锁定帧后即可提问';
    el.composerState.textContent = '当前帧问答需先暂停并锁定帧';
  } else {
    el.askInput.placeholder = '视频上传完成后即可提问';
    el.composerState.textContent = state.uploadStatus === 'failed' ? '上传失败，无法提问' : '等待视频上传';
  }
}

function syncPlayUI() {
  const video = el.video;
  const paused = video.paused || video.ended;
  const active = state.loaded && paused && !video.ended && video.currentTime > 0;
  document.body.classList.toggle('is-paused', active);
  el.pausedBadge.hidden = !active;
  el.playBtn.innerHTML = video.ended ? ICON_REPLAY : paused ? ICON_PLAY : ICON_PAUSE;
  el.playBtn.setAttribute('aria-label', video.ended ? '重播' : paused ? '播放' : '暂停');
  updateProgress();
  updateComposer();
}

function togglePlay() {
  const video = el.video;
  if (!state.loaded) return;
  if (video.ended) {
    video.currentTime = 0;
    video.play();
    return;
  }
  if (video.paused) video.play();
  else video.pause();
}

function showWorkspace() {
  el.dropzone.hidden = true;
  el.workspace.hidden = false;
  el.btnReplace.hidden = false;
}

function resetMessages() {
  el.messages.textContent = '';
  state.answerCount = 0;

  const wrap = document.createElement('div');
  wrap.className = 'msg msg-ai';

  const avatar = document.createElement('div');
  avatar.className = 'ai-avatar';
  avatar.textContent = 'VLM';

  const inner = document.createElement('div');
  inner.className = 'msg-inner';

  const body = document.createElement('div');
  body.className = 'msg-body';
  body.textContent = `已载入《${state.fileName}》。\n\n可选择「完整视频」针对整段视频提问，或切到「当前帧」暂停锁定某一帧后再提问。`;

  const suggest = document.createElement('div');
  suggest.className = 'suggest';
  ['视频里发生了什么？', '画面中有几个人？', '描述一下主要活动'].forEach((text) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'chip-suggest';
    btn.textContent = text;
    btn.addEventListener('click', () => askSuggested(text));
    suggest.appendChild(btn);
  });

  inner.append(body, suggest);
  wrap.append(avatar, inner);
  el.messages.appendChild(wrap);
  scrollMessages();
}

function startVideo(src, label) {
  state.loaded = true;
  state.fileName = label;
  state.lockedFrame = null;
  state.marks = [];
  state.busy = false;
  state.videoId = null;
  state.taskId = null;
  state.uploadStatus = 'idle';
  hideUploadBar();

  showWorkspace();
  resetMessages();
  syncContext();
  renderMarks();

  el.videoVeil.hidden = false;
  el.videoVeil.querySelector('span').textContent = '视频加载中';
  el.video.src = src;
  el.video.load();
  el.video.pause();
  updateProgress();
  syncPlayUI();
  setHint(['按 ', { key: '空格' }, ' 播放 / 暂停；暂停后可锁定当前帧']);
}

function loadFile(file) {
  if (!file) return;
  const isVideo = (file.type && file.type.startsWith('video/')) || /\.(mp4|webm|mov|m4v|ogv|avi)$/i.test(file.name);
  if (!isVideo) {
    toast('请选择视频文件');
    return;
  }
  const maxMb = Number(CONFIG.uploadMaxMb) || 500;
  if (file.size > maxMb * 1024 * 1024) {
    toast(`文件过大，请上传小于 ${maxMb}MB 的视频`);
    return;
  }
  if (state.objectUrl) URL.revokeObjectURL(state.objectUrl);
  state.objectUrl = URL.createObjectURL(file);
  startVideo(state.objectUrl, file.name);
  toast('视频已载入');
  uploadCurrentFile(file);
}

function showUploadBar(percent, text, isError) {
  if (!el.uploadBar) return;
  el.uploadBar.hidden = false;
  el.uploadBar.classList.toggle('is-error', !!isError);
  el.uploadBar.classList.toggle('is-done', percent >= 100 && !isError);
  el.uploadFill.style.width = `${Math.max(0, Math.min(100, percent))}%`;
  el.uploadText.textContent = text || '';
}

function hideUploadBar() {
  if (el.uploadBar) el.uploadBar.hidden = true;
}

async function uploadCurrentFile(file) {
  const client = api();
  if (!client) {
    state.uploadStatus = 'failed';
    updateComposer();
    return;
  }
  state.uploadStatus = 'uploading';
  state.videoId = null;
  state.taskId = null;
  showUploadBar(0, '准备上传…', false);
  updateComposer();
  try {
    const res = await client.uploadVideo(file, {
      onProgress: (pct) => showUploadBar(pct, `正在上传 ${pct}%`, false),
    });
    state.videoId = res.video_id || null;
    state.taskId = res.task_id || null;
    if (!state.taskId) throw new Error('后端未返回任务标识');
    state.uploadStatus = 'ready';
    backend.online = true;
    const dur = res.duration ? ` · ${formatTime(res.duration)}` : '';
    showUploadBar(100, `上传完成 · ${res.format || ''}${dur}`.trim(), false);
    toast('视频已上传，可开始提问');
  } catch (err) {
    state.uploadStatus = 'failed';
    backend.online = false;
    const msg = err && err.message ? err.message : '上传失败';
    showUploadBar(0, `上传失败：${msg}`, true);
    toast(CONFIG.mockFallback ? `后端不可用，已回退 MOCK：${msg}` : `上传失败：${msg}`);
  } finally {
    updateComposer();
  }
}

function addUserMessage(text, ctx) {
  const wrap = document.createElement('div');
  wrap.className = 'msg msg-user';
  const inner = document.createElement('div');
  inner.className = 'msg-inner';
  const body = document.createElement('div');
  body.className = 'msg-body';
  body.textContent = text;
  inner.appendChild(body);

  if (ctx) {
    const frameWrap = document.createElement('div');
    frameWrap.className = 'msg-frame';
    const img = document.createElement('img');
    img.src = ctx.dataUrl;
    img.alt = `引用帧 ${formatTime(ctx.time)}`;
    const stamp = document.createElement('span');
    stamp.textContent = formatTime(ctx.time);
    frameWrap.append(img, stamp);
    inner.appendChild(frameWrap);
  }

  wrap.appendChild(inner);
  el.messages.appendChild(wrap);
  scrollMessages();
}

function addPendingMessage(ctx) {
  const wrap = document.createElement('div');
  wrap.className = 'msg msg-ai';

  const avatar = document.createElement('div');
  avatar.className = 'ai-avatar';
  avatar.textContent = 'VLM';

  const inner = document.createElement('div');
  inner.className = 'msg-inner';
  const body = document.createElement('div');
  body.className = 'msg-body';

  const typing = document.createElement('div');
  typing.className = 'typing';
  typing.innerHTML = '<i></i><i></i><i></i>';

  const meta = document.createElement('div');
  meta.className = 'msg-meta';
  meta.textContent = ctx ? `正在分析 ${formatTime(ctx.time)} 的画面…` : '正在等待推理…';

  inner.append(body, typing, meta);
  wrap.append(avatar, inner);
  el.messages.appendChild(wrap);
  scrollMessages();
  return wrap;
}

function typeText(node, text) {
  return new Promise((resolve) => {
    let index = 0;
    const step = () => {
      index += Math.random() < 0.22 ? 2 : 1;
      node.textContent = text.slice(0, index);
      scrollMessages();
      if (index < text.length) setTimeout(step, 13 + Math.random() * 17);
      else resolve();
    };
    step();
  });
}

function setPendingState(pending, label, hint) {
  if (!pending) return;
  const meta = $('.msg-meta', pending);
  if (meta) meta.textContent = hint ? `${label} · ${hint}` : label;
}

function mapStatusLabel(status) {
  return {
    pending: 'Pending',
    processing: 'Processing',
    completed: 'Completed',
    failed: 'Failed',
  }[status] || status;
}

function statusHint(status, progress) {
  if (status === 'pending') return '等待处理…';
  if (status === 'processing') {
    return typeof progress === 'number' ? `模型推理中 ${progress}%` : '模型推理中…';
  }
  if (status === 'completed') return '推理完成';
  if (status === 'failed') return '推理失败';
  return '';
}

function setBackendState(stateName, label, title) {
  const chip = $('#backendChip');
  const text = $('#backendLabel');
  if (!chip || !text) return;
  chip.classList.toggle('is-online', stateName === 'online');
  chip.classList.toggle('is-offline', stateName === 'offline');
  text.textContent = label;
  chip.title = title || label;
}

function updateMockBadge(mode) {
  if (!el.modeBadge) return;
  const isMock = mode !== 'real';
  el.modeBadge.hidden = false;
  el.modeBadge.textContent = isMock ? 'MOCK 模式' : 'REAL 模式';
  el.modeBadge.classList.toggle('is-real', !isMock);
}

function updateModeUI() {
  if (el.modeSwitch) {
    el.modeSwitch.querySelectorAll('.mode-btn').forEach((btn) => {
      btn.classList.toggle('is-active', btn.dataset.mode === state.qaMode);
    });
  }
  updateChatSub();
  updateComposer();
}

function initModeSwitch() {
  if (!el.modeSwitch) return;
  el.modeSwitch.querySelectorAll('.mode-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      if (state.busy) return;
      state.qaMode = btn.dataset.mode === 'frame' ? 'frame' : 'video';
      updateModeUI();
    });
  });
}

async function checkBackend() {
  setBackendState('pending', '检测后端…');
  const client = api();
  if (!client) {
    backend.online = false;
    setBackendState('offline', CONFIG.mockFallback ? '后端离线 · MOCK' : '后端离线', 'api.js 未加载');
    updateMockBadge('mock');
    return;
  }
  try {
    const data = await client.health({ timeoutMs: CONFIG.healthTimeoutMs });
    backend.online = !!data.ok;
    backend.mode = data.mode || 'mock';
    backend.modelLoaded = !!data.model_loaded;
    backend.model = data.model || '';
    if (data.ok) {
      const modeLabel = data.mode === 'real'
        ? `OneStreamer ${data.model_loaded ? '已就绪' : '未加载'}`
        : 'MOCK 模式';
      setBackendState('online', `后端在线 · ${modeLabel}`, data.reason || `运行模式：${data.mode}`);
      updateMockBadge(data.mode);
    } else {
      setBackendState('offline', '后端异常', data.reason || '服务内部异常');
      updateMockBadge('mock');
    }
  } catch (err) {
    backend.online = false;
    setBackendState(
      'offline',
      CONFIG.mockFallback ? '后端离线 · MOCK' : '后端离线',
      '无法连接后端服务，请确认 FastAPI 已启动',
    );
    updateMockBadge('mock');
  } finally {
    backend.probed = true;
  }
}

function mockAnswer(question, ctx) {
  const time = ctx ? ctx.time : el.video.currentTime;
  const duration = el.video.duration || time + 2;
  const stamp = formatTime(time);
  const near = `${formatTime(Math.max(0, time - 1.4))} – ${formatTime(Math.min(duration, time + 1.6))}`;
  const has = (...keys) => keys.some((key) => question.includes(key));

  let lead;
  let points;

  if (has('文字', '字幕', '写着', '写了', '标识', 'logo', '标签', 'OCR')) {
    lead = `在这一帧（${stamp}）里，我没有读到清晰的叠加字幕。画面内只有一处低对比度的浅色角标，字符高度不足 12 px，识别置信度偏低。`;
    points = [
      ['可读文本', '未检测到连续文本行；疑似角标 1 处（置信度 0.38）'],
      ['文本位置', '画面右下角，约占画幅 8% × 3%'],
      ['建议', '放大到原始分辨率，或改用该片段内更清晰的帧重问'],
    ];
  } else if (has('人', '谁', '人物', '动作', '做什么', '干什么', '行为', '手')) {
    lead = `这一帧是 ${stamp}：主体位于画面中央偏右，中近景，身体朝向镜头侧面约 30°。手臂抬起的高度与前一秒相比有明显位移，说明这是某个连续动作的中间态，而不是静止摆拍。`;
    points = [
      ['主体', '单人，衣着与环境对比度较高，面部轮廓清晰'],
      ['动作阶段', `在 ${near} 区间内处于「动作进行中」，峰值姿态尚未出现`],
      ['推断', '更像是对某个物体进行操作，而非走位或回头；若要看完整动作，建议看前后 3 秒的连续片段'],
    ];
  } else if (has('颜色', '色调', '什么色', '色温', '光线', '光', '亮')) {
    lead = `这一帧（${stamp}）的整体色调偏冷，中间调集中在蓝灰与青绿之间，高光落在画面右上方的反射面上。`;
    points = [
      ['主色', '深蓝灰（约 #2A3038）与青绿（约 #3F6B64）占据画幅一半以上'],
      ['高光', `从右上向左下衰减，在 ${near} 内没有出现剧烈跳变`],
      ['饱和度', '整体偏低，仅主体边缘有一处暖色点缀，视觉重心因此偏左上'],
    ];
  } else if (has('为什么', '原因', '接下来', '之后', '会发生', '预测')) {
    lead = `基于 ${stamp} 前后的画面变化，这一帧更像是一个过渡状态，而不是动作的终点。`;
    points = [
      ['前因', `在 ${near} 之前，主体的位移方向单一，没有明显的停顿或回头`],
      ['当前', '重心偏向画面一侧，边缘留白变大，常见于转向或变焦过程中'],
      ['推测', '接下来 1–2 秒构图重心大概率向画面左侧移动；这是推断，不是识别结论'],
    ];
  } else if (has('物体', '什么', '有什么', '里有什么', '元素', '场景')) {
    lead = `在 ${stamp} 这一帧上，可以稳定识别的对象大致分四类：`;
    points = [
      ['前景', '一件高对比度的小型物体，位于画面下三分之一处'],
      ['中景', '构图的视觉主体，占画面约四分之一面积'],
      ['背景', '层次较平，有两处重复的竖向纹理，属于环境而非主体'],
      ['不确定', '画面左边缘存在遮挡，仅露出部分轮廓，无法判定类别'],
    ];
  } else {
    lead = `在 ${stamp} 这一帧里，画面主体清晰、背景轻微虚化，构图接近三分法。`;
    points = [
      ['场景', '室内环境，主光源来自画面右侧，色温偏暖'],
      ['主体', '单个对象占据视觉重心，与背景有明确的前后关系'],
      ['细节', '画面边缘有少量运动拖影，说明这一帧取自连续镜头而非定格画面'],
    ];
  }

  const body = points.map(([key, value]) => `· ${key}：${value}`).join('\n');
  const tail = state.answerCount === 0
    ? '\n\n以上是前端 MOCK 输出，用于演示「暂停 → 锁定帧 → 提问」的完整链路。'
    : '';

  return `${lead}\n\n${body}\n\n时间参考：${near}${tail}`;
}

async function askSuggested(text) {
  if (!state.loaded || state.busy) return;
  if (state.qaMode === 'frame' && !el.video.paused && !el.video.ended) el.video.pause();
  if (state.qaMode === 'frame' && !state.lockedFrame && el.video.readyState >= 2) lockFrame();
  el.askInput.value = text;
  autoGrow();
  await sleep(50);
  el.composer.requestSubmit();
}

async function resolveAnswer({ question, mode, ctx, pending }) {
  const hasBackend = state.uploadStatus === 'ready' && !!state.taskId && backend.online;

  if (hasBackend) {
    const payload = { question, mode };
    if (mode === 'frame' && ctx) {
      payload.timestamp = Number(ctx.time.toFixed(2));
      payload.frame = ctx.dataUrl;
    }
    setPendingState(pending, 'Pending', '问题已提交，等待受理…');
    const submitted = await api().submitQuestion(state.taskId, payload);
    setPendingState(pending, 'Processing', '模型正在推理…');
    const task = await api().pollTask(state.taskId, {
      intervalMs: CONFIG.pollIntervalMs,
      timeoutMs: CONFIG.requestTimeoutMs,
      onState: (t) => setPendingState(pending, mapStatusLabel(t.status), statusHint(t.status, t.progress)),
    });
    if (task.status === 'failed') throw new Error(task.error || '推理失败');
    const records = task.results || [];
    const record = records.find((r) => r.question_id === submitted.question_id)
      || records[records.length - 1];
    if (!record || !record.answer) throw new Error('模型未返回有效回答');
    return {
      answer: record.answer,
      source: record.source || 'mock',
      elapsed: record.elapsed,
      timestamp: record.timestamp,
    };
  }

  if (!CONFIG.mockFallback) throw new Error('后端不可用');
  setPendingState(pending, 'Processing', '本地 MOCK 生成中…');
  await sleep(620 + Math.random() * 520);
  return {
    answer: mockAnswer(question, ctx),
    source: 'mock',
    elapsed: null,
    timestamp: ctx ? ctx.time : el.video.currentTime,
  };
}

async function onSubmit(event) {
  event.preventDefault();
  if (state.busy || !state.loaded) return;

  const question = el.askInput.value.trim();
  if (!question) return;

  const mode = state.qaMode;
  if (mode === 'frame') {
    if (!el.video.paused && !el.video.ended) {
      toast('当前帧问答请先暂停视频');
      return;
    }
    if (!state.lockedFrame && el.video.readyState >= 2) lockFrame(false);
    if (!state.lockedFrame) {
      toast('请先暂停并锁定当前帧');
      return;
    }
  }

  const ctx = mode === 'frame' && state.lockedFrame ? { ...state.lockedFrame } : null;
  el.askInput.value = '';
  autoGrow();

  addUserMessage(question, ctx);
  if (ctx) {
    state.marks.push(ctx.time);
    renderMarks();
  }

  state.busy = true;
  updateComposer();

  const pending = addPendingMessage(ctx);
  const typing = $('.typing', pending);
  const body = $('.msg-body', pending);
  const meta = $('.msg-meta', pending);
  const started = performance.now();

  try {
    const result = await resolveAnswer({ question, mode, ctx, pending });
    if (typing) typing.remove();
    await typeText(body, result.answer);

    const elapsed = result.elapsed != null
      ? Number(result.elapsed).toFixed(1)
      : ((performance.now() - started) / 1000).toFixed(1);
    const frameTime = result.timestamp != null ? result.timestamp : (ctx ? ctx.time : el.video.currentTime);
    const srcLabel = result.source === 'real' ? (backend.model || 'OneStreamer') : 'MOCK';
    meta.textContent = mode === 'video'
      ? `整段视频 · ${srcLabel} · ${elapsed}s`
      : `帧 ${formatTime(frameTime)} · ${srcLabel} · ${elapsed}s`;
    if (result.source === 'mock' && pending) pending.classList.add('is-mock');
    state.answerCount += 1;
  } catch (err) {
    if (typing) typing.remove();
    body.textContent = `请求失败：${err.message}\n\n可调整问题后重新提交。`;
    meta.textContent = 'Failed';
    toast(`请求失败：${err.message}`);
  } finally {
    state.busy = false;
    scrollMessages();
    updateComposer();
  }
}

function seekTo(ratio) {
  const duration = el.video.duration;
  if (!duration) return;
  el.video.currentTime = Math.min(duration, Math.max(0, ratio * duration));
  updateProgress();
}

function ratioFromEvent(event) {
  const rect = el.track.getBoundingClientRect();
  return Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
}

function initPointer() {
  el.track.addEventListener('pointerdown', (event) => {
    if (!state.loaded || !el.video.duration) return;
    state.dragging = true;
    el.track.classList.add('is-dragging');
    el.track.setPointerCapture(event.pointerId);
    seekTo(ratioFromEvent(event));
  });

  el.track.addEventListener('pointermove', (event) => {
    const ratio = ratioFromEvent(event);
    el.trackTip.style.left = `${ratio * 100}%`;
    el.trackTip.textContent = formatTime(ratio * (el.video.duration || 0));
    if (state.dragging) seekTo(ratio);
  });

  const endDrag = (event) => {
    if (!state.dragging) return;
    state.dragging = false;
    el.track.classList.remove('is-dragging');
    try {
      el.track.releasePointerCapture(event.pointerId);
    } catch (err) {
      /* noop */
    }
  };

  el.track.addEventListener('pointerup', endDrag);
  el.track.addEventListener('pointercancel', endDrag);

  el.track.addEventListener('keydown', (event) => {
    if (!state.loaded || !el.video.duration) return;
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
    event.preventDefault();
    const delta = event.key === 'ArrowRight' ? 1 : -1;
    el.video.currentTime = Math.min(el.video.duration, Math.max(0, el.video.currentTime + delta));
  });
}

function initVideoEvents() {
  const video = el.video;

  video.addEventListener('loadedmetadata', () => {
    const duration = video.duration || 0;
    el.timeTotal.textContent = formatTime(duration);
    updateProgress();
    renderMarks();
    if (duration > 75) {
      setHint(['当前时长 ', formatTime(duration), '，已超出 1 分钟 · Demo 仍可正常使用'], true);
    } else {
      setHint(['时长 ', formatTime(duration), ' · 按 ', { key: '空格' }, ' 暂停并锁定当前帧']);
    }
  });

  video.addEventListener('loadeddata', () => {
    el.videoVeil.hidden = true;
    lockFrame(false);
    syncPlayUI();
  });

  video.addEventListener('timeupdate', updateProgress);
  video.addEventListener('play', syncPlayUI);
  video.addEventListener('pause', () => {
    syncPlayUI();
    if (!video.ended && video.readyState >= 2) lockFrame(true);
    if (!video.ended) setTimeout(() => el.askInput.focus({ preventScroll: true }), 80);
  });
  video.addEventListener('ended', syncPlayUI);
  video.addEventListener('seeked', () => {
    if (!video.paused) return;
    lockFrame(false);
    syncPlayUI();
  });
  video.addEventListener('volumechange', () => {
    el.muteBtn.classList.toggle('is-off', video.muted || video.volume === 0);
  });
  video.addEventListener('error', () => {
    el.videoVeil.hidden = false;
    el.videoVeil.querySelector('span').textContent = '视频加载失败';
    toast('无法播放这个视频，换一个文件或链接试试');
  });
}

function initDrop() {
  const hasFiles = (event) => Array.from(event.dataTransfer?.types || []).includes('Files');

  window.addEventListener('dragenter', (event) => {
    if (!hasFiles(event)) return;
    event.preventDefault();
    state.dragDepth += 1;
    el.dropzone.classList.add('is-dragover');
  });

  window.addEventListener('dragover', (event) => {
    if (!hasFiles(event)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'copy';
  });

  window.addEventListener('dragleave', () => {
    state.dragDepth = Math.max(0, state.dragDepth - 1);
    if (state.dragDepth === 0) el.dropzone.classList.remove('is-dragover');
  });

  window.addEventListener('drop', (event) => {
    event.preventDefault();
    state.dragDepth = 0;
    el.dropzone.classList.remove('is-dragover');
    const file = event.dataTransfer?.files?.[0];
    if (file) loadFile(file);
  });

  el.dropzone.addEventListener('click', (event) => {
    if (event.target.closest('button, input')) return;
    el.fileInput.click();
  });
}

function initChrome() {
  el.btnPick.addEventListener('click', () => el.fileInput.click());
  el.fileInput.addEventListener('change', (event) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (file) loadFile(file);
  });

  el.btnReplace.addEventListener('click', () => el.fileInput.click());

  el.urlInput.addEventListener('keydown', (event) => {
    if (event.key !== 'Enter') return;
    event.preventDefault();
    const url = el.urlInput.value.trim();
    if (!url) return;
    if (!url.startsWith('http://') && !url.startsWith('https://')) {
      toast('请粘贴 http(s) 开头的视频地址');
      return;
    }
    let name = url.split('/').pop().split('?')[0] || 'remote-video';
    try {
      name = decodeURIComponent(name);
    } catch (err) {
      name = name;
    }
    startVideo(url, name);
  });

  el.playBtn.addEventListener('click', togglePlay);

  el.muteBtn.addEventListener('click', () => {
    el.video.muted = !el.video.muted;
    el.muteBtn.classList.toggle('is-off', el.video.muted);
  });

  el.fullBtn.addEventListener('click', () => {
    if (document.fullscreenElement) {
      document.exitFullscreen();
      return;
    }
    if (el.playerPanel.requestFullscreen) {
      el.playerPanel.requestFullscreen().catch(() => toast('当前浏览器不支持全屏'));
    }
  });

  el.ctxClear.addEventListener('click', () => {
    state.lockedFrame = null;
    syncContext();
  });

  el.btnClear.addEventListener('click', () => {
    state.marks = [];
    state.lockedFrame = null;
    renderMarks();
    resetMessages();
    syncContext();
  });

  el.composer.addEventListener('submit', onSubmit);

  el.askInput.addEventListener('input', autoGrow);
  el.askInput.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      el.composer.requestSubmit();
    }
  });

  document.addEventListener('keydown', (event) => {
    if (event.code !== 'Space') return;
    const tag = event.target.tagName;
    if (tag === 'TEXTAREA' || tag === 'INPUT' || tag === 'BUTTON' || tag === 'SELECT') return;
    if (!state.loaded) return;
    event.preventDefault();
    togglePlay();
  });

  document.addEventListener('fullscreenchange', () => {
    el.fullBtn.setAttribute('aria-label', document.fullscreenElement ? '退出全屏' : '全屏');
  });
}

initDrop();
initPointer();
initVideoEvents();
initChrome();
initModeSwitch();
updateModeUI();
updateComposer();
checkBackend();