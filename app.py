import os
import sys
import json
import time
import textwrap
import threading
import subprocess
import webbrowser
import tkinter as tk
from tkinter import messagebox, simpledialog
import customtkinter as ctk
from PIL import Image

# 1. Аппаратная поддержка высокой четкости DPI Windows (ClearType Subpixel Rendering)
if sys.platform == "win32":
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("antigravity.dualagentstudio")
    except Exception:
        pass

from account_manager import (
    get_account_status,
    rotate_to_next_account,
    switch_account,
    save_current_account,
    delete_slot,
    rename_slot,
    get_current_email,
    authorize_slot_interactive
)
from remote_server import (
    start_remote_server,
    stop_remote_server,
    get_best_lan_ip,
    open_firewall_rule_elevated,
    start_tunnel,
    stop_tunnel
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))

def get_python_interpreter() -> str:
    venv_py = os.path.join(APP_DIR, ".venv", "Scripts", "python.exe")
    if os.path.exists(venv_py):
        return venv_py
    return sys.executable

def log_uncaught_exception(exctype, value, tb):
    import traceback
    with open("app_crash.log", "a", encoding="utf-8") as f:
        f.write("\n=== UNCAUGHT EXCEPTION ===\n")
        traceback.print_exception(exctype, value, tb, file=f)

sys.excepthook = log_uncaught_exception

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# Премиальная палитра Studio Pro (Linear / Fluent Dark - кристальная четкость и комфорт)
COLOR_BG_DARK = "#0d0f15"         # Глубокий матовый фон
COLOR_SIDEBAR = "#131620"         # Сайдбар
COLOR_CARD_BG = "#171a26"         # Поверхности карточек
COLOR_CARD_BORDER = "#23293d"     # Спокойная тонкая 1px рамка
COLOR_CARD_HOVER = "#1c2132"      # Мягкий ховер
COLOR_ACCENT_PRIMARY = "#4f46e5"   # Благородный Индиго (Claude / Modern IDE)
COLOR_ACCENT_HOVER = "#4338ca"
COLOR_SUCCESS = "#10b981"         # Мягкий изумрудный
COLOR_SUCCESS_BG = "#0f231f"
COLOR_WARNING = "#f59e0b"         # Теплый янтарь
COLOR_DANGER = "#f43f5e"          # Коралловый роуз
COLOR_TEXT_PRIMARY = "#f8fafc"    # Белый текст высокой четкости
COLOR_TEXT_SECONDARY = "#cbd5e1"  # Светло-серебристый текст
COLOR_TEXT_MUTED = "#828ea8"      # Четкий спокойный серый для подписей
COLOR_INPUT_BG = "#0e111a"        # Поля ввода
COLOR_INPUT_BORDER = "#23293d"
COLOR_CONSOLE_BG = "#090b10"      # Фон консоли

# Нативные шрифты Windows (Чистый TrueType Segoe UI с ClearType сглаживанием)
FONT_FAMILY = "Segoe UI"
FONT_CODE_FAMILY = "Cascadia Code"

