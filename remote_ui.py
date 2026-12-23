from model_registry import (
    ARCHITECT_OPTIONS,
    DEFAULT_ARCHITECT_LABEL,
    DEFAULT_ARCHITECT_MODEL,
    DEFAULT_REVIEWER_LABEL,
    DEFAULT_REVIEWER_MODEL,
    DEFAULT_WORKER_LABEL,
    DEFAULT_WORKER_MODEL,
    REVIEWER_OPTIONS,
    WORKER_OPTIONS,
    render_html_options,
)

_ARCH_OPTIONS_HTML = render_html_options(ARCHITECT_OPTIONS, DEFAULT_ARCHITECT_MODEL)
_WORK_OPTIONS_HTML = render_html_options(WORKER_OPTIONS, DEFAULT_WORKER_MODEL)
_REV_OPTIONS_HTML = render_html_options(REVIEWER_OPTIONS, DEFAULT_REVIEWER_MODEL)

HTML_DASHBOARD = (
    r"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="color-scheme" content="dark">
<title>Dual Agent Studio — Remote</title>
<style>
:root {
  --bg: #080b11;
  --sidebar: #0e131c;
  --card: #131926;
  --card-hover: #1b2436;
  --input: #0b1019;
  --console: #070a10;
  --border: #222c40;
  --accent: #5b6cff;
  --accent-soft: rgba(91, 108, 255, .14);
  --success: #34d399;
  --success-soft: rgba(52, 211, 153, .12);
  --warning: #f59e0b;
  --danger: #f43f5e;
  --text: #f3f6fc;
  --secondary: #b6c2d6;
  --muted: #7e8ca6;
}
* { box-sizing: border-box; }
html { min-height: 100%; background: var(--bg); }
body {
  margin: 0;
  min-height: 100vh;
  color: var(--text);
  background:
    radial-gradient(circle at 82% -8%, rgba(91, 108, 255, .16), transparent 34rem),
    radial-gradient(circle at 12% 108%, rgba(52, 211, 153, .06), transparent 28rem),
    var(--bg);
  font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
}
button, input, textarea, select { font: inherit; }
button { -webkit-tap-highlight-color: transparent; }
.shell { width: min(1180px, 100%); margin: 0 auto; padding: 24px; }
.topbar { display: flex; align-items: center; justify-content: space-between; gap: 20px; margin-bottom: 22px; }
.brand { display: flex; align-items: center; gap: 12px; min-width: 0; }
.brand-mark {
  display: grid; place-items: center; width: 42px; height: 42px; flex: 0 0 auto;
  border-radius: 12px; background: var(--accent); color: white; font-weight: 800; letter-spacing: -1px;
  box-shadow: 0 10px 30px rgba(108, 99, 246, .2);
}
.brand-title { font-size: 17px; font-weight: 700; letter-spacing: -.2px; }
.brand-subtitle { color: var(--muted); font-size: 12px; }
.top-actions { display: flex; align-items: center; justify-content: flex-end; gap: 8px; flex-wrap: wrap; }
.status {
  display: inline-flex; align-items: center; gap: 7px; min-height: 32px; padding: 5px 11px;
  border: 1px solid rgba(52, 211, 153, .3); border-radius: 999px;
  background: var(--success-soft); color: var(--success); font-size: 12px; font-weight: 650;
}
.status::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.status.busy { color: #a7a1ff; border-color: rgba(108, 99, 246, .4); background: var(--accent-soft); }
.status.error { color: var(--danger); border-color: rgba(251, 113, 133, .35); background: rgba(251, 113, 133, .1); }
.url-pill {
  max-width: 300px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  border: 1px solid var(--border); border-radius: 8px; padding: 6px 10px;
  background: var(--sidebar); color: var(--secondary); cursor: pointer; font: 11px "Cascadia Code", monospace;
}
.grid { display: grid; gap: 16px; min-width: 0; }
.card {
  min-width: 0; max-width: 100%;
  background: rgba(23, 28, 38, .94); border: 1px solid var(--border); border-radius: 16px;
  padding: 20px; box-shadow: 0 12px 32px rgba(0, 0, 0, .12);
}
.card-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 14px; }
.card-title { font-size: 14px; font-weight: 700; }
.card-note { color: var(--muted); font-size: 12px; margin-top: 2px; overflow-wrap: anywhere; }
.slots { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.slot { padding: 15px; border: 1px solid var(--border); border-radius: 12px; background: var(--input); transition: border-color .18s, transform .18s; }
.slot:hover { border-color: #3a465d; transform: translateY(-1px); }
.slot.pro { border-color: rgba(108, 99, 246, .55); background: rgba(31, 29, 58, .35); }
.slot.active { border-color: rgba(52, 211, 153, .65); background: rgba(16, 38, 31, .5); }
.slot-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; gap: 6px; }
.slot-title { font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .5px; color: var(--muted); }
.slot-state { font-size: 11px; font-weight: 600; color: var(--secondary); }
.slot.pro .slot-state { color: #a5b4fc; }
.slot.active .slot-state { color: var(--success); }
.slot-name { font-size: 13px; font-weight: 600; margin-bottom: 8px; min-height: 18px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.slot-bar-row { display: flex; justify-content: space-between; font-size: 10px; color: var(--secondary); margin-bottom: 3px; }
.slot-bar-track { height: 5px; border-radius: 999px; background: #1d2433; overflow: hidden; margin-bottom: 7px; }
.slot-bar-fill { height: 100%; border-radius: inherit; background: var(--success); transition: width .25s; }
.slot-bar-fill.warn { background: var(--warning); }
.slot-bar-fill.danger { background: var(--danger); }
.slot-meta { font-size: 10px; color: var(--muted); margin-bottom: 10px; min-height: 14px; }
.slot.pro .slot-meta, .slot.active .slot-meta { color: #a5b4fc; }
.header-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.role-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-bottom: 2px; }
.role-box { display: flex; flex-direction: column; gap: 4px; }
.role-label { font-size: 10px; color: var(--muted); font-weight: 600; }
.role-select { width: 100%; padding: 7px 9px; border: 1px solid var(--border); border-radius: 8px; background: var(--input); color: var(--text); font-size: 12px; }
.btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 6px;
  padding: 8px 14px; border: 0; border-radius: 8px; cursor: pointer; font-size: 13px; font-weight: 600;
  transition: opacity .15s, transform .1s;
}
.btn:hover:not(:disabled) { opacity: .92; transform: translateY(-1px); }
.btn:disabled { opacity: .45; cursor: not-allowed; }
.btn-primary { background: var(--accent); color: white; }
.btn-secondary { background: #222938; color: var(--text); border: 1px solid var(--border); }
.btn-danger { background: rgba(251, 113, 133, .2); color: var(--danger); border: 1px solid rgba(251, 113, 133, .35); }
.btn-small { padding: 5px 10px; font-size: 11px; border-radius: 6px; }
.workflow { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin-bottom: 16px; }
.step { padding: 12px; border: 1px solid var(--border); border-radius: 11px; background: var(--input); }
.step-number { font-size: 10px; font-weight: 700; color: var(--muted); }
.step-title { margin-top: 4px; font-size: 12px; font-weight: 700; }
.step-agent { margin-top: 2px; color: var(--muted); font-size: 10px; }
.step.active { border-color: var(--accent); background: var(--accent-soft); }
.step.active .step-number { color: #a7a1ff; }
.step.done { border-color: rgba(52, 211, 153, .35); }
.step.done .step-number { color: var(--success); }
.step-timer { margin-top: 5px; font-size: 10px; font-weight: 700; color: #a7a1ff; min-height: 14px; font-variant-numeric: tabular-nums; }
.step-timer.done { color: var(--success); }
.timer-pill {
  padding: 5px 10px; border-radius: 999px; border: 1px solid var(--border);
  background: var(--input); color: var(--muted); font-size: 11px; font-weight: 700;
  white-space: nowrap; font-variant-numeric: tabular-nums;
}
.timer-pill.running { border-color: rgba(108, 99, 246, .55); background: var(--accent-soft); color: #c4b5fd; }
.timer-pill.done { border-color: rgba(52, 211, 153, .4); background: rgba(52, 211, 153, .12); color: var(--success); }
.progress-banner {
  margin-bottom: 10px; padding: 8px 12px; border: 1px solid rgba(108, 99, 246, .35);
  border-radius: 9px; background: rgba(108, 99, 246, .12); color: #c4b5fd;
  font: 12px/1.45 "Cascadia Code", "Consolas", monospace; font-variant-numeric: tabular-nums;
}
.progress-track { height: 4px; margin: -6px 0 18px; border-radius: 4px; background: var(--border); overflow: hidden; }
.progress-value { width: 0; height: 100%; border-radius: inherit; background: var(--accent); transition: width .3s; }
.composer { display: flex; flex-direction: column; gap: 10px; }
.composer-row { display: flex; gap: 9px; align-items: center; justify-content: flex-end; flex-wrap: wrap; }
.goal {
  width: 100%; min-height: 84px; padding: 10px 13px; border: 1px solid var(--border); border-radius: 10px;
  background: var(--input); color: var(--text); resize: vertical; line-height: 1.5;
}
.goal::placeholder { color: var(--muted); }
.goal:focus { border-color: var(--accent); outline: none; }
.project-row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.project-select { flex: 1 1 240px; width: 100%; min-width: 0; max-width: 100%; overflow: hidden; text-overflow: ellipsis; min-height: 38px; padding: 7px 11px; border: 1px solid var(--border); border-radius: 8px; background: var(--input); color: var(--text); }
.project-input { flex: 2 1 280px; width: 100%; min-width: 0; max-width: 100%; min-height: 38px; padding: 7px 11px; border: 1px solid var(--border); border-radius: 8px; background: var(--input); color: var(--text); }
.tabs-header { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
.tabs { display: flex; gap: 6px; padding: 4px; border-radius: 10px; background: var(--input); overflow-x: auto; }
.tab { flex: 0 0 auto; padding: 7px 12px; border: 0; border-radius: 7px; background: transparent; color: var(--muted); cursor: pointer; font-size: 12px; font-weight: 650; }
.tab:hover { color: var(--text); }
.tab.active { background: var(--accent); color: white; }
.terminal-controls { display: flex; align-items: center; gap: 6px; }
.panel {
  height: 380px; overflow: auto; padding: 16px; border: 1px solid var(--border); border-radius: 11px;
  background: var(--console); color: var(--secondary); white-space: pre-wrap; overflow-wrap: anywhere;
  font: 12px/1.65 "Cascadia Code", "Consolas", monospace; position: relative;
}
.hidden { display: none !important; }
.toast {
  position: fixed; left: 50%; bottom: 24px; z-index: 20; transform: translate(-50%, 16px);
  max-width: calc(100% - 32px); padding: 10px 15px; border: 1px solid var(--border); border-radius: 10px;
  background: #222a38; color: var(--text); box-shadow: 0 16px 40px rgba(0,0,0,.35);
  opacity: 0; pointer-events: none; transition: opacity .2s, transform .2s;
}
.toast.visible { opacity: 1; transform: translate(-50%, 0); }
.modal { position: fixed; inset: 0; z-index: 10; display: grid; place-items: center; padding: 20px; background: rgba(3,5,8,.78); backdrop-filter: blur(8px); }
.modal-card { width: min(340px, 100%); padding: 24px; border: 1px solid var(--border); border-radius: 18px; background: var(--card); text-align: center; }
.modal-card h2 { margin: 0 0 6px; font-size: 18px; }
.modal-card p { margin: 0 0 16px; color: var(--muted); font-size: 12px; }
.qr-image { display: block; width: 210px; height: 210px; margin: 0 auto 16px; padding: 9px; border-radius: 12px; background: white; }
.modal-url { margin-bottom: 16px; color: #a7a1ff; font: 10px/1.5 "Cascadia Code", monospace; overflow-wrap: anywhere; }
@media (max-width: 1040px) {
  .slots { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 800px) {
  .shell { padding: 16px; }
  .topbar { flex-wrap: wrap; align-items: center; gap: 12px; }
  .top-actions { max-width: 100%; justify-content: flex-start; }
  .url-pill { display: none; }
  .slots { grid-template-columns: 1fr; }
  .slot-name { min-height: 0; }
  .workflow { grid-template-columns: 1fr 1fr; }
  .role-grid { grid-template-columns: 1fr; }
  .panel { height: 42vh; min-height: 260px; }
}
@media (max-width: 480px) {
  .brand-subtitle { display: none; }
  .brand-mark { width: 36px; height: 36px; }
  .brand-title { font-size: 14px; }
  .top-actions { width: 100%; justify-content: space-between; }
  .status { max-width: calc(100% - 84px); font-size: 11px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .card { padding: 14px; border-radius: 13px; }
  .composer-row { flex-direction: column; }
  .composer-row .btn { width: 100%; }
  .step { padding: 10px; }
}
</style>
</head>
<body>
<main class="shell">
  <header class="topbar">
    <div class="brand">
      <div class="brand-mark">DA</div>
      <div><div class="brand-title">Dual Agent Studio</div><div class="brand-subtitle">Удалённый веб-пульт управления</div></div>
    </div>
    <div class="top-actions">
      <button class="url-pill" id="lanPill" type="button" title="Скопировать адрес">Адрес подключения</button>
      <button class="btn btn-secondary btn-small" id="qrButton" type="button">QR-код</button>
      <span class="status" id="statusBadge">Подключение...</span>
    </div>
  </header>

  <div class="grid">
    <!-- КАРТОЧКА ПАПКИ ПРОЕКТА -->
    <section class="card">
      <div class="card-head">
        <div>
          <div class="card-title">Папка проекта и чат</div>
          <div class="card-note" id="currentProjectDisplay">Определение активного каталога...</div>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          <button class="btn btn-secondary btn-small" id="btnRenameChat" type="button">✏ Переименовать чат</button>
          <button class="btn btn-secondary btn-small" id="btnSwitchProject" type="button">Переключить проект</button>
        </div>
      </div>
      <div class="project-row">
        <select id="recentProjectsSelect" class="project-select" aria-label="Недавние проекты">
          <option value="">— Загрузка недавних проектов... —</option>
        </select>
        <input id="customProjectInput" class="project-input" placeholder="Или укажите полный путь к папке проекта (C:\...)" autocomplete="off">
      </div>
    </section>

    <!-- СЛОТЫ GEMINI -->
    <section class="card">
      <div class="card-head">
        <div><div class="card-title">Аккаунты и лимиты</div><div class="card-note">Live Connect-RPC синхронизация и авто-ротация воркеров (1–3) / Pro (#4)</div></div>
        <div class="header-actions">
          <button class="btn btn-secondary btn-small" id="refreshQuotasButton" type="button">↻ Обновить</button>
          <button class="btn btn-secondary btn-small" id="rotateButton" type="button">Сменить слот</button>
        </div>
      </div>
      <div class="slots" id="slotsGrid"></div>
    </section>

    <!-- ВОРКФЛОУ И КОМПОЗЕР ЗАДАЧИ -->
    <section class="card">
      <div class="card-head">
        <div><div class="card-title">Управление конвейером</div><div class="card-note">Планирование → Реализация → QA Unittest → Аудит кода</div></div>
        <span class="timer-pill" id="pipelineTimer">⏱ 0 с</span>
      </div>
      <div class="workflow">
        <div class="step" id="step0"><div class="step-number">01</div><div class="step-title">Планирование</div><div class="step-agent" id="stepAgent0">__DEFAULT_ARCH_LABEL__</div><div class="step-timer" id="stepTimer0"></div></div>
        <div class="step" id="step1"><div class="step-number">02</div><div class="step-title">Реализация</div><div class="step-agent" id="stepAgent1">__DEFAULT_WORK_LABEL__</div><div class="step-timer" id="stepTimer1"></div></div>
        <div class="step" id="step2"><div class="step-number">03</div><div class="step-title">Тестирование</div><div class="step-agent">unittest (локально)</div><div class="step-timer" id="stepTimer2"></div></div>
        <div class="step" id="step3"><div class="step-number">04</div><div class="step-title">Аудит</div><div class="step-agent" id="stepAgent3">__DEFAULT_REV_LABEL__</div><div class="step-timer" id="stepTimer3"></div></div>
      </div>
      <div class="progress-track"><div class="progress-value" id="progressValue"></div></div>
      <div class="composer">
        <div class="role-grid">
          <label class="role-box">
            <span class="role-label">Архитектор (ТЗ)</span>
            <select class="role-select" id="archSelect">
__ARCH_OPTIONS_HTML__
            </select>
          </label>
          <label class="role-box">
            <span class="role-label">Воркер (Код)</span>
            <select class="role-select" id="workSelect">
__WORK_OPTIONS_HTML__
            </select>
          </label>
          <label class="role-box">
            <span class="role-label">Ревьюер (Аудит)</span>
            <select class="role-select" id="revSelect">
__REV_OPTIONS_HTML__
            </select>
          </label>
        </div>
        <textarea class="goal" id="goalInput" rows="3" placeholder="Опишите задачу проекта или ТЗ доработки (нажмите Ctrl+Enter для запуска)..."></textarea>
        <div class="composer-row">
          <button class="btn btn-secondary" id="btnReset" type="button">Очистить отчёты</button>
          <button class="btn btn-danger" id="btnStop" type="button" disabled>Остановить</button>
          <button class="btn btn-primary" id="btnStart" type="button">Запустить проект</button>
        </div>
      </div>
    </section>

    <!-- КОНСОЛЬ, ЛОГИ И ОТЧЕТЫ -->
    <section class="card">
      <div class="tabs-header">
        <nav class="tabs" aria-label="Результаты проекта">
          <button class="tab active" type="button" data-tab="logs">Терминал</button>
          <button class="tab" type="button" data-tab="plan">План проекта</button>
          <button class="tab" type="button" data-tab="qa">Отчёт QA</button>
          <button class="tab" type="button" data-tab="review">Аудит качества</button>
        </nav>
        <div class="terminal-controls" id="terminalControls">
          <button class="btn btn-secondary btn-small" id="btnToggleScroll" type="button" title="Переключить режим автопрокрутки">⬇ Автопрокрутка: ВКЛ</button>
          <button class="btn btn-secondary btn-small" id="btnScrollBottom" type="button" title="Перейти к последним строкам">В самый низ</button>
        </div>
      </div>
      <div class="progress-banner hidden" id="remoteProgressBanner"></div>
      <div class="panel" id="panel-logs">Подключение к терминалу...</div>
      <div class="panel hidden" id="panel-plan">Загрузка плана...</div>
      <div class="panel hidden" id="panel-qa">Загрузка отчёта QA...</div>
      <div class="panel hidden" id="panel-review">Загрузка аудита...</div>
    </section>
  </div>
</main>

<div class="modal hidden" id="qrModal" role="dialog" aria-modal="true" aria-labelledby="qrTitle">
  <div class="modal-card">
    <h2 id="qrTitle">Вход со смартфона</h2>
    <p>Отсканируйте защищённую ссылку для управления со смартфона.</p>
    <img class="qr-image" id="qrImage" alt="QR-код доступа">
    <div class="modal-url" id="qrUrl"></div>
    <button class="btn btn-secondary" id="closeQr" type="button" style="width:100%">Закрыть</button>
  </div>
</div>
<div class="modal hidden" id="authModal" role="dialog" aria-modal="true" aria-labelledby="authTitle">
  <div class="modal-card">
    <h2 id="authTitle">Ключ доступа</h2>
    <p>Введите ключ из ссылки подключения или откройте ссылку с QR-кода повторно.</p>
    <input id="authTokenInput" class="project-input" style="width:100%;margin-bottom:12px;" placeholder="Вставьте ключ доступа (token)" autocomplete="off">
    <button class="btn btn-primary" id="btnAuthSubmit" type="button" style="width:100%">Подключиться</button>
  </div>
</div>
<div class="toast" id="toast" role="status"></div>

<script>
'use strict';
function readStoredToken() {
  try {
    return localStorage.getItem('studio_access_token') || sessionStorage.getItem('studio_access_token') || '';
  } catch (_e) {
    return sessionStorage.getItem('studio_access_token') || '';
  }
}
function storeToken(token) {
  if (!token) return;
  try { localStorage.setItem('studio_access_token', token); } catch (_e) {}
  try { sessionStorage.setItem('studio_access_token', token); } catch (_e) {}
}
function clearStoredToken() {
  try { localStorage.removeItem('studio_access_token'); } catch (_e) {}
  try { sessionStorage.removeItem('studio_access_token'); } catch (_e) {}
}
const query = new URLSearchParams(window.location.search);
const urlToken = (query.get('token') || '').trim();
let accessToken = urlToken || readStoredToken();
if (urlToken) {
  storeToken(urlToken);
}
let isRunning = false;
let currentTab = 'logs';
let latestUrl = '';
let pollTimer = null;
let autoScroll = true;
let manualScrollLock = false;
let lastScrollTop = 0;
let isUpdatingDom = false;
let lastLogsText = '';
let currentActiveStep = -1;
let baseStatusText = 'Подключение...';
let serverElapsedMs = 0;
let serverStepElapsedMs = 0;
let runAnchorMs = Date.now();
let stepAnchorMs = Date.now();
let stepDurations = {};
let serverProgressText = '';
let lastSyncAt = Date.now();
let lastQrUrl = '';

function showToast(message) {
  const toast = document.getElementById('toast');
  toast.textContent = message;
  toast.classList.add('visible');
  window.clearTimeout(showToast.timer);
  showToast.timer = window.setTimeout(() => toast.classList.remove('visible'), 2600);
}

async function apiFetch(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (accessToken) {
    headers.set('X-Access-Token', accessToken);
  }
  const response = await fetch(path, {...options, headers, cache: 'no-store', credentials: 'same-origin'});
  if (!response.ok) {
    let detail = 'Ошибка запроса: ' + response.status;
    try {
      const data = await response.json();
      if (data.error) detail = data.error;
    } catch (_error) {}
    const err = new Error(detail);
    err.status = response.status;
    throw err;
  }
  return response;
}

function makeElement(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function makeQuotaBar(labelText, pctValue, isSaved) {
  const wrap = makeElement('div');
  const row = makeElement('div', 'slot-bar-row');
  row.append(
    makeElement('span', '', labelText),
    makeElement('strong', '', isSaved ? (pctValue + '%') : '—')
  );
  const track = makeElement('div', 'slot-bar-track');
  const fill = makeElement('div', 'slot-bar-fill');
  const pct = isSaved ? Math.max(0, Math.min(100, Number(pctValue) || 0)) : 0;
  fill.style.width = pct + '%';
  if (pct <= 20) fill.classList.add('danger');
  else if (pct <= 50) fill.classList.add('warn');
  track.append(fill);
  wrap.append(row, track);
  return wrap;
}

function renderSlots(slots) {
  const container = document.getElementById('slotsGrid');
  container.replaceChildren();
  (slots || []).forEach((slot) => {
    const isPro = Boolean(slot.is_pro_slot || slot.slot === 4);
    const cls = 'slot' + (slot.is_active ? ' active' : (isPro ? ' pro' : ''));
    const card = makeElement('article', cls);
    const top = makeElement('div', 'slot-top');
    let stateLabel = 'Свободен';
    if (slot.needs_login) stateLabel = 'Нужен вход';
    else if (slot.is_active) stateLabel = slot.is_live ? 'Активен · Live' : 'Активен';
    else if (slot.is_saved) stateLabel = isPro ? (slot.is_live ? 'PRO · Live' : 'PRO · Готов') : (slot.is_live ? 'Live' : 'Готов');

    top.append(
      makeElement('div', 'slot-title', isPro ? ('Слот #' + slot.slot + ' (PRO)') : ('Слот #' + slot.slot)),
      makeElement('div', 'slot-state', stateLabel)
    );
    const displayName = slot.is_saved ? (slot.email || slot.name || 'Без имени') : 'Аккаунт не привязан';
    const name = makeElement('div', 'slot-name', displayName);
    name.title = displayName;
    const bar5h = makeQuotaBar('5 часов:', slot.pct_5h, slot.is_saved);
    const barWeek = makeQuotaBar('Неделя:', slot.pct_week, slot.is_saved);

    let extraText = 'Нет сохранённой авторизации';
    if (slot.is_saved) {
      if (slot.is_live || isPro) {
        extraText = 'Pro пул: ' + (slot.argon_week ?? 100) + '% · Claude: ' + (slot.claude_5h ?? 100) + '%';
      } else {
        extraText = 'Hydrogen / Helium · в ' + (slot.is_active ? 'работе' : 'резерве');
      }
    }
    const meta = makeElement('div', 'slot-meta', extraText);
    const button = makeElement('button', 'btn btn-secondary btn-small', slot.is_active ? 'Активен' : 'Выбрать');
    button.type = 'button';
    button.disabled = slot.is_active || !slot.is_saved || isRunning;
    button.addEventListener('click', () => switchSlot(slot.slot));
    card.append(top, name, bar5h, barWeek, meta, button);
    container.append(card);
  });
}

function syncRoleLabels() {
  const mapSelect = (selId, targetId) => {
    const sel = document.getElementById(selId);
    const lbl = document.getElementById(targetId);
    if (sel && lbl && sel.selectedOptions && sel.selectedOptions[0]) {
      lbl.textContent = sel.selectedOptions[0].textContent;
    }
  };
  mapSelect('archSelect', 'stepAgent0');
  mapSelect('workSelect', 'stepAgent1');
  mapSelect('revSelect', 'stepAgent3');
}

function formatSeconds(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0));
  if (s < 60) return s + ' с';
  const mins = Math.floor(s / 60);
  const rem = s % 60;
  return mins + 'м ' + String(rem).padStart(2, '0') + 'с (' + s + ' с)';
}

function advanceProgressSeconds(text, drift) {
  if (!text || drift <= 0) return text;
  return text.replace(/(\d+)\s*сек(?![а-яА-ЯёЁ\w])/g, (_m, num) => {
    const val = Math.max(0, Number(num) + drift);
    return val + ' сек';
  });
}

function renderTimers() {
  const now = Date.now();
  const drift = isRunning ? Math.max(0, Math.floor((now - lastSyncAt) / 1000)) : 0;
  const totalSec = isRunning
    ? Math.max(0, Math.floor((now - runAnchorMs) / 1000))
    : Math.max(0, Math.floor((Number(serverElapsedMs) || 0) / 1000));
  const stepSec = isRunning
    ? Math.max(0, Math.floor((now - stepAnchorMs) / 1000))
    : Math.max(0, Math.floor((Number(serverStepElapsedMs) || 0) / 1000));

  const timerPill = document.getElementById('pipelineTimer');
  if (timerPill) {
    if (isRunning) {
      timerPill.className = 'timer-pill running';
      timerPill.textContent = '⏱ ' + formatSeconds(totalSec);
    } else if (totalSec > 0) {
      timerPill.className = 'timer-pill done';
      timerPill.textContent = '⏱ Итого: ' + formatSeconds(totalSec);
    } else {
      timerPill.className = 'timer-pill';
      timerPill.textContent = '⏱ 0 с';
    }
  }

  for (let i = 0; i < 4; i += 1) {
    const el = document.getElementById('stepTimer' + i);
    if (!el) continue;
    if (isRunning && i === currentActiveStep) {
      el.className = 'step-timer';
      el.textContent = '⏱ ' + formatSeconds(stepSec);
    } else if (stepDurations && stepDurations[String(i)] !== undefined) {
      el.className = 'step-timer done';
      el.textContent = '✔ ' + formatSeconds(stepDurations[String(i)]);
    } else {
      el.className = 'step-timer';
      el.textContent = '';
    }
  }

  const badge = document.getElementById('statusBadge');
  if (badge && baseStatusText) {
    const cleanStatus = baseStatusText.replace(/^[●•]\s*/, '');
    badge.textContent = isRunning ? (cleanStatus + ' · ' + formatSeconds(totalSec)) : cleanStatus;
  }

  const banner = document.getElementById('remoteProgressBanner');
  if (banner) {
    if (isRunning) {
      const liveLine = serverProgressText
        ? advanceProgressSeconds(serverProgressText, drift)
        : ('Выполняется этап... (' + formatSeconds(stepSec) + ')');
      banner.textContent = '⏳ ' + liveLine;
      banner.classList.remove('hidden');
    } else {
      banner.textContent = '';
      banner.classList.add('hidden');
    }
  }
}

function renderWorkflow(activeStep, running) {
  for (let index = 0; index < 4; index += 1) {
    const step = document.getElementById('step' + index);
    if (step) {
      step.classList.toggle('done', index < activeStep || activeStep === 4);
      step.classList.toggle('active', running && index === activeStep);
    }
  }
  const progress = activeStep < 0 ? 0 : Math.min(100, (activeStep + (running ? .35 : 0)) * 25);
  const track = document.getElementById('progressValue');
  if (track) track.style.width = progress + '%';
}

function renderProjects(currentDir, recentList, chatNames) {
  const display = document.getElementById('currentProjectDisplay');
  if (display) {
    display.dataset.currentDir = currentDir || '';
    const customChat = (chatNames && currentDir && chatNames[currentDir]) ? ' «' + chatNames[currentDir] + '»' : '';
    display.textContent = (currentDir || 'Папка не выбрана') + customChat;
    display.title = currentDir || '';
  }
  const select = document.getElementById('recentProjectsSelect');
  const recentSig = JSON.stringify({currentDir, recentList: recentList || [], chatNames: chatNames || {}});
  if (select && select.dataset.recentSig !== recentSig) {
    const prevValue = select.value;
    select.replaceChildren();
    const defaultOpt = document.createElement('option');
    defaultOpt.value = '';
    defaultOpt.textContent = '— Выберите недавний проект —';
    select.appendChild(defaultOpt);
    (recentList || []).forEach((path) => {
      const opt = document.createElement('option');
      opt.value = path;
      const chatLabel = (chatNames && chatNames[path]) ? ' — ' + chatNames[path] : '';
      opt.textContent = path + chatLabel;
      if (path === (prevValue || currentDir)) opt.selected = true;
      select.appendChild(opt);
    });
    select.dataset.recentSig = recentSig;
  }
}

function updateScrollButtons() {
  const btnToggle = document.getElementById('btnToggleScroll');
  if (btnToggle) {
    btnToggle.textContent = autoScroll ? '⬇ Автопрокрутка: ВКЛ' : '⏸ Автопрокрутка: ВЫКЛ';
    btnToggle.style.borderColor = autoScroll ? 'var(--success)' : 'var(--warning)';
    btnToggle.style.color = autoScroll ? 'var(--success)' : 'var(--warning)';
  }
}

let isUserTouching = false;

// Умный скролл: колесо вверх или тач-свайп вверх блокируют прыжок камеры вниз!
const terminal = document.getElementById('panel-logs');
if (terminal) {
  terminal.addEventListener('wheel', (event) => {
    if (event.deltaY < 0) {
      // Пользователь крутит колесико вверх — жестко отключаем автоскролл и блокируем камеру
      autoScroll = false;
      manualScrollLock = true;
      updateScrollButtons();
    } else if (event.deltaY > 0) {
      const dist = terminal.scrollHeight - terminal.scrollTop - terminal.clientHeight;
      if (dist < 15) {
        manualScrollLock = false;
        autoScroll = true;
        updateScrollButtons();
      }
    }
  }, { passive: true });

  let touchStartY = 0;
  terminal.addEventListener('touchstart', (event) => {
    isUserTouching = true;
    if (event.touches.length === 1) {
      touchStartY = event.touches[0].clientY;
    }
  }, { passive: true });

  terminal.addEventListener('touchend', () => {
    isUserTouching = false;
  }, { passive: true });

  terminal.addEventListener('touchcancel', () => {
    isUserTouching = false;
  }, { passive: true });

  terminal.addEventListener('touchmove', (event) => {
    if (event.touches.length === 1) {
      const deltaY = event.touches[0].clientY - touchStartY;
      // Если палец двигается вниз (страница листается вверх)
      if (deltaY > 6) {
        autoScroll = false;
        manualScrollLock = true;
        updateScrollButtons();
      }
    }
  }, { passive: true });

  terminal.addEventListener('scroll', () => {
    if (isUpdatingDom) return;
    const dist = terminal.scrollHeight - terminal.scrollTop - terminal.clientHeight;
    if (dist > 35) {
      if (autoScroll) {
        autoScroll = false;
        updateScrollButtons();
      }
    } else if (dist < 10 && !manualScrollLock) {
      if (!autoScroll && terminal.scrollTop > lastScrollTop) {
        autoScroll = true;
        updateScrollButtons();
      }
    }
    lastScrollTop = terminal.scrollTop;
  }, { passive: true });
}

document.getElementById('btnToggleScroll').addEventListener('click', () => {
  autoScroll = !autoScroll;
  manualScrollLock = !autoScroll;
  updateScrollButtons();
  if (autoScroll && terminal) {
    terminal.scrollTop = terminal.scrollHeight;
  }
});

document.getElementById('btnScrollBottom').addEventListener('click', () => {
  autoScroll = true;
  manualScrollLock = false;
  updateScrollButtons();
  if (terminal) {
    terminal.scrollTop = terminal.scrollHeight;
  }
});

function setSelectValueSafely(selectId, value) {
  const sel = document.getElementById(selectId);
  if (!sel || !value) return;
  const hasOpt = Array.from(sel.options).some((opt) => opt.value === value);
  if (!hasOpt) {
    const opt = document.createElement('option');
    opt.value = value;
    opt.textContent = value;
    sel.appendChild(opt);
  }
  sel.value = value;
}

async function pollStatus() {
  try {
    const response = await apiFetch('/api/status');
    const data = await response.json();
    const authModal = document.getElementById('authModal');
    if (authModal) authModal.classList.add('hidden');
    isRunning = Boolean(data.is_running);
    currentActiveStep = typeof data.active_step === 'number' ? data.active_step : -1;
    baseStatusText = data.status_text || '';
    serverElapsedMs = typeof data.elapsed_ms === 'number'
      ? data.elapsed_ms
      : (Number(data.elapsed_seconds) || 0) * 1000;
    serverStepElapsedMs = typeof data.step_elapsed_ms === 'number'
      ? data.step_elapsed_ms
      : (Number(data.step_elapsed_seconds) || 0) * 1000;
    stepDurations = (data.step_durations && typeof data.step_durations === 'object') ? data.step_durations : {};
    serverProgressText = data.progress_text || '';
    lastSyncAt = Date.now();
    runAnchorMs = lastSyncAt - serverElapsedMs;
    stepAnchorMs = lastSyncAt - serverStepElapsedMs;
    latestUrl = data.lan_url || window.location.origin;
    const badge = document.getElementById('statusBadge');
    if (badge) {
      badge.className = 'status' + (isRunning ? ' busy' : '');
    }
    renderTimers();
    const pill = document.getElementById('lanPill');
    if (pill) pill.textContent = latestUrl;
    document.getElementById('btnStart').disabled = isRunning;
    document.getElementById('btnStop').disabled = !isRunning;
    document.getElementById('btnReset').disabled = isRunning;
    document.getElementById('rotateButton').disabled = isRunning;
    document.getElementById('btnSwitchProject').disabled = isRunning;
    const btnRenChat = document.getElementById('btnRenameChat');
    if (btnRenChat) btnRenChat.disabled = isRunning;
    const qrUrl = document.getElementById('qrUrl');
    if (qrUrl) qrUrl.textContent = latestUrl;
    const qrImg = document.getElementById('qrImage');
    if (qrImg && latestUrl !== lastQrUrl) {
      lastQrUrl = latestUrl;
      qrImg.src = '/qr?token=' + encodeURIComponent(accessToken) + '&v=' + encodeURIComponent(latestUrl);
    }

    renderWorkflow(data.active_step, isRunning);
    renderSlots(data.slots);
    renderProjects(data.current_project_dir, data.recent_projects, data.chat_names);
    if (isRunning && data.models) {
      setSelectValueSafely('archSelect', data.models.architect);
      setSelectValueSafely('workSelect', data.models.worker);
      setSelectValueSafely('revSelect', data.models.reviewer);
    }
    syncRoleLabels();

    if (currentTab === 'logs') {
      const newLogsText = (data.logs || []).join('\n');
      if (newLogsText !== lastLogsText) {
        if (!isUserTouching) {
          isUpdatingDom = true;
          const prevScrollTop = terminal.scrollTop;
          const prevScrollHeight = terminal.scrollHeight;
          const isAtBottom = (prevScrollHeight - prevScrollTop - terminal.clientHeight) < 30;

          terminal.textContent = newLogsText;

          if (autoScroll && isAtBottom && !manualScrollLock) {
            terminal.scrollTop = terminal.scrollHeight;
          } else {
            terminal.scrollTop = prevScrollTop;
          }
          lastLogsText = newLogsText;
          setTimeout(() => { isUpdatingDom = false; }, 60);
        }
      }
    }
  } catch (error) {
    const badge = document.getElementById('statusBadge');
    const isAuthErr = error && error.status === 401;
    if (isAuthErr) {
      accessToken = '';
      clearStoredToken();
      const authModal = document.getElementById('authModal');
      if (authModal) authModal.classList.remove('hidden');
    }
    if (badge) {
      badge.textContent = isAuthErr ? 'Нужен ключ доступа' : 'Нет соединения';
      badge.className = 'status error';
    }
  } finally {
    pollTimer = window.setTimeout(pollStatus, 1600);
  }
}

async function switchTab(tab) {
  currentTab = tab;
  document.querySelectorAll('.tab').forEach((button) => button.classList.toggle('active', button.dataset.tab === tab));
  document.querySelectorAll('.panel').forEach((panel) => panel.classList.toggle('hidden', panel.id !== 'panel-' + tab));
  const tc = document.getElementById('terminalControls');
  if (tc) tc.style.display = tab === 'logs' ? 'flex' : 'none';
  if (tab === 'logs') return;
  const panel = document.getElementById('panel-' + tab);
  panel.textContent = 'Загрузка...';
  try {
    const response = await apiFetch('/api/' + tab);
    if (tab === 'plan') {
      const plan = await response.json();
      const lines = ['ЦЕЛЬ ПРОЕКТА: ' + (plan.project_goal || 'Не указана'), ''];
      (plan.tasks || []).forEach((task) => {
        const st = (task.status || '').toLowerCase().trim();
        let badge = '○ ОЖИДАЕТ';
        if (st === 'done' || st === 'completed') badge = '✔ ЗАДАЧА ГОТОВА';
        else if (st === 'in_progress' || st === 'running') badge = '⏳ В ПРОЦЕССЕ';
        else if (st === 'failed' || st === 'error') badge = '✖ ОШИБКА';
        lines.push(`[${badge}] Задача #${task.id} · ${task.target_file}`);
        if (task.description) {
          lines.push('  Спецификация: ' + task.description);
        }
        lines.push('');
      });
      panel.textContent = plan.tasks && plan.tasks.length ? lines.join('\n') : 'План пуст. Опишите задачу и запустите проект.';
    } else {
      panel.textContent = await response.text();
    }
  } catch (error) {
    panel.textContent = error.message;
  }
}

async function switchProject() {
  const select = document.getElementById('recentProjectsSelect');
  const custom = document.getElementById('customProjectInput');
  const chosen = (custom && custom.value.trim()) || (select && select.value) || '';
  if (!chosen) {
    showToast('Выберите проект из списка или укажите путь к папке');
    return;
  }
  document.getElementById('btnSwitchProject').disabled = true;
  try {
    const res = await apiFetch('/api/switch_project', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({project_dir: chosen})
    });
    const result = await res.json();
    showToast('Проект переключён: ' + (result.current_project_dir || chosen));
    if (custom) custom.value = '';
    const sel = document.getElementById('recentProjectsSelect');
    if (sel) sel.dataset.recentSig = '';
    await pollStatus();
    if (currentTab !== 'logs') {
      await switchTab(currentTab);
    }
  } catch (error) {
    showToast(error.message);
  } finally {
    document.getElementById('btnSwitchProject').disabled = false;
  }
}

async function startProject() {
  const input = document.getElementById('goalInput');
  const goal = input.value.trim();
  if (!goal) return showToast('Введите задачу проекта');
  const architect = (document.getElementById('archSelect') || {}).value || '__DEFAULT_ARCH_MODEL__';
  const worker = (document.getElementById('workSelect') || {}).value || '__DEFAULT_WORK_MODEL__';
  const reviewer = (document.getElementById('revSelect') || {}).value || '__DEFAULT_REV_MODEL__';
  document.getElementById('btnStart').disabled = true;
  try {
    await apiFetch('/api/start', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({goal, architect, worker, reviewer})
    });
    autoScroll = true;
    updateScrollButtons();
    await switchTab('logs');
    showToast('Конвейер запущен');
  } catch (error) {
    showToast(error.message);
    document.getElementById('btnStart').disabled = false;
  }
}

async function stopProject() {
  document.getElementById('btnStop').disabled = true;
  try {
    await apiFetch('/api/stop', {method: 'POST'});
    showToast('Сигнал остановки отправлен');
  } catch (error) {
    showToast(error.message);
  }
}

async function resetProject() {
  if (!window.confirm('Очистить план и отчёты текущей рабочей области?')) return;
  try {
    await apiFetch('/api/reset', {method: 'POST'});
    document.getElementById('goalInput').value = '';
    await switchTab(currentTab);
    showToast('Отчёты рабочей области очищены');
  } catch (error) {
    showToast(error.message);
  }
}

async function switchSlot(slot) {
  try {
    const response = await apiFetch('/api/switch_slot', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({slot})
    });
    const data = await response.json();
    await pollStatus();
    showToast('Выбран слот #' + (data.slot || slot));
  } catch (error) {
    showToast(error.message);
  }
}

async function rotateSlot() {
  try {
    const response = await apiFetch('/api/rotate_slot', {method: 'POST'});
    const data = await response.json();
    await pollStatus();
    showToast('Выбран слот #' + data.slot);
  } catch (error) {
    showToast(error.message);
  }
}

async function copyUrl() {
  if (!latestUrl) return;
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(latestUrl);
      showToast('Ссылка скопирована в буфер обмена');
      return;
    }
  } catch (_error) {}
  try {
    const tmp = document.createElement('textarea');
    tmp.value = latestUrl;
    tmp.setAttribute('readonly', '');
    tmp.style.position = 'fixed';
    tmp.style.opacity = '0';
    document.body.appendChild(tmp);
    tmp.select();
    const ok = document.execCommand('copy');
    document.body.removeChild(tmp);
    if (ok) {
      showToast('Ссылка скопирована в буфер обмена');
      return;
    }
  } catch (_fallbackErr) {}
  showToast('Не удалось получить доступ к буферу обмена');
}

async function renameCurrentChat() {
  const display = document.getElementById('currentProjectDisplay');
  const currentDir = (display && display.dataset.currentDir) ? display.dataset.currentDir : '';
  const newTitle = prompt('Введите новое название для чата / задачи:');
  if (!newTitle || !newTitle.trim()) return;
  try {
    const res = await apiFetch('/api/rename_chat', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        project_dir: currentDir,
        new_title: newTitle.trim()
      })
    });
    showToast('Название чата изменено: ' + newTitle.trim());
    const sel = document.getElementById('recentProjectsSelect');
    if (sel) sel.dataset.recentSig = '';
    pollStatus();
  } catch (err) {
    showToast('Ошибка смены названия: ' + (err.message || err));
  }
}

async function refreshQuotasRemote() {
  const btn = document.getElementById('refreshQuotasButton');
  if (btn) btn.disabled = true;
  try {
    await apiFetch('/api/refresh_quotas', {method: 'POST'});
    await pollStatus();
    showToast('Лимиты обновлены');
  } catch (error) {
    showToast(error.message);
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function submitAuthToken() {
  const input = document.getElementById('authTokenInput');
  const candidate = input ? input.value.trim() : '';
  if (!candidate) {
    showToast('Введите ключ доступа');
    return;
  }
  try {
    const resp = await fetch('/api/auth', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      credentials: 'same-origin',
      cache: 'no-store',
      body: JSON.stringify({token: candidate})
    });
    if (!resp.ok) {
      showToast('Неверный ключ доступа');
      return;
    }
    accessToken = candidate;
    storeToken(candidate);
    const authModal = document.getElementById('authModal');
    if (authModal) authModal.classList.add('hidden');
    if (input) input.value = '';
    showToast('Подключено');
    await pollStatus();
  } catch (_e) {
    showToast('Нет соединения с сервером');
  }
}

function closeQr() { document.getElementById('qrModal').classList.add('hidden'); }
const btnAuthEl = document.getElementById('btnAuthSubmit');
if (btnAuthEl) btnAuthEl.addEventListener('click', submitAuthToken);
const authInputEl = document.getElementById('authTokenInput');
if (authInputEl) {
  authInputEl.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      submitAuthToken();
    }
  });
}
document.querySelectorAll('.tab').forEach((button) => button.addEventListener('click', () => switchTab(button.dataset.tab)));
document.getElementById('btnStart').addEventListener('click', startProject);
document.getElementById('btnStop').addEventListener('click', stopProject);
document.getElementById('btnReset').addEventListener('click', resetProject);
const btnRefreshQuotasEl = document.getElementById('refreshQuotasButton');
if (btnRefreshQuotasEl) btnRefreshQuotasEl.addEventListener('click', refreshQuotasRemote);
document.getElementById('rotateButton').addEventListener('click', rotateSlot);
['archSelect', 'workSelect', 'revSelect'].forEach((id) => {
  const el = document.getElementById(id);
  if (el) el.addEventListener('change', syncRoleLabels);
});
document.getElementById('btnSwitchProject').addEventListener('click', switchProject);
const btnRenChatEl = document.getElementById('btnRenameChat');
if (btnRenChatEl) btnRenChatEl.addEventListener('click', renameCurrentChat);

// Запуск по Ctrl+Enter в многострочном текстовом поле
document.getElementById('goalInput').addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    startProject();
  }
});

