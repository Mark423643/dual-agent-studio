import os
import sys
import json
import time
import textwrap
import threading
import subprocess
import webbrowser

import io

class _SafeStream(io.StringIO):
    def __init__(self, target=None, fd=None):
        super().__init__()
        self._target = target
        self._fd = fd

    @property
    def encoding(self):
        return "utf-8"

    @property
    def errors(self):
        return "replace"

    def write(self, s):
        if self._target and hasattr(self._target, 'write'):
            try:
                return self._target.write(s)
            except Exception:
                pass
        if self._fd is not None:
            try:
                os.write(self._fd, s.encode("utf-8", errors="replace"))
                return len(s)
            except Exception:
                pass
        return len(s) if s else 0

    def flush(self):
        if self._target and hasattr(self._target, 'flush'):
            try:
                self._target.flush()
            except Exception:
                pass

    @property
    def buffer(self):
        return self

for _sname, _fd in [("stdout", 1), ("stderr", 2)]:
    _cur = getattr(sys, _sname, None)
    if _cur is None:
        try:
            setattr(sys, _sname, open(_fd, "w", encoding="utf-8", errors="replace", closefd=False, buffering=1))
        except Exception:
            setattr(sys, _sname, _SafeStream(fd=_fd))
    elif hasattr(_cur, "reconfigure"):
        try:
            _cur.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            setattr(sys, _sname, _SafeStream(target=_cur, fd=_fd))

if sys.stdin is None:
    sys.stdin = io.StringIO()
import tkinter as tk
from tkinter import messagebox, simpledialog, filedialog
import customtkinter as ctk
# Отключаем внутренний цикл CustomTkinter check_dpi_scaling (100мс опрос), который
# сбрасывал прозрачность (-alpha 0.15) и приводил к лагам при масштабировании и перемещении
ctk.deactivate_automatic_dpi_awareness()
from PIL import Image

# 1. Аппаратная поддержка высокой четкости DPI Windows (Статичный системный DPI)
if sys.platform == "win32":
    import ctypes
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("antigravity.dualagentstudio")
    except Exception:
        pass

from model_registry import (
    ARCHITECT_OPTIONS,
    DEFAULT_ARCHITECT_LABEL,
    DEFAULT_REVIEWER_LABEL,
    DEFAULT_WORKER_LABEL,
    REVIEWER_OPTIONS,
    WORKER_OPTIONS,
    map_ui_label_to_model,
)
from account_manager import (
    cycle_next_account,
    get_account_status,
    rotate_to_next_account,
    switch_account,
    save_current_account,
    delete_slot,
    rename_slot,
    get_current_email,
    authorize_slot_interactive,
    set_slot_quota_percent,
    get_slot_quota_metrics,
    reset_slot_quota_to_full,
    fetch_live_antigravity_quota,
    start_live_quota_polling,
    switch_to_pro_slot,
)
from remote_server import (
    start_remote_server,
    stop_remote_server,
    get_best_lan_ip,
    get_remote_access_url,
    open_firewall_rule_elevated,
    start_tunnel,
    stop_tunnel,
    state as remote_state
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))

def get_python_interpreter(target_dir: str = "") -> str:
    """Определяет рабочий Python-интерпретатор с поддержкой .venv и защитой от frozen exe."""
    if target_dir:
        proj_venv = os.path.join(target_dir, ".venv", "Scripts", "python.exe")
        if os.path.isfile(proj_venv):
            return proj_venv
    venv_py = os.path.join(APP_DIR, ".venv", "Scripts", "python.exe")
    if os.path.isfile(venv_py):
        return venv_py
    if getattr(sys, "frozen", False) or "dualagentstudio" in sys.executable.lower():
        real_py = shutil.which("python") or shutil.which("python3")
        if real_py and "dualagentstudio" not in real_py.lower():
            return real_py
        default_py = r"C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe"
        if os.path.isfile(default_py):
            return default_py
    return sys.executable


def get_resource_path(filename: str) -> str:
    resource_dir = getattr(sys, "_MEIPASS", APP_DIR)
    return os.path.join(resource_dir, filename)


def log_uncaught_exception(exctype, value, tb):
    import traceback
    from datetime import datetime
    try:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(os.path.join(APP_DIR, "app_crash.log"), "a", encoding="utf-8") as f:
            f.write(f"\n=== UNCAUGHT EXCEPTION [{ts}] ===\n")
            traceback.print_exception(exctype, value, tb, file=f)
    except Exception:
        pass

sys.excepthook = log_uncaught_exception

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# Единая тема Obsidian Slate: глубокий графит, электрик-индиго и изумрудные статусы.
COLOR_BG_DARK = "#080b11"
COLOR_SIDEBAR = "#0e131c"
COLOR_CARD_BG = "#131926"
COLOR_CARD_BORDER = "#222c40"
COLOR_CARD_HOVER = "#1b2436"
COLOR_ACCENT_PRIMARY = "#5b6cff"
COLOR_ACCENT_HOVER = "#4959eb"
COLOR_SUCCESS = "#34d399"
COLOR_SUCCESS_BG = "#0e2920"
COLOR_WARNING = "#f59e0b"
COLOR_DANGER = "#f43f5e"
COLOR_TEXT_PRIMARY = "#f3f6fc"
COLOR_TEXT_SECONDARY = "#b6c2d6"
COLOR_TEXT_MUTED = "#7e8ca6"
COLOR_INPUT_BG = "#0b1019"
COLOR_INPUT_BORDER = "#243047"
COLOR_CONSOLE_BG = "#070a10"

FONT_FAMILY = "Segoe UI"
FONT_CODE_FAMILY = "Cascadia Code"

TAB_CONSOLE = "Терминал"
TAB_PLAN = "План проекта"
TAB_QA = "QA и тесты"
TAB_REVIEW = "Аудит качества"
TAB_REMOTE = "Удалённый доступ"


def format_url_for_display(url: str, width: int = 48) -> str:
    return "\n".join(
        textwrap.wrap(url, width=width, break_long_words=True, break_on_hyphens=False)
    )


_QR_CACHE = {}

def make_qr_image(url: str, size: int = 150):
    if not url:
        return None
    _k = (url, size)
    if _k in _QR_CACHE:
        return _QR_CACHE[_k]
    try:
        import qrcode
        qr = qrcode.QRCode(box_size=5, border=2)
        qr.add_data(url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
        ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=(size, size))
        _QR_CACHE[_k] = ctk_img
        return ctk_img
    except Exception as e:
        print(f"make_qr_image error: {e}")
        return None

class GoalTextbox(ctk.CTkTextbox):
    """Многострочный редактор для цели/ТЗ проекта.

    Мгновенно обрабатывает вставку больших объемов текста без зависания интерфейса.
    Поддерживает плейсхолдер, перенос строк и сохраняет обратную совместимость
    с методами Entry (get, delete, insert, set).
    """
    def __init__(self, master, placeholder_text="", on_submit=None, **kwargs):
        super().__init__(master, **kwargs)
        self._placeholder_text = placeholder_text
        self._on_submit = on_submit
        self._placeholder_active = False

        self.bind("<FocusIn>", self._on_focus_in)
        self.bind("<FocusOut>", self._on_focus_out)
        self.bind("<Return>", self._on_return)
        self.bind("<Shift-Return>", self._on_shift_return)
        self.bind("<Control-Return>", self._on_shift_return)

        # Перехватываем вставку на всех уровнях для мгновенной обработки больших текстов
        self.bind("<<Paste>>", self._safe_paste)
        self.bind("<Control-v>", self._safe_paste)
        self.bind("<Control-V>", self._safe_paste)
        self.bind("<Shift-Insert>", self._safe_paste)
        try:
            self._textbox.bind("<<Paste>>", self._safe_paste)
            self._textbox.bind("<Control-v>", self._safe_paste)
            self._textbox.bind("<Control-V>", self._safe_paste)
            self._textbox.bind("<Shift-Insert>", self._safe_paste)
        except Exception:
            pass

        self._check_placeholder()

    def _safe_paste(self, event=None):
        try:
            clip = self.clipboard_get()
        except Exception:
            try:
                import win32clipboard
                win32clipboard.OpenClipboard()
                clip = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
                win32clipboard.CloseClipboard()
            except Exception:
                clip = ""
        if not clip:
            return "break"

        clip = clip.replace("\0", "").replace("\r\n", "\n").replace("\r", "\n")
        # Ограничиваем максимальный размер ТЗ 100 000 символов для мгновенного отклика без зависаний
        if len(clip) > 100000:
            clip = clip[:100000]

        if self._placeholder_active:
            self._placeholder_active = False
            super().delete("1.0", "end")
            self.configure(text_color=COLOR_TEXT_PRIMARY)

        tb = self._textbox
        try:
            if tb.tag_ranges("sel"):
                tb.delete("sel.first", "sel.last")
            tb.insert("insert", clip)
            tb.see("insert")
        except Exception:
            pass
        return "break"

    def _check_placeholder(self):
        content = super().get("1.0", "end-1c")
        if not content:
            self._placeholder_active = True
            super().delete("1.0", "end")
            super().insert("1.0", self._placeholder_text)
            self.configure(text_color=COLOR_TEXT_MUTED)

    def _on_focus_in(self, event=None):
        if self._placeholder_active:
            self._placeholder_active = False
            super().delete("1.0", "end")
            self.configure(text_color=COLOR_TEXT_PRIMARY)

    def _on_focus_out(self, event=None):
        content = super().get("1.0", "end-1c").strip()
        if not content:
            self._placeholder_active = True
            super().delete("1.0", "end")
            super().insert("1.0", self._placeholder_text)
            self.configure(text_color=COLOR_TEXT_MUTED)

    def _on_return(self, event=None):
        if self._on_submit:
            self._on_submit()
        return "break"

    def _on_shift_return(self, event=None):
        super().insert("insert", "\n")
        return "break"

    def get(self, index1="1.0", index2="end"):
        if self._placeholder_active:
            return ""
        return super().get("1.0", "end").strip()

    def delete(self, index1=0, index2="end"):
        super().delete("1.0", "end")
        self._placeholder_active = False
        self._check_placeholder()

    def insert(self, index=0, text="", tags=None):
        if not text:
            return
        if self._placeholder_active:
            super().delete("1.0", "end")
            self._placeholder_active = False
            self.configure(text_color=COLOR_TEXT_PRIMARY)
        idx = "insert" if index in (0, "0", "1.0", "insert") else index
        super().insert(idx, text, tags)

    def set(self, text: str):
        self.delete(0, "end")
        if text:
            self.insert(0, text)


