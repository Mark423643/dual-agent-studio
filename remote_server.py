import os
import sys
import re
import json
import time
import socket
import threading
import subprocess
import io
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
if hasattr(sys.stderr, 'reconfigure'):
    try:
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

from account_manager import get_account_status, switch_account

if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))

def get_python_interpreter() -> str:
    venv_py = os.path.join(APP_DIR, ".venv", "Scripts", "python.exe")
    if os.path.exists(venv_py):
        return venv_py
    return sys.executable

HTML_DASHBOARD = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Dual Agent Studio - Remote Control</title>
<style>
  :root {
    --bg-dark: #0d1017;
    --sidebar-bg: #131722;
    --card-bg: #181c28;
    --border: #252b3d;
    --accent: #6366f1;
    --accent-hover: #4f46e5;
    --success: #10b981;
    --danger: #f43f5e;
    --warning: #f59e0b;
    --text: #f8fafc;
    --muted: #94a3b8;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
  body { background: var(--bg-dark); color: var(--text); padding: 16px; min-height: 100vh; }
  .header { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border); padding-bottom: 14px; margin-bottom: 16px; flex-wrap: wrap; gap: 10px; }
  .title { font-size: 20px; font-weight: 700; color: #fff; display: flex; align-items: center; gap: 8px; }
  .header-actions { display: flex; align-items: center; gap: 8px; }
  .status-badge { font-size: 13px; font-weight: 600; padding: 4px 10px; border-radius: 6px; background: rgba(16, 185, 129, 0.15); color: var(--success); border: 1px solid var(--success); }
  .status-badge.busy { background: rgba(56, 189, 248, 0.15); color: var(--accent); border-color: var(--accent); }
  
  .card { background: var(--card-bg); border: 1px solid var(--border); border-radius: 10px; padding: 16px; margin-bottom: 16px; }
  .card-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
  .card-title { font-size: 13px; font-weight: 700; color: var(--muted); text-transform: uppercase; letter-spacing: 0.5px; }

  .lan-pill { background: #121520; border: 1px solid var(--border); padding: 4px 10px; border-radius: 6px; font-size: 12px; font-family: Consolas, monospace; color: var(--accent); cursor: pointer; }
  .lan-pill:hover { border-color: var(--accent); }

  .slots-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; margin-bottom: 14px; }
  .slot-item { background: #121520; border: 1px solid var(--border); border-radius: 8px; padding: 10px; font-size: 12px; }
  .slot-item.active { border-color: var(--success); border-width: 2px; }
  .slot-name { font-weight: 700; color: #fff; margin-bottom: 4px; display: flex; justify-content: space-between; }
  .slot-email { color: var(--muted); margin-bottom: 8px; word-break: break-all; }
  .btn-slot { background: #2563eb; color: #fff; border: none; border-radius: 5px; padding: 6px 10px; font-size: 11px; font-weight: 600; cursor: pointer; width: 100%; transition: background 0.2s; }
  .btn-slot:hover { background: #1d4ed8; }
  .btn-slot:disabled { background: #272c3d; color: var(--muted); cursor: default; }

  .steps-row { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-bottom: 12px; }
  @media (max-width: 600px) { .steps-row { grid-template-columns: 1fr 1fr; } }
  .step-box { background: #121520; border: 1px solid var(--border); border-radius: 8px; padding: 10px; text-align: center; font-size: 11px; }
  .step-box.active { border-color: var(--accent); color: var(--accent); font-weight: 700; }
  .step-box.done { border-color: var(--success); color: var(--success); }

  .controls-row { display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 6px; }
  .input-goal { flex: 1; min-width: 240px; background: #121520; border: 1px solid var(--border); border-radius: 8px; padding: 12px 14px; color: #fff; font-size: 14px; }
  .input-goal:focus { outline: none; border-color: var(--accent); }
  .btn { border: none; border-radius: 8px; padding: 12px 18px; font-size: 14px; font-weight: 700; cursor: pointer; }
  .btn-start { background: var(--success); color: #fff; }
  .btn-start:hover { background: #059669; }
  .btn-start:disabled { background: #272c3d; color: var(--muted); cursor: not-allowed; }
  .btn-stop { background: var(--danger); color: #fff; }
  .btn-stop:hover { background: #dc2626; }
  .btn-stop:disabled { background: #272c3d; color: var(--muted); cursor: not-allowed; }
  .btn-reset { background: #2b3145; color: #cbd5e1; }
  .btn-reset:hover { background: #373e54; }

  .tabs-nav { display: flex; gap: 8px; margin-bottom: 10px; border-bottom: 1px solid var(--border); padding-bottom: 6px; }
  .tab-btn { background: transparent; border: none; color: var(--muted); font-size: 13px; font-weight: 600; padding: 6px 12px; cursor: pointer; border-radius: 6px; }
  .tab-btn.active { color: #fff; background: #272c3d; }

  .terminal { background: #080a0f; border: 1px solid var(--border); border-radius: 8px; padding: 12px; font-family: Consolas, monospace; font-size: 12px; height: 320px; overflow-y: auto; white-space: pre-wrap; line-height: 1.5; color: #cbd5e1; }
  .plan-box { background: #080a0f; border: 1px solid var(--border); border-radius: 8px; padding: 12px; font-family: Consolas, monospace; font-size: 12px; height: 320px; overflow-y: auto; white-space: pre-wrap; line-height: 1.5; color: #cbd5e1; }
  .qa-box { background: #080a0f; border: 1px solid var(--border); border-radius: 8px; padding: 12px; font-family: Consolas, monospace; font-size: 12px; height: 320px; overflow-y: auto; white-space: pre-wrap; line-height: 1.5; color: #cbd5e1; }
  .review-box { background: #080a0f; border: 1px solid var(--border); border-radius: 8px; padding: 12px; font-family: Consolas, monospace; font-size: 12px; height: 320px; overflow-y: auto; white-space: pre-wrap; line-height: 1.5; color: #cbd5e1; }

  /* Modal QR */
  .modal-overlay { display: none; position: fixed; top: 0; left: 0; right: 0; bottom: 0; background: rgba(0,0,0,0.75); z-index: 1000; align-items: center; justify-content: center; }
  .modal-overlay.open { display: flex; }
  .modal-card { background: var(--card-bg); border: 1px solid var(--border); border-radius: 12px; padding: 24px; text-align: center; max-width: 320px; width: 90%; }
  .modal-card img { width: 200px; height: 200px; border-radius: 8px; margin-bottom: 12px; background: #fff; padding: 8px; }
  .modal-card .btn-close { background: #2b3145; color: #fff; border: none; padding: 8px 16px; border-radius: 6px; cursor: pointer; font-weight: 600; width: 100%; }
</style>
</head>
<body>
  <div class="header">
    <div class="title">⚡ Dual Agent Studio Remote</div>
    <div class="header-actions">
      <span class="lan-pill" id="lanPill" onclick="copyLanUrl()" title="Нажмите, чтобы скопировать адрес">http://...</span>
      <button class="btn btn-reset" onclick="openQrModal()" style="padding: 6px 10px; font-size: 12px;">📱 QR-код</button>
      <div id="statusBadge" class="status-badge">● Готов к запуску</div>
    </div>
  </div>

  <div class="card">
    <div class="card-header">
      <div class="card-title">Слоты авторизации Gemini 3.8 Flash High</div>
      <button class="btn btn-reset" onclick="rotateSlot()" style="padding: 4px 8px; font-size: 11px;">↻ Ротация</button>
    </div>
    <div class="slots-grid" id="slotsGrid"></div>
  </div>

  <div class="card">
    <div class="card-title">Этапы конвейера</div>
    <div class="steps-row">
      <div id="step0" class="step-box">1. Планирование<br><small>Sonnet 5.5</small></div>
      <div id="step1" class="step-box">2. Генерация<br><small>Gemini 3.8 High</small></div>
      <div id="step2" class="step-box">3. Тестирование (QA)<br><small>Gemini 3.8 High</small></div>
      <div id="step3" class="step-box">4. Аудит<br><small>Opus 5.5</small></div>
    </div>
    <div class="controls-row">
      <input type="text" id="goalInput" class="input-goal" placeholder="Введите задачу проекта для запуска...">
      <button id="btnStart" class="btn btn-start" onclick="startProject()">▶ Запустить</button>
      <button id="btnStop" class="btn btn-stop" onclick="stopProject()" disabled>⏹ Прервать</button>
      <button id="btnNew" class="btn btn-reset" onclick="resetProject()">✨ Очистить</button>
    </div>
  </div>

  <div class="card">
    <div class="tabs-nav">
      <button id="tabBtnLogs" class="tab-btn active" onclick="switchTab('logs')">💻 Терминал & Логи</button>
      <button id="tabBtnPlan" class="tab-btn" onclick="switchTab('plan')">📋 План проекта (plan.json)</button>
      <button id="tabBtnQa" class="tab-btn" onclick="switchTab('qa')">🧪 Отчёт QA (Gemini 3.8)</button>
      <button id="tabBtnReview" class="tab-btn" onclick="switchTab('review')">⚖ Отчёт Ревьюера</button>
    </div>

    <div id="tabLogs" class="terminal">Подключение к студии...</div>
    <div id="tabPlan" class="plan-box" style="display: none;">Загрузка плана...</div>
    <div id="tabQa" class="qa-box" style="display: none;">Загрузка отчёта QA...</div>
    <div id="tabReview" class="review-box" style="display: none;">Загрузка отчета...</div>
  </div>

  <div class="modal-overlay" id="qrModal" onclick="closeQrModal(event)">
    <div class="modal-card">
      <h3 style="margin-bottom: 8px; color: #fff;">Вход со смартфона</h3>
      <p style="font-size: 12px; color: var(--muted); margin-bottom: 12px;">Наведите камеру телефона на QR-код (должен быть подключен к той же Wi-Fi сети):</p>
      <img src="/qr" alt="QR Code" id="qrImg">
      <div style="font-size: 12px; font-family: monospace; color: var(--accent); margin-bottom: 12px;" id="qrUrlText"></div>
      <button class="btn-close" onclick="closeQrModal()">Закрыть</button>
    </div>
  </div>

<script>
  let isRunning = false;
  let currentTab = 'logs';

  function switchTab(tab) {
    currentTab = tab;
    document.getElementById('tabBtnLogs').className = 'tab-btn' + (tab === 'logs' ? ' active' : '');
    document.getElementById('tabBtnPlan').className = 'tab-btn' + (tab === 'plan' ? ' active' : '');
    document.getElementById('tabBtnQa').className = 'tab-btn' + (tab === 'qa' ? ' active' : '');
    document.getElementById('tabBtnReview').className = 'tab-btn' + (tab === 'review' ? ' active' : '');

    document.getElementById('tabLogs').style.display = tab === 'logs' ? 'block' : 'none';
    document.getElementById('tabPlan').style.display = tab === 'plan' ? 'block' : 'none';
    document.getElementById('tabQa').style.display = tab === 'qa' ? 'block' : 'none';
    document.getElementById('tabReview').style.display = tab === 'review' ? 'block' : 'none';

    if (tab === 'plan') loadPlan();
    if (tab === 'qa') loadQa();
    if (tab === 'review') loadReview();
  }

  async function loadPlan() {
    try {
      const res = await fetch('/api/plan');
      const data = await res.json();
      const el = document.getElementById('tabPlan');
      if (!data.tasks || data.tasks.length === 0) {
        el.textContent = 'План пуст. Введите цель нового проекта вверху и нажмите «Запустить».';
        return;
      }
      let out = '┌─────────────────────────────────────────────────────────────\\n';
      out += '│ АРХИТЕКТУРНЫЙ ПЛАН (Claude Sonnet 5.5 + Gemini 3.8 Flash High)\\n';
      out += '│ Цель: ' + (data.project_goal || 'Не указана') + '\\n';
      out += '└─────────────────────────────────────────────────────────────\\n\\n';
      data.tasks.forEach(t => {
        out += '┌─ Задача #' + t.id + ' [' + (t.status || 'В РАБОТЕ') + ']\\n';
        out += '│ Целевой файл : ' + t.target_file + '\\n';
        out += '│ Спецификация : ' + t.description + '\\n';
        out += '└─────────────────────────────────────────────────────────────\\n\\n';
      });
      el.textContent = out;
    } catch(e) {
      document.getElementById('tabPlan').textContent = 'Ошибка загрузки плана: ' + e;
    }
  }

  async function loadQa() {
    try {
      const res = await fetch('/api/qa');
      const text = await res.text();
      document.getElementById('tabQa').textContent = text;
    } catch(e) {
      document.getElementById('tabQa').textContent = 'Ошибка загрузки отчета QA: ' + e;
    }
  }

  async function loadReview() {
    try {
      const res = await fetch('/api/review');
      const text = await res.text();
      document.getElementById('tabReview').textContent = text;
    } catch(e) {
      document.getElementById('tabReview').textContent = 'Ошибка загрузки отчета: ' + e;
    }
  }

  async function pollStatus() {
    try {
      const res = await fetch('/api/status');
      const data = await res.json();
      
      isRunning = data.is_running;
      const badge = document.getElementById('statusBadge');
      badge.textContent = data.status_text;
      if (isRunning) {
        badge.className = 'status-badge busy';
      } else {
        badge.className = 'status-badge';
      }

      const lanPill = document.getElementById('lanPill');
      lanPill.textContent = data.lan_url || ('http://' + window.location.host);
      document.getElementById('qrUrlText').textContent = data.lan_url || ('http://' + window.location.host);

      document.getElementById('btnStart').disabled = isRunning;
      document.getElementById('btnStop').disabled = !isRunning;

      // Этапы
      for (let i = 0; i < 4; i++) {
        const el = document.getElementById('step' + i);
        el.className = 'step-box';
        if (i < data.active_step) el.classList.add('done');
        else if (i === data.active_step && isRunning) el.classList.add('active');
      }

      // Слоты
      const slotsContainer = document.getElementById('slotsGrid');
      slotsContainer.innerHTML = '';
      data.slots.forEach(s => {
        const div = document.createElement('div');
        div.className = 'slot-item' + (s.is_active ? ' active' : '');
        div.innerHTML = `
          <div class="slot-name">
            <span>Слот #${s.slot}</span>
            <span style="color: ${s.is_active ? 'var(--success)' : (s.is_saved ? 'var(--accent)' : 'var(--muted)')}">
              [${s.is_active ? 'АКТИВЕН' : (s.is_saved ? 'ГОТОВ' : 'СВОБОДЕН')}]
            </span>
          </div>
          <div class="slot-email">${s.name}</div>
          <button class="btn-slot" ${s.is_active || !s.is_saved ? 'disabled' : ''} onclick="switchSlot(${s.slot})">
            ${s.is_active ? '✔ Активный профиль' : (s.is_saved ? 'Выбрать этот аккаунт' : 'Свободен')}
          </button>
        `;
        slotsContainer.appendChild(div);
      });

      // Логи
      if (currentTab === 'logs') {
        const term = document.getElementById('tabLogs');
        term.textContent = data.logs.join('\\n');
        term.scrollTop = term.scrollHeight;
      }

    } catch(e) {
      console.error(e);
    }
  }

  async function startProject() {
    const goal = document.getElementById('goalInput').value.trim();
    if (!goal) return alert('Введите задачу проекта');
    await fetch('/api/start', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({goal: goal})
    });
    pollStatus();
  }

  async function stopProject() {
    await fetch('/api/stop', {method: 'POST'});
    pollStatus();
  }

  async function resetProject() {
    if (confirm('Очистить цель, текущий план и создать чистую область проекта?')) {
      await fetch('/api/reset', {method: 'POST'});
      document.getElementById('goalInput').value = '';
      pollStatus();
      if (currentTab === 'plan') loadPlan();
      if (currentTab === 'review') loadReview();
    }
  }

  async function switchSlot(slot) {
    await fetch('/api/switch_slot', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({slot: slot})
    });
    pollStatus();
  }

  async function rotateSlot() {
    await fetch('/api/rotate_slot', {method: 'POST'});
    pollStatus();
  }

  function copyLanUrl() {
    const text = document.getElementById('lanPill').textContent;
    navigator.clipboard.writeText(text).then(() => {
      alert('Ссылка скопирована: ' + text);
    });
  }

  function openQrModal() {
    document.getElementById('qrModal').classList.add('open');
  }

  function closeQrModal(e) {
    if (!e || e.target.id === 'qrModal' || e.target.className === 'btn-close') {
      document.getElementById('qrModal').classList.remove('open');
    }
  }

  setInterval(pollStatus, 1500);
  pollStatus();
</script>
</body>
</html>
"""

_CACHED_LAN_IP = None
_LAST_LAN_IP_TIME = 0.0

def get_best_lan_ip(force_refresh: bool = False) -> str:
    global _CACHED_LAN_IP, _LAST_LAN_IP_TIME
    now = time.time()
    if not force_refresh and _CACHED_LAN_IP and (now - _LAST_LAN_IP_TIME < 60.0):
        return _CACHED_LAN_IP

    # 1. Точный парсинг ipconfig на Windows (находит реальный физический адаптер с шлюзом роутера)
    if sys.platform == "win32":
        try:
            creation_flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            res = subprocess.run(
                ["ipconfig"],
                capture_output=True,
                text=True,
                encoding="cp866",
                errors="ignore",
                creationflags=creation_flags
            )
            blocks = res.stdout.split("\n\n")
            candidates = []
            for b in blocks:
                lines = b.splitlines()
                header = lines[0].lower() if lines else ""
                # Отсекаем виртуальные адаптеры Hyper-V, WSL, VPN TUN и Bluetooth
                if any(v in header for v in ["vethernet", "virtual", "meta", "bluetooth", "loopback", "wsl", "pseudo"]):
                    continue
                ip_m = re.search(r"IPv4[^\r\n:]*:\s*([\d\.]+)", b)
                gw_m = re.search(r"(?:шлюз|gateway)[^\r\n:]*:\s*([\d\.]+)", b, re.IGNORECASE)
                if ip_m:
                    ip = ip_m.group(1).strip()
                    has_gw = bool(gw_m and gw_m.group(1).strip())
                    if ip and not ip.startswith("127.") and not ip.startswith("169.254.") and not ip.startswith("198.18.") and not ip.startswith("192.168.80."):
                        candidates.append((has_gw, ip))
            candidates.sort(key=lambda x: x[0], reverse=True)
            if candidates:
                _CACHED_LAN_IP = candidates[0][1]
                _LAST_LAN_IP_TIME = now
                return _CACHED_LAN_IP
        except Exception:
            pass

    # 2. Общий fallback через socket
    try:
        host_name = socket.gethostname()
        for ip in socket.gethostbyname_ex(host_name)[2]:
            if not ip.startswith("127.") and not ip.startswith("169.254.") and not ip.startswith("198.18.") and not ip.startswith("192.168.80."):
                _CACHED_LAN_IP = ip
        _LAST_LAN_IP_TIME = now
        return ip
    except Exception:
        pass
    _CACHED_LAN_IP = "127.0.0.1"
    _LAST_LAN_IP_TIME = now
    return "127.0.0.1"

class RemoteState:
    def __init__(self):
        self.lock = threading.Lock()
        self.is_running = False
        self.status_text = "● Готов к запуску"
        self.active_step = -1
        self.lan_url = ""
        self.logs = [
            "─────────────────────────────────────────────────────────────",
            "⚡ Dual Agent Studio Remote Server",
            "   • Архитектор  : Claude Sonnet 5.5",
            "   • Воркер      : Gemini 3.8 Flash High",
            "   • Тестировщик : Gemini 3.8 Flash High (QA & Unittest)",
            "   • Ревьюер     : Claude Opus 5.5",
            "ℹ Введите цель проекта в поле выше и нажмите «Запустить».",
            "─────────────────────────────────────────────────────────────"
        ]
        self.current_process = None

    def add_log(self, line: str):
        with self.lock:
            cleaned = line.strip()
            if not cleaned or any(k in cleaned for k in ["[PHASE:", "[TASK_START:", "[TASK_DONE:"]):
                return
            if cleaned.startswith("[+]"): cleaned = "✔ " + cleaned[3:].strip()
            elif cleaned.startswith("[-]"): cleaned = "✖ " + cleaned[3:].strip()
            elif cleaned.startswith("[*]"): cleaned = "ℹ " + cleaned[3:].strip()
            elif cleaned.startswith("[!]"): cleaned = "⚠ " + cleaned[3:].strip()
            self.logs.append(cleaned)
            if len(self.logs) > 300:
                self.logs.pop(0)

    def reset(self):
        with self.lock:
            self.active_step = -1
            self.is_running = False
            self.status_text = "● Готов к запуску"
            self.logs = [
                "─────────────────────────────────────────────────────────────",
                "⚡ Новая рабочая область создана",
                "ℹ Введите цель проекта в поле выше и нажмите «Запустить».",
                "─────────────────────────────────────────────────────────────"
            ]

state = RemoteState()

class RemoteHandler(BaseHTTPRequestHandler):
    def handle(self):
        try:
            super().handle()
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            pass

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/" or url.path == "/index.html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(HTML_DASHBOARD.encode("utf-8"))

        elif url.path == "/api/status":
            slots = get_account_status()
            with state.lock:
                data = {
                    "is_running": state.is_running,
                    "status_text": state.status_text,
                    "active_step": state.active_step,
                    "lan_url": state.lan_url,
                    "slots": slots,
                    "logs": list(state.logs)
                }
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))

        elif url.path == "/api/plan":
            plan_data = {"project_goal": "", "tasks": []}
            if os.path.exists("plan.json"):
                try:
                    with open("plan.json", "r", encoding="utf-8") as f:
                        plan_data = json.load(f)
                except Exception:
                    pass
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(json.dumps(plan_data, ensure_ascii=False).encode("utf-8"))

        elif url.path == "/api/qa":
            report_text = "Отчёт QA ещё не сформирован."
            if os.path.exists("qa_report.txt"):
                try:
                    with open("qa_report.txt", "r", encoding="utf-8") as f:
                        report_text = f.read()
                except Exception:
                    pass
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(report_text.encode("utf-8"))

        elif url.path == "/api/review":
            report_text = "Отчёт ревьюера ещё не сформирован."
            if os.path.exists("review_report.txt"):
                try:
                    with open("review_report.txt", "r", encoding="utf-8") as f:
                        report_text = f.read()
                except Exception:
                    pass
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(report_text.encode("utf-8"))

        elif url.path == "/qr":
            try:
                import qrcode
                target_url = state.lan_url or f"http://{get_best_lan_ip()}:8080"
                qr = qrcode.QRCode(box_size=8, border=2)
                qr.add_data(target_url)
                qr.make(fit=True)
                img = qr.make_image(fill_color="black", back_color="white")
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                png_bytes = buf.getvalue()

                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(png_bytes)))
                self.end_headers()
                self.wfile.write(png_bytes)
            except Exception as e:
                self.send_response(500)
                self.end_headers()
                self.wfile.write(str(e).encode("utf-8"))

        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        url = urlparse(self.path)
        content_len = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_len).decode("utf-8") if content_len > 0 else "{}"
        try:
            req_data = json.loads(body)
        except Exception:
            req_data = {}

        if url.path == "/api/start":
            goal = req_data.get("goal", "").strip()
            if not goal:
                self.send_response(400)
                self.end_headers()
                return

            with state.lock:
                if state.is_running:
                    self.send_response(409)
                    self.end_headers()
                    return
                state.is_running = True
                state.status_text = "● Конвейер выполняется..."
                state.active_step = 0

            threading.Thread(target=self._run_pipeline_thread, args=(goal,), daemon=True).start()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status": "started"}')

        elif url.path == "/api/stop":
            with state.lock:
                if state.current_process and state.current_process.poll() is None:
                    try:
                        if sys.platform == "win32":
                            subprocess.run(["taskkill", "/PID", str(state.current_process.pid), "/T", "/F"], capture_output=True)
                        else:
                            state.current_process.kill()
                    except Exception:
                        pass
                state.is_running = False
                state.status_text = "● Остановлено пользователем"
            self.send_response(200)
            self.end_headers()

        elif url.path == "/api/reset":
            with open("plan.json", "w", encoding="utf-8") as f:
                json.dump({"project_goal": "", "tasks": []}, f, indent=2)
            with open("qa_report.txt", "w", encoding="utf-8") as f:
                f.write("Тестировщик : Ожидание запуска\nВердикт     : ОЖИДАНИЕ ЗАПУСКА\n────────────────────────────────────────────────────────────\nОтчёт QA ещё не сформирован. После генерации кода тестировщик Gemini 3.8 Flash High запустит unittest и проведёт анализ покрытия.\n")
            with open("review_report.txt", "w", encoding="utf-8") as f:
                f.write("Ревьюер : Ожидание запуска\nВердикт : ОЖИДАНИЕ ЗАПУСКА\n────────────────────────────────────────────────────────────\nОтчёт ревьюера ещё не сформирован.\n")
            state.reset()
            self.send_response(200)
            self.end_headers()

        elif url.path == "/api/switch_slot":
            slot = int(req_data.get("slot", 1))
            switch_account(slot)
            state.add_log(f"✔ Активный слот переключен на #{slot}")
            self.send_response(200)
            self.end_headers()

        elif url.path == "/api/rotate_slot":
            from account_manager import rotate_to_next_account
            new_slot = rotate_to_next_account()
            state.add_log(f"↻ Выполнена ротация слотов: активен Слот #{new_slot}")
            self.send_response(200)
            self.end_headers()

        else:
            self.send_response(404)
            self.end_headers()

    def _run_pipeline_thread(self, goal: str):
        state.add_log(f"🚀 Запуск удаленного конвейера: '{goal}'")
        cmd = [get_python_interpreter(), os.path.join(APP_DIR, "orchestrator.py"), goal, "--architect", "auto", "--qa", "gemini", "--reviewer", "auto"]
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", cwd=APP_DIR)
            with state.lock:
                state.current_process = proc

            for line in proc.stdout:
                clean = line.rstrip()
                if "[PHASE:PLANNING]" in clean:
                    with state.lock: state.active_step = 0
                elif "[PHASE:GENERATION]" in clean:
                    with state.lock: state.active_step = 1
                elif "[PHASE:QA]" in clean:
                    with state.lock: state.active_step = 2
                elif "[PHASE:REVIEW]" in clean:
                    with state.lock: state.active_step = 3
                elif "[PHASE:COMPLETE:APPROVED]" in clean:
                    with state.lock:
                        state.active_step = 4
                        state.status_text = "● Проект успешно принят!"
                elif "[PHASE:COMPLETE:REJECTED]" in clean:
                    with state.lock:
                        state.active_step = 3
                        state.status_text = "● Отклонено ревьюером"

                state.add_log(clean)

            proc.wait()
            success = (proc.returncode == 0)
            with state.lock:
                state.is_running = False
                state.status_text = "● Готов к запуску" if success else "● Ошибка конвейера"
        except Exception as e:
            state.add_log(f"✖ Ошибка выполнения конвейера: {e}")
            with state.lock:
                state.is_running = False
                state.status_text = "● Ошибка"
        finally:
            with state.lock:
                state.current_process = None

    def log_message(self, format, *args):
        # Подавляем спам запросов polling в стандартный вывод консоли
        return

_server_instance = None
_server_thread = None

def start_remote_server(port: int = 8080) -> str:
    global _server_instance, _server_thread
    best_ip = get_best_lan_ip()
    target_url = f"http://{best_ip}:{port}"

    if _server_instance is not None:
        state.lan_url = target_url
        return target_url

    try:
        _server_instance = ThreadingHTTPServer(("0.0.0.0", port), RemoteHandler)
        _server_thread = threading.Thread(target=_server_instance.serve_forever, daemon=True)
        _server_thread.start()
        state.lan_url = target_url
        print(f"✔ Удаленный доступ запущен: {target_url} (локально: http://localhost:{port})")
        return target_url
    except Exception as e:
        print(f"✖ Не удалось запустить сервер удаленного доступа: {e}")
        return ""

def stop_remote_server():
    global _server_instance, _server_thread
    if _server_instance:
        try:
            _server_instance.shutdown()
        except Exception:
            pass
        _server_instance = None
        _server_thread = None
        print("✔ Удаленный доступ остановлен")

def open_firewall_rule_elevated() -> bool:
    """Запускает команду открытия порта 8080 в Брандмауэре Windows через запрос прав администратора (UAC)."""
    try:
        if sys.platform == "win32":
            netsh_cmd = "netsh advfirewall firewall add rule name=DualAgentStudio8080 dir=in action=allow protocol=TCP localport=8080 profile=any"
            ps_script = f"Start-Process cmd -Verb runAs -ArgumentList '/c {netsh_cmd}'"
            subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW
            )
            return True
    except Exception as e:
        print(f"✖ Ошибка открытия порта: {e}")
    return False

_tunnel_process = None
_tunnel_url = ""

def _drain_tunnel_stdout(proc):
    """Фоновый поток для непрерывного чтения вывода туннеля во избежание переполнения буфера pipe."""
    try:
        for _ in proc.stdout:
            pass
    except Exception:
        pass

def start_tunnel(port: int = 8080) -> str:
    """
    Запускает сверхнадёжный защищённый HTTPS-туннель для мгновенного входа со смартфона.
    Приоритет 1: OpenSSH туннель localhost.run (стандартный ssh.exe Windows 10/11) -> мгновенный HTTPS-адрес,
                не зависит от блокировок QUIC/РКН и полностью исключает Cloudflare Error 1033.
    Приоритет 2: Cloudflare Tunnel (cloudflared.exe с протоколом http2) как резерв.
    Приоритет 3: localtunnel как дополнительный fallback.
    Запускается с флагом CREATE_NO_WINDOW (окна консоли не открываются).
    """
    global _tunnel_process, _tunnel_url
    if _tunnel_url:
        return _tunnel_url

    creation_flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

    # 1. Приоритет 1: localhost.run через стандартный OpenSSH Windows
    try:
        known_hosts = "NUL" if sys.platform == "win32" else "/dev/null"
        cmd = [
            "ssh",
            "-o", "StrictHostKeyChecking=no",
            "-o", f"UserKnownHostsFile={known_hosts}",
            "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=3",
            "-R", f"80:127.0.0.1:{port}",
            "nokey@localhost.run"
        ]
        _tunnel_process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="ignore",
            creationflags=creation_flags
        )

        start_time = time.time()
        while time.time() - start_time < 10:
            line = _tunnel_process.stdout.readline()
            if not line:
                break
            m = re.search(r"https://[a-zA-Z0-9-]+\.lhr\.life", line)
            if m:
                _tunnel_url = m.group(0)
                state.lan_url = _tunnel_url
                print(f"✔ Защищенный HTTPS-туннель активен: {_tunnel_url}")
                threading.Thread(target=_drain_tunnel_stdout, args=(_tunnel_process,), daemon=True).start()
                return _tunnel_url
    except Exception as e:
        print(f"⚠ Ошибка запуска OpenSSH-туннеля: {e}")

    # 2. Приоритет 2: Cloudflare Tunnel (http2)
    cf_exe = os.path.join(APP_DIR, "cloudflared.exe")
    if not os.path.exists(cf_exe) and hasattr(sys, "_MEIPASS"):
        meipass_cf = os.path.join(getattr(sys, "_MEIPASS"), "cloudflared.exe")
        if os.path.exists(meipass_cf):
            cf_exe = meipass_cf

    if os.path.exists(cf_exe):
        try:
            cmd = [cf_exe, "tunnel", "--protocol", "http2", "--url", f"http://127.0.0.1:{port}"]
            _tunnel_process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="ignore",
                creationflags=creation_flags
            )
            start_time = time.time()
            while time.time() - start_time < 12:
                line = _tunnel_process.stdout.readline()
                if not line:
                    break
                m = re.search(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com", line)
                if m:
                    _tunnel_url = m.group(0)
                    state.lan_url = _tunnel_url
                    print(f"✔ Защищенный Cloudflare HTTPS-туннель активен: {_tunnel_url}")
                    threading.Thread(target=_drain_tunnel_stdout, args=(_tunnel_process,), daemon=True).start()
                    return _tunnel_url
        except Exception as e:
            print(f"⚠ Ошибка запуска Cloudflare: {e}")

    # 3. Приоритет 3: localtunnel fallback
    try:
        cmd = ["npx.cmd" if sys.platform == "win32" else "npx", "-y", "localtunnel", "--port", str(port)]
        _tunnel_process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="ignore",
            creationflags=creation_flags
        )
        start_time = time.time()
        while time.time() - start_time < 12:
            line = _tunnel_process.stdout.readline()
            if not line:
                break
            if "your url is:" in line:
                _tunnel_url = line.split("your url is:")[1].strip()
                state.lan_url = _tunnel_url
                print(f"✔ Защищенный localtunnel активен: {_tunnel_url}")
                threading.Thread(target=_drain_tunnel_stdout, args=(_tunnel_process,), daemon=True).start()
                return _tunnel_url
    except Exception as e:
        print(f"✖ Ошибка запуска интернет-туннеля: {e}")

    return ""

def stop_tunnel():
    global _tunnel_process, _tunnel_url
    if _tunnel_process:
        try:
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill", "/PID", str(_tunnel_process.pid), "/T", "/F"],
                    capture_output=True,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
            else:
                _tunnel_process.kill()
        except Exception:
            pass
        _tunnel_process = None
        _tunnel_url = ""

# Алиасы для обратной совместимости
start_localtunnel = start_tunnel
stop_localtunnel = stop_tunnel

if __name__ == "__main__":
    url = start_remote_server(8080)
    print(f"Remote Dashboard активен по адресу: {url}")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        stop_remote_server()