document.getElementById('lanPill').addEventListener('click', copyUrl);
document.getElementById('qrButton').addEventListener('click', () => document.getElementById('qrModal').classList.remove('hidden'));
document.getElementById('closeQr').addEventListener('click', closeQr);
document.getElementById('qrModal').addEventListener('click', (event) => { if (event.target.id === 'qrModal') closeQr(); });
document.addEventListener('keydown', (event) => { if (event.key === 'Escape') closeQr(); });
updateScrollButtons();
window.setInterval(renderTimers, 1000);
pollStatus();
</script>
</body>
</html>
"""
    .replace("__ARCH_OPTIONS_HTML__", _ARCH_OPTIONS_HTML)
    .replace("__WORK_OPTIONS_HTML__", _WORK_OPTIONS_HTML)
    .replace("__REV_OPTIONS_HTML__", _REV_OPTIONS_HTML)
    .replace("__DEFAULT_ARCH_LABEL__", DEFAULT_ARCHITECT_LABEL)
    .replace("__DEFAULT_WORK_LABEL__", DEFAULT_WORKER_LABEL)
    .replace("__DEFAULT_REV_LABEL__", DEFAULT_REVIEWER_LABEL)
    .replace("__DEFAULT_ARCH_MODEL__", DEFAULT_ARCHITECT_MODEL)
    .replace("__DEFAULT_WORK_MODEL__", DEFAULT_WORKER_MODEL)
    .replace("__DEFAULT_REV_MODEL__", DEFAULT_REVIEWER_MODEL)
)