def make_qr_image(url: str, size: int = 150):
    try:
        import qrcode
        qr = qrcode.QRCode(box_size=5, border=2)
        qr.add_data(url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
        return ctk.CTkImage(light_image=img, dark_image=img, size=(size, size))
    except Exception as e:
        print(f"make_qr_image error: {e}")
        return None

class DualAgentApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Dual Agent Studio Pro • Claude & Gemini Workspace")
        self.geometry("1300x860")
        self.minsize(1120, 740)
        self.configure(fg_color=COLOR_BG_DARK)

        icon_path = os.path.join(APP_DIR, "icon.ico")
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

        # Набор унифицированных шрифтов Segoe UI (без синтетического утолщения)
        # Шрифтовая система Windows 11 ClearType
        self.font_header = ctk.CTkFont(family=FONT_FAMILY, size=16, weight="bold")
        self.font_title = ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold")
        self.font_section = ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold")
        self.font_label = ctk.CTkFont(family=FONT_FAMILY, size=12)
        self.font_label_muted = ctk.CTkFont(family=FONT_FAMILY, size=11)
        self.font_body = ctk.CTkFont(family=FONT_FAMILY, size=12)
        self.font_body_bold = ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold")
        self.font_btn = ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold")
        self.font_btn_sm = ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold")
        self.font_badge = ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold")
        self.font_code = ctk.CTkFont(family=FONT_CODE_FAMILY, size=12)
        self.font_code_bold = ctk.CTkFont(family=FONT_CODE_FAMILY, size=12, weight="bold")

        # Жесткая фиксация сайдбара: 290px без сдвигов
        self.grid_columnconfigure(0, weight=0, minsize=290)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # 1. Быстро строим базовый каркас
        self._build_sidebar()
        self._build_main_area()

        # 2. Мгновенно отображаем окно
        self.update_accounts_cards()

        # 3. Отложенная неблокирующая инициализация тяжелых элементов
        self.after(40, self._deferred_init)

    def _deferred_init(self):
        self._build_secondary_tabs()
        self.after(250, self._auto_start_remote_server)

    # =========================================================================
    # 1. САЙДБАР: СТРОГАЯ СТАБИЛИЗАЦИЯ И ЧЕТКИЕ ШРИФТЫ
    # =========================================================================
    def _build_sidebar(self):
        self.sidebar = ctk.CTkFrame(
            self,
            width=290,
            corner_radius=0,
            fg_color=COLOR_SIDEBAR,
            border_width=0
        )
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.pack_propagate(False)

        # Логотип и статус
        logo_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        logo_frame.pack(fill="x", padx=18, pady=(18, 4))

        lbl_logo = ctk.CTkLabel(
            logo_frame,
            text="Dual Agent Studio",
            font=self.font_header,
            text_color=COLOR_TEXT_PRIMARY
        )
        lbl_logo.pack(side="left")

        lbl_pro = ctk.CTkLabel(
            logo_frame,
            text="PRO",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            fg_color="#4f46e5",
            corner_radius=4,
            text_color="#ffffff",
            padx=6,
            pady=1
        )
        lbl_pro.pack(side="left", padx=6)

        lbl_sub = ctk.CTkLabel(
            self.sidebar,
            text="Claude Opus/Sonnet 5.5 + Gemini 3.8 High",
            font=self.font_label,
            text_color=COLOR_TEXT_MUTED,
            wraplength=250,
            justify="left"
        )
        lbl_sub.pack(anchor="w", padx=18, pady=(0, 10))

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
            values=[
                "Авто (Sonnet 5.5 -> Gemini 3.8)",
                "Claude Sonnet 5.5",
                "Gemini 3.8 Flash High"
            ],
            height=30,
            font=self.font_body,
            dropdown_font=self.font_body,
            fg_color=COLOR_CARD_BG,
            button_color="#222738",
            button_hover_color="#2c3349",
            dropdown_fg_color=COLOR_CARD_BG,
            dropdown_hover_color="#222738",
            text_color=COLOR_TEXT_PRIMARY
        )
        self.opt_architect.set("Авто (Sonnet 5.5 -> Gemini 3.8)")
        self.opt_architect.pack(fill="x", padx=18, pady=(0, 6))

        # Воркер
        lbl_work = ctk.CTkLabel(
            self.sidebar,
            text="Воркер (Написание кода):",
            font=self.font_label,
            text_color=COLOR_TEXT_MUTED
        )
        lbl_work.pack(anchor="w", padx=18, pady=(2, 1))

        self.opt_worker = ctk.CTkOptionMenu(
            self.sidebar,
            values=["Gemini 3.8 Flash High"],
            height=30,
            font=self.font_body,
            dropdown_font=self.font_body,
            fg_color=COLOR_CARD_BG,
            button_color="#222738",
            button_hover_color="#2c3349",
            dropdown_fg_color=COLOR_CARD_BG,
            text_color=COLOR_TEXT_PRIMARY
        )
        self.opt_worker.set("Gemini 3.8 Flash High")
        self.opt_worker.pack(fill="x", padx=18, pady=(0, 6))

        # Тестировщик QA
        lbl_qa = ctk.CTkLabel(
            self.sidebar,
            text="Тестировщик (QA и тесты):",
            font=self.font_label,
            text_color=COLOR_TEXT_MUTED
        )
        lbl_qa.pack(anchor="w", padx=18, pady=(2, 1))

        self.opt_qa = ctk.CTkOptionMenu(
            self.sidebar,
            values=["Gemini 3.8 Flash High", "Claude Sonnet 5.5"],
            height=30,
            font=self.font_body,
            dropdown_font=self.font_body,
            fg_color=COLOR_CARD_BG,
            button_color="#222738",
            button_hover_color="#2c3349",
            dropdown_fg_color=COLOR_CARD_BG,
            text_color=COLOR_TEXT_PRIMARY
        )
        self.opt_qa.set("Gemini 3.8 Flash High")
        self.opt_qa.pack(fill="x", padx=18, pady=(0, 6))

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
            values=[
                "Авто (Opus 5.5 -> Gemini 3.8)",
                "Claude Opus 5.5",
                "Gemini 3.8 Flash High"
            ],
            height=30,
            font=self.font_body,
            dropdown_font=self.font_body,
            fg_color=COLOR_CARD_BG,
            button_color="#222738",
            button_hover_color="#2c3349",
            dropdown_fg_color=COLOR_CARD_BG,
            text_color=COLOR_TEXT_PRIMARY
        )
        self.opt_reviewer.set("Авто (Opus 5.5 -> Gemini 3.8)")
        self.opt_reviewer.pack(fill="x", padx=18, pady=(0, 8))

        sep2 = ctk.CTkFrame(self.sidebar, height=1, fg_color=COLOR_CARD_BORDER)
        sep2.pack(fill="x", padx=18, pady=4)

        # Секция: Удаленный доступ
        rem_title = ctk.CTkLabel(
            self.sidebar,
            text="Удалённый доступ (LAN / Web)",
            font=self.font_section,
            text_color=COLOR_TEXT_PRIMARY
        )
        rem_title.pack(anchor="w", padx=18, pady=(8, 2))

        self.switch_remote = ctk.CTkSwitch(
            self.sidebar,
            text="Веб-пульт по сети",
            font=self.font_body,
            text_color=COLOR_TEXT_SECONDARY,
            progress_color=COLOR_ACCENT_PRIMARY,
            command=self.on_toggle_remote
        )
        self.switch_remote.pack(anchor="w", padx=18, pady=(2, 4))

        self.lbl_remote_url = ctk.CTkLabel(
            self.sidebar,
            text="● Сервер запускается...",
            font=ctk.CTkFont(family=FONT_CODE_FAMILY, size=11),
            text_color="#818cf8",
            wraplength=250,
            justify="left"
        )
        self.lbl_remote_url.pack(anchor="w", padx=18, pady=(0, 6))

        remote_btn_row = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        remote_btn_row.pack(fill="x", padx=18, pady=(0, 6))

        self.btn_open_remote = ctk.CTkButton(
            remote_btn_row,
            text="🌐 Браузер",
            height=30,
            font=self.font_label,
            fg_color="#181c28",
            hover_color="#242c3f",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_PRIMARY,
            command=self.on_open_remote_browser
        )
        self.btn_open_remote.pack(side="left", fill="x", expand=True, padx=(0, 4))

        self.btn_qr_remote = ctk.CTkButton(
            remote_btn_row,
            text="📱 QR",
            width=58,
            height=30,
            font=self.font_label,
            fg_color="#181c28",
            hover_color="#242c3f",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_PRIMARY,
            command=self.on_show_qr_dialog
        )
        self.btn_qr_remote.pack(side="left", padx=(0, 4))

        self.btn_copy_remote = ctk.CTkButton(
            remote_btn_row,
            text="📋",
            width=36,
            height=30,
            font=self.font_label,
            fg_color="#181c28",
            hover_color="#242c3f",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_PRIMARY,
            command=self.on_copy_remote_url
        )
        self.btn_copy_remote.pack(side="left")

        # Кнопка разрешения в брандмауэре
        self.btn_firewall = ctk.CTkButton(
            self.sidebar,
            text="Открыть порт 8080 в Брандмауэре",
            height=26,
            font=self.font_label,
            fg_color="#181c28",
            hover_color="#22283a",
            border_width=1,
            border_color="#23293d",
            text_color=COLOR_TEXT_SECONDARY,
            command=self.on_open_firewall
        )
        self.btn_firewall.pack(fill="x", padx=18, pady=(0, 8))

        sep3 = ctk.CTkFrame(self.sidebar, height=1, fg_color=COLOR_CARD_BORDER)
        sep3.pack(fill="x", padx=18, pady=4)

        # Секция: Действия над проектом
        act_title = ctk.CTkLabel(
            self.sidebar,
            text="Действия над проектом",
            font=self.font_section,
            text_color=COLOR_TEXT_PRIMARY
        )
        act_title.pack(anchor="w", padx=18, pady=(8, 4))

        self.btn_new = ctk.CTkButton(
            self.sidebar,
            text="+ Новый проект",
            height=32,
            font=self.font_body,
            fg_color="#181c28",
            hover_color="#242c3f",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_PRIMARY,
            command=self.on_new_project
        )
        self.btn_new.pack(fill="x", padx=18, pady=2)

        self.btn_open_folder = ctk.CTkButton(
            self.sidebar,
            text="📁 Папка проекта",
            height=32,
            font=self.font_body,
            fg_color="#181c28",
            hover_color="#242c3f",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_PRIMARY,
            command=self.on_open_folder
        )
        self.btn_open_folder.pack(fill="x", padx=18, pady=2)

        self.btn_copy_log = ctk.CTkButton(
            self.sidebar,
            text="📋 Скопировать лог",
            height=32,
            font=self.font_body,
            fg_color="#181c28",
            hover_color="#242c3f",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_PRIMARY,
            command=self.on_copy_log
        )
        self.btn_copy_log.pack(fill="x", padx=18, pady=2)

        self.btn_clear_log = ctk.CTkButton(
            self.sidebar,
            text="🧹 Очистить лог",
            height=32,
            font=self.font_body,
            fg_color="#181c28",
            hover_color="#242c3f",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_PRIMARY,
            command=self.on_clear_log
        )
        self.btn_clear_log.pack(fill="x", padx=18, pady=2)

        footer_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        footer_frame.pack(side="bottom", fill="x", padx=18, pady=10)
        lbl_footer = ctk.CTkLabel(
            footer_frame,
            text="Dual Agent Studio Pro • Zero-Cost TDD",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10),
            text_color=COLOR_TEXT_MUTED
        )
        lbl_footer.pack()

    # =========================================================================
    # 2. ОСНОВНАЯ ОБЛАСТЬ: СЛОТЫ, ТРЕКЕР, ТАБЫ И ЗАПУСК
    # =========================================================================
    def _build_main_area(self):
        self.main_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.main_frame.grid(row=0, column=1, sticky="nsew", padx=16, pady=16)

        self.main_frame.grid_columnconfigure(0, weight=1)
        self.main_frame.grid_rowconfigure(2, weight=1)

        # 1. ПАНЕЛЬ СЛОТОВ АККАУНТОВ GEMINI (Создаем каркас один раз)
        self.accounts_box = ctk.CTkFrame(self.main_frame, fg_color="transparent")
        self.accounts_box.grid(row=0, column=0, sticky="ew", pady=(0, 10))

        acc_header = ctk.CTkFrame(self.accounts_box, fg_color="transparent")
        acc_header.pack(fill="x", pady=(0, 6))

        lbl_acc_title = ctk.CTkLabel(
            acc_header,
            text="Слоты авторизации Gemini 3.8 Flash High (Авто-ротация квот)",
            font=self.font_section,
            text_color=COLOR_TEXT_PRIMARY
        )
        lbl_acc_title.pack(side="left")

        btn_rotate = ctk.CTkButton(
            acc_header,
            text="↻ Ротация слотов",
            width=135,
            height=28,
            font=self.font_btn_sm,
            fg_color="#181c28",
            hover_color="#242c3f",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_PRIMARY,
            command=self.on_rotate
        )
        btn_rotate.pack(side="right")

        self.accounts_container = ctk.CTkFrame(self.accounts_box, fg_color="transparent")
        self.accounts_container.pack(fill="x")

        # Создаем 3 слота статически (без постоянного destroy/recreate)
        self.slot_ui_cards = []
        for s in range(1, 4):
            card = ctk.CTkFrame(
                self.accounts_container,
                corner_radius=8,
                border_width=1,
                border_color=COLOR_CARD_BORDER,
                fg_color=COLOR_CARD_BG
            )
            card.pack(side="left", padx=4, fill="both", expand=True)

            top_line = ctk.CTkFrame(card, fg_color="transparent")
            top_line.pack(fill="x", padx=12, pady=(8, 0))

            lbl_title = ctk.CTkLabel(
                top_line,
                text=f"Слот #{s}",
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
            acc_row.pack(fill="x", padx=12, pady=(4, 8))

            lbl_avatar = ctk.CTkLabel(
                acc_row,
                text="•",
                width=24,
                height=24,
                corner_radius=12,
                fg_color="#1f2538",
                font=self.font_badge,
                text_color="#818cf8"
            )
            lbl_avatar.pack(side="left", padx=(0, 8))

            lbl_name = ctk.CTkLabel(
                acc_row,
                text="Не привязан",
                font=self.font_body,
                text_color=COLOR_TEXT_MUTED,
                anchor="w"
            )
            lbl_name.pack(side="left", fill="x", expand=True)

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
                "btn_primary": btn_primary,
                "btn_menu": btn_menu
            })

        # 2. ТРЕКЕР ЭТАПОВ КОНВЕЙЕРА (STEP PROGRESS)
        self.steps_frame = ctk.CTkFrame(self.main_frame, fg_color=COLOR_SIDEBAR, corner_radius=10)
        self.steps_frame.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        steps_top = ctk.CTkFrame(self.steps_frame, fg_color="transparent")
        steps_top.pack(fill="x", padx=12, pady=(8, 4))

        lbl_pipe_title = ctk.CTkLabel(
            steps_top,
            text="Этапы выполнения проекта",
            font=self.font_section,
            text_color=COLOR_TEXT_PRIMARY
        )
        lbl_pipe_title.pack(side="left")

        self.status_badge = ctk.CTkLabel(
            steps_top,
            text="● Готов к запуску",
            font=self.font_badge,
            text_color=COLOR_SUCCESS
        )
        self.status_badge.pack(side="right")

        self.steps_grid = ctk.CTkFrame(self.steps_frame, fg_color="transparent")
        self.steps_grid.pack(fill="x", padx=8, pady=(0, 8))
        for col in range(4):
            self.steps_grid.grid_columnconfigure(col, weight=1)

        self.step_widgets = []
        step_names = [
            ("01", "Планирование (TDD)", "Claude Sonnet 5.5"),
            ("02", "Генерация кода", "Gemini 3.8 Flash High"),
            ("03", "Тестирование (QA)", "Gemini 3.8 Flash High"),
            ("04", "Аудит качества", "Claude Opus 5.5")
        ]

        for idx, (num, title, agent) in enumerate(step_names):
            box = ctk.CTkFrame(
                self.steps_grid,
                corner_radius=8,
                fg_color=COLOR_CARD_BG,
                border_width=1,
                border_color=COLOR_CARD_BORDER
            )
            box.grid(row=0, column=idx, padx=4, pady=4, sticky="ew")

            top_row = ctk.CTkFrame(box, fg_color="transparent")
            top_row.pack(fill="x", padx=10, pady=(8, 2))

            pill = ctk.CTkLabel(
                top_row,
                text=num,
                font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
                fg_color="#202538",
                corner_radius=4,
                text_color="#818cf8",
                padx=5,
                pady=1
            )
            pill.pack(side="left", padx=(0, 6))

            t_lbl = ctk.CTkLabel(top_row, text=title, font=self.font_body_bold, text_color=COLOR_TEXT_PRIMARY)
            t_lbl.pack(side="left")

            a_lbl = ctk.CTkLabel(box, text=agent, font=self.font_label_muted, text_color=COLOR_TEXT_MUTED)
            a_lbl.pack(anchor="w", padx=10, pady=(0, 4))

            s_lbl = ctk.CTkLabel(box, text="○ Ожидание", font=self.font_badge, text_color=COLOR_TEXT_MUTED)
            s_lbl.pack(anchor="e", padx=10, pady=(0, 8))

            self.step_widgets.append({"frame": box, "title": t_lbl, "agent": a_lbl, "status": s_lbl})

        self.progress_bar = ctk.CTkProgressBar(self.steps_frame, height=3, corner_radius=0, progress_color=COLOR_ACCENT_PRIMARY)
        self.progress_bar.pack(fill="x")
        self.progress_bar.set(0.0)

        # 3. ТАБВЬЮ
        self.tabview = ctk.CTkTabview(
            self.main_frame,
            corner_radius=10,
            fg_color=COLOR_SIDEBAR,
            segmented_button_selected_color=COLOR_ACCENT_PRIMARY,
            segmented_button_selected_hover_color=COLOR_ACCENT_HOVER,
            segmented_button_fg_color=COLOR_CARD_BG,
            segmented_button_unselected_color=COLOR_CARD_BG,
            segmented_button_unselected_hover_color="#222738"
        )
        self.tabview.grid(row=2, column=0, sticky="nsew", pady=(0, 10))

        self.tab_console = self.tabview.add("💻 Терминал и Логи")
        self.tab_plan = self.tabview.add("📋 План проекта")
        self.tab_qa = self.tabview.add("🧪 Отчёт QA")
        self.tab_review = self.tabview.add("⚖ Отчёт Ревьюера")
        self.tab_remote = self.tabview.add("🌐 Удалённый доступ")

        self.tabview.configure(command=self._on_tab_changed)

        # Консоль монтируется сразу
        self.tab_console.grid_columnconfigure(0, weight=1)
        self.tab_console.grid_rowconfigure(0, weight=1)
        self.console = ctk.CTkTextbox(
            self.tab_console,
            font=self.font_code,
            corner_radius=8,
            fg_color=COLOR_CONSOLE_BG,
            text_color="#e2e8f0"
        )
        self.console.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)
        self._print_welcome_banner()

        # 4. НИЖНЯЯ ПАНЕЛЬ ЗАПУСКА
        self.input_frame = ctk.CTkFrame(self.main_frame, fg_color="transparent")
        self.input_frame.grid(row=3, column=0, sticky="ew")

        self.btn_clear_input = ctk.CTkButton(
            self.input_frame,
            text="✕ Очистить",
            width=95,
            height=44,
            corner_radius=8,
            fg_color="#181c28",
            hover_color="#242c3f",
            border_width=1,
            border_color="#272e42",
            font=self.font_label,
            text_color=COLOR_TEXT_SECONDARY,
            command=lambda: self.entry_goal.delete(0, "end")
        )
        self.btn_clear_input.pack(side="left", padx=(0, 8))

        self.entry_goal = ctk.CTkEntry(
            self.input_frame,
            placeholder_text="Введите задачу для конвейера (например: 'Консольный текстовый редактор' или 'REST API сервер')...",
            height=44,
            corner_radius=8,
            fg_color="#0e111a",
            border_color="#272e42",
            border_width=1,
            text_color=COLOR_TEXT_PRIMARY,
            placeholder_text_color=COLOR_TEXT_MUTED,
            font=self.font_body
        )
        self.entry_goal.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.btn_stop = ctk.CTkButton(
            self.input_frame,
            text="⏹ Прервать",
            height=44,
            width=110,
            corner_radius=8,
            font=self.font_btn,
            fg_color="#181c28",
            border_color="#222738",
            border_width=1,
            text_color="#475569",
            state="disabled",
            command=self.on_stop
        )
        self.btn_stop.pack(side="right")

        self.btn_start = ctk.CTkButton(
            self.input_frame,
            text="▶ Запустить проект",
            height=44,
            width=175,
            corner_radius=8,
            font=self.font_btn,
            fg_color="#059669",
            hover_color="#047857",
            text_color="#ffffff",
            command=self.on_start
        )
        self.btn_start.pack(side="right", padx=(0, 8))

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

        self.refresh_plan_view()
        self.refresh_qa_report()
        self.refresh_review_report()

    def _on_tab_changed(self):
        if not self._secondary_tabs_built:
            self._build_secondary_tabs()

        if self.tabview.get() == "Удалённый доступ (Dashboard)" and not self._remote_tab_built:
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

        curr_url = getattr(self, "remote_active_url", "") or f"http://{get_best_lan_ip()}:8080"
        self.lbl_big_lan_url = ctk.CTkLabel(
            left_main,
            text=curr_url,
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
            command=lambda: self._copy_text(f"http://{get_best_lan_ip()}:8080")
        )
        btn_copy_lan.pack(side="left")

    def _print_welcome_banner(self):
        self.console.insert("end", "┌─────────────────────────────────────────────────────────────┐\n")
        self.console.insert("end", "│  DUAL AGENT STUDIO PRO • Autonomous TDD Pipeline            │\n")
        self.console.insert("end", "│  • Архитектор  : Claude Sonnet 5.5 (Автопереключение)        │\n")
        self.console.insert("end", "│  • Воркер      : Gemini 3.8 Flash High                      │\n")
        self.console.insert("end", "│  • QA Тесты    : Gemini 3.8 Flash High (Автотесты)          │\n")
        self.console.insert("end", "│  • Ревьюер     : Claude Opus 5.5 (Контроль качества)        │\n")
        self.console.insert("end", "└─────────────────────────────────────────────────────────────┘\n")
        self.console.insert("end", "ℹ Введите цель проекта в поле внизу и нажмите «Запустить проект».\n\n")

    # =========================================================================
    # УДАЛЕННЫЙ ДОСТУП
    # =========================================================================
    def _auto_start_remote_server(self):
        url = start_remote_server(8080)
        if url:
            self.switch_remote.select()
            lan_url = f"http://{get_best_lan_ip()}:8080"
            self.remote_active_url = lan_url
            self.lbl_remote_url.configure(text=f"● Wi-Fi: {get_best_lan_ip()}:8080", text_color="#818cf8")
            self.btn_open_remote.configure(state="normal")
            if hasattr(self, "lbl_lan_direct"):
                self.lbl_lan_direct.configure(text=f"Прямой адрес: {lan_url} (локально: http://localhost:8080)")
            self.log(f"✔ Удаленный веб-сервер запущен: {lan_url}")
            threading.Thread(target=self._run_tunnel_thread, daemon=True).start()
        else:
            self.switch_remote.deselect()
            self.remote_active_url = ""
            self.lbl_remote_url.configure(text="○ Выключен", text_color=COLOR_TEXT_MUTED)

    def on_toggle_remote(self):
        if self.switch_remote.get() == 1:
            url = start_remote_server(8080)
            if url:
                lan_url = f"http://{get_best_lan_ip()}:8080"
                self.remote_active_url = lan_url
                self.lbl_remote_url.configure(text=f"● Wi-Fi: {get_best_lan_ip()}:8080", text_color="#818cf8")
                self.btn_open_remote.configure(state="normal")
                self.log(f"✔ Удаленный веб-сервер активирован: {lan_url}")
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
            self.log("✔ Удаленный доступ остановлен")

    def on_open_firewall(self):
        msg = (
            "Открыть входящий порт 8080 в Брандмауэре Windows?\n\n"
            "Это снимет блокировку Windows Firewall, после чего ваш телефон "
            "сможет свободно подключиться по локальной сети Wi-Fi.\n\n"
            "В открывшемся окне подтвердите повышение прав (Да)."
        )
        if messagebox.askyesno("Брандмауэр Windows", msg):
            self.log("🛡 Запрос открытия порта 8080 в Брандмауэре Windows...")
            ok = open_firewall_rule_elevated()
            if ok:
                self.log("✔ Команда открытия порта отправлена. Подтвердите окно Windows UAC.")
            else:
                messagebox.showerror("Ошибка", "Не удалось отправить запрос на открытие порта.")

    def on_toggle_tunnel(self):
        if hasattr(self, "btn_tunnel"):
            self.btn_tunnel.configure(text="⏳ Подключение...", state="disabled")
        if hasattr(self, "lbl_tab_remote_status"):
            self.lbl_tab_remote_status.configure(text="● Запуск туннеля...", text_color="#818cf8")
        self.log("🌍 Запуск защищенного HTTPS-туннеля для телефона...")
        stop_tunnel()
        threading.Thread(target=self._run_tunnel_thread, daemon=True).start()

    def _run_tunnel_thread(self):
        url = start_tunnel(8080)
        if url:
            self.after(0, lambda: self._on_tunnel_connected(url))
        else:
            self.after(0, lambda: self._on_tunnel_failed())

    def _on_tunnel_connected(self, url: str):
        self.remote_active_url = url
        self.lbl_remote_url.configure(text="● HTTPS активен", text_color=COLOR_SUCCESS)
        if hasattr(self, "lbl_big_lan_url"):
            self.lbl_big_lan_url.configure(text=url, text_color=COLOR_SUCCESS)
        if hasattr(self, "lbl_tab_remote_status"):
            self.lbl_tab_remote_status.configure(text="● Туннель активен", text_color=COLOR_SUCCESS)
        if hasattr(self, "btn_tunnel"):
            self.btn_tunnel.configure(text="Перезапустить туннель", state="normal")
        self._update_qr(url)
        self.log(f"✔ Защищенный HTTPS-туннель успешно запущен: {url}")

    def _on_tunnel_failed(self):
        lan_url = f"http://{get_best_lan_ip()}:8080"
        self.remote_active_url = lan_url
        self.lbl_remote_url.configure(text=f"● Wi-Fi: {get_best_lan_ip()}:8080", text_color="#818cf8")
        if hasattr(self, "lbl_big_lan_url"):
            self.lbl_big_lan_url.configure(text=lan_url, text_color="#818cf8")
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
        target = getattr(self, "remote_active_url", "") or f"http://{get_best_lan_ip()}:8080"
        webbrowser.open(target)

    def on_copy_remote_url(self):
        target = getattr(self, "remote_active_url", "") or f"http://{get_best_lan_ip()}:8080"
        self._copy_text(target)

    def _copy_text(self, text: str):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.log(f"✔ Ссылка скопирована: {text}")

    def on_show_qr_dialog(self):
        target_url = getattr(self, "remote_active_url", "") or f"http://{get_best_lan_ip()}:8080"

        dialog = ctk.CTkToplevel(self)
        dialog.title("QR-код для смартфона")
        dialog.geometry("340x440")
        dialog.resizable(False, False)
        dialog.configure(fg_color=COLOR_BG_DARK)
        dialog.grab_set()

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

        lbl_u = ctk.CTkLabel(dialog, text=target_url, font=ctk.CTkFont(family=FONT_CODE_FAMILY, size=11, weight="bold"), text_color="#818cf8")
        lbl_u.pack(pady=6)

        btn_c = ctk.CTkButton(
            dialog,
            text="Скопировать ссылку",
            height=30,
            font=self.font_btn,
            fg_color=COLOR_ACCENT_PRIMARY,
            hover_color=COLOR_ACCENT_HOVER,
            command=lambda: [self.clipboard_clear(), self.clipboard_append(target_url), dialog.destroy()]
        )
        btn_c.pack(pady=4)

    # =========================================================================
    # УПРАВЛЕНИЕ СЛОТАМИ АККАУНТОВ GEMINI (БЕЗ УДАЛЕНИЯ ВИДЖЕТОВ)
    # =========================================================================
    def update_accounts_cards(self):
        accounts = get_account_status()
        acc_dict = {a.get("slot", 1): a for a in accounts}

        for card_data in self.slot_ui_cards:
            slot = card_data["slot"]
            acc = acc_dict.get(slot, {})

            is_active = acc.get("is_active", False)
            is_saved = acc.get("is_saved", False)
            name = acc.get("name", "") or "Не привязан"

            if is_active:
                border_col = COLOR_SUCCESS
                badge_text = "● Активен"
                badge_col = COLOR_SUCCESS
                name_col = COLOR_TEXT_PRIMARY
            elif is_saved:
                border_col = COLOR_ACCENT_PRIMARY
                badge_text = "● Готов"
                badge_col = COLOR_ACCENT_PRIMARY
                name_col = COLOR_TEXT_SECONDARY
            else:
                border_col = COLOR_CARD_BORDER
                badge_text = "○ Свободен"
                badge_col = COLOR_TEXT_MUTED
                name_col = COLOR_TEXT_MUTED

            card_data["frame"].configure(border_color=border_col)
            card_data["badge"].configure(text=badge_text, text_color=badge_col)
            card_data["name"].configure(text=name, text_color=name_col)

            if "avatar" in card_data:
                av = card_data["avatar"]
                if is_saved and name:
                    letter = name[0].upper()
                    if is_active:
                        av.configure(text=letter, fg_color="#10362c", text_color="#34d399")
                    else:
                        av.configure(text=letter, fg_color="#20263b", text_color="#a5b4fc")
                else:
                    av.configure(text="•", fg_color="#181c28", text_color="#64748b")

            btn_p = card_data["btn_primary"]
            btn_m = card_data["btn_menu"]

            if is_active:
                btn_p.configure(
                    text="✔ Активен",
                    state="disabled",
                    fg_color="#102a24",
                    border_color="#10b981",
                    border_width=1,
                    text_color="#10b981"
                )
            elif is_saved:
                btn_p.configure(
                    text="Выбрать слот",
                    state="normal",
                    fg_color="#1e2438",
                    hover_color="#2a334e",
                    border_color="#384366",
                    border_width=1,
                    text_color="#c7d2fe",
                    command=lambda s=slot: self.on_switch_slot(s)
                )
            else:
                btn_p.configure(
                    text="+ Привязать",
                    state="normal",
                    fg_color="#181c28",
                    hover_color="#222838",
                    border_color="#272e42",
                    border_width=1,
                    text_color=COLOR_TEXT_PRIMARY,
                    command=lambda s=slot: self.on_save_slot(s)
                )

            btn_m.configure(command=lambda s=slot, n=name, sa=is_saved: self._show_slot_menu(s, n, sa))

    def _show_slot_menu(self, slot: int, current_name: str, is_saved: bool):
        dialog = ctk.CTkToplevel(self)
        dialog.title(f"Слот #{slot}")
        dialog.geometry("280x230")
        dialog.resizable(False, False)
        dialog.configure(fg_color=COLOR_BG_DARK)
        dialog.grab_set()

        lbl = ctk.CTkLabel(dialog, text=f"Управление Слотом #{slot}", font=self.font_section, text_color=COLOR_TEXT_PRIMARY)
        lbl.pack(pady=(14, 10))

        btn_auth = ctk.CTkButton(
            dialog,
            text="Авторизовать в браузере",
            height=30,
            font=self.font_label,
            fg_color="#1c2130",
            hover_color="#282f44",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_PRIMARY,
            command=lambda: [dialog.destroy(), self.on_authorize_slot(slot)]
        )
        btn_auth.pack(fill="x", padx=16, pady=3)

        btn_save = ctk.CTkButton(
            dialog,
            text="Сохранить текущий вход",
            height=30,
            font=self.font_label,
            fg_color="#1c2130",
            hover_color="#282f44",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_PRIMARY,
            command=lambda: [dialog.destroy(), self.on_save_slot(slot)]
        )
        btn_save.pack(fill="x", padx=16, pady=3)

        btn_ren = ctk.CTkButton(
            dialog,
            text="Переименовать",
            height=30,
            font=self.font_label,
            fg_color="#1c2130",
            hover_color="#282f44",
            border_width=1,
            border_color="#272e42",
            text_color=COLOR_TEXT_PRIMARY,
            command=lambda: [dialog.destroy(), self.on_rename_slot(slot, current_name)]
        )
        btn_ren.pack(fill="x", padx=16, pady=3)

        if is_saved:
            btn_del = ctk.CTkButton(
                dialog,
                text="Очистить слот",
                height=30,
                font=self.font_label,
                fg_color="#26171d",
                hover_color="#3d1e29",
                border_width=1,
                border_color="#451e29",
                text_color=COLOR_DANGER,
                command=lambda: [dialog.destroy(), self.on_clear_slot(slot)]
            )
            btn_del.pack(fill="x", padx=16, pady=3)

    def on_switch_slot(self, slot: int):
        success = switch_account(slot)
        if success:
            self.update_accounts_cards()
            self.log(f"✔ Активный слот переключен на #{slot}")
        else:
            messagebox.showerror("Ошибка", f"Не удалось переключиться на Слот #{slot}")

    def on_authorize_slot(self, slot: int):
        msg = f"Открыть окно авторизации Google для Слота #{slot}?\n\nВ открывшемся браузере выберите ваш аккаунт Google. После завершения авторизация привяжется к этому слоту."
        if messagebox.askyesno("Авторизация Google", msg):
            self.log(f"🔑 Запуск авторизации Google для Слота #{slot}...")
            threading.Thread(target=self._run_authorize_thread, args=(slot,), daemon=True).start()

    def _run_authorize_thread(self, slot: int):
        authorize_slot_interactive(slot)
        self.after(500, self.update_accounts_cards)
        self.after(500, lambda: self.log(f"✔ Авторизация для Слота #{slot} успешно обновлена"))

    def on_save_slot(self, slot: int):
        email = get_current_email()
        prompt_text = f"Привязать текущий профиль '{email}' к Слоту #{slot}?" if email else f"Сохранить текущую авторизацию в Слот #{slot}?"
        if messagebox.askyesno("Сохранить слот", prompt_text):
            success = save_current_account(slot)
            if success:
                self.update_accounts_cards()
                self.log(f"✔ Авторизация успешно сохранена в Слот #{slot}")
            else:
                messagebox.showwarning("Внимание", "Файл авторизации токена не найден.")

    def on_clear_slot(self, slot: int):
        if messagebox.askyesno("Очистить слот", f"Удалить профиль из Слота #{slot}?"):
            delete_slot(slot)
            self.update_accounts_cards()
            self.log(f"✔ Слот #{slot} очищен")

    def on_rename_slot(self, slot: int, old_name: str):
        new_name = simpledialog.askstring("Переименовать слот", f"Введите название для Слота #{slot}:", initialvalue=old_name)
        if new_name and new_name.strip():
            rename_slot(slot, new_name.strip())
            self.update_accounts_cards()
            self.log(f"✔ Слот #{slot} переименован в '{new_name.strip()}'")

    def on_rotate(self):
        new_slot = rotate_to_next_account()
        self.update_accounts_cards()
        self.log(f"↻ Выполнена ротация слотов (активен Слот #{new_slot})")

    # =========================================================================
    # УПРАВЛЕНИЕ ЭТАПАМИ (PIPELINE STEP TRACKER)
    # =========================================================================
    def reset_pipeline_steps(self):
        for col in range(4):
            self.step_widgets[col]["frame"].configure(border_color=COLOR_CARD_BORDER, fg_color=COLOR_CARD_BG, border_width=1)
            self.step_widgets[col]["status"].configure(text="○ Ожидание", text_color=COLOR_TEXT_MUTED)
        self.progress_bar.set(0.0)

    def set_step_active(self, step_idx: int):
        for col in range(step_idx):
            self.step_widgets[col]["frame"].configure(border_color=COLOR_SUCCESS, fg_color="#10201d", border_width=1)
            self.step_widgets[col]["status"].configure(text="✔ Готово", text_color=COLOR_SUCCESS)

        self.step_widgets[step_idx]["frame"].configure(border_color="#4f46e5", fg_color="#171b2d", border_width=1)
        self.step_widgets[step_idx]["status"].configure(text="● В работе...", text_color="#818cf8")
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
    def log(self, text: str):
        cleaned = text.strip()
        if not cleaned:
            self.console.insert("end", "\n")
            self.console.see("end")
            return

        if any(marker in cleaned for marker in ["[PHASE:", "[TASK_START:", "[TASK_DONE:"]):
            return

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
        self.console.see("end")

    def on_clear_log(self):
        self.console.delete("1.0", "end")
        self._print_welcome_banner()

    def on_copy_log(self):
        text = self.console.get("1.0", "end").strip()
        self.clipboard_clear()
        self.clipboard_append(text)
        self.btn_copy_log.configure(text="Скопировано!", fg_color=COLOR_SUCCESS)
        self.after(1500, lambda: self.btn_copy_log.configure(text="Скопировать лог", fg_color="#1c2130"))

    def on_open_folder(self):
        try:
            if sys.platform == "win32":
                os.startfile(".")
            else:
                subprocess.Popen(["xdg-open", "."])
            self.log("✔ Папка проекта открыта в Проводнике")
        except Exception as e:
            self.log(f"✖ Не удалось открыть папку: {e}")

    def on_new_project(self):
        if self.current_process is not None:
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

        with open("plan.json", "w", encoding="utf-8") as f:
            json.dump({"project_goal": "", "tasks": []}, f, indent=2)
        with open("qa_report.txt", "w", encoding="utf-8") as f:
            f.write("Тестировщик : Ожидание запуска\nВердикт     : ОЖИДАНИЕ ЗАПУСКА\n────────────────────────────────────────────────────────────\nОтчёт QA ещё не сформирован. После генерации кода тестировщик Gemini 3.8 Flash High проведет тестирование.\n")
        with open("review_report.txt", "w", encoding="utf-8") as f:
            f.write("Ревьюер : Ожидание запуска\nВердикт : ОЖИДАНИЕ ЗАПУСКА\n────────────────────────────────────────────────────────────\nОтчёт ревьюера ещё не сформирован.\n")

        self.refresh_plan_view()
        self.refresh_qa_report()
        self.refresh_review_report()
        self.tabview.set("💻 Терминал и Логи")
        self.log("ℹ Создана новая рабочая область. Введите задачу в поле внизу.")

    def on_clean_plan(self):
        with open("plan.json", "w", encoding="utf-8") as f:
            json.dump({"project_goal": "", "tasks": []}, f, indent=2)
        with open("qa_report.txt", "w", encoding="utf-8") as f:
            f.write("Тестировщик : Ожидание запуска\nВердикт     : ОЖИДАНИЕ ЗАПУСКА\n────────────────────────────────────────────────────────────\nОтчёт QA ещё не сформирован.\n")
        with open("review_report.txt", "w", encoding="utf-8") as f:
            f.write("Ревьюер : Ожидание запуска\nВердикт : ОЖИДАНИЕ ЗАПУСКА\n────────────────────────────────────────────────────────────\nОтчёт ревьюера ещё не сформирован.\n")
        self.entry_goal.delete(0, "end")
        self.refresh_plan_view()
        self.refresh_qa_report()
        self.refresh_review_report()
        self.log("✔ План и цель проекта полностью очищены")

    def refresh_plan_view(self):
        if not hasattr(self, "plan_textbox"):
            return
        if not os.path.exists("plan.json"):
            if hasattr(self, "lbl_plan_goal"):
                self.lbl_plan_goal.configure(text="Цель: не задана (введите задачу внизу)")
            self.plan_textbox.delete("1.0", "end")
            self.plan_textbox.insert("end", "План пуст. Введите цель нового проекта внизу и нажмите «Запустить проект».")
            return

        try:
            with open("plan.json", "r", encoding="utf-8") as f:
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

            self.plan_textbox.delete("1.0", "end")
            self.plan_textbox.insert("end", f"┌─────────────────────────────────────────────────────────────\n")
            self.plan_textbox.insert("end", f"│ АРХИТЕКТУРНЫЙ ПЛАН (Claude Sonnet 5.5 + Gemini 3.8 Flash High)\n")
            self.plan_textbox.insert("end", f"│ Цель: {goal}\n")
            self.plan_textbox.insert("end", f"└─────────────────────────────────────────────────────────────\n\n")

            tasks = plan.get("tasks", [])
            if not tasks:
                self.plan_textbox.insert("end", "В плане пока нет задач.\n")
                return

            for t in tasks:
                tid = t.get("id", "?")
                target = t.get("target_file", "")
                raw_desc = t.get("description", "")
                exists = os.path.exists(target)
                status_str = "СОЗДАН ✓" if exists else "ОЖИДАЕТ..."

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
        if not os.path.exists("qa_report.txt"):
            if hasattr(self, "lbl_qa_verdict"):
                self.lbl_qa_verdict.configure(text="ВЕРДИКТ: ОЖИДАНИЕ ЗАПУСКА", text_color=COLOR_TEXT_MUTED)
            self.qa_textbox.delete("1.0", "end")
            self.qa_textbox.insert("end", "Отчёт тестировщика ещё не сформирован.\nПосле генерации кода тестировщик Gemini 3.8 Flash High проведет тестирование.")
            return

        try:
            with open("qa_report.txt", "r", encoding="utf-8") as f:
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
        if not os.path.exists("review_report.txt"):
            if hasattr(self, "lbl_review_verdict"):
                self.lbl_review_verdict.configure(text="ВЕРДИКТ: ОЖИДАНИЕ ЗАПУСКА", text_color=COLOR_TEXT_MUTED)
            self.review_textbox.delete("1.0", "end")
            self.review_textbox.insert("end", "Отчёт ревьюера ещё не сформирован.\nПосле завершения работы воркера Ревьюер проведёт аудит качества.")
            return

        try:
            with open("review_report.txt", "r", encoding="utf-8") as f:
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
        goal = self.entry_goal.get().strip()
        if not goal:
            messagebox.showwarning("Внимание", "Введите цель проекта в поле внизу перед запуском!")
            return

        arch_sel = self.opt_architect.get()
        if "Gemini" in arch_sel:
            architect_arg = "gemini"
        elif "Claude" in arch_sel and "Авто" not in arch_sel:
            architect_arg = "claude"
        else:
            architect_arg = "auto"

        qa_sel = self.opt_qa.get()
        qa_arg = "gemini" if "Gemini" in qa_sel else "claude"

        rev_sel = self.opt_reviewer.get()
        if "Gemini" in rev_sel:
            reviewer_arg = "gemini"
        elif "Claude" in rev_sel and "Авто" not in rev_sel:
            reviewer_arg = "claude"
        else:
            reviewer_arg = "auto"

        self.btn_start.configure(state="disabled", text="⏳ Выполняется...")
        self.btn_stop.configure(
            state="normal",
            fg_color="#dc2626",
            hover_color="#b91c1c",
            border_color="#ef4444",
            text_color="#ffffff"
        )
        self.status_badge.configure(text="● Конвейер в работе...", text_color="#818cf8")

        self.reset_pipeline_steps()
        self.tabview.set("💻 Терминал и Логи")

        self.pipeline_thread = threading.Thread(
            target=self._run_pipeline,
            args=(goal, architect_arg, qa_arg, reviewer_arg),
            daemon=True
        )
        self.pipeline_thread.start()

    def on_stop(self):
        if self.current_process and self.current_process.poll() is None:
            self.log("\n⚠ Принудительная остановка конвейера пользователем...")
            try:
                if sys.platform == "win32":
                    subprocess.run(
                        ["taskkill", "/PID", str(self.current_process.pid), "/T", "/F"],
                        capture_output=True,
                        text=True
                    )
                else:
                    self.current_process.kill()
            except Exception as e:
                self.log(f"✖ Ошибка при остановке: {e}")
        self._on_pipeline_finished(success=False, interrupted=True)

    def _run_pipeline(self, goal: str, architect: str, qa_model: str, reviewer: str):
        self.after(0, lambda: self.log(
            "\n" + "─" * 45 + "\n"
            f"🚀 Запуск проекта: '{goal}'\n"
            f"   • Архитектор  : Claude Sonnet 5.5 (режим: {architect})\n"
            f"   • Воркер      : Gemini 3.8 Flash High\n"
            f"   • Тестировщик : Gemini 3.8 Flash High (QA)\n"
            f"   • Ревьюер     : Claude Opus 5.5 (режим: {reviewer})\n"
            + "─" * 45 + "\n"
        ))

        cmd = [
            get_python_interpreter(),
            os.path.join(APP_DIR, "orchestrator.py"),
            goal,
            "--architect",
            architect,
            "--qa",
            qa_model,
            "--reviewer",
            reviewer
        ]

        try:
            self.current_process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                cwd=APP_DIR
            )

            for line in self.current_process.stdout:
                clean_line = line.rstrip()
                self.after(0, lambda l=clean_line: self._handle_pipeline_output(l))

            self.current_process.wait()
            ret_code = self.current_process.returncode
            success = (ret_code == 0)
        except Exception as e:
            self.after(0, lambda err=e: self.log(f"✖ Ошибка конвейера: {err}"))
            success = False
        finally:
            self.current_process = None
            self.after(0, lambda: self._on_pipeline_finished(success=success, interrupted=False))

    def _handle_pipeline_output(self, line: str):
        if "[PHASE:PLANNING]" in line:
            self.set_step_active(0)
            self.status_badge.configure(text="● Архитектура (Claude Sonnet 5.5)...", text_color="#818cf8")
            return
        elif "[PHASE:GENERATION]" in line:
            self.set_step_done(0)
            self.set_step_active(1)
            self.status_badge.configure(text="● Генерация (Gemini 3.8 Flash High)...", text_color="#818cf8")
            self.refresh_plan_view()
            return
        elif "[TASK_START:" in line:
            return
        elif "[TASK_DONE:" in line:
            self.refresh_plan_view()
            return
        elif "[PHASE:QA]" in line:
            self.set_step_done(1)
            self.set_step_active(2)
            self.status_badge.configure(text="● Тестирование (QA: Gemini 3.8 Flash High)...", text_color="#818cf8")
            return
        elif "[PHASE:REVIEW]" in line:
            self.set_step_done(2)
            self.set_step_active(3)
            self.status_badge.configure(text="● Аудит качества (Claude Opus 5.5)...", text_color="#818cf8")
            self.refresh_qa_report()
            return
        elif "[PHASE:COMPLETE:APPROVED]" in line:
            self.set_step_done(3)
            self.progress_bar.set(1.0)
            self.status_badge.configure(text="● Проект успешно принят!", text_color=COLOR_SUCCESS)
            self.refresh_qa_report()
            self.refresh_review_report()
            self.refresh_plan_view()
            return
        elif "[PHASE:COMPLETE:REJECTED]" in line:
            self.set_step_failed(3)
            self.status_badge.configure(text="● Отклонено ревьюером", text_color=COLOR_DANGER)
            self.refresh_qa_report()
            self.refresh_review_report()
            return

        self.log(line)

    def _on_pipeline_finished(self, success: bool, interrupted: bool = False):
        self.btn_start.configure(state="normal", text="▶ Запустить проект")
        self.btn_stop.configure(
            state="disabled",
            fg_color="#181c28",
            border_color="#222738",
            text_color="#475569"
        )
        self.update_accounts_cards()
        self.refresh_plan_view()
        self.refresh_qa_report()
        self.refresh_review_report()

        if interrupted:
            self.status_badge.configure(text="● Работа прервана", text_color=COLOR_DANGER)
        elif success:
            self.status_badge.configure(text="● Проект завершен успешно", text_color=COLOR_SUCCESS)

if __name__ == "__main__":
    app = DualAgentApp()
    app.mainloop()
