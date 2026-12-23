import hmac
import io
import json
import os
import queue
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlencode, urlparse, parse_qs

from account_manager import (
    cycle_next_account,
    fetch_live_antigravity_quota,
    get_account_status,
    get_current_email,
    rotate_to_next_account,
    start_live_quota_polling,
    switch_account,
    switch_to_pro_slot,
)
from model_registry import (
    ALLOWED_ARCHITECT_MODELS as _ALLOWED_ARCHITECT_MODELS,
    ALLOWED_WORKER_MODELS as _ALLOWED_WORKER_MODELS,
    DEFAULT_ARCHITECT_MODEL,
    DEFAULT_REVIEWER_MODEL,
    DEFAULT_WORKER_MODEL,
)
from remote_ui import HTML_DASHBOARD

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

APP_DIR = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
_MAX_REQUEST_BYTES = 512 * 1024
_MAX_GOAL_CHARS = 100_000
_AUTH_COOKIE_NAME = "studio_token"


def _load_or_create_access_token() -> str:
    """Загружает постоянный токен удалённого доступа либо создаёт новый и сохраняет его в ~/.gemini."""
    gemini_dir = os.path.expanduser("~/.gemini")
    token_path = os.path.join(gemini_dir, "remote_access_token")
    if os.path.isfile(token_path):
        try:
            with open(token_path, "r", encoding="utf-8") as f:
                saved = f.read().strip()
            if len(saved) >= 16:
                return saved
        except Exception:
            pass
    info_path = os.path.join(gemini_dir, "remote_access_info.json")
    if os.path.isfile(info_path):
        try:
            with open(info_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            saved = str(data.get("token") or "").strip()
            if len(saved) >= 16:
                os.makedirs(gemini_dir, exist_ok=True)
                with open(token_path, "w", encoding="utf-8") as tf:
                    tf.write(saved)
                return saved
        except Exception:
            pass
    fresh = secrets.token_urlsafe(32)
    try:
        os.makedirs(gemini_dir, exist_ok=True)
        with open(token_path, "w", encoding="utf-8") as tf:
            tf.write(fresh)
    except Exception:
        pass
    return fresh


_ACCESS_TOKEN = _load_or_create_access_token()


def get_python_interpreter() -> str:
    venv_python = os.path.join(APP_DIR, ".venv", "Scripts", "python.exe")
    if os.path.exists(venv_python):
        return venv_python
    if getattr(sys, "frozen", False):
        return sys.executable
    return sys.executable


def _get_active_project_dir() -> str:
    """Возвращает активную папку проекта из конфигурации студии либо APP_DIR."""
    cfg_path = os.path.join(os.path.expanduser("~/.gemini"), "dual_agent_projects.json")
    if os.path.isfile(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            saved_dir = data.get("current_project_dir", "")
            if isinstance(saved_dir, str) and saved_dir and os.path.isdir(saved_dir):
                return os.path.abspath(saved_dir)
        except Exception:
            pass
    return APP_DIR


def _get_recent_projects() -> list[str]:
    """Возвращает список недавних проектов из конфигурации dual_agent_projects.json."""
    cfg_path = os.path.join(os.path.expanduser("~/.gemini"), "dual_agent_projects.json")
    if os.path.isfile(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            recents = data.get("recent_projects", [])
            if isinstance(recents, list):
                return [os.path.abspath(p) for p in recents if isinstance(p, str) and os.path.isdir(p)]
        except Exception:
            pass
    active = _get_active_project_dir()
    return [active] if active and os.path.isdir(active) else []


def _get_chat_names() -> dict[str, str]:
    """Возвращает словарь названий чатов из конфигурации dual_agent_projects.json."""
    cfg_path = os.path.join(os.path.expanduser("~/.gemini"), "dual_agent_projects.json")
    if os.path.isfile(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            names = data.get("chat_names", {})
            if isinstance(names, dict):
                return {os.path.abspath(k): str(v) for k, v in names.items() if isinstance(k, str)}
        except Exception:
            pass
    return {}


def _get_dashboard_html() -> str:
    """Динамически считывает актуальный HTML дашборда из remote_ui.py если файл доступен на диске."""
    try:
        ui_path = os.path.join(APP_DIR, "remote_ui.py")
        if os.path.isfile(ui_path):
            with open(ui_path, "r", encoding="utf-8") as f:
                content = f.read()
            m = re.search(r'HTML_DASHBOARD\s*=\s*r?"""(.*?)"""', content, re.DOTALL)
            if m:
                return m.group(1)
    except Exception:
        pass
    from remote_ui import HTML_DASHBOARD
    return HTML_DASHBOARD


def _project_path(filename: str) -> str:
    return os.path.join(_get_active_project_dir(), filename)


def _access_url(host: str, port: int) -> str:
    return f"http://{host}:{port}/?{urlencode({'token': _ACCESS_TOKEN})}"


def get_remote_access_url(port: int = 8080) -> str:
    """Возвращает URL с текущим ключом, не запуская сетевые службы."""
    return state.lan_url or _access_url(get_best_lan_ip(), port)


_CACHED_LAN_IP = ""
_LAST_LAN_IP_TIME = 0.0


def get_best_lan_ip(force_refresh: bool = False) -> str:
    global _CACHED_LAN_IP, _LAST_LAN_IP_TIME
    now = time.monotonic()
    if not force_refresh and _CACHED_LAN_IP and now - _LAST_LAN_IP_TIME < 60:
        return _CACHED_LAN_IP

    # Быстрый и неблокирующий поиск активного LAN IP через сокет (0.0001 сек)
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.05)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith(("127.", "169.254.", "198.18.", "172.31.")):
            _CACHED_LAN_IP = ip
            _LAST_LAN_IP_TIME = now
            return _CACHED_LAN_IP
    except Exception:
        pass

    if sys.platform == "win32":
        try:
            result = subprocess.run(
                ["ipconfig"],
                capture_output=True,
                text=True,
                encoding="cp866",
                errors="replace",
                stdin=subprocess.DEVNULL,
                timeout=4,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            candidates: list[tuple[bool, str]] = []
            for block in result.stdout.split("\n\n"):
                lines = block.splitlines()
                header = lines[0].lower() if lines else ""
                if any(value in header for value in ["vethernet", "virtual", "bluetooth", "loopback", "wsl", "pseudo"]):
                    continue
                ip_match = re.search(r"IPv4[^\r\n:]*:\s*([\d.]+)", block)
                gateway_match = re.search(r"(?:шлюз|gateway)[^\r\n:]*:\s*([\d.]+)", block, re.IGNORECASE)
                if not ip_match:
                    continue
                ip = ip_match.group(1).strip()
                if not ip.startswith(("127.", "169.254.", "198.18.", "192.168.80.")):
                    candidates.append((bool(gateway_match), ip))
            candidates.sort(key=lambda item: item[0], reverse=True)
            if candidates:
                _CACHED_LAN_IP = candidates[0][1]
                _LAST_LAN_IP_TIME = now
                return _CACHED_LAN_IP
        except (OSError, subprocess.SubprocessError):
            pass

    try:
        addresses = socket.gethostbyname_ex(socket.gethostname())[2]
        for ip in addresses:
            if not ip.startswith(("127.", "169.254.", "198.18.", "192.168.80.")):
                _CACHED_LAN_IP = ip
                _LAST_LAN_IP_TIME = now
                return ip
    except OSError:
        pass

    _CACHED_LAN_IP = "127.0.0.1"
    _LAST_LAN_IP_TIME = now
    return _CACHED_LAN_IP


def _terminate_process_tree(process: subprocess.Popen[str]) -> None:
    if process is None or process.poll() is not None:
        return
    try:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=10,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        else:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
    except (OSError, subprocess.SubprocessError):
        pass


class RemoteState:
    def __init__(self):
        self.lock = threading.RLock()
        self.is_running = False
        self.status_text = "● Готов к запуску"
        self.active_step = -1
        self.lan_url = ""
        self.logs = [
            "Dual Agent Studio Remote",
            "Планирование → реализация → unittest → аудит",
            "Опишите задачу и нажмите «Запустить».",
        ]
        self.current_process = None
        self.run_id = 0
        self.stop_requested = False
        self.architect = DEFAULT_ARCHITECT_MODEL
        self.worker = DEFAULT_WORKER_MODEL
        self.reviewer = DEFAULT_REVIEWER_MODEL
        self.started_at: float | None = None
        self.step_started_at: float | None = None
        self.finished_elapsed: int | None = None
        self.finished_elapsed_ms: int | None = None
        self.step_durations: dict[int, int] = {}
        self.progress_text: str = ""

    def set_progress(self, text: str) -> None:
        cleaned = (text or "").strip().lstrip("\r")
        if cleaned.startswith("[PROGRESS]"):
            cleaned = cleaned[len("[PROGRESS]"):].strip()
        with self.lock:
            self.progress_text = cleaned

    def begin_external_run(
        self,
        status_text: str = "● Конвейер выполняется",
        architect: str | None = None,
        worker: str | None = None,
        reviewer: str | None = None,
        process=None,
    ) -> None:
        now = time.time()
        with self.lock:
            self.is_running = True
            self.stop_requested = False
            self.active_step = 0
            self.status_text = status_text
            if architect:
                self.architect = architect
            if worker:
                self.worker = worker
            if reviewer:
                self.reviewer = reviewer
            self.current_process = process
            self.started_at = now
            self.step_started_at = now
            self.finished_elapsed = None
            self.finished_elapsed_ms = None
            self.step_durations = {}
            self.progress_text = ""

    def update_phase(self, active_step: int, status_text: str = "") -> None:
        now = time.time()
        with self.lock:
            if active_step != self.active_step:
                if self.active_step in (0, 1, 2, 3) and self.step_started_at is not None:
                    self.step_durations[self.active_step] = int(max(0, now - self.step_started_at))
                self.step_started_at = now
                self.progress_text = ""
            elif self.step_started_at is None:
                self.step_started_at = now
            self.active_step = active_step
            if status_text:
                self.status_text = status_text

    def finish_run(self, status_text: str, active_step: int | None = None) -> None:
        now = time.time()
        with self.lock:
            if self.is_running or self.finished_elapsed is None:
                if self.started_at is not None:
                    elapsed_float = max(0.0, now - self.started_at)
                    self.finished_elapsed = int(elapsed_float)
                    self.finished_elapsed_ms = int(elapsed_float * 1000)
                if self.active_step in (0, 1, 2, 3) and self.step_started_at is not None:
                    self.step_durations[self.active_step] = int(max(0, now - self.step_started_at))
            self.is_running = False
            self.current_process = None
            self.progress_text = ""
            if active_step is not None:
                self.active_step = active_step
            if status_text:
                self.status_text = status_text

    def add_log(self, line: str) -> None:
        cleaned = line.strip()
        if not cleaned:
            return
        if cleaned.lstrip("\r").startswith("[PROGRESS]"):
            self.set_progress(cleaned)
            return
        if any(marker in cleaned for marker in ["[PHASE:", "[TASK_START:", "[TASK_DONE:"]):
            return
        with self.lock:
            self.logs.append(cleaned)
            if len(self.logs) > 300:
                del self.logs[:-300]

    def begin_run(
        self,
        architect: str = DEFAULT_ARCHITECT_MODEL,
        worker: str = DEFAULT_WORKER_MODEL,
        reviewer: str = DEFAULT_REVIEWER_MODEL,
    ) -> int | None:
        now = time.time()
        with self.lock:
            if self.is_running:
                return None
            self.run_id += 1
            self.is_running = True
            self.stop_requested = False
            self.architect = architect
            self.worker = worker
            self.reviewer = reviewer
            self.status_text = "● Конвейер выполняется"
            self.active_step = 0
            self.started_at = now
            self.step_started_at = now
            self.finished_elapsed = None
            self.finished_elapsed_ms = None
            self.step_durations = {}
            self.progress_text = ""
            return self.run_id

    def reset(self) -> None:
        with self.lock:
            self.active_step = -1
            self.is_running = False
            self.stop_requested = False
            self.status_text = "● Готов к запуску"
            self.started_at = None
            self.step_started_at = None
            self.finished_elapsed = None
            self.finished_elapsed_ms = None
            self.step_durations = {}
            self.progress_text = ""
            self.logs = ["Новая рабочая область", "Опишите задачу и нажмите «Запустить»."]

    def snapshot(self) -> dict:
        now = time.time()
        with self.lock:
            if self.is_running and self.started_at is not None:
                elapsed_float = max(0.0, now - self.started_at)
                elapsed_seconds = int(elapsed_float)
                elapsed_ms = int(elapsed_float * 1000)
            elif self.finished_elapsed is not None:
                elapsed_seconds = self.finished_elapsed
                elapsed_ms = self.finished_elapsed_ms if self.finished_elapsed_ms is not None else self.finished_elapsed * 1000
            else:
                elapsed_seconds = 0
                elapsed_ms = 0

            if self.is_running and self.step_started_at is not None:
                step_float = max(0.0, now - self.step_started_at)
                step_elapsed_seconds = int(step_float)
                step_elapsed_ms = int(step_float * 1000)
            else:
                step_elapsed_seconds = 0
                step_elapsed_ms = 0

            return {
                "is_running": self.is_running,
                "status_text": self.status_text,
                "active_step": self.active_step,
                "elapsed_seconds": elapsed_seconds,
                "elapsed_ms": elapsed_ms,
                "step_elapsed_seconds": step_elapsed_seconds,
                "step_elapsed_ms": step_elapsed_ms,
                "step_durations": {str(k): v for k, v in self.step_durations.items()},
                "progress_text": self.progress_text,
                "lan_url": self.lan_url,
                "models": {
                    "architect": self.architect,
                    "worker": self.worker,
                    "reviewer": self.reviewer,
                },
                "slots": get_account_status(),
                "logs": list(self.logs),
                "current_project_dir": _get_active_project_dir(),
                "recent_projects": _get_recent_projects(),
                "chat_names": _get_chat_names(),
            }


state = RemoteState()
_server_instance = None
_server_thread = None
_server_port = 8080


class RemoteHandler(BaseHTTPRequestHandler):
    server_version = "DualAgentStudio"
    sys_version = ""

    def handle(self):
        try:
            super().handle()
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            pass

    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src 'self' data:",
        )

    def _send_bytes(
        self,
        status: int,
        content_type: str,
        payload: bytes,
        cache: bool = False,
        extra_headers: list[tuple[str, str]] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "max-age=3600" if cache else "no-store")
        if extra_headers:
            for name, value in extra_headers:
                self.send_header(name, value)
        self._security_headers()
        self.end_headers()
        self.wfile.write(payload)

    def _send_text(
        self,
        status: int,
        text: str,
        content_type: str = "text/plain; charset=utf-8",
        extra_headers: list[tuple[str, str]] | None = None,
    ) -> None:
        self._send_bytes(status, content_type, text.encode("utf-8"), extra_headers=extra_headers)

    def _send_json(
        self,
        status: int,
        data: dict,
        extra_headers: list[tuple[str, str]] | None = None,
    ) -> None:
        self._send_text(status, json.dumps(data, ensure_ascii=False), "application/json; charset=utf-8", extra_headers=extra_headers)

    @staticmethod
    def _is_valid_token(supplied: str) -> bool:
        if not supplied:
            return False
        if hmac.compare_digest(supplied, _ACCESS_TOKEN):
            return True
        info_path = os.path.join(os.path.expanduser("~/.gemini"), "remote_access_info.json")
        if os.path.isfile(info_path):
            try:
                with open(info_path, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                valid_tok = saved.get("token", "")
                if valid_tok and hmac.compare_digest(supplied, valid_tok):
                    return True
            except Exception:
                pass
        return False

    def _extract_cookie_token(self) -> str:
        raw_cookie = self.headers.get("Cookie", "")
        if not raw_cookie:
            return ""
        try:
            cookie = SimpleCookie()
            cookie.load(raw_cookie)
            morsel = cookie.get(_AUTH_COOKIE_NAME)
            return morsel.value if morsel is not None else ""
        except Exception:
            return ""

    def _auth_cookie_header(self, token_value: str) -> list[tuple[str, str]]:
        return [(
            "Set-Cookie",
            f"{_AUTH_COOKIE_NAME}={token_value}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000",
        )]

    def _authorized(self, url) -> bool:
        candidates = [
            self.headers.get("X-Access-Token", "").strip(),
            parse_qs(url.query).get("token", [""])[0].strip(),
            self._extract_cookie_token().strip(),
        ]
        return any(self._is_valid_token(cand) for cand in candidates if cand)

    def _require_auth(self, url) -> bool:
        if self._authorized(url):
            return True
        self._send_json(401, {"error": "Неверный или отсутствующий ключ доступа"})
        return False

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in ("/", "/index.html"):
            query_token = parse_qs(url.query).get("token", [""])[0].strip()
            extra = self._auth_cookie_header(query_token) if self._is_valid_token(query_token) else None
            self._send_text(200, _get_dashboard_html(), "text/html; charset=utf-8", extra_headers=extra)
            return
        if url.path == "/favicon.ico":
            self._send_bytes(204, "image/x-icon", b"", cache=True)
            return
        if not self._require_auth(url):
            return

        if url.path == "/api/status":
            self._send_json(200, state.snapshot())
        elif url.path == "/api/projects":
            self._send_json(200, {
                "current_project_dir": _get_active_project_dir(),
                "recent_projects": _get_recent_projects(),
                "chat_names": _get_chat_names(),
            })
        elif url.path == "/api/plan":
            plan_data = {"project_goal": "", "tasks": []}
            try:
                with open(_project_path("plan.json"), "r", encoding="utf-8") as plan_file:
                    loaded = json.load(plan_file)
                if isinstance(loaded, dict):
                    plan_data = loaded
            except FileNotFoundError:
                pass
            except (OSError, UnicodeError, json.JSONDecodeError):
                self._send_json(500, {"error": "Файл плана повреждён или недоступен"})
                return
            self._send_json(200, plan_data)
        elif url.path in ("/api/qa", "/api/review"):
            filename = "qa_report.txt" if url.path == "/api/qa" else "review_report.txt"
            try:
                with open(_project_path(filename), "r", encoding="utf-8") as report_file:
                    report = report_file.read()
            except FileNotFoundError:
                report = "Отчёт ещё не сформирован."
            except OSError as exc:
                self._send_json(500, {"error": f"Не удалось прочитать отчёт: {exc}"})
                return
            self._send_text(200, report)
        elif url.path == "/qr":
            self._serve_qr()
        else:
            self._send_json(404, {"error": "Ресурс не найден"})

    def _serve_qr(self) -> None:
        try:
            import qrcode

            target_url = state.lan_url or _access_url(get_best_lan_ip(), _server_port)
            qr = qrcode.QRCode(box_size=8, border=2)
            qr.add_data(target_url)
            qr.make(fit=True)
            image = qr.make_image(fill_color="black", back_color="white")
            with io.BytesIO() as buffer:
                image.save(buffer, format="PNG")
                payload = buffer.getvalue()
            self._send_bytes(200, "image/png", payload)
        except Exception as exc:
            self._send_json(500, {"error": f"Не удалось создать QR-код: {exc}"})

    def do_POST(self):
        url = urlparse(self.path)
        if url.path != "/api/auth" and not self._require_auth(url):
            return
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"error": "Некорректный Content-Length"})
            return
        if content_length < 0 or content_length > _MAX_REQUEST_BYTES:
            self._send_json(413, {"error": "Запрос слишком большой"})
            return
        try:
            raw_body = self.rfile.read(content_length) if content_length else b"{}"
            request_data = json.loads(raw_body.decode("utf-8"))
            if not isinstance(request_data, dict):
                raise ValueError
        except (UnicodeError, json.JSONDecodeError, ValueError):
            self._send_json(400, {"error": "Требуется корректный JSON-объект"})
            return

        if url.path == "/api/auth":
            supplied = str(request_data.get("token") or self.headers.get("X-Access-Token") or "").strip()
            if not self._is_valid_token(supplied):
                self._send_json(401, {"error": "Неверный ключ доступа"})
                return
            self._send_json(200, {"status": "ok"}, extra_headers=self._auth_cookie_header(supplied))
            return

        if url.path == "/api/start":
            goal = request_data.get("goal", "")
            if not isinstance(goal, str) or not goal.strip():
                self._send_json(400, {"error": "Введите непустую цель проекта"})
                return
            if len(goal) > _MAX_GOAL_CHARS:
                self._send_json(400, {"error": f"Цель проекта слишком длинная (максимум {_MAX_GOAL_CHARS} символов)"})
                return
            arch = str(request_data.get("architect", DEFAULT_ARCHITECT_MODEL)).strip()
            work = str(request_data.get("worker", DEFAULT_WORKER_MODEL)).strip()
            rev = str(request_data.get("reviewer", DEFAULT_REVIEWER_MODEL)).strip()
            if arch not in _ALLOWED_ARCHITECT_MODELS:
                arch = DEFAULT_ARCHITECT_MODEL
            if work not in _ALLOWED_WORKER_MODELS:
                work = DEFAULT_WORKER_MODEL
            if rev not in _ALLOWED_ARCHITECT_MODELS:
                rev = DEFAULT_REVIEWER_MODEL
            run_id = state.begin_run(architect=arch, worker=work, reviewer=rev)
            if run_id is None:
                self._send_json(409, {"error": "Конвейер уже выполняется"})
                return
            threading.Thread(
                target=self._run_pipeline_thread,
                args=(goal.strip(), run_id, arch, work, rev),
                daemon=True,
                name=f"remote-pipeline-{run_id}",
            ).start()
            self._send_json(202, {"status": "started", "run_id": run_id})
        elif url.path == "/api/refresh_quotas":
            live = fetch_live_antigravity_quota(force=True)
            self._send_json(200, {"live": live, "slots": get_account_status()})
        elif url.path == "/api/stop":
            with state.lock:
                process = state.current_process
                state.stop_requested = True
                state.status_text = "● Остановка конвейера"
            if process is not None:
                _terminate_process_tree(process)
            try:
                switch_to_pro_slot()
            except Exception:
                pass
            state.finish_run("● Остановлено пользователем")
            self._send_json(200, {"status": "stopped"})
        elif url.path == "/api/reset":
            with state.lock:
                if state.is_running:
                    self._send_json(409, {"error": "Сначала остановите конвейер"})
                    return
            self._reset_project_files()
            state.reset()
            self._send_json(200, {"status": "reset"})
        elif url.path == "/api/switch_slot":
            with state.lock:
                if state.is_running:
                    self._send_json(409, {"error": "Нельзя менять аккаунт вручную во время конвейера"})
                    return
            slot = request_data.get("slot")
            if isinstance(slot, bool) or not isinstance(slot, int) or slot not in (1, 2, 3, 4):
                self._send_json(400, {"error": "Слот должен быть целым числом от 1 до 4"})
                return
            if not switch_account(slot):
                self._send_json(409, {"error": "Слот недоступен или не авторизован"})
                return
            email = get_current_email()
            label = f"#{slot} ({email})" if email else f"#{slot}"
            state.add_log(f"✔ Активный слот переключён на {label}")
            self._send_json(200, {"status": "switched", "slot": slot, "email": email})
        elif url.path == "/api/rotate_slot":
            with state.lock:
                if state.is_running:
                    self._send_json(409, {"error": "Нельзя менять аккаунт вручную во время конвейера"})
                    return
            new_slot = cycle_next_account()
            if new_slot is None:
                self._send_json(409, {"error": "Нет доступных авторизованных слотов"})
                return
            email = get_current_email()
            label = f"#{new_slot} ({email})" if email else f"#{new_slot}"
            state.add_log(f"↻ Выполнено переключение на слот {label}")
            self._send_json(200, {"status": "rotated", "slot": new_slot, "email": email})
        elif url.path == "/api/switch_project":
            with state.lock:
                if state.is_running:
                    self._send_json(409, {"error": "Нельзя переключать проект во время выполнения конвейера"})
                    return
            target_dir = request_data.get("project_dir", "")
            if not isinstance(target_dir, str) or not target_dir.strip():
                self._send_json(400, {"error": "Укажите путь к папке проекта"})
                return
            abs_target = os.path.abspath(target_dir.strip())
            if not os.path.isdir(abs_target):
                self._send_json(404, {"error": f"Папка не найдена: {abs_target}"})
                return
            cfg_path = os.path.join(os.path.expanduser("~/.gemini"), "dual_agent_projects.json")
            recents = []
            try:
                data = {}
                if os.path.isfile(cfg_path):
                    with open(cfg_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                data["current_project_dir"] = abs_target
                recents = data.get("recent_projects", [])
                if not isinstance(recents, list):
                    recents = []
                recents = [os.path.abspath(p) for p in recents if isinstance(p, str) and os.path.isdir(p)]
                if abs_target in recents:
                    recents.remove(abs_target)
                recents.insert(0, abs_target)
                data["recent_projects"] = recents[:15]
                os.makedirs(os.path.dirname(cfg_path), exist_ok=True)
                with open(cfg_path, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
            except Exception as exc:
                self._send_json(500, {"error": f"Не удалось обновить конфигурацию проектов: {exc}"})
                return
            state.add_log(f"✔ Активный проект переключён на: '{abs_target}'")
            self._send_json(200, {
                "status": "switched",
                "current_project_dir": abs_target,
                "recent_projects": recents[:15],
            })
        elif url.path == "/api/rename_chat":
            target_dir = request_data.get("project_dir") or _get_active_project_dir()
            new_title = (request_data.get("new_title") or request_data.get("goal") or "").strip()
            if not new_title:
                self._send_json(400, {"error": "Укажите новое название чата"})
                return
            abs_target = os.path.abspath(target_dir.strip())
            if not os.path.isdir(abs_target):
                self._send_json(404, {"error": f"Папка не найдена: {abs_target}"})
                return

            plan_path = os.path.join(abs_target, "plan.json")
            try:
                plan_data = {"project_goal": new_title, "tasks": []}
                if os.path.isfile(plan_path):
                    with open(plan_path, "r", encoding="utf-8") as f:
                        loaded = json.load(f)
                        if isinstance(loaded, dict):
                            loaded["project_goal"] = new_title
                            plan_data = loaded
                with open(plan_path, "w", encoding="utf-8") as f:
                    json.dump(plan_data, f, indent=2, ensure_ascii=False)
            except Exception as exc:
                self._send_json(500, {"error": f"Ошибка обновления plan.json: {exc}"})
                return

            cfg_path = os.path.join(os.path.expanduser("~/.gemini"), "dual_agent_projects.json")
            try:
                data = {}
                if os.path.isfile(cfg_path):
                    with open(cfg_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                chat_names = data.get("chat_names", {})
                if not isinstance(chat_names, dict):
                    chat_names = {}
                chat_names[abs_target] = new_title
                data["chat_names"] = chat_names
                os.makedirs(os.path.dirname(cfg_path), exist_ok=True)
                with open(cfg_path, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
            except Exception:
                pass

            state.add_log(f"✔ Название чата для «{os.path.basename(abs_target)}» изменено на: «{new_title}»")
            self._send_json(200, {
                "status": "ok",
                "project_dir": abs_target,
                "new_title": new_title,
                "chat_names": _get_chat_names(),
            })
        else:
            self._send_json(404, {"error": "Ресурс не найден"})

    @staticmethod
    def _reset_project_files() -> None:
        with open(_project_path("plan.json"), "w", encoding="utf-8") as plan_file:
            json.dump({"project_goal": "", "tasks": []}, plan_file, ensure_ascii=False, indent=2)
        with open(_project_path("qa_report.txt"), "w", encoding="utf-8") as qa_file:
            qa_file.write("QA: ожидание запуска\nВердикт: ОЖИДАНИЕ ЗАПУСКА\n")
        with open(_project_path("review_report.txt"), "w", encoding="utf-8") as review_file:
            review_file.write("Аудит: ожидание запуска\nВердикт: ОЖИДАНИЕ ЗАПУСКА\n")

    def _run_pipeline_thread(
        self,
        goal: str,
        run_id: int,
        architect: str = DEFAULT_ARCHITECT_MODEL,
        worker: str = DEFAULT_WORKER_MODEL,
        reviewer: str = DEFAULT_REVIEWER_MODEL,
    ) -> None:
        state.add_log(f"Запуск удалённого конвейера: {goal[:200]}..." if len(goal) > 200 else f"Запуск удалённого конвейера: {goal}")
        state.add_log(f"Роли: Архитектор={architect} | Воркер={worker} | Ревьюер={reviewer}")
        project_dir = _get_active_project_dir()
        orch_script = os.path.join(APP_DIR, "orchestrator.py")

        goal_file = None
        if len(goal) > 1000:
            try:
                goal_file = os.path.join(project_dir, ".dual_agent_goal.tmp")
                with open(goal_file, "w", encoding="utf-8") as gf:
                    gf.write(goal)
            except Exception:
                goal_file = None

        if os.path.exists(orch_script):
            if goal_file:
                command = [get_python_interpreter(), "-u", orch_script, "--goal-file", goal_file]
            else:
                command = [get_python_interpreter(), "-u", orch_script, goal]
        elif getattr(sys, "frozen", False):
            if goal_file:
                command = [sys.executable, "--pipeline", "--goal-file", goal_file]
            else:
                command = [sys.executable, "--pipeline", goal]
        else:
            if goal_file:
                command = [get_python_interpreter(), "-u", orch_script, "--goal-file", goal_file]
            else:
                command = [get_python_interpreter(), "-u", orch_script, goal]
        command.extend([
            "--architect", architect,
            "--worker", worker,
            "--qa", "gemini",
            "--reviewer", reviewer,
            "--project-dir", project_dir,
            "--protect-kimi-quota",
        ])
        process = None
        pipe_env = os.environ.copy()
        pipe_env["PYTHONIOENCODING"] = "utf-8"
        pipe_env["PYTHONUTF8"] = "1"
        pipe_env["NODE_NO_WARNINGS"] = "1"
        try:
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=pipe_env,
                cwd=project_dir,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
            with state.lock:
                if run_id != state.run_id:
                    _terminate_process_tree(process)
                    return
                state.current_process = process

            stdout_stream = process.stdout
            line_iter = iter(stdout_stream.readline, "") if hasattr(stdout_stream, "readline") else iter(stdout_stream)
            for line in line_iter:
                clean = line.rstrip()
                with state.lock:
                    if run_id != state.run_id:
                        break
                    if "[PHASE:PLANNING:FAILED]" in clean:
                        state.update_phase(0, "✖ Ошибка планирования")
                    elif "[PHASE:PLANNING]" in clean:
                        state.update_phase(0, "● Планирование архитектуры")
                    elif "[PHASE:GENERATION:FAILED]" in clean:
                        state.update_phase(1, "✖ Ошибка реализации")
                    elif "[PHASE:GENERATION]" in clean:
                        state.update_phase(1, "● Реализация кода")
                    elif "[PHASE:QA:FAILED]" in clean:
                        state.update_phase(2, "✖ Автотесты не пройдены")
                    elif "[PHASE:QA]" in clean:
                        state.update_phase(2, "● Запуск автотестов")
                    elif "[PHASE:REVIEW:FAILED]" in clean:
                        state.update_phase(3, "✖ Замечания аудита")
                    elif "[PHASE:REVIEW]" in clean:
                        state.update_phase(3, "● Независимый аудит кода")
                    elif "[PHASE:COMPLETE:APPROVED]" in clean:
                        state.finish_run("● Проект принят", active_step=4)
                    elif "[PHASE:COMPLETE:REJECTED]" in clean:
                        state.finish_run("● Требуется доработка")
                state.add_log(clean)

            return_code = process.wait()
            with state.lock:
                if run_id == state.run_id:
                    if state.stop_requested:
                        state.finish_run("● Остановлено пользователем")
                    elif return_code == 0:
                        state.finish_run("● Проект принят", active_step=4)
                    else:
                        state.finish_run("● Завершено с ошибками")
        except Exception as exc:
            state.add_log(f"Ошибка выполнения конвейера: {exc}")
            with state.lock:
                if run_id == state.run_id:
                    state.finish_run("● Ошибка конвейера")
        finally:
            try:
                switch_to_pro_slot()
            except Exception:
                pass
            if goal_file and os.path.isfile(goal_file):
                try:
                    os.remove(goal_file)
                except Exception:
                    pass
            if process is not None and process.stdout is not None:
                process.stdout.close()
            with state.lock:
                if run_id == state.run_id:
                    state.current_process = None
                    state.is_running = False

    def log_message(self, _format, *args):
        return


class StudioHttpServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def start_remote_server(port: int = 8080) -> str:
    global _server_instance, _server_thread, _server_port
    try:
        start_live_quota_polling()
    except Exception:
        pass
    if _server_instance is not None:
        return state.lan_url

    try:
        server = StudioHttpServer(("0.0.0.0", port), RemoteHandler)
    except OSError as exc:
        print(f"Не удалось запустить веб-пульт: {exc}")
        return ""

    _server_instance = server
    _server_port = server.server_address[1]
    target_url = _access_url(get_best_lan_ip(), _server_port)
    state.lan_url = target_url
    info_path = os.path.join(os.path.expanduser("~/.gemini"), "remote_access_info.json")
    try:
        os.makedirs(os.path.dirname(info_path), exist_ok=True)
        with open(info_path, "w", encoding="utf-8") as f:
            json.dump({
                "port": _server_port,
                "token": _ACCESS_TOKEN,
                "lan_url": target_url,
                "updated_at": time.time(),
            }, f, indent=2)
    except Exception:
        pass
    _server_thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": 0.25},
        daemon=True,
        name="remote-http-server",
    )
    _server_thread.start()
    print(f"Локальный веб-пульт: {target_url}")
    return target_url


def stop_remote_server() -> None:
    global _server_instance, _server_thread
    server = _server_instance
    thread = _server_thread
    _server_instance = None
    _server_thread = None
    state.lan_url = ""
    if server is None:
        return
    try:
        server.shutdown()
        server.server_close()
    finally:
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2)


def open_firewall_rule_elevated() -> bool:
    if sys.platform != "win32":
        return False
    try:
        command = "netsh advfirewall firewall add rule name=DualAgentStudio8080 dir=in action=allow protocol=TCP localport=8080 profile=any"
        script = f"Start-Process cmd -Verb runAs -ArgumentList '/c {command}'"
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


_tunnel_process = None
_tunnel_url = ""
_tunnel_lock = threading.Lock()


def _run_tunnel_command(
    command: list[str],
    pattern: re.Pattern[str],
    timeout: float,
    ready_pattern: re.Pattern[str] | None = None,
) -> str:
    """Читает вывод через очередь: проверяет появление URL и (при необходимости) подтверждение активного соединения."""
    global _tunnel_process
    if _tunnel_stop_flag:
        return ""
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )
    _tunnel_process = process
    lines: queue.Queue[str] = queue.Queue()
    keep_buffering = threading.Event()
    keep_buffering.set()

    def read_lines() -> None:
        try:
            for line in process.stdout:
                if keep_buffering.is_set():
                    lines.put(line)
        except (OSError, ValueError):
            pass

    threading.Thread(target=read_lines, daemon=True, name="tunnel-output").start()
    deadline = time.monotonic() + timeout
    found_url = ""
    is_ready = ready_pattern is None
    try:
        while time.monotonic() < deadline and not _tunnel_stop_flag:
            try:
                line = lines.get(timeout=0.25)
            except queue.Empty:
                if process.poll() is not None:
                    break
                continue
            if not found_url:
                match = pattern.search(line)
                if match:
                    found_url = match.group(0)
            if ready_pattern is not None and not is_ready:
                if ready_pattern.search(line):
                    is_ready = True
            if found_url and is_ready:
                break
        if _tunnel_stop_flag or (found_url and not is_ready):
            found_url = ""
    finally:
        keep_buffering.clear()
        if not found_url:
            _terminate_process_tree(process)
            _tunnel_process = None
    return found_url


_tunnel_watchdog_thread: threading.Thread | None = None
_tunnel_stop_flag = False


_LAND_VPS_DEFAULT_HOST = ""
_LAND_VPS_DEFAULT_USER = "root"
_LAND_VPS_DEFAULT_SSH_PORT = 22
_LAND_VPS_DEFAULT_REMOTE_PORT = 8080


def _read_local_vps_config() -> dict[str, object]:
    """Читает локальный ~/.gemini/remote_tunnel_config.json (не попадает в git)."""
    cfg_path = os.path.join(os.path.expanduser("~/.gemini"), "remote_tunnel_config.json")
    if not os.path.isfile(cfg_path):
        return {}
    try:
        with open(cfg_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _get_land_vps_config() -> dict[str, object]:
    """Возвращает конфигурацию SSH-туннеля через собственный VPS (env или ~/.gemini/remote_tunnel_config.json)."""
    local_cfg = _read_local_vps_config()
    host = (os.getenv("LAND_VPS_HOST") or str(local_cfg.get("host") or "") or _LAND_VPS_DEFAULT_HOST).strip()
    user = (os.getenv("LAND_VPS_USER") or str(local_cfg.get("user") or "") or _LAND_VPS_DEFAULT_USER).strip()
    try:
        ssh_port = int(
            (os.getenv("LAND_VPS_SSH_PORT") or str(local_cfg.get("ssh_port") or _LAND_VPS_DEFAULT_SSH_PORT)).strip()
        )
    except ValueError:
        ssh_port = _LAND_VPS_DEFAULT_SSH_PORT
    try:
        remote_port = int(
            (
                os.getenv("LAND_VPS_REMOTE_PORT")
                or str(local_cfg.get("remote_port") or _LAND_VPS_DEFAULT_REMOTE_PORT)
            ).strip()
        )
    except ValueError:
        remote_port = _LAND_VPS_DEFAULT_REMOTE_PORT
    key_path = (os.getenv("LAND_VPS_KEY_PATH") or str(local_cfg.get("key_path") or "")).strip()
    if not key_path:
        default_key = os.path.expanduser("~/.ssh/id_ed25519")
        if os.path.isfile(default_key):
            key_path = default_key
    return {
        "host": host,
        "user": user,
        "ssh_port": ssh_port,
        "remote_port": remote_port,
        "key_path": key_path,
    }


def _cleanup_stale_land_vps_tunnel(cfg: dict[str, object]) -> None:
    """Освобождает зависший предыдущий обратный SSH-туннель Dual Agent Studio на LandVPS."""
    host = str(cfg["host"])
    user = str(cfg["user"])
    ssh_port = int(cfg["ssh_port"])
    remote_port = int(cfg["remote_port"])
    key_path = str(cfg.get("key_path") or "")
    if not host or not user:
        return
    cmd = [
        "ssh", "-T",
        "-p", str(ssh_port),
        "-o", "BatchMode=yes",
        "-o", "GSSAPIAuthentication=no",
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", "ConnectTimeout=5",
    ]
    if key_path and os.path.isfile(key_path):
        cmd.extend(["-i", key_path])
    cmd.extend([
        f"{user}@{host}",
        f"if ss -tln 2>/dev/null | grep -q ':{remote_port} '; then pkill -9 -f '[D]UAL_AGENT_VPS_TUNNEL_READY' 2>/dev/null || true; sleep 0.25; fi",
    ])
    try:
        subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except (OSError, subprocess.SubprocessError):
        pass


def _build_tunnel_providers(port: int) -> list[tuple[str, list[str], re.Pattern[str], float, re.Pattern[str] | None]]:
    """Формирует список провайдеров внешнего туннеля с приоритетом LandVPS."""
    providers: list[tuple[str, list[str], re.Pattern[str], float, re.Pattern[str] | None]] = []
    vps = _get_land_vps_config()
    vps_host = str(vps["host"])
    vps_user = str(vps["user"])
    vps_ssh_port = int(vps["ssh_port"])
    vps_remote_port = int(vps["remote_port"])
    vps_key_path = str(vps.get("key_path") or "")

    if vps_host and vps_user:
        vps_cmd = [
            "ssh", "-T",
            "-p", str(vps_ssh_port),
            "-o", "BatchMode=yes",
            "-o", "GSSAPIAuthentication=no",
            "-o", "StrictHostKeyChecking=accept-new",
            "-o", "ConnectTimeout=10",
            "-o", "ExitOnForwardFailure=yes",
            "-o", "ServerAliveInterval=15",
            "-o", "ServerAliveCountMax=3",
            "-o", "TCPKeepAlive=yes",
        ]
        if vps_key_path and os.path.isfile(vps_key_path):
            vps_cmd.extend(["-i", vps_key_path])
        vps_url = f"http://{vps_host}:{vps_remote_port}"
        vps_cmd.extend([
            "-R", f"0.0.0.0:{vps_remote_port}:127.0.0.1:{port}",
            f"{vps_user}@{vps_host}",
            f"orig_ppid=$PPID; trap 'kill 0 2>/dev/null; exit 0' TERM INT HUP; echo DUAL_AGENT_VPS_TUNNEL_READY {vps_url}; while [ \"$orig_ppid\" -gt 1 ] && kill -0 \"$orig_ppid\" 2>/dev/null; do sleep 3 & wait $!; done",
        ])
        providers.append((
            "landvps",
            vps_cmd,
            re.compile(rf"http://{re.escape(vps_host)}:{vps_remote_port}"),
            25,
            re.compile(r"DUAL_AGENT_VPS_TUNNEL_READY"),
        ))

    cloudflared = os.path.join(APP_DIR, "cloudflared.exe")
    if os.path.exists(cloudflared):
        providers.append((
            "cloudflared",
            [cloudflared, "tunnel", "--protocol", "http2", "--url", f"http://127.0.0.1:{port}"],
            re.compile(r"https://[a-zA-Z0-9-.]+\.trycloudflare\.com"),
            16,
            re.compile(r"Registered tunnel connection", re.IGNORECASE),
        ))
    providers.extend([
        (
            "localhost.run",
            [
                "ssh", "-T", "-o", "StrictHostKeyChecking=no",
                "-o", f"UserKnownHostsFile={'NUL' if sys.platform == 'win32' else '/dev/null'}",
                "-o", "ConnectTimeout=10",
                "-o", "ExitOnForwardFailure=yes",
                "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3",
                "-o", "TCPKeepAlive=yes",
                "-R", f"80:127.0.0.1:{port}", "nokey@localhost.run",
            ],
            re.compile(r"https://[a-zA-Z0-9-.]+\.lhr\.life"),
            15,
            None,
        ),
        (
            "localtunnel",
            ["npx.cmd" if sys.platform == "win32" else "npx", "-y", "localtunnel", "--port", str(port)],
            re.compile(r"https://[^\s]+"),
            15,
            None,
        ),
    ])
    return providers


def _start_tunnel_once(port: int = 8080) -> str:
    global _tunnel_process, _tunnel_url
    with _tunnel_lock:
        if _tunnel_stop_flag:
            return ""
        if _tunnel_url and _tunnel_process is not None and _tunnel_process.poll() is None:
            return _tunnel_url
        _tunnel_url = ""

        providers = _build_tunnel_providers(port)
        for name, command, pattern, timeout, ready_pattern in providers:
            if _tunnel_stop_flag:
                break
            if name == "landvps":
                _cleanup_stale_land_vps_tunnel(_get_land_vps_config())
                if _tunnel_stop_flag:
                    break
            try:
                url = _run_tunnel_command(command, pattern, timeout, ready_pattern=ready_pattern)
            except OSError:
                continue
            if _tunnel_stop_flag:
                if _tunnel_process is not None:
                    _terminate_process_tree(_tunnel_process)
                    _tunnel_process = None
                break
            if url:
                secured_url = url.rstrip("/") + "/?" + urlencode({"token": _ACCESS_TOKEN})
                _tunnel_url = secured_url
                state.lan_url = secured_url
                info_path = os.path.join(os.path.expanduser("~/.gemini"), "remote_access_info.json")
                try:
                    data = {}
                    if os.path.isfile(info_path):
                        with open(info_path, "r", encoding="utf-8") as f:
                            data = json.load(f)
                    data["tunnel_url"] = secured_url
                    with open(info_path, "w", encoding="utf-8") as f:
                        json.dump(data, f, ensure_ascii=False, indent=2)
                except Exception:
                    pass
                print(f"✔ Активен внешний туннель ({name}): {secured_url}", flush=True)
                return secured_url
        _tunnel_process = None
        return ""


def _tunnel_watchdog_loop(port: int) -> None:
    global _tunnel_process, _tunnel_url, _tunnel_stop_flag
    while not _tunnel_stop_flag:
        time.sleep(3)
        if _tunnel_stop_flag:
            break
        if _tunnel_process is None or _tunnel_process.poll() is not None:
            _start_tunnel_once(port)


def start_tunnel(port: int = 8080) -> str:
    """Запускает внешний защищённый туннель и сторожевой поток автовосстановления связи."""
    global _tunnel_watchdog_thread, _tunnel_stop_flag
    _tunnel_stop_flag = False
    url = _start_tunnel_once(port)
    if _tunnel_watchdog_thread is None or not _tunnel_watchdog_thread.is_alive():
        _tunnel_watchdog_thread = threading.Thread(
            target=_tunnel_watchdog_loop,
            args=(port,),
            daemon=True,
            name="tunnel-watchdog",
        )
        _tunnel_watchdog_thread.start()
    return url


def stop_tunnel() -> None:
    global _tunnel_process, _tunnel_url, _tunnel_stop_flag
    _tunnel_stop_flag = True
    process = _tunnel_process
    _tunnel_process = None
    _tunnel_url = ""
    if process is not None:
        _terminate_process_tree(process)
        if process.stdout is not None:
            try:
                process.stdout.close()
            except Exception:
                pass
    with _tunnel_lock:
        if _tunnel_process is not None:
            _terminate_process_tree(_tunnel_process)
            _tunnel_process = None
        _tunnel_url = ""
    if _server_instance is not None:
        state.lan_url = _access_url(get_best_lan_ip(), _server_port)


start_localtunnel = start_tunnel
stop_localtunnel = stop_tunnel


if __name__ == "__main__":
    port = 8080
    args = sys.argv[1:]
    with_tunnel = "--tunnel" in args
    clean_args = [a for a in args if a != "--tunnel"]
    if clean_args and clean_args[0].isdigit():
        port = int(clean_args[0])
    url = start_remote_server(port)
    if not url and port == 8080:
        print("Порт 8080 занят другим процессом, запускаем на 8085...")
        port = 8085
        url = start_remote_server(port)
    print(f"Remote Dashboard: {url}")
    if with_tunnel or port == 8085:
        tunnel_url = start_tunnel(port)
        if tunnel_url:
            print(f"PUBLIC_TUNNEL_URL: {tunnel_url}")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        stop_tunnel()
        stop_remote_server()