class DualAgentApp(ctk.CTk):
    def __init__(self):
        try:
            ctk.ScalingTracker.update_loop_interval = 500
        except Exception:
            pass
        self._deactivate_windows_window_header_manipulation = True
        super().__init__(fg_color=COLOR_BG_DARK)
        self.withdraw()

        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        w = min(1400, max(1000, screen_w - 100))
        h = min(900, max(680, screen_h - 100))
        w = min(w, max(760, screen_w - 40))
        h = min(h, max(600, screen_h - 40))
        x = max(0, int((screen_w - w) / 2))
        y = max(0, int((screen_h - h) / 2) - 20)
        self._target_height = h
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.minsize(min(1100, w), min(720, h))
        self.title("Dual Agent Studio Pro")
        self._last_win_size = None

        icon_path = get_resource_path("icon.ico")
        if os.path.exists(icon_path):
            try:
                self.iconbitmap(icon_path)
            except Exception:
                pass

        self.current_process = None
        self.pipeline_thread = None
        self.remote_active_url = ""
        self.qr_ctk_img = None
        self._secondary_tabs_built = False
        self._remote_tab_built = False
        self._closing = False
        self._pipeline_cancelled = False
        self._pipeline_finished_handled = True
        self._quota_after_id = None
        self.autoscroll_enabled = True

        self.font_header = ctk.CTkFont(family=FONT_FAMILY, size=20, weight="bold")
        self.font_title = ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold")
        self.font_section = ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold")
        self.font_label = ctk.CTkFont(family=FONT_FAMILY, size=12)
        self.font_label_muted = ctk.CTkFont(family=FONT_FAMILY, size=11)
        self.font_body = ctk.CTkFont(family=FONT_FAMILY, size=13)
        self.font_body_bold = ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold")
        self.font_btn = ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold")
        self.font_btn_sm = ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold")
        self.font_badge = ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold")
        self.font_xs = ctk.CTkFont(family=FONT_FAMILY, size=10)
        self.font_xs_bold = ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold")
        self.font_micro_bold = ctk.CTkFont(family=FONT_FAMILY, size=9, weight="bold")
        self.font_code = ctk.CTkFont(family=FONT_CODE_FAMILY, size=12)
        self.font_code_bold = ctk.CTkFont(family=FONT_CODE_FAMILY, size=12, weight="bold")

        self.grid_columnconfigure(0, weight=0, minsize=296)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._active_dialog = None
        self._active_overlay = None
        self._init_projects_state()
        self._build_sidebar()
        self._build_main_area()
        self._build_secondary_tabs()
        self._sync_workflow_labels()
        self.update_accounts_cards()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Escape>", lambda _event: self._close_active_dialog())
        win_tag = f"dual_main_{id(self)}"
        self.bindtags((win_tag,) + self.bindtags())
        self.bind_class(win_tag, "<Configure>", self._on_window_configure)
        self.bind_all("<Control-KeyPress>", self._on_global_control_key)

        self.update_idletasks()
        self._apply_compact_layout()

        if sys.platform == "win32":
            try:
                import ctypes
                hwnd_inner = self.winfo_id()
                hwnd_parent = ctypes.windll.user32.GetParent(hwnd_inner) or hwnd_inner

                try:
                    from win32com.propsys import propsys, pscon
                    store = propsys.SHGetPropertyStoreForWindow(hwnd_parent, propsys.IID_IPropertyStore)
                    prop = propsys.PROPVARIANTType("antigravity.dualagentstudio")
                    store.SetValue(pscon.PKEY_AppUserModel_ID, prop)
                    store.Commit()
                except Exception:
                    pass

                if os.path.exists(icon_path):
                    WM_SETICON = 0x0080
                    ICON_SMALL = 0
                    ICON_BIG = 1
                    IMAGE_ICON = 1
                    LR_LOADFROMFILE = 0x00000010
                    LR_DEFAULTSIZE = 0x00000040
                    hicon_big = ctypes.windll.user32.LoadImageW(
                        0, icon_path, IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE
                    )
                    hicon_sm = ctypes.windll.user32.LoadImageW(
                        0, icon_path, IMAGE_ICON, 16, 16, LR_LOADFROMFILE
                    )
                    if hicon_big:
                        ctypes.windll.user32.SendMessageW(hwnd_parent, WM_SETICON, ICON_BIG, hicon_big)
                    if hicon_sm:
                        ctypes.windll.user32.SendMessageW(hwnd_parent, WM_SETICON, ICON_SMALL, hicon_sm)

                val_dark = ctypes.c_int(1)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd_parent, 20, ctypes.byref(val_dark), ctypes.sizeof(val_dark))
                color_bg = ctypes.c_int(0x00150F0D)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd_parent, 35, ctypes.byref(color_bg), ctypes.sizeof(color_bg))
            except Exception:
                pass

        self._window_exists = True
        self.deiconify()
        self.lift()
        self.focus_force()

        self.after(60, self._ensure_default_pro_slot)
        self.after(250, self._start_background_services)
        self._quota_after_id = self.after(3000, self._auto_refresh_quotas)

    def _ensure_default_pro_slot(self):
        if self._closing:
            return
        try:
            if switch_to_pro_slot():
                self.update_accounts_cards()
        except Exception:
            pass

    def _on_close(self):
        """Мгновенно скрывает окно, освобождает замок экземпляра и останавливает службы."""
        if self._closing:
            return
        self._closing = True
        self._pipeline_cancelled = True
        try:
            self.withdraw()
        except Exception:
            pass
        release_single_instance()
        if self._quota_after_id is not None:
            try:
                self.after_cancel(self._quota_after_id)
            except Exception:
                pass
        if getattr(self, "_resize_job", None) is not None:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass
        process = self.current_process
        if process is not None and process.poll() is None:
            try:
                if sys.platform == "win32":
                    subprocess.run(
                        ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        timeout=2,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )
                else:
                    process.terminate()
            except Exception:
                pass
        try:
            stop_tunnel()
            stop_remote_server()
        except Exception:
            pass
        if process is not None:
            try:
                switch_to_pro_slot()
            except Exception:
                pass
        self.destroy()

    def _init_projects_state(self):
        self.projects_config_file = os.path.join(
            os.path.expanduser("~/.gemini"), "dual_agent_projects.json"
        )
        self.current_project_dir = APP_DIR
        self.recent_projects = []
        self.chat_names: dict[str, str] = {}
        if os.path.exists(self.projects_config_file):
            try:
                with open(self.projects_config_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                saved_dir = data.get("current_project_dir", "")
                if saved_dir and os.path.isdir(saved_dir):
                    self.current_project_dir = os.path.abspath(saved_dir)
                recents = data.get("recent_projects", [])
                self.recent_projects = [p for p in recents if isinstance(p, str) and os.path.isdir(p)]
                saved_names = data.get("chat_names", {})
                if isinstance(saved_names, dict):
                    self.chat_names = {os.path.abspath(k): str(v) for k, v in saved_names.items() if isinstance(k, str)}
            except Exception:
                pass

        self.recent_projects = self.recent_projects[:25]

    def _format_relative_time(self, timestamp: float) -> str:
        diff = max(0, time.time() - timestamp)
        if diff < 60:
            return "сейчас"
        if diff < 3600:
            return f"{int(diff // 60)}m"
        if diff < 86400:
            return f"{int(diff // 3600)}h"
        if diff < 2592000:
            return f"{int(diff // 86400)}d"
        return f"{int(diff // 2592000)}mo"

    def _get_project_meta(self, project_path: str) -> dict:
        name = os.path.basename(project_path) or project_path
        plan_path = os.path.join(project_path, "plan.json")
        goal = ""
        mtime = 0
        abs_p = os.path.abspath(project_path)

        if hasattr(self, "chat_names") and isinstance(self.chat_names, dict):
            custom_title = self.chat_names.get(abs_p, "").strip()
            if custom_title:
                goal = custom_title

        if os.path.exists(plan_path):
            try:
                mtime = os.path.getmtime(plan_path)
                if not goal:
                    with open(plan_path, "r", encoding="utf-8") as f:
                        plan = json.load(f)
                    goal = plan.get("project_goal", "").strip()
            except Exception:
                pass
        if not mtime:
            try:
                mtime = os.path.getmtime(project_path)
            except Exception:
                mtime = time.time()
        if not goal:
            mem = self.get_project_memory(project_path)
            hist = mem.get("history", [])
            if hist:
                goal = hist[-1].get("goal", "Рабочая область")
            else:
                goal = "Рабочая область (без задач)"
        return {
            "path": project_path,
            "name": name,
            "goal": goal,
            "mtime": mtime,
            "time_str": self._format_relative_time(mtime),
        }

    def _save_projects_state(self):
        try:
            os.makedirs(os.path.dirname(self.projects_config_file), exist_ok=True)
            data = {
                "current_project_dir": self.current_project_dir,
                "recent_projects": self.recent_projects[:25],
                "chat_names": getattr(self, "chat_names", {})
            }
            with open(self.projects_config_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def get_project_file(self, filename: str) -> str:
        return os.path.join(self.current_project_dir, filename)

    def _shorten_path(self, path: str, max_len: int = 34) -> str:
        if len(path) <= max_len:
            return path
        return "..." + path[-(max_len - 3):]

    # =========================================================================
    # ПАМЯТЬ ПРОЕКТА (PROJECT MEMORY SYSTEM)
    # =========================================================================
    def get_project_memory(self, project_dir: str = None) -> dict:
        target_dir = project_dir or self.current_project_dir
        mem_file = os.path.join(target_dir, "project_memory.json")
        default_data = {
            "project_name": os.path.basename(target_dir) or target_dir,
            "notes": "",
            "decisions": [],
            "history": []
        }
        if os.path.exists(mem_file):
            try:
                with open(mem_file, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    if isinstance(loaded, dict):
                        default_data.update(loaded)
            except Exception:
                pass
        return default_data

    def save_project_memory(self, notes: str, project_dir: str = None):
        target_dir = project_dir or self.current_project_dir
        mem_file = os.path.join(target_dir, "project_memory.json")
        data = self.get_project_memory(target_dir)
        data["notes"] = notes.strip()
        data["last_updated"] = time.strftime("%Y-%m-%d %H:%M")
        try:
            with open(mem_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            self.log(f"🧠 Память проекта сохранена: '{os.path.basename(target_dir)}'")
        except Exception as e:
            self.log(f"✖ Ошибка сохранения памяти проекта: {e}")

    def on_open_project_memory(self, project_dir: str = None):
        target_dir = project_dir or self.current_project_dir
        name = os.path.basename(target_dir) or target_dir
        dialog = self._create_modal_dialog(f"Память проекта: {name}", 560, 600)
        if dialog is None:
            return

        lbl_t = ctk.CTkLabel(
            dialog,
            text=f"🧠 Память проекта: {name}",
            font=self.font_header,
            text_color="#818cf8"
        )
        lbl_t.pack(anchor="w", padx=10, pady=(2, 2))

        lbl_desc = ctk.CTkLabel(
            dialog,
            text="Долгосрочный контекст, стек, правила и история задач проекта. "
                 "Архитектор, Воркер и Ревьюер автоматически учитывают эту память при работе.",
            font=self.font_label_muted,
            text_color=COLOR_TEXT_MUTED,
            wraplength=520,
            justify="left"
        )
        lbl_desc.pack(anchor="w", padx=10, pady=(0, 8))

        mem_data = self.get_project_memory(target_dir)

        # Поле заметок и правил проекта
        ctk.CTkLabel(
            dialog,
            text="Контекст и правила проекта (запоминаются нейросетями):",
            font=self.font_section,
            text_color=COLOR_TEXT_PRIMARY
        ).pack(anchor="w", padx=10, pady=(4, 2))

        txt_notes = ctk.CTkTextbox(
            dialog,
            height=140,
            font=self.font_body,
            fg_color=COLOR_INPUT_BG,
            border_width=1,
            border_color=COLOR_INPUT_BORDER,
            text_color=COLOR_TEXT_PRIMARY
        )
        txt_notes.pack(fill="x", padx=10, pady=(0, 8))
        current_notes = mem_data.get("notes", "")
        if current_notes:
            txt_notes.insert("1.0", current_notes)

        # История выполненных задач и решений
        ctk.CTkLabel(
            dialog,
            text="История выполненных решений и задач:",
            font=self.font_section,
            text_color=COLOR_TEXT_PRIMARY
        ).pack(anchor="w", padx=10, pady=(4, 2))

        history_scroll = ctk.CTkScrollableFrame(
            dialog,
            height=150,
            fg_color=COLOR_CARD_BG,
            border_width=1,
            border_color=COLOR_CARD_BORDER
        )
        history_scroll.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        history = mem_data.get("history", [])
        if not history:
            ctk.CTkLabel(
                history_scroll,
                text="История пока пуста. После успешного завершения задач цели автоматически сохраняются сюда.",
                font=self.font_label_muted,
                text_color=COLOR_TEXT_MUTED,
                wraplength=480,
                justify="left"
            ).pack(anchor="w", padx=8, pady=12)
        else:
            for item in reversed(history[-15:]):
                h_box = ctk.CTkFrame(history_scroll, fg_color="transparent")
                h_box.pack(fill="x", pady=2)
                st = item.get("status", "")
                st_color = COLOR_SUCCESS if st == "APPROVED" else COLOR_DANGER
                st_badge = "✔ Принято" if st == "APPROVED" else "✗ Отклонено"
                ctk.CTkLabel(
                    h_box,
                    text=f"● {item.get('goal', '')}",
                    font=self.font_label,
                    text_color=COLOR_TEXT_PRIMARY,
                    anchor="w",
                    wraplength=380,
                    justify="left"
                ).pack(side="left", fill="x", expand=True)
                ctk.CTkLabel(
                    h_box,
                    text=f"{st_badge} · {item.get('date', '')}",
                    font=ctk.CTkFont(size=10),
                    text_color=st_color
                ).pack(side="right")

        # Кнопки сохранения
        btn_row = ctk.CTkFrame(dialog, fg_color="transparent")
        btn_row.pack(fill="x", padx=10, pady=(4, 0))

        def _do_save():
            new_notes = txt_notes.get("1.0", "end")
            self.save_project_memory(new_notes, target_dir=target_dir)
            self._close_active_dialog(dialog)

        btn_save = ctk.CTkButton(
            btn_row,
            text="Сохранить память проекта",
            height=34,
            font=self.font_btn,
            fg_color="#10b981",
            hover_color="#059669",
            text_color="#07130f",
            command=_do_save
        )
        btn_save.pack(side="left", fill="x", expand=True, padx=(0, 6))

        def _do_clear_history():
            if messagebox.askyesno("Очистить историю", "Очистить историю выполненных задач этого проекта?", parent=self):
                data = self.get_project_memory(target_dir)
                data["history"] = []
                mem_file = os.path.join(target_dir, "project_memory.json")
                try:
                    with open(mem_file, "w", encoding="utf-8") as f:
                        json.dump(data, f, indent=2, ensure_ascii=False)
                    self._close_active_dialog(dialog)
                    self.on_open_project_memory(target_dir)
                except Exception:
                    pass

        btn_clr_hist = ctk.CTkButton(
            btn_row,
            text="Очистить историю",
            width=130,
            height=34,
            font=self.font_label,
            fg_color="#1c2130",
            hover_color="#282f44",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_MUTED,
            command=_do_clear_history
        )
        btn_clr_hist.pack(side="right")

    # =========================================================================
    # УДАЛЕНИЕ И ПЕРЕКЛЮЧЕНИЕ ПРОЕКТОВ, СМЕНА НАЗВАНИЯ ЧАТА
    # =========================================================================
    def set_chat_name(self, project_path: str, new_name: str) -> bool:
        """Сохраняет новое название чата/задачи в конфигурацию проектов и plan.json."""
        target_dir = os.path.abspath(project_path)
        new_name = new_name.strip()
        if not new_name:
            return False

        if not hasattr(self, "chat_names") or not isinstance(self.chat_names, dict):
            self.chat_names = {}
        self.chat_names[target_dir] = new_name
        self._save_projects_state()

        plan_file = os.path.join(target_dir, "plan.json")
        try:
            plan_data = {"project_goal": new_name, "tasks": []}
            if os.path.isfile(plan_file):
                with open(plan_file, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    if isinstance(loaded, dict):
                        loaded["project_goal"] = new_name
                        plan_data = loaded
            with open(plan_file, "w", encoding="utf-8") as f:
                json.dump(plan_data, f, indent=2, ensure_ascii=False)
        except Exception as exc:
            self.log(f"⚠ Ошибка обновления plan.json: {exc}")

        if os.path.abspath(self.current_project_dir) == target_dir:
            self.refresh_plan_view()

        self._render_projects_list()
        self.log(f"✔ Название чата для «{os.path.basename(target_dir)}» изменено на: «{new_name}»")
        return True

    def on_rename_chat(self, project_path: str = None):
        """Открывает встроенный оверлей для изменения названия чата / цели проекта."""
        target_dir = os.path.abspath(project_path or self.current_project_dir)
        meta = self._get_project_meta(target_dir)
        current_name = meta["name"]
        current_goal = meta["goal"]
        if current_goal in ("Рабочая область (без задач)", "Рабочая область"):
            current_goal = ""

        dialog = self._create_modal_dialog(f"Переименовать чат: {current_name}", 520, 240)
        if dialog is None:
            return

        lbl_desc = ctk.CTkLabel(
            dialog,
            text=f"Новое название чата / задачи для папки «{current_name}»:",
            font=self.font_label,
            text_color="#cbd5e1",
            anchor="w",
            justify="left"
        )
        lbl_desc.pack(fill="x", padx=16, pady=(6, 8))

        entry = ctk.CTkEntry(
            dialog,
            font=self.font_body,
            text_color=COLOR_TEXT_PRIMARY,
            fg_color=COLOR_INPUT_BG,
            border_color=COLOR_INPUT_BORDER,
            border_width=1,
            corner_radius=8,
            height=38
        )
        entry.pack(fill="x", padx=16, pady=(0, 16))
        entry.insert(0, current_goal)
        self.after(20, lambda: entry.focus_set() if entry.winfo_exists() else None)

        btn_row = ctk.CTkFrame(dialog, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=(0, 10))

        def _apply():
            val = entry.get().strip()
            if not val:
                messagebox.showwarning("Внимание", "Название чата не может быть пустым.", parent=self)
                return
            self._close_active_dialog()
            self.set_chat_name(target_dir, val)

        btn_save = ctk.CTkButton(
            btn_row,
            text="Сохранить",
            height=34,
            corner_radius=8,
            font=self.font_btn,
            fg_color=COLOR_ACCENT_PRIMARY,
            hover_color=COLOR_ACCENT_HOVER,
            text_color="#ffffff",
            command=_apply
        )
        btn_save.pack(side="right", padx=(8, 0))

        btn_cancel = ctk.CTkButton(
            btn_row,
            text="Отмена",
            height=34,
            width=90,
            corner_radius=8,
            font=self.font_btn,
            fg_color="#1e293b",
            hover_color="#334155",
            text_color="#94a3b8",
            command=self._close_active_dialog
        )
        btn_cancel.pack(side="right")

        entry.bind("<Return>", lambda _e: _apply())
        entry.bind("<Escape>", lambda _e: self._close_active_dialog())

    def _attach_project_context_menu(self, widget, target_path: str):
        target = getattr(widget, "_label", getattr(widget, "_frame", widget))
        def _popup(event):
            menu = tk.Menu(
                self,
                tearoff=0,
                bg="#181c26",
                fg="#e2e8f0",
                activebackground="#2563eb",
                activeforeground="#ffffff",
                bd=1,
                relief="solid",
                font=(FONT_FAMILY, 10)
            )
            menu.add_command(label="✏ Переименовать чат...", command=lambda: self.on_rename_chat(target_path))
            menu.add_command(label="🧠 Память проекта...", command=lambda: self.on_open_project_memory(target_path))
            menu.add_separator()
            menu.add_command(label="✕ Удалить из списка", command=lambda: self.remove_project(target_path))
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()

        try:
            target.bind("<Button-3>", _popup)
        except Exception:
            pass

    def remove_project(self, target_path: str):
        if self._is_pipeline_running():
            messagebox.showwarning("Внимание", "Сейчас выполняется проект. Сначала остановите его.")
            return
        target_path = os.path.abspath(target_path)
        name = os.path.basename(target_path) or target_path
        msg = (
            f"Убрать проект «{name}» из списка проектов студии?\n\n"
            f"Путь: {target_path}\n\n"
            "Файлы проекта на вашем диске затронуты НЕ будут."
        )
        if messagebox.askyesno("Удалить проект из списка", msg, parent=self):
            if target_path in self.recent_projects:
                self.recent_projects.remove(target_path)
            if os.path.abspath(self.current_project_dir) == target_path:
                if self.recent_projects:
                    self.switch_project(self.recent_projects[0])
                else:
                    self.current_project_dir = APP_DIR
                    self._save_projects_state()
                    self._render_projects_list()
                    self.refresh_plan_view()
                    self.refresh_qa_report()
                    self.refresh_review_report()
            else:
                self._save_projects_state()
                self._render_projects_list()
            self.log(f"🗑 Проект «{name}» убран из списка")

    def _render_projects_list(self):
        if not hasattr(self, "projects_list_frame"):
            return
        for widget in self.projects_list_frame.winfo_children():
            widget.destroy()

        valid_projects = [p for p in self.recent_projects if os.path.isdir(p)]
        if not valid_projects:
            lbl_empty = ctk.CTkLabel(
                self.projects_list_frame,
                text="Список проектов пуст.\nНажмите [+] чтобы добавить.",
                font=ctk.CTkFont(family=FONT_FAMILY, size=11),
                text_color="#64748b",
                justify="center"
            )
            lbl_empty.pack(fill="x", padx=4, pady=8)
            return

        for path in valid_projects:
            meta = self._get_project_meta(path)
            is_active = (os.path.abspath(path) == os.path.abspath(self.current_project_dir))

            item_box = ctk.CTkFrame(self.projects_list_frame, fg_color="transparent")
            item_box.pack(fill="x", pady=2)

            f_row = ctk.CTkFrame(item_box, fg_color="transparent")
            f_row.pack(fill="x", padx=4, pady=(1, 2))

            icon_col = "#60a5fa" if is_active else "#94a3b8"
            f_icon = ctk.CTkLabel(f_row, text="📁", font=self.font_label_muted, text_color=icon_col)
            f_icon.pack(side="left", padx=(0, 4))

            # Кнопка удаления проекта из списка
            btn_del = ctk.CTkButton(
                f_row,
                text="✕",
                width=20,
                height=18,
                corner_radius=4,
                font=self.font_micro_bold,
                fg_color="#181c26",
                hover_color="#451822",
                border_width=1,
                border_color="#2e2329",
                text_color="#f87171",
                command=lambda p=path: self.remove_project(p)
            )
            btn_del.pack(side="right", padx=(2, 0))

            # Кнопка переименования чата
            btn_ren = ctk.CTkButton(
                f_row,
                text="✏",
                width=22,
                height=18,
                corner_radius=4,
                font=self.font_xs,
                fg_color="#181c26",
                hover_color="#283548",
                border_width=1,
                border_color="#2e3850",
                text_color="#60a5fa",
                command=lambda p=path: self.on_rename_chat(p)
            )
            btn_ren.pack(side="right", padx=(2, 2))

            # Кнопка памяти проекта
            btn_mem = ctk.CTkButton(
                f_row,
                text="🧠",
                width=22,
                height=18,
                corner_radius=4,
                font=self.font_xs,
                fg_color="#181c26",
                hover_color="#27324d",
                border_width=1,
                border_color="#28334e",
                text_color="#a5b4fc",
                command=lambda p=path: self.on_open_project_memory(p)
            )
            btn_mem.pack(side="right", padx=(2, 2))

            short_name = meta["name"]
            if len(short_name) > 16:
                short_name = short_name[:14] + "..."
            f_title = ctk.CTkLabel(
                f_row,
                text=short_name,
                font=self.font_label_muted,
                text_color=icon_col,
                anchor="w"
            )
            f_title.pack(side="left", fill="x", expand=True)

            card_bg = "#161d2d" if is_active else "transparent"
            border_c = "#3b82f6" if is_active else COLOR_CARD_BORDER
            border_w = 1 if is_active else 0

            pill = ctk.CTkFrame(
                item_box,
                corner_radius=6,
                fg_color=card_bg,
                border_width=border_w,
                border_color=border_c
            )
            pill.pack(fill="x", padx=2, pady=(0, 2))

            raw_goal = meta["goal"]
            if len(raw_goal) > 24:
                disp_goal = raw_goal[:22] + "..."
            else:
                disp_goal = raw_goal

            goal_col = "#f8fafc" if is_active else "#94a3b8"
            time_col = "#93c5fd" if is_active else "#64748b"
            goal_font = self.font_body_bold if is_active else self.font_label

            lbl_g = ctk.CTkLabel(
                pill,
                text=disp_goal,
                font=goal_font,
                text_color=goal_col,
                anchor="w"
            )
            lbl_g.pack(side="left", fill="x", expand=True, padx=(8, 4), pady=5)

            lbl_t = ctk.CTkLabel(
                pill,
                text=meta["time_str"],
                font=self.font_xs,
                text_color=time_col
            )
            lbl_t.pack(side="right", padx=(0, 8), pady=5)

            def _bind_click(widget, target_path=path):
                widget.bind("<Button-1>", lambda _e: self.switch_project(target_path))

            for w in (item_box, f_row, f_icon, f_title, pill, lbl_g, lbl_t):
                _bind_click(w)
                self._attach_project_context_menu(w, path)

            # Двойной клик на плашку чата для быстрого переименования
            pill.bind("<Double-Button-1>", lambda _e, p=path: self.on_rename_chat(p))
            lbl_g.bind("<Double-Button-1>", lambda _e, p=path: self.on_rename_chat(p))

            if not is_active:
                def _on_enter(e, p=pill, g=lbl_g):
                    try:
                        p.configure(fg_color="#141a27")
                        g.configure(text_color="#cbd5e1")
                    except Exception:
                        pass

                def _on_leave(e, p=pill, g=lbl_g):
                    try:
                        p.configure(fg_color="transparent")
                        g.configure(text_color="#94a3b8")
                    except Exception:
                        pass

                for w in (item_box, f_row, pill, lbl_g, lbl_t):
                    w.bind("<Enter>", _on_enter)
                    w.bind("<Leave>", _on_leave)

    def switch_project(self, target_dir: str):
        if self._is_pipeline_running():
            messagebox.showwarning("Внимание", "Сейчас выполняется проект. Сначала остановите его.")
            return
        if not target_dir or not os.path.isdir(target_dir):
            return
        target_dir = os.path.abspath(target_dir)
        self.current_project_dir = target_dir
        if target_dir in self.recent_projects:
            self.recent_projects.remove(target_dir)
        self.recent_projects.insert(0, target_dir)
        self.recent_projects = self.recent_projects[:25]
        self._save_projects_state()
        self._render_projects_list()

        plan_path = self.get_project_file("plan.json")
        if not os.path.exists(plan_path):
            try:
                with open(plan_path, "w", encoding="utf-8") as f:
                    json.dump({"project_goal": "", "tasks": []}, f, indent=2)
            except Exception:
                pass

        self.refresh_plan_view()
        self.refresh_qa_report()
        self.refresh_review_report()
        try:
            if not remote_state.is_running:
                remote_state.reset()
        except Exception:
            pass
        proj_name = os.path.basename(self.current_project_dir) or self.current_project_dir
        self.log(f"📁 Активный проект переключен: '{proj_name}' ({self.current_project_dir})")

    def on_choose_project_dir(self):
        if self._is_pipeline_running():
            messagebox.showwarning("Внимание", "Сейчас выполняется проект. Сначала остановите его.")
            return

        dialog = self._create_modal_dialog("Добавить проект", 480, 280)
        if dialog is None:
            return

        lbl_t = ctk.CTkLabel(
            dialog,
            text="Добавить папку проекта",
            font=self.font_header,
            text_color=COLOR_TEXT_PRIMARY
        )
        lbl_t.pack(pady=(4, 2))

        lbl_sub = ctk.CTkLabel(
            dialog,
            text="Выберите рабочую папку через Проводник или вставьте путь:",
            font=self.font_label_muted,
            text_color=COLOR_TEXT_MUTED
        )
        lbl_sub.pack(pady=(0, 12))

        btn_browse = ctk.CTkButton(
            dialog,
            text="📂 Открыть Проводник Windows...",
            height=38,
            font=self.font_btn,
            fg_color=COLOR_ACCENT_PRIMARY,
            hover_color=COLOR_ACCENT_HOVER,
            command=lambda: self._browse_directory_native(dialog)
        )
        btn_browse.pack(fill="x", padx=14, pady=(0, 12))

        box_input = ctk.CTkFrame(dialog, fg_color=COLOR_CARD_BG, corner_radius=8, border_width=1, border_color=COLOR_CARD_BORDER)
        box_input.pack(fill="x", padx=14, pady=(0, 10))

        ctk.CTkLabel(box_input, text="Или указать путь вручную:", font=self.font_label, text_color=COLOR_TEXT_SECONDARY).pack(anchor="w", padx=10, pady=(8, 4))

        row_in = ctk.CTkFrame(box_input, fg_color="transparent")
        row_in.pack(fill="x", padx=10, pady=(0, 10))

        ent_path = ctk.CTkEntry(
            row_in,
            placeholder_text="Вставьте путь (например: C:\\Projects\\MyApp)...",
            height=34,
            font=self.font_body
        )
        ent_path.pack(side="left", fill="x", expand=True, padx=(0, 8))

        def _apply_manual_path():
            raw = ent_path.get().strip().strip('"').strip("'")
            if not raw:
                return
            if not os.path.exists(raw):
                msg = f"Папка не существует:\n{raw}\n\nСоздать новую папку по этому пути?"
                if messagebox.askyesno("Создание папки", msg, parent=self):
                    try:
                        os.makedirs(raw, exist_ok=True)
                    except Exception as e:
                        messagebox.showerror("Ошибка", f"Не удалось создать папку:\n{e}", parent=self)
                        return
                else:
                    return
            self._close_active_dialog(dialog)
            self.switch_project(raw)

        btn_ok = ctk.CTkButton(
            row_in,
            text="Добавить",
            width=84,
            height=34,
            font=self.font_btn,
            fg_color="#10b981",
            hover_color="#059669",
            text_color="#07130f",
            command=_apply_manual_path
        )
        btn_ok.pack(side="right")
        ent_path.bind("<Return>", lambda _e: _apply_manual_path())

    def _browse_directory_native(self, dialog=None):
        try:
            initial = os.path.dirname(self.current_project_dir) if os.path.exists(self.current_project_dir) else "C:\\"
            selected = filedialog.askdirectory(parent=self, initialdir=initial, title="Выберите рабочую папку проекта")
            if selected and os.path.isdir(selected):
                if dialog:
                    self._close_active_dialog(dialog)
                self.switch_project(selected)
        except Exception as e:
            self.log(f"✖ Ошибка диалога папки: {e}")

    def _create_modal_dialog(self, title: str, width: int, height: int):
        """Создает модальный диалог в виде встроенного оверлея прямо в главном окне (0 сторонних окон OS, 0 дубликатов в MyDock)."""
        now = time.time()
        last_t = getattr(self, "_last_modal_open_time", 0)
        if now - last_t < 0.35:
            return None
        self._last_modal_open_time = now

        if getattr(self, "_active_overlay", None) is not None:
            try:
                self._active_overlay.destroy()
            except Exception:
                pass
            self._active_overlay = None

        # Затемняющий слой поверх главного окна (лёгкий tk.Frame без тяжёлого полноэкранного Canvas)
        overlay = tk.Frame(self, bg="#080a10", bd=0, highlightthickness=0)
        self._active_overlay = overlay
        overlay.bind("<Button-1>", lambda e: self._close_active_dialog())

        # Центрированная модальная карточка
        card = ctk.CTkFrame(
            overlay,
            width=width,
            height=height,
            corner_radius=12,
            fg_color=COLOR_SIDEBAR,
            border_width=1,
            border_color="#2e3850"
        )
        card.place(relx=0.5, rely=0.5, anchor="center")
        card.pack_propagate(False)

        top_bar = ctk.CTkFrame(card, fg_color="transparent")
        top_bar.pack(fill="x", padx=16, pady=(12, 6))

        lbl_t = ctk.CTkLabel(top_bar, text=title, font=self.font_header, text_color=COLOR_TEXT_PRIMARY)
        lbl_t.pack(side="left")

        btn_x = ctk.CTkButton(
            top_bar,
            text="✕",
            width=28,
            height=28,
            font=self.font_body_bold,
            fg_color="#181c28",
            hover_color="#36171d",
            text_color="#94a3b8",
            command=self._close_active_dialog
        )
        btn_x.pack(side="right")

        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=(0, 14))

        def _reveal_overlay():
            if overlay.winfo_exists() and self._active_overlay is overlay:
                overlay.place(relx=0, rely=0, relwidth=1, relheight=1)
                overlay.update_idletasks()
                overlay.lift()

        self.after_idle(_reveal_overlay)
        return body

    def _close_active_dialog(self, dialog=None):
        """Безопасно закрывает активный модальный оверлей и освобождает ресурсы."""
        if getattr(self, "_active_overlay", None) is not None:
            try:
                self._active_overlay.destroy()
            except Exception:
                pass
            self._active_overlay = None

    # =========================================================================
    # 1. САЙДБАР: СТРОГАЯ СТАБИЛИЗАЦИЯ И ЧЕТКИЕ ШРИФТЫ
    # =========================================================================
    def _build_sidebar(self):
        self.sidebar = ctk.CTkScrollableFrame(
            self,
            width=282,
            corner_radius=0,
            fg_color=COLOR_SIDEBAR,
            border_width=0,
            scrollbar_fg_color=COLOR_SIDEBAR,
            scrollbar_button_color=COLOR_CARD_BORDER,
            scrollbar_button_hover_color=COLOR_ACCENT_PRIMARY,
        )
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        try:
            self.sidebar._parent_canvas.configure(bg=COLOR_SIDEBAR, highlightthickness=0)
        except Exception:
            pass

        logo_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        logo_frame.pack(fill="x", padx=20, pady=(24, 6))

        lbl_logo = ctk.CTkLabel(
            logo_frame,
            text="Dual Agent",
            font=self.font_header,
            text_color=COLOR_TEXT_PRIMARY
        )
        lbl_logo.pack(side="left")

        lbl_pro = ctk.CTkLabel(
            logo_frame,
            text="PRO v3",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color=COLOR_ACCENT_PRIMARY,
            corner_radius=6,
            text_color="#ffffff",
            padx=7,
            pady=2
        )
        lbl_pro.pack(side="left", padx=8)

        lbl_sub = ctk.CTkLabel(
            self.sidebar,
            text="Мультиагентный оркестратор\nTDD · Локальный QA · Аудит",
            font=self.font_label,
            text_color=COLOR_TEXT_MUTED,
            wraplength=220,
            justify="left"
        )
        lbl_sub.pack(anchor="w", padx=20, pady=(0, 16))

        sep1 = ctk.CTkFrame(self.sidebar, height=1, fg_color=COLOR_CARD_BORDER)
        sep1.pack(fill="x", padx=18, pady=4)

        # Секция: Роли нейросетей
        lbl_models = ctk.CTkLabel(
            self.sidebar,
            text="Роли нейросетей",
            font=self.font_section,
            text_color=COLOR_TEXT_PRIMARY
        )
        lbl_models.pack(anchor="w", padx=18, pady=(8, 4))

        # Архитектор
        lbl_arch = ctk.CTkLabel(
            self.sidebar,
            text="Архитектор (ТЗ и структура):",
            font=self.font_label,
            text_color=COLOR_TEXT_MUTED
        )
        lbl_arch.pack(anchor="w", padx=18, pady=(2, 1))

        self.opt_architect = ctk.CTkOptionMenu(
            self.sidebar,
            values=[label for _, label, _ in ARCHITECT_OPTIONS],
            height=30,
            font=self.font_body,
            dropdown_font=self.font_body,
            fg_color=COLOR_CARD_BG,
            button_color="#1d2638",
            button_hover_color="#28354f",
            dropdown_fg_color=COLOR_CARD_BG,
            dropdown_hover_color="#1d2638",
            text_color=COLOR_TEXT_PRIMARY,
            command=lambda _v: self._sync_workflow_labels(),
        )
        self.opt_architect.set(DEFAULT_ARCHITECT_LABEL)
        self.opt_architect.pack(fill="x", padx=16, pady=(0, 6))

        # Воркер
        lbl_work = ctk.CTkLabel(
            self.sidebar,
            text="Воркер (Написание кода):",
            font=self.font_label,
            text_color=COLOR_TEXT_MUTED
        )
        lbl_work.pack(anchor="w", padx=16, pady=(2, 1))

        self.opt_worker = ctk.CTkOptionMenu(
            self.sidebar,
            values=[label for _, label, _ in WORKER_OPTIONS],
            height=32,
            font=self.font_body,
            dropdown_font=self.font_body,
            fg_color=COLOR_CARD_BG,
            button_color=COLOR_CARD_BORDER,
            button_hover_color=COLOR_CARD_HOVER,
            dropdown_fg_color=COLOR_CARD_BG,
            text_color=COLOR_TEXT_PRIMARY,
            command=lambda _v: self._sync_workflow_labels(),
        )
        self.opt_worker.set(DEFAULT_WORKER_LABEL)
        self.opt_worker.pack(fill="x", padx=16, pady=(0, 8))

        lbl_qa = ctk.CTkLabel(
            self.sidebar,
            text="Проверка результата (без ИИ):",
            font=self.font_label,
            text_color=COLOR_TEXT_MUTED
        )
        lbl_qa.pack(anchor="w", padx=18, pady=(2, 1))

        self.qa_badge = ctk.CTkLabel(
            self.sidebar,
            text="Локальный unittest",
            height=34,
            corner_radius=7,
            anchor="w",
            padx=12,
            font=self.font_body,
            fg_color=COLOR_CARD_BG,
            text_color=COLOR_TEXT_PRIMARY
        )
        self.qa_badge.pack(fill="x", padx=18, pady=(0, 8))

        # Ревьюер
        lbl_rev = ctk.CTkLabel(
            self.sidebar,
            text="Ревьюер (Аудит и контроль):",
            font=self.font_label,
            text_color=COLOR_TEXT_MUTED
        )
        lbl_rev.pack(anchor="w", padx=18, pady=(2, 1))

        self.opt_reviewer = ctk.CTkOptionMenu(
            self.sidebar,
            values=[label for _, label, _ in REVIEWER_OPTIONS],
            height=30,
            font=self.font_body,
            dropdown_font=self.font_body,
            fg_color=COLOR_CARD_BG,
            button_color="#1d2638",
            button_hover_color="#28354f",
            dropdown_fg_color=COLOR_CARD_BG,
            text_color=COLOR_TEXT_PRIMARY,
            command=lambda _v: self._sync_workflow_labels(),
        )
        self.opt_reviewer.set(DEFAULT_REVIEWER_LABEL)
        self.opt_reviewer.pack(fill="x", padx=16, pady=(0, 8))

        sep2 = ctk.CTkFrame(self.sidebar, height=1, fg_color=COLOR_CARD_BORDER)
        sep2.pack(fill="x", padx=16, pady=4)

        rem_title = ctk.CTkLabel(
            self.sidebar,
            text="Удалённый доступ",
            font=self.font_section,
            text_color=COLOR_TEXT_PRIMARY
        )
        rem_title.pack(anchor="w", padx=16, pady=(10, 4))

        self.switch_remote = ctk.CTkSwitch(
            self.sidebar,
            text="Локальный веб-пульт",
            font=self.font_body,
            text_color=COLOR_TEXT_SECONDARY,
            progress_color=COLOR_ACCENT_PRIMARY,
            command=self.on_toggle_remote
        )
        self.switch_remote.select()
        self.switch_remote.pack(anchor="w", padx=16, pady=(2, 4))

        self.lbl_remote_url = ctk.CTkLabel(
            self.sidebar,
            text="○ Подключение к локальной сети",
            font=self.font_label_muted,
            text_color=COLOR_TEXT_MUTED,
            wraplength=245,
            justify="left"
        )
        self.lbl_remote_url.pack(anchor="w", padx=16, pady=(0, 8))

        remote_btn_row = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        remote_btn_row.pack(fill="x", padx=16, pady=(0, 8))
        remote_btn_row.grid_columnconfigure(0, weight=1)
        remote_btn_row.grid_columnconfigure(1, weight=0)
        remote_btn_row.grid_columnconfigure(2, weight=0)

        button_style = {
            "height": 34,
            "corner_radius": 8,
            "font": self.font_label,
            "fg_color": COLOR_CARD_BG,
            "hover_color": COLOR_CARD_HOVER,
            "border_width": 1,
            "border_color": COLOR_CARD_BORDER,
            "text_color": COLOR_TEXT_PRIMARY,
        }
        self.btn_open_remote = ctk.CTkButton(
            remote_btn_row, text="Открыть", command=self.on_open_remote_browser, **button_style
        )
        self.btn_open_remote.grid(row=0, column=0, sticky="ew", padx=(0, 4))

        self.btn_qr_remote = ctk.CTkButton(
            remote_btn_row, text="QR", width=44, command=self.on_show_qr_dialog, **button_style
        )
        self.btn_qr_remote.grid(row=0, column=1, padx=(0, 4))

        self.btn_copy_remote = ctk.CTkButton(
            remote_btn_row, text="URL", width=48, command=self.on_copy_remote_url, **button_style
        )
        self.btn_copy_remote.grid(row=0, column=2)

        self.btn_firewall = ctk.CTkButton(
            self.sidebar,
            text="Разрешить порт в Windows",
            command=self.on_open_firewall,
            **button_style,
        )
        self.btn_firewall.pack(fill="x", padx=16, pady=(0, 10))

        sep3 = ctk.CTkFrame(self.sidebar, height=1, fg_color=COLOR_CARD_BORDER)
        sep3.pack(fill="x", padx=18, pady=6)

        # Секция Projects (в точном стиле Antigravity)
        proj_hdr = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        proj_hdr.pack(fill="x", padx=16, pady=(10, 4))

        lbl_proj_title = ctk.CTkLabel(
            proj_hdr,
            text="Projects",
            font=self.font_section,
            text_color=COLOR_TEXT_PRIMARY
        )
        lbl_proj_title.pack(side="left")

        btn_add_proj = ctk.CTkButton(
            proj_hdr,
            text="＋",
            width=26,
            height=24,
            corner_radius=6,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            fg_color="#1a202c",
            hover_color="#2d3748",
            border_width=1,
            border_color=COLOR_CARD_BORDER,
            text_color="#93c5fd",
            command=self.on_choose_project_dir
        )
        btn_add_proj.pack(side="right", padx=(4, 0))

        btn_refresh_proj = ctk.CTkButton(
            proj_hdr,
            text="↻",
            width=26,
            height=24,
            corner_radius=6,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            fg_color="#1a202c",
            hover_color="#2d3748",
            border_width=1,
            border_color=COLOR_CARD_BORDER,
            text_color="#94a3b8",
            command=self._render_projects_list
        )
        btn_refresh_proj.pack(side="right")

        # Контейнер списка проектов (в стиле Antigravity)
        self.projects_list_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        self.projects_list_frame.pack(fill="x", padx=14, pady=(2, 6))
        self._render_projects_list()

        # Кнопки действий
        self.btn_choose_folder = ctk.CTkButton(
            self.sidebar, text="📁 Выбрать папку...", command=self.on_choose_project_dir, **button_style
        )
        self.btn_choose_folder.pack(fill="x", padx=16, pady=2)

        self.btn_new = ctk.CTkButton(
            self.sidebar, text="➕ Новый проект...", command=self.on_new_project, **button_style
        )
        self.btn_new.pack(fill="x", padx=16, pady=2)

        self.btn_open_folder = ctk.CTkButton(
            self.sidebar, text="↗ Открыть папку", command=self.on_open_folder, **button_style
        )
        self.btn_open_folder.pack(fill="x", padx=16, pady=2)

        self.btn_copy_log = ctk.CTkButton(
            self.sidebar, text="Скопировать журнал", command=self.on_copy_log, **button_style
        )
        self.btn_copy_log.pack(fill="x", padx=16, pady=2)

        self.btn_clear_log = ctk.CTkButton(
            self.sidebar, text="Очистить журнал", command=self.on_clear_log, **button_style
        )
        self.btn_clear_log.pack(fill="x", padx=16, pady=2)

        footer_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        footer_frame.pack(fill="x", padx=18, pady=16)
        lbl_footer = ctk.CTkLabel(
            footer_frame,
            text="TDD · QA · Независимый аудит",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10),
            text_color=COLOR_TEXT_MUTED
        )
        lbl_footer.pack()

    def _on_window_configure(self, event):
        if event.widget is self:
            new_size = (event.width, event.height)
            if getattr(self, "_last_win_size", None) == new_size:
                return
            self._last_win_size = new_size
            if hasattr(self, "_resize_job") and self._resize_job is not None:
                try:
                    self.after_cancel(self._resize_job)
                except Exception:
                    pass
            self._resize_job = self.after(70, self._apply_compact_layout)

    def _apply_compact_layout(self):
        """На низких окнах сохраняет рабочую область, скрывая вторичные детали."""
        try:
            state = self.state()
        except Exception:
            state = "normal"
        cur_h = self.winfo_height()
        if state == "withdrawn" or cur_h <= 1:
            cur_h = getattr(self, "_target_height", 900)
        compact = cur_h < 800
        if compact == getattr(self, "_compact_layout", None):
            return
        self._compact_layout = compact

        for card in self.slot_ui_cards:
            if compact:
                card["quota_box"].pack_forget()
            else:
                card["quota_box"].pack(
                    before=card["btn_panel"], fill="x", padx=10, pady=(0, 8)
                )

        for step in self.step_widgets:
            if compact:
                step["agent"].pack_forget()
            else:
                step["agent"].pack(
                    before=step["status"], anchor="w", padx=12, pady=(0, 2)
                )

        if compact:
            self.progress_bar.pack_forget()
        else:
            self.progress_bar.pack(fill="x", padx=16, pady=(6, 12))

    # =========================================================================
    # 2. ОСНОВНАЯ ОБЛАСТЬ: СЛОТЫ, ТРЕКЕР, ТАБЫ И ЗАПУСК
    # =========================================================================
    def _build_main_area(self):
        self.main_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.main_frame.grid(row=0, column=1, sticky="nsew", padx=22, pady=20)

        self.main_frame.grid_columnconfigure(0, weight=1)
        self.main_frame.grid_rowconfigure(0, weight=0)
        self.main_frame.grid_rowconfigure(1, weight=0)
        self.main_frame.grid_rowconfigure(2, weight=1)
        self.main_frame.grid_rowconfigure(3, weight=0, minsize=56)

        # 1. ПАНЕЛЬ СЛОТОВ АККАУНТОВ GEMINI (Создаем каркас один раз)
        self.accounts_box = ctk.CTkFrame(self.main_frame, fg_color="transparent")
        self.accounts_box.grid(row=0, column=0, sticky="ew", pady=(0, 14))

        acc_header = ctk.CTkFrame(self.accounts_box, fg_color="transparent")
        acc_header.pack(fill="x", pady=(0, 10))

        lbl_acc_title = ctk.CTkLabel(
            acc_header,
            text="Аккаунты и лимиты",
            font=self.font_header,
            text_color=COLOR_TEXT_PRIMARY
        )
        lbl_acc_title.pack(side="left")

        btn_quota_info = ctk.CTkButton(
            acc_header,
            text="Сводка лимитов",
            width=128,
            height=32,
            corner_radius=8,
            font=self.font_btn_sm,
            fg_color=COLOR_CARD_BG,
            hover_color=COLOR_CARD_HOVER,
            border_width=1,
            border_color=COLOR_CARD_BORDER,
            text_color=COLOR_TEXT_SECONDARY,
            command=self.show_quota_inspector
        )
        btn_quota_info.pack(side="right", padx=(6, 0))

        self.btn_refresh_quotas = ctk.CTkButton(
            acc_header,
            text="↻",
            width=34,
            height=32,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            fg_color=COLOR_CARD_BG,
            hover_color=COLOR_CARD_HOVER,
            border_width=1,
            border_color=COLOR_CARD_BORDER,
            text_color=COLOR_TEXT_SECONDARY,
            command=self.on_refresh_live_quotas,
        )
        self.btn_refresh_quotas.pack(side="right", padx=(6, 0))

        btn_rotate = ctk.CTkButton(
            acc_header,
            text="Сменить аккаунт",
            width=138,
            height=32,
            corner_radius=8,
            font=self.font_btn_sm,
            fg_color=COLOR_CARD_BG,
            hover_color=COLOR_CARD_HOVER,
            border_width=1,
            border_color=COLOR_CARD_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            command=self.on_rotate
        )
        btn_rotate.pack(side="right")

        self.accounts_container = ctk.CTkFrame(self.accounts_box, fg_color="transparent")
        self.accounts_container.pack(fill="x")

        self.slot_ui_cards = []
        for s in range(1, 5):
            card = ctk.CTkFrame(
                self.accounts_container,
                corner_radius=12,
                border_width=1,
                border_color=COLOR_CARD_BORDER,
                fg_color=COLOR_CARD_BG
            )
            card.pack(side="left", padx=5, fill="both", expand=True)

            top_line = ctk.CTkFrame(card, fg_color="transparent")
            top_line.pack(fill="x", padx=12, pady=(10, 0))

            lbl_title = ctk.CTkLabel(
                top_line,
                text=f"Слот #{s} (PRO)" if s == 4 else f"Слот #{s}",
                font=self.font_title,
                text_color=COLOR_TEXT_PRIMARY
            )
            lbl_title.pack(side="left")

            lbl_badge = ctk.CTkLabel(
                top_line,
                text="○ Свободен",
                font=self.font_badge,
                text_color=COLOR_TEXT_MUTED
            )
            lbl_badge.pack(side="right")

            acc_row = ctk.CTkFrame(card, fg_color="transparent")
            acc_row.pack(fill="x", padx=12, pady=(6, 8))

            lbl_avatar = ctk.CTkLabel(
                acc_row,
                text="•",
                width=30,
                height=30,
                corner_radius=15,
                fg_color=COLOR_CARD_HOVER,
                font=self.font_badge,
                text_color=COLOR_ACCENT_PRIMARY
            )
            lbl_avatar.pack(side="left", padx=(0, 8))

            lbl_name = ctk.CTkLabel(
                acc_row,
                text="Аккаунт не привязан",
                font=self.font_label,
                text_color=COLOR_TEXT_MUTED,
                anchor="w",
                justify="left",
                wraplength=0,
                height=26,
            )
            lbl_name.pack(side="left", fill="x", expand=True)

            quota_box = ctk.CTkFrame(card, fg_color=COLOR_INPUT_BG, corner_radius=9, border_width=1, border_color=COLOR_CARD_BORDER)
            quota_box.pack(fill="x", padx=10, pady=(0, 8))

            # 5-часовой лимит
            row_5h = ctk.CTkFrame(quota_box, fg_color="transparent")
            row_5h.pack(fill="x", padx=10, pady=(5, 1))

            lbl_5h_caption = ctk.CTkLabel(
                row_5h,
                text="5-часовой лимит:",
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
                text_color=COLOR_TEXT_SECONDARY
            )
            lbl_5h_caption.pack(side="left")

            lbl_5h_val = ctk.CTkLabel(
                row_5h,
                text="100%",
                font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
                text_color=COLOR_SUCCESS
            )
            lbl_5h_val.pack(side="right")

            bar_5h = ctk.CTkProgressBar(
                quota_box,
                height=6,
                corner_radius=3,
                progress_color=COLOR_SUCCESS,
                fg_color="#181d2a"
            )
            bar_5h.pack(fill="x", padx=10, pady=(1, 3))
            bar_5h.set(1.0)

            # Недельный лимит
            row_week = ctk.CTkFrame(quota_box, fg_color="transparent")
            row_week.pack(fill="x", padx=10, pady=(2, 1))

            lbl_week_caption = ctk.CTkLabel(
                row_week,
                text="Недельный лимит:",
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
                text_color=COLOR_TEXT_SECONDARY
            )
            lbl_week_caption.pack(side="left")

            lbl_week_val = ctk.CTkLabel(
                row_week,
                text="100%",
                font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
                text_color=COLOR_SUCCESS
            )
            lbl_week_val.pack(side="right")

            bar_week = ctk.CTkProgressBar(
                quota_box,
                height=6,
                corner_radius=3,
                progress_color=COLOR_SUCCESS,
                fg_color="#181d2a"
            )
            bar_week.pack(fill="x", padx=10, pady=(1, 4))
            bar_week.set(1.0)

            lbl_quota_hint = ctk.CTkLabel(
                quota_box,
                text="100% доступно • Flash High",
                font=ctk.CTkFont(family=FONT_FAMILY, size=10),
                text_color=COLOR_TEXT_MUTED,
                anchor="w"
            )
            lbl_quota_hint.pack(fill="x", padx=10, pady=(0, 6))

            btn_panel = ctk.CTkFrame(card, fg_color="transparent")
            btn_panel.pack(fill="x", padx=10, pady=(0, 10))

            btn_primary = ctk.CTkButton(
                btn_panel,
                text="+ Привязать",
                height=30,
                font=self.font_btn,
                fg_color="#181c28",
                hover_color="#242c3f",
                border_width=1,
                border_color="#272e42",
                text_color=COLOR_TEXT_PRIMARY
            )
            btn_primary.pack(side="left", fill="x", expand=True, padx=(0, 6))

            btn_menu = ctk.CTkButton(
                btn_panel,
                text="⚙",
                width=32,
                height=30,
                font=ctk.CTkFont(family=FONT_FAMILY, size=13),
                fg_color="#181c28",
                hover_color="#242c3f",
                border_width=1,
                border_color="#272e42",
                text_color=COLOR_TEXT_SECONDARY
            )
            btn_menu.pack(side="right")

            self.slot_ui_cards.append({
                "slot": s,
                "frame": card,
                "title": lbl_title,
                "badge": lbl_badge,
                "avatar": lbl_avatar,
                "name": lbl_name,
                "val_5h": lbl_5h_val,
                "bar_5h": bar_5h,
                "val_week": lbl_week_val,
                "bar_week": bar_week,
                "quota_hint": lbl_quota_hint,
                "quota_box": quota_box,
                "btn_panel": btn_panel,
                "btn_primary": btn_primary,
                "btn_menu": btn_menu
            })

        # 2. ТРЕКЕР ЭТАПОВ КОНВЕЙЕРА (STEP PROGRESS)
        self.steps_frame = ctk.CTkFrame(
            self.main_frame,
            fg_color=COLOR_SIDEBAR,
            corner_radius=14,
            border_width=1,
            border_color=COLOR_CARD_BORDER,
        )
        self.steps_frame.grid(row=1, column=0, sticky="ew", pady=(0, 14))

        steps_top = ctk.CTkFrame(self.steps_frame, fg_color="transparent")
        steps_top.pack(fill="x", padx=16, pady=(12, 8))

        lbl_pipe_title = ctk.CTkLabel(
            steps_top,
            text="Ход работы",
            font=self.font_section,
            text_color=COLOR_TEXT_PRIMARY
        )
        lbl_pipe_title.pack(side="left")

        self.status_badge = ctk.CTkLabel(
            steps_top,
            text="● Готов к запуску",
            font=self.font_badge,
            text_color=COLOR_TEXT_MUTED
        )
        self.status_badge.pack(side="right")

        self.steps_grid = ctk.CTkFrame(self.steps_frame, fg_color="transparent")
        self.steps_grid.pack(fill="x", padx=10)
        for col in range(4):
            self.steps_grid.grid_columnconfigure(col, weight=1)

        self.step_widgets = []
        step_names = [
            ("01", "План", DEFAULT_ARCHITECT_LABEL),
            ("02", "Реализация", DEFAULT_WORKER_LABEL),
            ("03", "Проверка", "unittest (локально)"),
            ("04", "Аудит", DEFAULT_REVIEWER_LABEL),
        ]

        for idx, (num, title, agent) in enumerate(step_names):
            box = ctk.CTkFrame(
                self.steps_grid,
                corner_radius=10,
                fg_color=COLOR_CARD_BG,
                border_width=1,
                border_color=COLOR_CARD_BORDER
            )
            box.grid(row=0, column=idx, padx=5, pady=4, sticky="ew")

            top_row = ctk.CTkFrame(box, fg_color="transparent")
            top_row.pack(fill="x", padx=12, pady=(10, 3))

            pill = ctk.CTkLabel(
                top_row,
                text=num,
                font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
                fg_color=COLOR_CARD_HOVER,
                corner_radius=6,
                text_color=COLOR_ACCENT_PRIMARY,
                padx=6,
                pady=2
            )
            pill.pack(side="left", padx=(0, 8))

            t_lbl = ctk.CTkLabel(top_row, text=title, font=self.font_body_bold, text_color=COLOR_TEXT_PRIMARY)
            t_lbl.pack(side="left")

            a_lbl = ctk.CTkLabel(box, text=agent, font=self.font_label_muted, text_color=COLOR_TEXT_MUTED)
            a_lbl.pack(anchor="w", padx=12, pady=(0, 2))

            s_lbl = ctk.CTkLabel(box, text="○ Ожидание", font=self.font_badge, text_color=COLOR_TEXT_MUTED)
            s_lbl.pack(anchor="w", padx=12, pady=(0, 10))

            self.step_widgets.append({"frame": box, "title": t_lbl, "agent": a_lbl, "status": s_lbl})

        self.progress_bar = ctk.CTkProgressBar(
            self.steps_frame,
            height=5,
            corner_radius=3,
            progress_color=COLOR_ACCENT_PRIMARY,
            fg_color=COLOR_CARD_BORDER,
        )
        self.progress_bar.pack(fill="x", padx=16, pady=(6, 12))
        self.progress_bar.set(0.0)

        # 3. ТАБВЬЮ
        self.tabview = ctk.CTkTabview(
            self.main_frame,
            corner_radius=14,
            border_width=1,
            border_color=COLOR_CARD_BORDER,
            fg_color=COLOR_SIDEBAR,
            segmented_button_selected_color=COLOR_ACCENT_PRIMARY,
            segmented_button_selected_hover_color=COLOR_ACCENT_HOVER,
            segmented_button_fg_color=COLOR_BG_DARK,
            segmented_button_unselected_color=COLOR_BG_DARK,
            segmented_button_unselected_hover_color=COLOR_CARD_HOVER,
        )
        self.tabview.grid(row=2, column=0, sticky="nsew", pady=(0, 12))

        self.tab_console = self.tabview.add(TAB_CONSOLE)
        self.tab_plan = self.tabview.add(TAB_PLAN)
        self.tab_qa = self.tabview.add(TAB_QA)
        self.tab_review = self.tabview.add(TAB_REVIEW)
        self.tab_remote = self.tabview.add(TAB_REMOTE)

        self.tabview.configure(command=self._on_tab_changed)

        # Консоль монтируется сразу
        self.tab_console.grid_columnconfigure(0, weight=1)
        self.tab_console.grid_rowconfigure(0, weight=0)
        self.tab_console.grid_rowconfigure(1, weight=1)

        self.console_toolbar = ctk.CTkFrame(self.tab_console, fg_color="transparent", height=32)
        self.console_toolbar.grid(row=0, column=0, sticky="ew", padx=4, pady=(2, 4))

        self.btn_autoscroll = ctk.CTkButton(
            self.console_toolbar,
            text="⬇ Автоскролл: ВКЛ",
            width=140,
            height=28,
            corner_radius=6,
            fg_color=COLOR_ACCENT_PRIMARY,
            hover_color="#1d4ed8",
            font=self.font_label,
            text_color="#ffffff",
            command=self.on_toggle_autoscroll,
        )
        self.btn_autoscroll.pack(side="left", padx=(0, 6))

        self.btn_scroll_bottom = ctk.CTkButton(
            self.console_toolbar,
            text="В самый низ ⬇",
            width=110,
            height=28,
            corner_radius=6,
            fg_color=COLOR_CARD_BG,
            hover_color=COLOR_CARD_HOVER,
            border_width=1,
            border_color=COLOR_CARD_BORDER,
            font=self.font_label,
            text_color=COLOR_TEXT_PRIMARY,
            command=self.on_scroll_bottom,
        )
        self.btn_scroll_bottom.pack(side="left", padx=(0, 6))

        self.console = ctk.CTkTextbox(
            self.tab_console,
            font=self.font_code,
            corner_radius=8,
            fg_color=COLOR_CONSOLE_BG,
            text_color="#e2e8f0"
        )
        self.console.grid(row=1, column=0, sticky="nsew", padx=4, pady=(0, 4))
        self.attach_context_menu(self.console, is_editable=False)

        def _on_console_wheel(event):
            delta = getattr(event, "delta", 0)
            if delta > 0:  # scrolling UP
                if getattr(self, "autoscroll_enabled", True):
                    self.autoscroll_enabled = False
                    self._update_autoscroll_ui()

        try:
            self.console._textbox.bind("<MouseWheel>", _on_console_wheel, add="+")
            self.console._textbox.bind("<Button-4>", _on_console_wheel, add="+")
        except Exception:
            pass
        self._print_welcome_banner()

        # 4. НИЖНЯЯ ПАНЕЛЬ ЗАПУСКА (Строго фиксированная высота, предотвращающая сплющивание)
        self.input_frame = ctk.CTkFrame(self.main_frame, fg_color="transparent", height=56)
        self.input_frame.grid(row=3, column=0, sticky="ew")
        self.input_frame.grid_propagate(False)

        self.btn_clear_input = ctk.CTkButton(
            self.input_frame,
            text="Очистить",
            width=90,
            height=46,
            corner_radius=10,
            fg_color=COLOR_CARD_BG,
            hover_color=COLOR_CARD_HOVER,
            border_width=1,
            border_color=COLOR_CARD_BORDER,
            font=self.font_label,
            text_color=COLOR_TEXT_SECONDARY,
            command=lambda: self.entry_goal.delete(0, "end")
        )
        self.btn_clear_input.pack(side="left", padx=(0, 10))

        self.entry_goal = GoalTextbox(
            self.input_frame,
            placeholder_text="Опишите задачу: что нужно разработать или исправить...",
            height=46,
            corner_radius=10,
            fg_color=COLOR_INPUT_BG,
            border_color=COLOR_INPUT_BORDER,
            border_width=1,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.font_body,
            wrap="word",
            on_submit=self.on_start
        )
        self.entry_goal.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.attach_context_menu(self.entry_goal, is_editable=True)

        self.btn_stop = ctk.CTkButton(
            self.input_frame,
            text="Остановить",
            height=46,
            width=112,
            corner_radius=10,
            font=self.font_btn,
            fg_color=COLOR_CARD_BG,
            border_color=COLOR_CARD_BORDER,
            border_width=1,
            text_color=COLOR_TEXT_MUTED,
            state="disabled",
            command=self.on_stop
        )
        self.btn_stop.pack(side="right")

        self.btn_start = ctk.CTkButton(
            self.input_frame,
            text="Запустить проект",
            height=46,
            width=170,
            corner_radius=10,
            font=self.font_btn,
            fg_color="#10b981",
            hover_color="#059669",
            text_color="#07130f",
            command=self.on_start
        )
        self.btn_start.pack(side="right", padx=(0, 10))

    def _build_secondary_tabs(self):
        if self._secondary_tabs_built:
            return
        self._secondary_tabs_built = True

        # Вкладка Плана
        self.tab_plan.grid_columnconfigure(0, weight=1)
        self.tab_plan.grid_rowconfigure(1, weight=1)

        plan_top = ctk.CTkFrame(self.tab_plan, fg_color="transparent")
        plan_top.grid(row=0, column=0, sticky="ew", padx=6, pady=6)
        self.lbl_plan_goal = ctk.CTkLabel(
            plan_top,
            text="Цель: не задана (введите задачу в поле внизу)",
            font=self.font_body_bold,
            text_color=COLOR_TEXT_PRIMARY
        )
        self.lbl_plan_goal.pack(side="left")
        self.lbl_plan_goal.bind("<Double-Button-1>", lambda _e: self.on_rename_chat(self.current_project_dir))

        btn_clean_plan = ctk.CTkButton(
            plan_top,
            text="Очистить",
            width=90,
            height=26,
            font=self.font_label,
            fg_color="#1c2130",
            hover_color="#282f44",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_SECONDARY,
            command=self.on_clean_plan
        )
        btn_clean_plan.pack(side="right", padx=(6, 0))

        btn_rename_chat = ctk.CTkButton(
            plan_top,
            text="✏ Переименовать",
            width=120,
            height=26,
            font=self.font_label,
            fg_color="#1c2130",
            hover_color="#283548",
            border_width=1,
            border_color="#28354e",
            text_color="#60a5fa",
            command=lambda: self.on_rename_chat(self.current_project_dir)
        )
        btn_rename_chat.pack(side="right", padx=(6, 0))

        btn_refresh_plan = ctk.CTkButton(
            plan_top,
            text="Обновить",
            width=90,
            height=26,
            font=self.font_label,
            fg_color="#1c2130",
            hover_color="#282f44",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_SECONDARY,
            command=self.refresh_plan_view
        )
        btn_refresh_plan.pack(side="right")

        self.plan_textbox = ctk.CTkTextbox(
            self.tab_plan,
            font=self.font_code,
            corner_radius=8,
            fg_color=COLOR_CONSOLE_BG,
            text_color="#cbd5e1"
        )
        self.plan_textbox.grid(row=1, column=0, sticky="nsew", padx=4, pady=4)
        self.attach_context_menu(self.plan_textbox, is_editable=False)

        # Вкладка QA Тестировщика
        self.tab_qa.grid_columnconfigure(0, weight=1)
        self.tab_qa.grid_rowconfigure(1, weight=1)

        qa_top = ctk.CTkFrame(self.tab_qa, fg_color="transparent")
        qa_top.grid(row=0, column=0, sticky="ew", padx=6, pady=6)

        self.lbl_qa_verdict = ctk.CTkLabel(
            qa_top,
            text="ВЕРДИКТ: ОЖИДАНИЕ ЗАПУСКА",
            font=self.font_body_bold,
            text_color=COLOR_TEXT_MUTED
        )
        self.lbl_qa_verdict.pack(side="left")

        btn_refresh_qa = ctk.CTkButton(
            qa_top,
            text="Обновить",
            width=90,
            height=26,
            font=self.font_label,
            fg_color="#1c2130",
            hover_color="#282f44",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_SECONDARY,
            command=self.refresh_qa_report
        )
        btn_refresh_qa.pack(side="right")

        self.qa_textbox = ctk.CTkTextbox(
            self.tab_qa,
            font=self.font_code,
            corner_radius=8,
            fg_color=COLOR_CONSOLE_BG,
            text_color="#cbd5e1"
        )
        self.qa_textbox.grid(row=1, column=0, sticky="nsew", padx=4, pady=4)
        self.attach_context_menu(self.qa_textbox, is_editable=False)

        # Вкладка Ревьюера
        self.tab_review.grid_columnconfigure(0, weight=1)
        self.tab_review.grid_rowconfigure(1, weight=1)

        rev_top = ctk.CTkFrame(self.tab_review, fg_color="transparent")
        rev_top.grid(row=0, column=0, sticky="ew", padx=6, pady=6)

        self.lbl_review_verdict = ctk.CTkLabel(
            rev_top,
            text="ВЕРДИКТ: ОЖИДАНИЕ ЗАПУСКА",
            font=self.font_body_bold,
            text_color=COLOR_TEXT_MUTED
        )
        self.lbl_review_verdict.pack(side="left")

        btn_refresh_rev = ctk.CTkButton(
            rev_top,
            text="Обновить",
            width=90,
            height=26,
            font=self.font_label,
            fg_color="#1c2130",
            hover_color="#282f44",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_SECONDARY,
            command=self.refresh_review_report
        )
        btn_refresh_rev.pack(side="right")

        self.review_textbox = ctk.CTkTextbox(
            self.tab_review,
            font=self.font_code,
            corner_radius=8,
            fg_color=COLOR_CONSOLE_BG,
            text_color="#cbd5e1"
        )
        self.review_textbox.grid(row=1, column=0, sticky="nsew", padx=4, pady=4)
        self.attach_context_menu(self.review_textbox, is_editable=False)

    def _on_tab_changed(self):
        curr = self.tabview.get()
        if not self._secondary_tabs_built:
            self._build_secondary_tabs()

        if curr == TAB_PLAN:
            self.refresh_plan_view()
        elif curr == TAB_QA:
            self.refresh_qa_report()
        elif curr == TAB_REVIEW:
            self.refresh_review_report()
        elif curr == TAB_REMOTE and not self._remote_tab_built:
            self._build_remote_tab(self.tab_remote)
            self._remote_tab_built = True

    # =========================================================================
    # ВКЛАДКА УДАЛЕННОГО ДОСТУПА (ЛЕНИВАЯ ЗАГРУЗКА)
    # =========================================================================
    def _build_remote_tab(self, tab):
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(0, weight=1)

        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        scroll.grid(row=0, column=0, sticky="nsew", padx=6, pady=6)

        # Карточка 1: Вход со смартфона
        box_main = ctk.CTkFrame(scroll, corner_radius=10, fg_color=COLOR_CARD_BG, border_width=1, border_color=COLOR_CARD_BORDER)
        box_main.pack(fill="x", padx=4, pady=6)

        header_main = ctk.CTkFrame(box_main, fg_color="transparent")
        header_main.pack(fill="x", padx=14, pady=(12, 6))

        lbl_t1 = ctk.CTkLabel(header_main, text="Вход со смартфона (Защищенный HTTPS)", font=self.font_section, text_color=COLOR_TEXT_PRIMARY)
        lbl_t1.pack(side="left")

        self.lbl_tab_remote_status = ctk.CTkLabel(header_main, text="● Сервер активен", font=self.font_badge, text_color=COLOR_SUCCESS)
        self.lbl_tab_remote_status.pack(side="right")

        content_main = ctk.CTkFrame(box_main, fg_color="transparent")
        content_main.pack(fill="x", padx=14, pady=(0, 14))

        left_main = ctk.CTkFrame(content_main, fg_color="transparent")
        left_main.pack(side="left", fill="both", expand=True, padx=(0, 12))

        lbl_main_desc = ctk.CTkLabel(
            left_main,
            text="Наведите камеру смартфона на QR-код справа. Мобильный пульт откроется мгновенно как по домашнему Wi-Fi, так и через мобильный интернет 4G/5G:",
            font=self.font_label,
            text_color=COLOR_TEXT_SECONDARY,
            wraplength=440,
            justify="left"
        )
        lbl_main_desc.pack(anchor="w", pady=(0, 8))

        lbl_u_title = ctk.CTkLabel(left_main, text="Ссылка для телефона:", font=self.font_badge, text_color=COLOR_TEXT_MUTED)
        lbl_u_title.pack(anchor="w")

        curr_url = getattr(self, "remote_active_url", "") or get_remote_access_url()
        self.lbl_big_lan_url = ctk.CTkLabel(
            left_main,
            text=format_url_for_display(curr_url),
            font=ctk.CTkFont(family=FONT_CODE_FAMILY, size=13, weight="bold"),
            text_color="#818cf8",
            wraplength=440,
            justify="left"
        )
        self.lbl_big_lan_url.pack(anchor="w", pady=(2, 8))

        btn_row_main = ctk.CTkFrame(left_main, fg_color="transparent")
        btn_row_main.pack(fill="x", pady=(0, 8))

        btn_browser = ctk.CTkButton(
            btn_row_main,
            text="Открыть в браузере",
            height=30,
            font=self.font_btn,
            fg_color=COLOR_ACCENT_PRIMARY,
            hover_color=COLOR_ACCENT_HOVER,
            command=self.on_open_remote_browser
        )
        btn_browser.pack(side="left", padx=(0, 8))

        self.btn_tunnel = ctk.CTkButton(
            btn_row_main,
            text="Перезапустить туннель",
            height=30,
            font=self.font_label,
            fg_color="#1c2130",
            hover_color="#282f44",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_PRIMARY,
            command=self.on_toggle_tunnel
        )
        self.btn_tunnel.pack(side="left")

        # Правая колонка с QR-кодом
        right_main = ctk.CTkFrame(content_main, corner_radius=8, fg_color="#0e111a", border_width=1, border_color=COLOR_CARD_BORDER)
        right_main.pack(side="right", padx=(0, 6), pady=(0, 4))

        self.lbl_qr_preview = ctk.CTkLabel(right_main, text="", font=self.font_label)
        self.lbl_qr_preview.pack(padx=10, pady=(10, 4))
        self._update_qr(curr_url)

        lbl_qr_hint = ctk.CTkLabel(right_main, text="Наведите камеру смартфона", font=self.font_label, text_color=COLOR_TEXT_MUTED)
        lbl_qr_hint.pack(pady=(0, 8))

        # Карточка 2: Прямое подключение по домашнему Wi-Fi (LAN)
        box_lan2 = ctk.CTkFrame(scroll, corner_radius=10, fg_color=COLOR_CARD_BG, border_width=1, border_color=COLOR_CARD_BORDER)
        box_lan2.pack(fill="x", padx=4, pady=6)

        header_lan2 = ctk.CTkFrame(box_lan2, fg_color="transparent")
        header_lan2.pack(fill="x", padx=14, pady=(12, 6))

        lbl_t2 = ctk.CTkLabel(header_lan2, text="Прямое подключение по Wi-Fi (Домашняя сеть LAN)", font=self.font_section, text_color=COLOR_TEXT_PRIMARY)
        lbl_t2.pack(side="left")

        content_lan2 = ctk.CTkFrame(box_lan2, fg_color="transparent")
        content_lan2.pack(fill="x", padx=14, pady=(0, 14))

        lan_ip = get_best_lan_ip()
        self.lbl_lan_direct = ctk.CTkLabel(
            content_lan2,
            text=f"Прямой адрес: http://{lan_ip}:8080 (локально: http://localhost:8080)",
            font=ctk.CTkFont(family=FONT_CODE_FAMILY, size=12),
            text_color=COLOR_TEXT_SECONDARY,
            wraplength=440,
            justify="left"
        )
        self.lbl_lan_direct.pack(anchor="w", pady=(0, 6))

        btn_row_lan2 = ctk.CTkFrame(content_lan2, fg_color="transparent")
        btn_row_lan2.pack(fill="x")

        btn_firewall = ctk.CTkButton(
            btn_row_lan2,
            text="Разрешить порт 8080 в Брандмауэре Windows",
            height=28,
            font=self.font_label,
            fg_color="#1c2130",
            hover_color="#282f44",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_WARNING,
            command=self.on_open_firewall
        )
        btn_firewall.pack(side="left", padx=(0, 8))

        btn_copy_lan = ctk.CTkButton(
            btn_row_lan2,
            text="Скопировать LAN-адрес",
            height=28,
            font=self.font_label,
            fg_color="#1c2130",
            hover_color="#282f44",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_PRIMARY,
            command=lambda: self._copy_text(get_remote_access_url())
        )
        btn_copy_lan.pack(side="left")

    def _sync_workflow_labels(self):
        if not hasattr(self, "step_widgets") or len(self.step_widgets) < 4:
            return
        if hasattr(self, "opt_architect"):
            self.step_widgets[0]["agent"].configure(text=self.opt_architect.get())
        if hasattr(self, "opt_worker"):
            self.step_widgets[1]["agent"].configure(text=self.opt_worker.get())
        if hasattr(self, "opt_reviewer"):
            self.step_widgets[3]["agent"].configure(text=self.opt_reviewer.get())

    def _print_welcome_banner(self):
        arch = self.opt_architect.get() if hasattr(self, "opt_architect") else DEFAULT_ARCHITECT_LABEL
        work = self.opt_worker.get() if hasattr(self, "opt_worker") else DEFAULT_WORKER_LABEL
        rev = self.opt_reviewer.get() if hasattr(self, "opt_reviewer") else DEFAULT_REVIEWER_LABEL
        self.console.insert("end", "DUAL AGENT STUDIO PRO v3\n")
        self.console.insert("end", "─" * 58 + "\n")
        self.console.insert("end", "Планирование (TDD)  →  реализация  →  unittest QA  →  аудит\n\n")
        self.console.insert("end", f"Архитектор:  {arch}\n")
        self.console.insert("end", f"Исполнитель: {work}\n")
        self.console.insert("end", "Проверка:    детерминированный unittest (без расхода токенов)\n")
        self.console.insert("end", f"Ревьюер:     {rev}\n")
        self.console.insert("end", "─" * 58 + "\n")
        self.console.insert("end", "Опишите задачу в поле внизу и нажмите «Запустить проект».\n\n")

    # =========================================================================
    # УДАЛЕННЫЙ ДОСТУП
    # =========================================================================
    def _start_background_services(self):
        try:
            start_live_quota_polling()
        except Exception:
            pass
        if not self._closing and self.switch_remote.get() == 1:
            threading.Thread(
                target=self._background_services_startup,
                daemon=True,
                name="remote-services-startup",
            ).start()

    def _background_services_startup(self):
        try:
            url = start_remote_server(8080)
            if self._closing:
                return
            if url:
                lan_url = get_remote_access_url()
                self.remote_active_url = lan_url
                self.after(0, lambda: self._apply_remote_started(lan_url))
                threading.Thread(target=self._run_tunnel_thread, daemon=True).start()
            else:
                self.after(0, self._apply_remote_disabled)
        except Exception as exc:
            if not self._closing:
                self.after(0, lambda error=exc: self.log(f"✖ Ошибка сетевых служб: {error}"))
                self.after(0, self._apply_remote_disabled)

    def _apply_remote_started(self, lan_url: str):
        if self._closing or self.switch_remote.get() == 0:
            return
        self.remote_active_url = lan_url
        self.btn_open_remote.configure(state="normal")
        self.lbl_remote_url.configure(text="● Локальный доступ с ключом", text_color=COLOR_ACCENT_PRIMARY)
        if hasattr(self, "lbl_lan_direct"):
            self.lbl_lan_direct.configure(text=f"Защищённый локальный адрес: {lan_url}")
        self.log(f"✔ Локальный веб-сервер запущен: {lan_url}")

    def _apply_remote_disabled(self):
        if self._closing:
            return
        self.switch_remote.deselect()
        self.remote_active_url = ""
        self.lbl_remote_url.configure(text="○ Выключен", text_color=COLOR_TEXT_MUTED)

    def on_toggle_remote(self):
        if self.switch_remote.get() == 1:
            url = start_remote_server(8080)
            if url:
                lan_url = get_remote_access_url()
                self.remote_active_url = lan_url
                self.lbl_remote_url.configure(text="● Локальный доступ с ключом", text_color=COLOR_ACCENT_PRIMARY)
                self.btn_open_remote.configure(state="normal")
                if hasattr(self, "lbl_tab_remote_status"):
                    self.lbl_tab_remote_status.configure(text="● Запуск туннеля...", text_color="#818cf8")
                if hasattr(self, "btn_tunnel"):
                    self.btn_tunnel.configure(text="⏳ Подключение...", state="disabled")
                self.log(f"✔ Локальный веб-сервер активирован: {lan_url}")
                threading.Thread(target=self._run_tunnel_thread, daemon=True).start()
            else:
                self.switch_remote.deselect()
                self.remote_active_url = ""
                self.lbl_remote_url.configure(text="✖ Ошибка порта", text_color=COLOR_DANGER)
        else:
            stop_tunnel()
            stop_remote_server()
            self.remote_active_url = ""
            self.lbl_remote_url.configure(text="○ Выключен", text_color=COLOR_TEXT_MUTED)
            self.btn_open_remote.configure(state="disabled")
            if hasattr(self, "lbl_tab_remote_status"):
                self.lbl_tab_remote_status.configure(text="○ Отключен", text_color=COLOR_TEXT_MUTED)
            if hasattr(self, "btn_tunnel"):
                self.btn_tunnel.configure(text="Запустить туннель", state="disabled")
            self.log("✔ Удаленный доступ остановлен")

    def on_open_firewall(self):
        msg = (
            "Открыть входящий порт 8080 в Брандмауэре Windows?\n\n"
            "Это снимет блокировку Windows Firewall, после чего ваш телефон "
            "сможет свободно подключиться по локальной сети Wi-Fi.\n\n"
            "В открывшемся окне подтвердите повышение прав (Да)."
        )
        if messagebox.askyesno("Брандмауэр Windows", msg, parent=self):
            self.log("🛡 Запрос открытия порта 8080 в Брандмауэре Windows...")
            ok = open_firewall_rule_elevated()
            if ok:
                self.log("✔ Команда открытия порта отправлена. Подтвердите окно Windows UAC.")
            else:
                messagebox.showerror("Ошибка", "Не удалось отправить запрос на открытие порта.", parent=self)

    def on_toggle_tunnel(self):
        if hasattr(self, "btn_tunnel"):
            self.btn_tunnel.configure(text="⏳ Подключение...", state="disabled")
        if hasattr(self, "lbl_tab_remote_status"):
            self.lbl_tab_remote_status.configure(text="● Запуск туннеля...", text_color="#818cf8")
        self.log("🌍 Запуск внешнего туннеля LandVPS для телефона...")
        stop_tunnel()
        threading.Thread(target=self._run_tunnel_thread, daemon=True).start()

    def _run_tunnel_thread(self):
        url = start_tunnel(8080)
        if self._closing or self.switch_remote.get() == 0:
            return
        if url:
            self.after(0, lambda u=url: self._on_tunnel_connected(u))
        else:
            self.after(0, self._on_tunnel_failed)

    def _on_tunnel_connected(self, url: str):
        if self._closing or self.switch_remote.get() == 0:
            return
        self.remote_active_url = url
        is_https = url.startswith("https://")
        badge_text = "● HTTPS активен" if is_https else "● LandVPS активен"
        self.lbl_remote_url.configure(text=badge_text, text_color=COLOR_SUCCESS)
        if hasattr(self, "lbl_big_lan_url"):
            self.lbl_big_lan_url.configure(text=format_url_for_display(url), text_color=COLOR_SUCCESS)
        if hasattr(self, "lbl_tab_remote_status"):
            self.lbl_tab_remote_status.configure(text="● Туннель активен", text_color=COLOR_SUCCESS)
        if hasattr(self, "btn_tunnel"):
            self.btn_tunnel.configure(text="Перезапустить туннель", state="normal")
        self._update_qr(url)
        self.log(f"✔ Внешний туннель успешно запущен: {url}")

    def _on_tunnel_failed(self):
        if self._closing or self.switch_remote.get() == 0:
            return
        lan_url = get_remote_access_url()
        self.remote_active_url = lan_url
        self.lbl_remote_url.configure(text=f"● Wi-Fi: {get_best_lan_ip()}:8080", text_color="#818cf8")
        if hasattr(self, "lbl_big_lan_url"):
            self.lbl_big_lan_url.configure(text=format_url_for_display(lan_url), text_color="#818cf8")
        if hasattr(self, "lbl_tab_remote_status"):
            self.lbl_tab_remote_status.configure(text="● Локальный Wi-Fi", text_color="#818cf8")
        if hasattr(self, "btn_tunnel"):
            self.btn_tunnel.configure(text="Запустить туннель", state="normal")
        self._update_qr(lan_url)
        self.log(f"ℹ Внешний туннель не подключился. Доступен адрес Wi-Fi: {lan_url}")

    def _update_qr(self, target_url: str):
        new_img = make_qr_image(target_url, size=130)
        if new_img and hasattr(self, "lbl_qr_preview"):
            self.qr_ctk_img = new_img
            self.lbl_qr_preview.configure(image=new_img, text="")

    def on_open_remote_browser(self):
        target = getattr(self, "remote_active_url", "") or get_remote_access_url()
        webbrowser.open(target)

    def on_copy_remote_url(self):
        target = getattr(self, "remote_active_url", "") or get_remote_access_url()
        self._copy_text(target)

    def _copy_text(self, text: str):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.log(f"✔ Ссылка скопирована: {text}")

    def on_show_qr_dialog(self):
        target_url = getattr(self, "remote_active_url", "") or get_remote_access_url()
        dialog = self._create_modal_dialog("QR-код для смартфона", 360, 450)
        if dialog is None:
            return

        lbl_t = ctk.CTkLabel(dialog, text="Вход со смартфона", font=self.font_header, text_color=COLOR_TEXT_PRIMARY)
        lbl_t.pack(pady=(16, 4))

        lbl_hint = ctk.CTkLabel(
            dialog,
            text="Наведите камеру смартфона на QR-код для мгновенного входа в дашборд:",
            font=self.font_label,
            text_color=COLOR_TEXT_SECONDARY,
            wraplength=280
        )
        lbl_hint.pack(pady=(0, 10))

        qr_img = make_qr_image(target_url, size=180)
        if qr_img:
            lbl_qr = ctk.CTkLabel(dialog, text="", image=qr_img)
            lbl_qr.pack(pady=4)

        lbl_u = ctk.CTkLabel(
            dialog,
            text=format_url_for_display(target_url, width=42),
            font=ctk.CTkFont(family=FONT_CODE_FAMILY, size=10, weight="bold"),
            text_color="#818cf8",
            justify="center",
        )
        lbl_u.pack(pady=6)

        btn_c = ctk.CTkButton(
            dialog,
            text="Скопировать ссылку",
            height=30,
            font=self.font_btn,
            fg_color=COLOR_ACCENT_PRIMARY,
            hover_color=COLOR_ACCENT_HOVER,
            command=lambda: [self.clipboard_clear(), self.clipboard_append(target_url), self._close_active_dialog(dialog)]
        )
        btn_c.pack(pady=4)

    # =========================================================================
    # УПРАВЛЕНИЕ СЛОТАМИ АККАУНТОВ GEMINI (БЕЗ УДАЛЕНИЯ ВИДЖЕТОВ)
    # =========================================================================
    @staticmethod
    def _format_slot_email(raw_name: str, max_len: int = 20) -> str:
        s = (raw_name or "").strip()
        if not s:
            return "Аккаунт не привязан"
        if len(s) <= max_len:
            return s
        if "@" in s:
            local, domain = s.split("@", 1)
            if len(domain) <= 11:
                keep = max(4, max_len - len(domain) - 2)
                return f"{local[:keep]}…@{domain}"
        return s[:max(4, max_len - 1)] + "…"

    def on_refresh_live_quotas(self):
        if hasattr(self, "btn_refresh_quotas"):
            self.btn_refresh_quotas.configure(state="disabled", text="⏳")
        def _worker():
            try:
                live = fetch_live_antigravity_quota(force=True)
                email = live.get("email", "")
                if email:
                    self.after(0, lambda e=email, g5=live.get("gemini_5h"), gw=live.get("gemini_week"), ar=live.get("argon_week"): self.log(f"↻ Live RPC ({e}): Gemini 5ч={g5}% / Нед={gw}% · Pro пул={ar}%"))
                else:
                    self.after(0, lambda: self.log("ℹ Live RPC недоступен (IDE Antigravity не запущена) — показаны локальные счётчики."))
            except Exception as exc:
                self.after(0, lambda e=exc: self.log(f"⚠ Ошибка обновления Live RPC: {e}"))
            finally:
                def _done():
                    self._cards_cache = {}
                    self.update_accounts_cards()
                    if hasattr(self, "btn_refresh_quotas"):
                        self.btn_refresh_quotas.configure(state="normal", text="↻")
                self.after(0, _done)
        threading.Thread(target=_worker, daemon=True, name="refresh-live-quotas").start()

    def update_accounts_cards(self):
        """Обновляет карточки всех слотов аккаунтов со 100% PRO-статусом и плавными индикаторами."""
        accounts = get_account_status()
        acc_dict = {a.get("slot", 1): a for a in accounts}

        if not hasattr(self, "_cards_cache"):
            self._cards_cache = {}

        current_state = {}
        for card_data in self.slot_ui_cards:
            slot = card_data["slot"]
            acc = acc_dict.get(slot, {})

            is_active = acc.get("is_active", False)
            is_saved = acc.get("is_saved", False)
            needs_login = acc.get("needs_login", False)
            is_pro = acc.get("is_pro_slot", slot == 4)
            is_live = bool(acc.get("is_live", False))
            raw_name = acc.get("email") or acc.get("name", "")
            full_name = raw_name if is_saved and raw_name else "Аккаунт не привязан"
            name = self._format_slot_email(raw_name, 20) if is_saved and raw_name else "Аккаунт не привязан"
            pct_5h = acc.get("pct_5h", 100) if is_saved else 0
            pct_week = acc.get("pct_week", 100) if is_saved else 0
            argon_week = acc.get("argon_week", 100)
            claude_5h = acc.get("claude_5h", 100)

            val_5h_str = f"{pct_5h}%" if is_saved else "—"
            val_week_str = f"{pct_week}%" if is_saved else "—"
            val_5h_frac = max(0.0, min(1.0, pct_5h / 100.0))
            val_week_frac = max(0.0, min(1.0, pct_week / 100.0))

            col_5h = COLOR_SUCCESS if pct_5h > 50 else (COLOR_WARNING if pct_5h > 20 else COLOR_DANGER)
            col_week = COLOR_SUCCESS if pct_week > 50 else (COLOR_WARNING if pct_week > 20 else COLOR_DANGER)
            if not is_saved:
                col_5h = col_week = COLOR_TEXT_MUTED

            if not is_saved:
                border_col = COLOR_CARD_BORDER
                badge_text = "○ Свободен"
                badge_col = COLOR_TEXT_MUTED
                name_col = COLOR_TEXT_MUTED
                hint_text = "Подключите аккаунт"
                hint_col = COLOR_TEXT_MUTED
            elif needs_login:
                border_col = COLOR_WARNING
                badge_text = "⚠ Вход"
                badge_col = COLOR_WARNING
                name_col = COLOR_TEXT_PRIMARY
                hint_text = "Сессия истекла — войдите"
                hint_col = COLOR_WARNING
            elif is_active:
                border_col = COLOR_SUCCESS
                badge_text = "● Активен · Live" if is_live else "● Активен"
                badge_col = COLOR_SUCCESS
                name_col = COLOR_TEXT_PRIMARY
                if is_live or is_pro:
                    hint_text = f"Pro пул: {argon_week}% · Claude: {claude_5h}%"
                else:
                    hint_text = f"{pct_5h}% доступно · Hydrogen / Helium"
                hint_col = COLOR_SUCCESS
            elif is_pro:
                border_col = COLOR_ACCENT_PRIMARY
                badge_text = "● PRO · Live" if is_live else "● PRO · Готов"
                badge_col = "#a5b4fc"
                name_col = COLOR_TEXT_PRIMARY
                hint_text = f"Pro пул: {argon_week}% · Claude: {claude_5h}%"
                hint_col = "#a5b4fc"
            else:
                border_col = COLOR_CARD_BORDER
                badge_text = "● Live" if is_live else "● Готов"
                badge_col = COLOR_ACCENT_PRIMARY
                name_col = COLOR_TEXT_PRIMARY
                hint_text = f"{pct_5h}% в резерве · Hydrogen / Helium"
                hint_col = COLOR_TEXT_SECONDARY

            slot_state = (name, badge_text, val_5h_str, val_week_str, hint_text, is_active, is_saved, needs_login, is_live)
            current_state[slot] = slot_state

            if self._cards_cache.get(slot) == slot_state:
                continue

            card_data["frame"].configure(border_color=border_col)
            card_data["badge"].configure(text=badge_text, text_color=badge_col)
            card_data["name"].configure(text=name, text_color=name_col)

            if "avatar" in card_data:
                av = card_data["avatar"]
                letter = full_name[0].upper() if full_name else "G"
                if is_active:
                    av.configure(text=letter, fg_color="#10362c", text_color="#34d399")
                elif is_pro:
                    av.configure(text=letter, fg_color="#232046", text_color="#c4b5fd")
                else:
                    av.configure(text=letter, fg_color="#20263b", text_color="#a5b4fc")

            if "val_5h" in card_data:
                card_data["val_5h"].configure(text=val_5h_str, text_color=col_5h)
                card_data["bar_5h"].configure(progress_color=col_5h)
                card_data["bar_5h"].set(val_5h_frac)
                card_data["val_week"].configure(text=val_week_str, text_color=col_week)
                card_data["bar_week"].configure(progress_color=col_week)
                card_data["bar_week"].set(val_week_frac)
                card_data["quota_hint"].configure(text=hint_text, text_color=hint_col)

            btn_p = card_data["btn_primary"]
            btn_m = card_data["btn_menu"]

            if not is_saved or needs_login:
                btn_p.configure(
                    text="Войти" if needs_login else "Подключить",
                    state="normal",
                    fg_color=COLOR_ACCENT_PRIMARY,
                    hover_color=COLOR_ACCENT_HOVER,
                    border_color=COLOR_ACCENT_PRIMARY,
                    text_color="#ffffff",
                    command=lambda s=slot: self.on_authorize_slot(s),
                )
            elif is_active:
                btn_p.configure(
                    text="Активен",
                    state="disabled",
                    fg_color=COLOR_SUCCESS_BG,
                    border_color=COLOR_SUCCESS,
                    border_width=1,
                    text_color=COLOR_SUCCESS,
                )
            else:
                btn_p.configure(
                    text="Выбрать",
                    state="normal",
                    fg_color=COLOR_CARD_HOVER,
                    hover_color=COLOR_CARD_BORDER,
                    border_color=COLOR_CARD_BORDER,
                    border_width=1,
                    text_color=COLOR_TEXT_PRIMARY,
                    command=lambda s=slot: self.on_switch_slot(s),
                )

            btn_m.configure(command=lambda s=slot, n=full_name, saved=is_saved: self._show_slot_menu(s, n, saved))

        self._cards_cache = current_state

    def _auto_refresh_quotas(self):
        """Обновляет карточки, не оставляя периодических задач после закрытия."""
        if self._closing:
            return
        try:
            self.update_accounts_cards()
        except Exception as exc:
            self.log(f"⚠ Не удалось обновить состояние аккаунтов: {exc}")
        self._quota_after_id = self.after(5000, self._auto_refresh_quotas)

    def _show_slot_menu(self, slot: int, current_name: str, is_saved: bool):
        dialog = self._create_modal_dialog(f"Управление Слотом #{slot}", 430, 520)
        if dialog is None:
            return

        # Кнопка закрытия зафиксирована снизу диалога (side="bottom")
        btn_close = ctk.CTkButton(
            dialog,
            text="Закрыть",
            height=32,
            font=self.font_btn_sm,
            fg_color="#181c28",
            hover_color="#242c3f",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_PRIMARY,
            command=self._close_active_dialog
        )
        btn_close.pack(side="bottom", fill="x", pady=(8, 0))

        lbl_cur = ctk.CTkLabel(dialog, text=f"Аккаунт: {current_name}", font=self.font_title, text_color="#818cf8")
        lbl_cur.pack(anchor="w", pady=(2, 8))

        # 1. Блок автоматических лимитов и состояния квоты
        box_quota = ctk.CTkFrame(dialog, fg_color=COLOR_CARD_BG, corner_radius=8, border_width=1, border_color="#2e3850")
        box_quota.pack(fill="x", pady=(0, 10))

        lbl_q_head = ctk.CTkLabel(box_quota, text="Остаток квоты (Google Antigravity Live):", font=self.font_section, text_color=COLOR_TEXT_PRIMARY)
        lbl_q_head.pack(anchor="w", padx=12, pady=(8, 4))

        from account_manager import get_slot_quota_metrics, reset_slot_quota_to_full
        metrics = get_slot_quota_metrics(slot)
        cur_5h = metrics.get("pct_5h", 100)
        cur_week = metrics.get("pct_week", 100)
        cur_reset = metrics.get("reset_str_5h", "Лимит полон")

        # 5-часовой лимит индикатор
        f_5h = ctk.CTkFrame(box_quota, fg_color="transparent")
        f_5h.pack(fill="x", padx=12, pady=(2, 2))
        lbl_5h_title = ctk.CTkLabel(f_5h, text=f"5-часовой лимит ({cur_reset}):", font=self.font_label, text_color=COLOR_TEXT_SECONDARY)
        lbl_5h_title.pack(side="left")
        col_5h = COLOR_SUCCESS if cur_5h > 50 else (COLOR_WARNING if cur_5h > 20 else COLOR_DANGER)
        lbl_5h_num = ctk.CTkLabel(f_5h, text=f"{cur_5h}%", font=self.font_body_bold, text_color=col_5h)
        lbl_5h_num.pack(side="right")

        bar_5h = ctk.CTkProgressBar(box_quota, height=4, corner_radius=2, progress_color=col_5h, fg_color="#181d2a")
        bar_5h.pack(fill="x", padx=12, pady=(2, 6))
        bar_5h.set(cur_5h / 100.0)

        # Недельный лимит индикатор
        f_week = ctk.CTkFrame(box_quota, fg_color="transparent")
        f_week.pack(fill="x", padx=12, pady=(2, 2))
        cur_week_reset = metrics.get("reset_str_week", "7 дней")
        lbl_week_title = ctk.CTkLabel(f_week, text=f"Недельный лимит ({cur_week_reset}):", font=self.font_label, text_color=COLOR_TEXT_SECONDARY)
        lbl_week_title.pack(side="left")
        col_week = COLOR_SUCCESS if cur_week > 50 else (COLOR_WARNING if cur_week > 20 else COLOR_DANGER)
        lbl_week_num = ctk.CTkLabel(f_week, text=f"{cur_week}%", font=self.font_body_bold, text_color=col_week)
        lbl_week_num.pack(side="right")

        bar_week = ctk.CTkProgressBar(box_quota, height=4, corner_radius=2, progress_color=col_week, fg_color="#181d2a")
        bar_week.pack(fill="x", padx=12, pady=(2, 10))
        bar_week.set(cur_week / 100.0)

        # 2. Кнопки действий
        btn_box = ctk.CTkFrame(dialog, fg_color="transparent")
        btn_box.pack(fill="x", pady=2)

        btn_auth = ctk.CTkButton(
            btn_box,
            text="🔑 Авторизовать Google в браузере",
            height=32,
            font=self.font_btn,
            fg_color="#1e2438",
            hover_color="#2a334e",
            border_width=1,
            border_color="#384366",
            text_color="#c7d2fe",
            command=lambda: [self._close_active_dialog(), self.on_authorize_slot(slot)]
        )
        btn_auth.pack(fill="x", pady=3)

        btn_save = ctk.CTkButton(
            btn_box,
            text="💾 Привязать текущий профиль",
            height=32,
            font=self.font_btn,
            fg_color="#1e2438",
            hover_color="#2a334e",
            border_width=1,
            border_color="#384366",
            text_color="#c7d2fe",
            command=lambda: [self.on_save_slot(slot), self._close_active_dialog()]
        )
        btn_save.pack(fill="x", pady=3)

        btn_ren = ctk.CTkButton(
            btn_box,
            text="✏ Переименовать",
            height=32,
            font=self.font_btn,
            fg_color="#1e2438",
            hover_color="#2a334e",
            border_width=1,
            border_color="#384366",
            text_color="#c7d2fe",
            command=lambda: [self._close_active_dialog(), self.on_rename_slot(slot, current_name)]
        )
        btn_ren.pack(fill="x", pady=3)

        # Кнопка очистки слота ВСЕГДА доступна, если в слоте есть имя или статус
        btn_del = ctk.CTkButton(
            btn_box,
            text="🗑 Очистить слот",
            height=32,
            font=self.font_btn,
            fg_color="#26171d",
            hover_color="#3d1e29",
            border_width=1,
            border_color="#451e29",
            text_color=COLOR_DANGER,
            command=lambda: [self.on_clear_slot(slot), self._close_active_dialog()]
        )
        btn_del.pack(fill="x", pady=3)

    def show_quota_inspector(self):
        """Открывает встроенный оверлей монитора квот Antigravity Models & Usage."""
        dialog = self._create_modal_dialog("Лимиты Google AI (Models & Usage)", 600, 700)
        if dialog is None:
            return

        btn_row = ctk.CTkFrame(dialog, fg_color="transparent")
        btn_row.pack(side="bottom", fill="x", pady=(8, 0))

        lbl_test_res = ctk.CTkLabel(dialog, text="", font=self.font_label_muted, text_color=COLOR_TEXT_MUTED, wraplength=550)
        lbl_test_res.pack(side="bottom", fill="x", pady=(4, 4))

        scroll_body = ctk.CTkScrollableFrame(
            dialog,
            fg_color="transparent",
            scrollbar_button_color=COLOR_CARD_BORDER,
            scrollbar_button_hover_color=COLOR_ACCENT_PRIMARY,
        )
        scroll_body.pack(fill="both", expand=True)

        def _pool_color(pct: int) -> str:
            if pct > 50:
                return COLOR_SUCCESS
            if pct > 20:
                return COLOR_WARNING
            return COLOR_DANGER

        def _add_bar_row(parent, title: str, pct: int, reset_hint: str = ""):
            r = ctk.CTkFrame(parent, fg_color="transparent")
            r.pack(fill="x", padx=12, pady=(2, 1))
            ctk.CTkLabel(r, text=title, font=self.font_label, text_color=COLOR_TEXT_SECONDARY).pack(side="left")
            if reset_hint:
                ctk.CTkLabel(r, text=reset_hint, font=ctk.CTkFont(family=FONT_FAMILY, size=10), text_color=COLOR_TEXT_MUTED).pack(side="left", padx=(8, 0))
            col = _pool_color(pct)
            ctk.CTkLabel(r, text=f"{pct}%", font=self.font_body_bold, text_color=col).pack(side="right")
            bar = ctk.CTkProgressBar(parent, height=6, corner_radius=3, progress_color=col, fg_color="#181d2a")
            bar.pack(fill="x", padx=12, pady=(1, 4))
            bar.set(max(0.0, min(1.0, pct / 100.0)))

        def _populate(live_override: dict | None = None):
            for w in scroll_body.winfo_children():
                w.destroy()
            from account_manager import get_active_slot
            active_slot = get_active_slot()
            accounts_list = get_account_status()
            accounts = {a["slot"]: a for a in accounts_list}
            cur_acc = accounts.get(active_slot, {})
            cur_email = cur_acc.get("email") or cur_acc.get("name", "Не привязан")
            live = live_override if live_override is not None else fetch_live_antigravity_quota()

            live_email = str(live.get("email", "")).strip()
            is_live_ok = bool(live.get("is_live"))
            use_live = bool(
                is_live_ok
                and live_email
                and cur_email
                and live_email.strip().lower() == cur_email.strip().lower()
            )
            user_plan = (
                live.get("user_plan")
                if use_live
                else cur_acc.get("user_plan")
            ) or ("Google AI Pro" if active_slot == 4 else "Google Account")

            g5 = live.get("gemini_5h", cur_acc.get("pct_5h", 100)) if use_live else cur_acc.get("pct_5h", 100)
            gw = live.get("gemini_week", cur_acc.get("pct_week", 100)) if use_live else cur_acc.get("pct_week", 100)
            r5 = (live.get("reset_str_5h", "") if use_live else "") or cur_acc.get("reset_str_5h", "")
            rw = (live.get("reset_str_week", "") if use_live else "") or cur_acc.get("reset_str_week", "")

            ar_w = live.get("argon_week", cur_acc.get("argon_week", 100)) if use_live else cur_acc.get("argon_week", 100)
            r_ar = (live.get("reset_str_argon", "") if use_live else "") or cur_acc.get("reset_str_argon", "")

            cl_5 = live.get("claude_5h", cur_acc.get("claude_5h", 100)) if use_live else cur_acc.get("claude_5h", 100)
            cl_w = live.get("claude_week", cur_acc.get("claude_week", 100)) if use_live else cur_acc.get("claude_week", 100)
            r_cl5 = (live.get("reset_str_claude_5h", "") if use_live else "") or cur_acc.get("reset_str_claude_5h", "")
            r_clw = (live.get("reset_str_claude_week", "") if use_live else "") or cur_acc.get("reset_str_claude_week", "")

            # 1. Карточка статуса
            plan_card = ctk.CTkFrame(scroll_body, fg_color=COLOR_CARD_BG, corner_radius=8, border_width=1, border_color="#2e3850")
            plan_card.pack(fill="x", pady=(0, 6))
            p_top = ctk.CTkFrame(plan_card, fg_color="transparent")
            p_top.pack(fill="x", padx=12, pady=(8, 2))
            ctk.CTkLabel(p_top, text=f"Тариф: {user_plan}", font=self.font_title, text_color="#86efac").pack(side="left")
            rpc_lbl = "● Live Connect-RPC" if use_live else "○ Локальный счётчик"
            rpc_col = COLOR_SUCCESS if use_live else COLOR_TEXT_MUTED
            ctk.CTkLabel(p_top, text=rpc_lbl, font=self.font_badge, text_color=rpc_col).pack(side="right")
            ctk.CTkLabel(plan_card, text=f"Активный CLI слот #{active_slot}: {cur_email}", font=self.font_body, text_color=COLOR_TEXT_SECONDARY, anchor="w").pack(fill="x", padx=12, pady=(2, 0))
            ide_txt = f"IDE Live RPC привязан к: {live_email}" if live_email else "IDE Antigravity не запущена (локальные окна)"
            ctk.CTkLabel(plan_card, text=ide_txt, font=self.font_label_muted, text_color="#a5b4fc" if live_email else COLOR_TEXT_MUTED, anchor="w").pack(fill="x", padx=12, pady=(0, 8))

            # 2. Gemini Models
            g_box = ctk.CTkFrame(scroll_body, fg_color="#0c111a", corner_radius=8, border_width=1, border_color=COLOR_CARD_BORDER)
            g_box.pack(fill="x", pady=(0, 6))
            ctk.CTkLabel(g_box, text="Gemini 4 (Neon, Helium, Hydrogen)", font=self.font_section, text_color=COLOR_TEXT_PRIMARY, anchor="w").pack(fill="x", padx=12, pady=(6, 2))
            _add_bar_row(g_box, "5-часовой лимит:", g5, r5)
            _add_bar_row(g_box, "Недельный лимит:", gw, rw)

            # 3. Отдельный пул Pro (Carbon / Orchestrator)
            a_box = ctk.CTkFrame(scroll_body, fg_color="#0c111a", corner_radius=8, border_width=1, border_color=COLOR_CARD_BORDER)
            a_box.pack(fill="x", pady=(0, 6))
            ctk.CTkLabel(a_box, text="Gemini 4 Carbon / Orchestrator (отдельный пул Pro)", font=self.font_section, text_color=COLOR_TEXT_PRIMARY, anchor="w").pack(fill="x", padx=12, pady=(6, 2))
            _add_bar_row(a_box, "Недельный лимит:", ar_w, r_ar)

            # 4. Claude 5.5
            c_box = ctk.CTkFrame(scroll_body, fg_color="#0c111a", corner_radius=8, border_width=1, border_color=COLOR_CARD_BORDER)
            c_box.pack(fill="x", pady=(0, 6))
            ctk.CTkLabel(c_box, text="Claude 5.5 (Opus, Sonnet)", font=self.font_section, text_color=COLOR_TEXT_PRIMARY, anchor="w").pack(fill="x", padx=12, pady=(6, 2))
            _add_bar_row(c_box, "5-часовой лимит:", cl_5, r_cl5)
            _add_bar_row(c_box, "Недельный лимит:", cl_w, r_clw)

            # 5. Слоты
            slots_box = ctk.CTkFrame(scroll_body, fg_color=COLOR_CARD_BG, corner_radius=8, border_width=1, border_color=COLOR_CARD_BORDER)
            slots_box.pack(fill="x", pady=(0, 4))
            ctk.CTkLabel(slots_box, text="Слоты аккаунтов", font=self.font_section, text_color=COLOR_TEXT_PRIMARY, anchor="w").pack(fill="x", padx=12, pady=(6, 2))

            for s in range(1, 5):
                s_acc = accounts.get(s, {})
                s_is_active = (s == active_slot)
                s_is_saved = s_acc.get("is_saved", False)
                s_name = (s_acc.get("email") or s_acc.get("name", "")) if s_is_saved else "Не привязан"
                s_5h = s_acc.get("pct_5h", 100)
                s_week = s_acc.get("pct_week", 100)

                row = ctk.CTkFrame(slots_box, fg_color="transparent")
                row.pack(fill="x", padx=10, pady=3)

                role_tag = f"#{s} (PRO)" if s == 4 else f"#{s} (Ворк)"
                ctk.CTkLabel(row, text=role_tag, font=self.font_body_bold, text_color="#c4b5fd" if s == 4 else COLOR_TEXT_PRIMARY, width=74, anchor="w").pack(side="left")
                ctk.CTkLabel(row, text=self._format_slot_email(s_name, 22) if s_is_saved else "Не привязан", font=self.font_body, text_color=COLOR_TEXT_SECONDARY, anchor="w").pack(side="left", fill="x", expand=True)

                if s_is_active:
                    tag = f"Активен · {s_5h}%/{s_week}%"
                    col = COLOR_SUCCESS
                elif s_acc.get("needs_login"):
                    tag = "Нужен вход"
                    col = COLOR_WARNING
                elif s_is_saved:
                    tag = f"{s_5h}%/{s_week}%" + (" · Live" if s_acc.get("is_live") else "")
                    col = "#a5b4fc"
                else:
                    tag = "Свободен"
                    col = COLOR_TEXT_MUTED

                ctk.CTkLabel(row, text=tag, font=self.font_badge, text_color=col).pack(side="left", padx=(4, 6))
                if s_is_saved and not s_is_active and not s_acc.get("needs_login"):
                    ctk.CTkButton(
                        row,
                        text="Выбрать",
                        width=68,
                        height=24,
                        font=self.font_label,
                        fg_color=COLOR_CARD_HOVER,
                        hover_color=COLOR_CARD_BORDER,
                        command=lambda slot_id=s: [self.on_switch_slot(slot_id), _populate()],
                    ).pack(side="right")

        def _refresh_live_btn():
            lbl_test_res.configure(text="⏳ Опрос Live Connect-RPC...", text_color="#818cf8")
            btn_refresh_modal.configure(state="disabled")
            def _th():
                live = fetch_live_antigravity_quota(force=True)
                def _ui():
                    if self._closing or not dialog.winfo_exists():
                        return
                    _populate(live)
                    self._cards_cache = {}
                    self.update_accounts_cards()
                    btn_refresh_modal.configure(state="normal")
                    if live.get("is_live"):
                        lbl_test_res.configure(text=f"✔ Live RPC обновлён ({live.get('email')})", text_color=COLOR_SUCCESS)
                    else:
                        lbl_test_res.configure(text="ℹ IDE Antigravity не обнаружена — используются локальные лимиты", text_color=COLOR_TEXT_MUTED)
                self.after(0, _ui)
            threading.Thread(target=_th, daemon=True).start()

        def _run_test_quota():
            lbl_test_res.configure(text="⏳ Проверка отклика agy CLI и Live RPC...", text_color="#818cf8")
            btn_test.configure(state="disabled")
            def _th():
                t0 = time.time()
                live = {}
                try:
                    res = subprocess.run(
                        ["agy", "models"],
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=25,
                        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
                    )
                    dt = int((time.time() - t0) * 1000)
                    live = fetch_live_antigravity_quota(force=True)
                    if res.returncode == 0:
                        msg = f"✔ agy CLI отвечает ({dt} мс). Счётчик запросов не списан."
                        color = COLOR_SUCCESS
                    else:
                        msg = f"⚠ Ошибка API (код {res.returncode}): {res.stderr.strip()[:60]}"
                        color = COLOR_WARNING
                except subprocess.TimeoutExpired:
                    live = fetch_live_antigravity_quota(force=True)
                    msg = "⚠ Превышено время ожидания agy CLI (25 с)"
                    color = COLOR_WARNING
                except Exception as ex:
                    msg = f"✖ Ошибка вызова CLI: {ex}"
                    color = COLOR_DANGER
                def _done():
                    if self._closing or not dialog.winfo_exists():
                        return
                    if live:
                        _populate(live)
                    lbl_test_res.configure(text=msg, text_color=color)
                    btn_test.configure(state="normal")
                    self._cards_cache = {}
                    self.update_accounts_cards()
                self.after(0, _done)
            threading.Thread(target=_th, daemon=True).start()

        btn_refresh_modal = ctk.CTkButton(
            btn_row,
            text="↻ Обновить Live",
            height=34,
            font=self.font_btn_sm,
            fg_color=COLOR_CARD_BG,
            hover_color=COLOR_CARD_HOVER,
            border_width=1,
            border_color=COLOR_CARD_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            command=_refresh_live_btn,
        )
        btn_refresh_modal.pack(side="left", padx=(0, 8))

        btn_test = ctk.CTkButton(
            btn_row,
            text="⚡ Проверить agy CLI",
            height=34,
            font=self.font_btn_sm,
            fg_color="#1e2842",
            hover_color="#2b3b63",
            border_width=1,
            border_color="#384970",
            text_color="#93c5fd",
            command=_run_test_quota
        )
        btn_test.pack(side="left", fill="x", expand=True, padx=(0, 8))

        btn_close = ctk.CTkButton(
            btn_row,
            text="Закрыть",
            height=34,
            width=95,
            font=self.font_btn_sm,
            fg_color="#181c28",
            hover_color="#242c3f",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_PRIMARY,
            command=self._close_active_dialog
        )
        btn_close.pack(side="right")

        _populate()

    def on_switch_slot(self, slot: int):
        if self._is_pipeline_running():
            self.log("⚠ Нельзя переключать аккаунты во время выполнения конвейера")
            return
        success = switch_account(slot)
        if success:
            self._cards_cache = {}
            self.update_accounts_cards()
            email = get_current_email()
            label = f"#{slot} ({email})" if email else f"#{slot}"
            self.log(f"✔ Активный слот переключен на {label}")
        else:
            self.log(f"⚠ Не удалось переключиться на Слот #{slot}")

    def on_authorize_slot(self, slot: int):
        if self._is_pipeline_running():
            self.log("⚠ Нельзя авторизовывать слоты во время выполнения конвейера")
            return
        self.log(f"🔑 Запуск окна авторизации для Слота #{slot}... Закройте консоль после входа.")
        threading.Thread(target=self._run_authorize_thread, args=(slot,), daemon=True).start()

    def _run_authorize_thread(self, slot: int):
        success = authorize_slot_interactive(slot)
        if success:
            import os as _os
            from account_manager import _get_token_email
            slot_cli = _os.path.join(
                _os.path.expanduser("~/.gemini"), "account_profiles", f"acc_{slot}_cli.json"
            )
            email = get_current_email() or _get_token_email(slot_cli) or f"Слот #{slot}"
            self.after(100, self.update_accounts_cards)
            self.after(200, lambda e=email: self.log(f"✔ Слот #{slot} привязан: {e}"))
        else:
            self.after(100, lambda: self.log(f"⚠ Авторизация для Слота #{slot} не завершена — восстановлен прежний профиль."))

    def on_save_slot(self, slot: int):
        if self._is_pipeline_running():
            self.log("⚠ Нельзя изменять слоты во время выполнения конвейера")
            return
        success = save_current_account(slot)
        if success:
            self._cards_cache = {}
            self.update_accounts_cards()
            email = get_current_email()
            self.log(f"✔ Авторизация успешно сохранена в Слот #{slot} ({email})")
        else:
            self.log(f"⚠ Файл авторизации токена не найден для Слота #{slot}")

    def on_clear_slot(self, slot: int):
        if self._is_pipeline_running():
            self.log("⚠ Нельзя очищать слоты во время выполнения конвейера")
            return
        delete_slot(slot)
        self._cards_cache = {}
        self.update_accounts_cards()
        self.log(f"✔ Слот #{slot} очищен")

    def on_rename_slot(self, slot: int, old_name: str):
        new_name = simpledialog.askstring("Переименовать слот", f"Введите название для Слота #{slot}:", initialvalue=old_name, parent=self)
        if new_name and new_name.strip():
            rename_slot(slot, new_name.strip())
            self._cards_cache = {}
            self.update_accounts_cards()
            self.log(f"✔ Слот #{slot} переименован в '{new_name.strip()}'")

    def on_rotate(self):
        if self._is_pipeline_running():
            self.log("⚠ Нельзя переключать аккаунты во время выполнения конвейера")
            return
        new_slot = cycle_next_account()
        self._cards_cache = {}
        self.update_accounts_cards()
        email = get_current_email()
        label = f"#{new_slot} ({email})" if email else f"#{new_slot}"
        self.log(f"↻ Активный слот переключен на {label}")
    # =========================================================================
    def _is_pipeline_running(self) -> bool:
        return (self.current_process is not None and self.current_process.poll() is None) or bool(getattr(remote_state, "is_running", False))

    def reset_pipeline_steps(self):
        for col in range(4):
            self.step_widgets[col]["frame"].configure(border_color=COLOR_CARD_BORDER, fg_color=COLOR_CARD_BG, border_width=1)
            self.step_widgets[col]["status"].configure(text="○ Ожидание", text_color=COLOR_TEXT_MUTED)
        self.progress_bar.set(0.0)

    def set_step_active(self, step_idx: int):
        for col in range(step_idx):
            self.step_widgets[col]["frame"].configure(border_color=COLOR_SUCCESS, fg_color="#10201d", border_width=1)
            self.step_widgets[col]["status"].configure(text="✔ Готово", text_color=COLOR_SUCCESS)

        self.step_widgets[step_idx]["frame"].configure(border_color=COLOR_ACCENT_PRIMARY, fg_color="#1d1d31", border_width=1)
        self.step_widgets[step_idx]["status"].configure(text="● Выполняется", text_color=COLOR_ACCENT_PRIMARY)

        for col in range(step_idx + 1, 4):
            self.step_widgets[col]["frame"].configure(border_color=COLOR_CARD_BORDER, fg_color=COLOR_CARD_BG, border_width=1)
            self.step_widgets[col]["status"].configure(text="○ Ожидание", text_color=COLOR_TEXT_MUTED)

        self.progress_bar.set((step_idx + 0.3) / 4.0)

    def set_step_done(self, step_idx: int):
        self.step_widgets[step_idx]["frame"].configure(border_color=COLOR_SUCCESS, fg_color="#10201d", border_width=1)
        self.step_widgets[step_idx]["status"].configure(text="✔ Готово", text_color=COLOR_SUCCESS)
        self.progress_bar.set((step_idx + 1) / 4.0)

    def set_step_failed(self, step_idx: int):
        self.step_widgets[step_idx]["frame"].configure(border_color=COLOR_DANGER, fg_color="#241419", border_width=1)
        self.step_widgets[step_idx]["status"].configure(text="✗ Ошибка", text_color=COLOR_DANGER)

    # =========================================================================
    # ЛОГИ И ДЕЙСТВИЯ
    # =========================================================================
    def _should_autoscroll(self) -> bool:
        if not getattr(self, "autoscroll_enabled", True):
            return False
        try:
            yview = self.console._textbox.yview()
            if yview[1] < 0.95:
                self.autoscroll_enabled = False
                self._update_autoscroll_ui()
                return False
            return True
        except Exception:
            return True

    def on_toggle_autoscroll(self):
        self.autoscroll_enabled = not getattr(self, "autoscroll_enabled", True)
        self._update_autoscroll_ui()
        if self.autoscroll_enabled:
            self.console.see("end")

    def on_scroll_bottom(self):
        self.autoscroll_enabled = True
        self._update_autoscroll_ui()
        self.console.see("end")

    def _update_autoscroll_ui(self):
        if not hasattr(self, "btn_autoscroll"):
            return
        if getattr(self, "autoscroll_enabled", True):
            self.btn_autoscroll.configure(
                text="⬇ Автоскролл: ВКЛ",
                fg_color=COLOR_ACCENT_PRIMARY,
                text_color="#ffffff",
            )
        else:
            self.btn_autoscroll.configure(
                text="⏸ Автоскролл: ВЫКЛ",
                fg_color=COLOR_CARD_BG,
                text_color=COLOR_TEXT_MUTED,
            )

    def log(self, text: str):
        cleaned = text.strip()
        should_scroll = self._should_autoscroll()
        if not cleaned:
            self.console.insert("end", "\n")
            if should_scroll:
                self.console.see("end")
            return

        if any(marker in cleaned for marker in ["[PHASE:", "[TASK_START:", "[TASK_DONE:"]):
            return

        if getattr(self, "_progress_line_active", False):
            self._progress_line_active = False
            try:
                self.console._textbox.delete("end - 2 lines linestart", "end - 1 line")
            except Exception:
                pass

        if cleaned.startswith("[+]"):
            cleaned = "✔ " + cleaned[3:].strip()
        elif cleaned.startswith("[-]"):
            cleaned = "✖ " + cleaned[3:].strip()
        elif cleaned.startswith("[*]"):
            cleaned = "ℹ " + cleaned[3:].strip()
        elif cleaned.startswith("[!]"):
            cleaned = "⚠ " + cleaned[3:].strip()

        if cleaned.startswith("===") or cleaned.startswith("---") or cleaned.startswith("───"):
            cleaned = "─" * 60

        self.console.insert("end", cleaned + "\n")
        if should_scroll:
            self.console.see("end")
        try:
            remote_state.add_log(cleaned)
        except Exception:
            pass

    def _update_progress_line(self, text: str):
        should_scroll = self._should_autoscroll()
        inner = self.console._textbox
        if getattr(self, "_progress_line_active", False):
            try:
                inner.delete("end - 2 lines linestart", "end - 1 line")
            except Exception:
                pass
        self._progress_line_active = True
        self.console.insert("end", f"⏳ {text}\n")
        if should_scroll:
            self.console.see("end")

    def on_clear_log(self):
        self._progress_line_active = False
        self.console.delete("1.0", "end")
        self._print_welcome_banner()

    def on_copy_log(self):
        try:
            text = self.console.get("1.0", "end").strip()
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update_idletasks()
            self.btn_copy_log.configure(text="Скопировано!", fg_color=COLOR_SUCCESS)
            self.after(1500, lambda: self.btn_copy_log.configure(text="Скопировать журнал", fg_color=COLOR_CARD_BG))
        except Exception as e:
            self.log(f"✖ Ошибка копирования журнала: {e}")

    def _safe_paste_to_target(self, target):
        """Безопасно вставляет текст из буфера обмена без зависаний и переполнения буфера."""
        try:
            clip = self.clipboard_get()
        except Exception:
            try:
                import win32clipboard
                win32clipboard.OpenClipboard()
                clip = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
                win32clipboard.CloseClipboard()
            except Exception:
                clip = ""
        if not clip:
            return "break"

        clip = clip.replace("\0", "").replace("\r\n", "\n").replace("\r", "\n")

        is_entry = False
        raw_w = target
        if hasattr(target, "_entry"):
            is_entry = True
            raw_w = target._entry
        elif isinstance(target, tk.Entry):
            is_entry = True
            raw_w = target
        elif hasattr(target, "_textbox"):
            raw_w = target._textbox

        if is_entry:
            clip = clip.replace("\n", " ")
            if len(clip) > 5000:
                clip = clip[:5000]
        else:
            if len(clip) > 200000:
                clip = clip[:200000]

        try:
            if hasattr(raw_w, "selection_present") and raw_w.selection_present():
                raw_w.delete("sel.first", "sel.last")
            elif hasattr(raw_w, "tag_ranges") and raw_w.tag_ranges("sel"):
                raw_w.delete("sel.first", "sel.last")
        except Exception:
            pass

        try:
            if hasattr(target, "_on_focus_in"):
                target._on_focus_in()
            if hasattr(raw_w, "insert"):
                raw_w.insert("insert", clip)
            if hasattr(raw_w, "see"):
                raw_w.see("insert")
        except Exception as exc:
            self.log(f"⚠ Ошибка безопасной вставки: {exc}")
        return "break"

    def _on_global_control_key(self, event):
        kc = getattr(event, "keycode", 0)
        widget = getattr(event, "widget", None)
        if not widget:
            return
        target = getattr(widget, "_textbox", getattr(widget, "_entry", widget))
        # 67: C (Копировать), 86: V (Вставить), 88: X (Вырезать), 65: A (Выделить всё)
        if kc == 67:
            try:
                target.event_generate("<<Copy>>")
                return "break"
            except Exception:
                pass
        elif kc == 86:
            try:
                return self._safe_paste_to_target(target)
            except Exception:
                pass
        elif kc == 88:
            try:
                target.event_generate("<<Cut>>")
                return "break"
            except Exception:
                pass
        elif kc == 65:
            try:
                if hasattr(target, "select_range"):
                    target.select_range(0, "end")
                    target.icursor("end")
                    return "break"
                elif hasattr(target, "tag_add"):
                    target.tag_add("sel", "1.0", "end")
                    return "break"
            except Exception:
                pass

    def attach_context_menu(self, widget, is_editable=False):
        target = getattr(widget, "_textbox", getattr(widget, "_entry", widget))
        menu = tk.Menu(
            self,
            tearoff=0,
            bg="#181c26",
            fg="#e2e8f0",
            activebackground="#2563eb",
            activeforeground="#ffffff",
            bd=1,
            relief="solid",
            font=(FONT_FAMILY, 10)
        )

        def _do_copy():
            try:
                target.event_generate("<<Copy>>")
            except Exception:
                pass

        def _do_paste():
            try:
                self._safe_paste_to_target(target)
            except Exception:
                pass

        def _do_cut():
            try:
                target.event_generate("<<Cut>>")
            except Exception:
                pass

        def _do_select_all():
            try:
                if hasattr(target, "select_range"):
                    target.select_range(0, "end")
                    target.icursor("end")
                elif hasattr(target, "tag_add"):
                    target.tag_add("sel", "1.0", "end")
            except Exception:
                pass

        def _do_clear():
            try:
                if hasattr(target, "delete"):
                    if isinstance(target, tk.Text):
                        target.delete("1.0", "end")
                    else:
                        target.delete(0, "end")
            except Exception:
                pass

        menu.add_command(label="Копировать (Ctrl+C)", command=_do_copy)
        if is_editable:
            menu.add_command(label="Вставить (Ctrl+V)", command=_do_paste)
            menu.add_command(label="Вырезать (Ctrl+X)", command=_do_cut)
            try:
                target.bind("<Control-v>", lambda _e: self._safe_paste_to_target(target))
                target.bind("<Control-V>", lambda _e: self._safe_paste_to_target(target))
            except Exception:
                pass
        menu.add_separator()
        menu.add_command(label="Выделить всё (Ctrl+A)", command=_do_select_all)
        if is_editable:
            menu.add_command(label="Очистить", command=_do_clear)

        def _show_menu(event):
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()

        target.bind("<Button-3>", _show_menu)
        if hasattr(widget, "bind") and widget is not target:
            widget.bind("<Button-3>", _show_menu)

    def on_open_folder(self):
        try:
            target = getattr(self, "current_project_dir", APP_DIR)
            if sys.platform == "win32":
                os.startfile(target)
            else:
                subprocess.Popen(["xdg-open", target])
            self.log(f"✔ Папка проекта открыта в Проводнике: {target}")
        except Exception as e:
            self.log(f"✖ Не удалось открыть папку: {e}")

    def on_new_project(self):
        if self._is_pipeline_running():
            messagebox.showwarning("Внимание", "Сейчас выполняется проект. Сначала остановите его.")
            return

        self.entry_goal.delete(0, "end")
        self.reset_pipeline_steps()
        self.status_badge.configure(text="● Готов к запуску", text_color=COLOR_SUCCESS)
        if hasattr(self, "lbl_review_verdict"):
            self.lbl_review_verdict.configure(text="ВЕРДИКТ: ОЖИДАНИЕ ЗАПУСКА", text_color=COLOR_TEXT_MUTED)
        if hasattr(self, "lbl_qa_verdict"):
            self.lbl_qa_verdict.configure(text="ВЕРДИКТ: ОЖИДАНИЕ ЗАПУСКА", text_color=COLOR_TEXT_MUTED)
        self.on_clear_log()

        plan_file = self.get_project_file("plan.json")
        qa_file = self.get_project_file("qa_report.txt")
        review_file = self.get_project_file("review_report.txt")

        with open(plan_file, "w", encoding="utf-8") as f:
            json.dump({"project_goal": "", "tasks": []}, f, indent=2)
        with open(qa_file, "w", encoding="utf-8") as f:
            f.write("Тестировщик : Ожидание запуска\nВердикт     : ОЖИДАНИЕ ЗАПУСКА\n────────────────────────────────────────────────────────────\nОтчёт QA ещё не сформирован. После генерации кода тестировщик Gemini 3.8 Flash High проведет тестирование.\n")
        with open(review_file, "w", encoding="utf-8") as f:
            f.write("Ревьюер : Ожидание запуска\nВердикт : ОЖИДАНИЕ ЗАПУСКА\n────────────────────────────────────────────────────────────\nОтчёт ревьюера ещё не сформирован.\n")

        self.refresh_plan_view()
        self.refresh_qa_report()
        self.refresh_review_report()
        try:
            if not remote_state.is_running:
                remote_state.reset()
        except Exception:
            pass
        self.tabview.set(TAB_CONSOLE)
        self.log(f"ℹ Создана новая рабочая область в '{self.current_project_dir}'. Введите задачу в поле внизу.")

    def on_clean_plan(self):
        plan_file = self.get_project_file("plan.json")
        qa_file = self.get_project_file("qa_report.txt")
        review_file = self.get_project_file("review_report.txt")

        with open(plan_file, "w", encoding="utf-8") as f:
            json.dump({"project_goal": "", "tasks": []}, f, indent=2)
        with open(qa_file, "w", encoding="utf-8") as f:
            f.write("Тестировщик : Ожидание запуска\nВердикт     : ОЖИДАНИЕ ЗАПУСКА\n────────────────────────────────────────────────────────────\nОтчёт QA ещё не сформирован.\n")
        with open(review_file, "w", encoding="utf-8") as f:
            f.write("Ревьюер : Ожидание запуска\nВердикт : ОЖИДАНИЕ ЗАПУСКА\n────────────────────────────────────────────────────────────\nОтчёт ревьюера ещё не сформирован.\n")
        self.entry_goal.delete(0, "end")
        self.refresh_plan_view()
        self.refresh_qa_report()
        self.refresh_review_report()
        try:
            if not remote_state.is_running:
                remote_state.reset()
        except Exception:
            pass
        self.log("✔ План и цель проекта полностью очищены")

    def refresh_plan_view(self):
        if not hasattr(self, "plan_textbox"):
            return
        plan_file = self.get_project_file("plan.json")
        if not os.path.exists(plan_file):
            if hasattr(self, "lbl_plan_goal"):
                self.lbl_plan_goal.configure(text="Цель: не задана (введите задачу внизу)")
            self.plan_textbox.delete("1.0", "end")
            self.plan_textbox.insert("end", "План пуст. Введите цель нового проекта внизу и нажмите «Запустить проект».")
            return

        try:
            with open(plan_file, "r", encoding="utf-8") as f:
                plan = json.load(f)
            goal = plan.get("project_goal", "").strip()

            if not goal:
                if hasattr(self, "lbl_plan_goal"):
                    self.lbl_plan_goal.configure(text="Цель: не задана (введите задачу внизу)")
                self.plan_textbox.delete("1.0", "end")
                self.plan_textbox.insert("end", "План пуст. Введите цель нового проекта внизу и нажмите «Запустить проект».")
                return

            if hasattr(self, "lbl_plan_goal"):
                self.lbl_plan_goal.configure(text=f"Цель: {goal[:60]}...")

            arch_sel = self.opt_architect.get() if hasattr(self, "opt_architect") else DEFAULT_ARCHITECT_LABEL
            work_sel = self.opt_worker.get() if hasattr(self, "opt_worker") else DEFAULT_WORKER_LABEL
            arch_title = arch_sel.split("(")[0].strip() if "(" in arch_sel else arch_sel
            work_title = work_sel.split("(")[0].strip() if "(" in work_sel else work_sel
            self.plan_textbox.delete("1.0", "end")
            self.plan_textbox.insert("end", "┌─────────────────────────────────────────────────────────────\n")
            self.plan_textbox.insert("end", f"│ АРХИТЕКТУРНЫЙ ПЛАН ({arch_title} + {work_title})\n")
            self.plan_textbox.insert("end", f"│ Цель: {goal}\n")
            self.plan_textbox.insert("end", "└─────────────────────────────────────────────────────────────\n\n")

            tasks = plan.get("tasks", [])
            if not tasks:
                self.plan_textbox.insert("end", "В плане пока нет задач.\n")
                return

            for t in tasks:
                tid = t.get("id", "?")
                target = t.get("target_file", "")
                raw_desc = t.get("description", "")
                st = str(t.get("status", "")).lower().strip()
                if st in ("done", "completed", "готово", "готов"):
                    status_str = "ЗАДАЧА ГОТОВА ✓"
                elif st in ("in_progress", "running", "выполняется", "в процессе"):
                    status_str = "В ПРОЦЕССЕ ⏳"
                elif st in ("failed", "error", "ошибка"):
                    status_str = "ОШИБКА ✖"
                else:
                    status_str = "ОЖИДАЕТ ○"

                self.plan_textbox.insert("end", f"┌─ Задача #{tid} [{status_str}]\n")
                self.plan_textbox.insert("end", f"│ Целевой файл : {target}\n")
                self.plan_textbox.insert("end", f"│ Спецификация :\n")

                wrapped_lines = textwrap.wrap(raw_desc, width=82)
                for line in wrapped_lines:
                    self.plan_textbox.insert("end", f"│   {line}\n")
                self.plan_textbox.insert("end", f"└─────────────────────────────────────────────────────────────\n\n")

        except Exception as e:
            self.plan_textbox.delete("1.0", "end")
            self.plan_textbox.insert("end", f"Ошибка чтения plan.json: {e}")

    def refresh_qa_report(self):
        if not hasattr(self, "qa_textbox"):
            return
        qa_file = self.get_project_file("qa_report.txt")
        if not os.path.exists(qa_file):
            if hasattr(self, "lbl_qa_verdict"):
                self.lbl_qa_verdict.configure(text="ВЕРДИКТ: ОЖИДАНИЕ ЗАПУСКА", text_color=COLOR_TEXT_MUTED)
            self.qa_textbox.delete("1.0", "end")
            self.qa_textbox.insert("end", "Отчёт тестировщика ещё не сформирован.\nПосле генерации кода тестировщик Gemini 3.8 Flash High проведет тестирование.")
            return

        try:
            with open(qa_file, "r", encoding="utf-8") as f:
                content = f.read()

            if hasattr(self, "lbl_qa_verdict"):
                if "ВСЕ ТЕСТЫ ПРОЙДЕНЫ (OK)" in content or "ТЕСТЫ ПРОЙДЕНЫ" in content:
                    self.lbl_qa_verdict.configure(text="ВЕРДИКТ: ТЕСТЫ ПРОЙДЕНЫ (OK) ✓", text_color=COLOR_SUCCESS)
                elif "ЕСТЬ ОШИБКИ" in content or "FAIL" in content or "ERROR" in content:
                    self.lbl_qa_verdict.configure(text="ВЕРДИКТ: ОБНАРУЖЕНЫ ОШИБКИ ✗", text_color=COLOR_DANGER)
                else:
                    self.lbl_qa_verdict.configure(text="ВЕРДИКТ: ОЖИДАНИЕ ЗАПУСКА", text_color=COLOR_TEXT_MUTED)

            self.qa_textbox.delete("1.0", "end")
            self.qa_textbox.insert("end", content)
        except Exception as e:
            self.qa_textbox.delete("1.0", "end")
            self.qa_textbox.insert("end", f"Ошибка чтения отчета QA: {e}")

    def refresh_review_report(self):
        if not hasattr(self, "review_textbox"):
            return
        review_file = self.get_project_file("review_report.txt")
        if not os.path.exists(review_file):
            if hasattr(self, "lbl_review_verdict"):
                self.lbl_review_verdict.configure(text="ВЕРДИКТ: ОЖИДАНИЕ ЗАПУСКА", text_color=COLOR_TEXT_MUTED)
            self.review_textbox.delete("1.0", "end")
            self.review_textbox.insert("end", "Отчёт ревьюера ещё не сформирован.\nПосле завершения работы воркера Ревьюер проведёт аудит качества.")
            return

        try:
            with open(review_file, "r", encoding="utf-8") as f:
                content = f.read()

            if hasattr(self, "lbl_review_verdict"):
                if "ИТОГОВЫЙ ВЕРДИКТ: ПРИНЯТО" in content or "ВЕРДИКТ: ПРИНЯТО" in content:
                    self.lbl_review_verdict.configure(text="ВЕРДИКТ: ПРИНЯТО ✓", text_color=COLOR_SUCCESS)
                elif "ИТОГОВЫЙ ВЕРДИКТ: ОТКЛОНЕНО" in content or "ВЕРДИКТ: ОТКЛОНЕНО" in content:
                    self.lbl_review_verdict.configure(text="ВЕРДИКТ: ОТКЛОНЕНО ✗", text_color=COLOR_DANGER)
                else:
                    self.lbl_review_verdict.configure(text="ВЕРДИКТ: ОЖИДАНИЕ ЗАПУСКА", text_color=COLOR_TEXT_MUTED)

            self.review_textbox.delete("1.0", "end")
            self.review_textbox.insert("end", content)
        except Exception as e:
            self.review_textbox.delete("1.0", "end")
            self.review_textbox.insert("end", f"Ошибка чтения отчета: {e}")

    # =========================================================================
    # ЗАПУСК И ОСТАНОВКА ПРОЕКТА
    # =========================================================================
    def on_start(self):
        if self._closing:
            return

        if (self.current_process is not None and self.current_process.poll() is None) or remote_state.is_running:
            messagebox.showwarning("Внимание", "Сейчас уже выполняется проект. Нажмите «Остановить», чтобы прервать.")
            return

        goal = self.entry_goal.get().strip()
        if not goal:
            messagebox.showwarning("Внимание", "Введите цель проекта в поле внизу перед запуском.")
            return

        self.entry_goal.delete(0, "end")

        arch_sel = self.opt_architect.get()
        architect_arg = map_ui_label_to_model(arch_sel)

        work_sel = self.opt_worker.get()
        worker_arg = map_ui_label_to_model(work_sel)

        rev_sel = self.opt_reviewer.get()
        reviewer_arg = map_ui_label_to_model(rev_sel)

        self._pipeline_cancelled = False
        self._pipeline_finished_handled = False
        self.btn_start.configure(state="disabled", text="Выполняется...")
        self.btn_stop.configure(
            state="normal",
            text="Остановить",
            fg_color="#b4233c",
            hover_color="#921b32",
            border_color=COLOR_DANGER,
            text_color="#ffffff"
        )
        self.status_badge.configure(text="● Конвейер выполняется", text_color=COLOR_ACCENT_PRIMARY)
        self.reset_pipeline_steps()
        self.tabview.set(TAB_CONSOLE)

        target_dir = getattr(self, "current_project_dir", APP_DIR)
        self.log(
            "\n" + "─" * 45 + "\n"
            f"▶ Запуск проекта: '{goal}'\n"
            f"   Папка: {target_dir}\n"
            f"   Архитектор: {arch_sel}\n"
            f"   Воркер: {work_sel}\n"
            "   QA: unittest\n"
            f"   Ревьюер: {rev_sel}\n"
            + "─" * 45
        )

        self.pipeline_thread = threading.Thread(
            target=self._run_pipeline,
            args=(goal, architect_arg, worker_arg, "gemini", reviewer_arg),
            daemon=True,
            name="dual-agent-pipeline",
        )
        self.pipeline_thread.start()

    def on_stop(self):
        self._pipeline_cancelled = True
        process = self.current_process
        if process and process.poll() is None:
            self.log("\n⚠ Останавливаем конвейер и дочерние процессы...")
            self.btn_stop.configure(state="disabled", text="Остановка...")
            try:
                if sys.platform == "win32":
                    subprocess.run(
                        ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        timeout=5,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )
                else:
                    process.terminate()
            except Exception as exc:
                self.log(f"✖ Ошибка при остановке: {exc}")
        self.current_process = None
        self._on_pipeline_finished(success=False, interrupted=True)

    def _run_pipeline(self, goal: str, architect: str, worker: str, qa_model: str, reviewer: str):
        target_dir = getattr(self, "current_project_dir", APP_DIR)
        orch_script = os.path.join(APP_DIR, "orchestrator.py")
        py_bin = get_python_interpreter(target_dir)

        goal_file = None
        if len(goal) > 1000:
            try:
                goal_file = os.path.join(target_dir, ".dual_agent_goal.tmp")
                with open(goal_file, "w", encoding="utf-8") as gf:
                    gf.write(goal)
            except Exception:
                goal_file = None

        if os.path.exists(orch_script):
            if goal_file:
                cmd = [py_bin, "-u", orch_script, "--goal-file", goal_file]
            else:
                cmd = [py_bin, "-u", orch_script, goal]
        elif getattr(sys, "frozen", False):
            if goal_file:
                cmd = [sys.executable, "--pipeline", "--goal-file", goal_file]
            else:
                cmd = [sys.executable, "--pipeline", goal]
        else:
            if goal_file:
                cmd = [py_bin, "-u", orch_script, "--goal-file", goal_file]
            else:
                cmd = [py_bin, "-u", orch_script, goal]

        cmd.extend([
            "--architect", architect,
            "--worker", worker,
            "--qa", qa_model,
            "--reviewer", reviewer,
            "--project-dir", target_dir,
        ])
        process = None
        success = False
        pipe_env = os.environ.copy()
        pipe_env["PYTHONIOENCODING"] = "utf-8"
        pipe_env["PYTHONUTF8"] = "1"
        pipe_env["NODE_NO_WARNINGS"] = "1"
        try:
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=pipe_env,
                cwd=target_dir,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
            self.current_process = process
            try:
                remote_state.begin_external_run(
                    "● Конвейер выполняется",
                    architect=architect,
                    worker=worker,
                    reviewer=reviewer,
                    process=process,
                )
            except Exception:
                pass
            while not self._pipeline_cancelled:
                if remote_state.stop_requested:
                    self._pipeline_cancelled = True
                    break
                try:
                    line = process.stdout.readline()
                except (ValueError, OSError):
                    break
                if not line:
                    if process.poll() is not None:
                        break
                    time.sleep(0.05)
                    continue
                clean_line = line.rstrip()
                if not self._closing:
                    self.after(0, lambda value=clean_line: self._handle_pipeline_output(value))
            return_code = process.wait()
            if remote_state.stop_requested:
                self._pipeline_cancelled = True
            success = return_code == 0 and not self._pipeline_cancelled
        except Exception as exc:
            if not self._closing and not self._pipeline_cancelled:
                self.after(0, lambda error=exc: self.log(f"✖ Ошибка конвейера: {error}"))
        finally:
            if goal_file and os.path.isfile(goal_file):
                try:
                    os.remove(goal_file)
                except Exception:
                    pass
            if process is not None and process.stdout is not None:
                try:
                    process.stdout.close()
                except Exception:
                    pass
            self.current_process = None
            if not self._closing:
                stopped = self._pipeline_cancelled
                self.after(0, lambda ok=success, stop=stopped: self._on_pipeline_finished(success=ok, interrupted=stop))

    def _handle_pipeline_output(self, line: str):
        if self._closing or self._pipeline_cancelled or remote_state.stop_requested:
            return
        clean_strip = line.strip().lstrip("\r")
        if clean_strip.startswith("[PROGRESS]"):
            prog_text = clean_strip[len("[PROGRESS]"):].strip()
            self._update_progress_line(prog_text)
            try:
                remote_state.set_progress(prog_text)
            except Exception:
                pass
            return

        try:
            if "[PHASE:PLANNING]" in line:
                remote_state.update_phase(0, "● Планирование архитектуры")
            elif "[PHASE:GENERATION]" in line:
                remote_state.update_phase(1, "● Реализация кода")
            elif "[PHASE:QA]" in line:
                remote_state.update_phase(2, "● Запуск автотестов")
            elif "[PHASE:REVIEW]" in line:
                remote_state.update_phase(3, "● Независимый аудит кода")
            elif "[PHASE:COMPLETE:APPROVED]" in line:
                remote_state.finish_run("● Проект успешно завершён", active_step=4)
            elif "[PHASE:COMPLETE:REJECTED]" in line:
                remote_state.finish_run("● Проект требует доработки")
        except Exception:
            pass

        if "[PHASE:PLANNING:FAILED]" in line:
            self.set_step_failed(0)
            return
        if "[PHASE:PLANNING]" in line:
            self.set_step_active(0)
            self.status_badge.configure(text="● Планирование архитектуры", text_color=COLOR_ACCENT_PRIMARY)
            self.update_accounts_cards()
            return
        if "[PHASE:GENERATION:FAILED]" in line:
            self.set_step_failed(1)
            return
        if "[PHASE:GENERATION]" in line:
            self.set_step_done(0)
            self.set_step_active(1)
            self.status_badge.configure(text="● Реализация кода", text_color=COLOR_ACCENT_PRIMARY)
            self.refresh_plan_view()
            self.update_accounts_cards()
            return
        if "[TASK_DONE:" in line:
            self.refresh_plan_view()
            return
        if "[TASK_START:" in line:
            self.refresh_plan_view()
            return
        if "[PHASE:QA:FAILED]" in line:
            self.set_step_failed(2)
            self.refresh_qa_report()
            return
        if "[PHASE:QA:PASSED]" in line:
            self.set_step_done(2)
            self.refresh_qa_report()
            return
        if "[PHASE:QA]" in line:
            self.set_step_done(1)
            self.set_step_active(2)
            self.status_badge.configure(text="● Запуск автотестов", text_color=COLOR_ACCENT_PRIMARY)
            return
        if "[PHASE:REVIEW:FAILED]" in line:
            self.set_step_failed(3)
            self.refresh_review_report()
            return
        if "[PHASE:REVIEW]" in line:
            self.set_step_done(2)
            self.set_step_active(3)
            self.status_badge.configure(text="● Независимый аудит кода", text_color=COLOR_ACCENT_PRIMARY)
            self.refresh_qa_report()
            self.update_accounts_cards()
            return
        if "[PHASE:COMPLETE:APPROVED]" in line:
            self.set_step_done(3)
            self.progress_bar.set(1.0)
            self.status_badge.configure(text="● Проект принят", text_color=COLOR_SUCCESS)
            self.refresh_qa_report()
            self.refresh_review_report()
            self.refresh_plan_view()
            return
        if "[PHASE:COMPLETE:REJECTED]" in line:
            self.status_badge.configure(text="● Проект требует доработки", text_color=COLOR_DANGER)
            self.refresh_qa_report()
            self.refresh_review_report()
            return
        self.log(line)

    def _on_pipeline_finished(self, success: bool, interrupted: bool = False):
        if getattr(self, "_progress_line_active", False):
            self._progress_line_active = False
            try:
                self.console._textbox.delete("end - 2 lines linestart", "end - 1 line")
            except Exception:
                pass

        if self._closing or self._pipeline_finished_handled:
            return
        self._pipeline_finished_handled = True
        self.pipeline_thread = None
        try:
            if remote_state.is_running:
                remote_state.finish_run(
                    "● Проект принят" if success else ("● Работа остановлена" if interrupted else "✖ Завершено с ошибками"),
                    active_step=4 if success else None,
                )
        except Exception:
            pass
        self.btn_start.configure(state="normal", text="Запустить проект")
        self.btn_stop.configure(
            state="disabled",
            text="Остановить",
            fg_color=COLOR_CARD_BG,
            border_color=COLOR_CARD_BORDER,
            text_color=COLOR_TEXT_MUTED,
        )
        try:
            switch_to_pro_slot()
        except Exception:
            pass
        self._cards_cache = {}
        self.update_accounts_cards()
        self.refresh_plan_view()
        self.refresh_qa_report()
        self.refresh_review_report()

        if interrupted:
            self.status_badge.configure(text="● Работа остановлена", text_color=COLOR_WARNING)
        elif success:
            self.status_badge.configure(text="● Проект завершён успешно", text_color=COLOR_SUCCESS)
        else:
            self.status_badge.configure(text="● Завершено с ошибками", text_color=COLOR_DANGER)

_app_mutex_handle = None

_singleton_socket = None


def release_single_instance():
    """Освобождает сокетный замок единственного экземпляра."""
    global _singleton_socket
    sock = _singleton_socket
    _singleton_socket = None
    if sock is not None:
        try:
            sock.close()
        except Exception:
            pass


def _acquire_single_instance():
    """Гарантирует запуск строго единственного экземпляра приложения через сокетный замок."""
    global _singleton_socket
    import socket
    for attempt in range(8):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
            s.bind(("127.0.0.1", 39281))
            s.listen(1)
            _singleton_socket = s
            return
        except OSError:
            s.close()
            if sys.platform == "win32":
                try:
                    import ctypes
                    user32 = ctypes.windll.user32
                    hwnd = user32.FindWindowW(None, "Dual Agent Studio Pro")
                    if hwnd and user32.IsWindowVisible(hwnd):
                        user32.ShowWindow(hwnd, 9)
                        user32.SetForegroundWindow(hwnd)
                        raise SystemExit(0)
                except SystemExit:
                    raise
                except Exception:
                    pass
            if attempt < 7:
                time.sleep(0.25)
                continue
            if sys.platform == "win32":
                try:
                    import ctypes
                    user32 = ctypes.windll.user32
                    hwnd = user32.FindWindowW(None, "Dual Agent Studio Pro")
                    if hwnd:
                        user32.ShowWindow(hwnd, 9)
                        user32.SetForegroundWindow(hwnd)
                except Exception:
                    pass
            raise SystemExit(0)


if __name__ == "__main__":
    if getattr(sys, "frozen", False) and len(sys.argv) > 1 and sys.argv[1] == "--pipeline":
        from orchestrator import main as pipeline_main
        raise SystemExit(pipeline_main(sys.argv[2:]))
    _acquire_single_instance()
    app = DualAgentApp()
    try:
        app.mainloop()
    finally:
        release_single_instance()
