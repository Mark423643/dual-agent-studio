import json
import subprocess
import sys
import os
import signal
import time
import shutil
import threading
import re
from model_registry import (
    AGY_ARCHITECT_MODELS,
    DEFAULT_ARCHITECT_MODEL,
    is_pro_pool_model as _is_pro_pool_model,
    next_pro_pool_model as _next_pro_pool_model,
)
from account_manager import (
    get_active_slot,
    record_slot_auth_error,
    record_slot_rate_limit,
    record_slot_request,
    rotate_to_next_account,
    switch_to_pro_slot,
)
from cli_utils import (
    extract_stream_json_text,
    format_cli_error_preview,
    is_auth_required_error,
    is_capacity_unavailable_error,
    is_eligibility_error,
    is_rate_limit_error,
    kill_process_tree,
    set_fatal_pipeline_error,
    wait_process_with_activity,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _extract_text_from_stream_json(raw: str) -> str:
    """Извлекает итоговый текст ответа из потока stream-json CLI либо возвращает исходный текст."""
    return extract_stream_json_text(raw)


def parse_json_from_output(raw: str) -> dict | None:
    """Извлекает валидный JSON-объект архитектурного плана из смешанного вывода CLI или stream-json."""
    text = _extract_text_from_stream_json(raw)
    decoder = json.JSONDecoder()
    candidates: list[dict] = []
    for start, char in enumerate(text):
        if char != "{":
            continue
        try:
            value, _end = decoder.raw_decode(text[start:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            if "event" in value and ("init" in value or "step_update" in value or "result" in value):
                continue
            if "tasks" in value and "project_goal" in value:
                return value
            if "tasks" in value or "project_goal" in value:
                candidates.append(value)
    return candidates[0] if candidates else None


def _kill_planner_process_tree(pid: int) -> None:
    """Безопасно завершает дерево процессов планировщика."""
    kill_process_tree(pid)


def _wait_planner_process(
    process: subprocess.Popen[str],
    progress_label: str,
    inactivity_timeout_seconds: int = 300,
) -> str:
    """Читает stdout планировщика потоково и прерывает процесс только при реальном зависании."""
    return wait_process_with_activity(
        process,
        progress_label=progress_label,
        inactivity_timeout_seconds=inactivity_timeout_seconds,
        poll_interval_print=1.5,
        hang_marker="планировщик завис",
        kill_fn=_kill_planner_process_tree,
    )


def _sanitize_target_file(raw_target: str, task_id: int, desc: str = "", goal: str = "") -> str:
    """Нормализует путь задачи, авто-исправляет каталоги ('tests/') и блокирует обход каталогов."""
    if not isinstance(raw_target, str) or not raw_target.strip():
        raise ValueError(f"задача #{task_id}: пустой target_file")

    cleaned = raw_target.strip().replace("\\", "/")

    # Проверка на абсолютные пути и диск Windows (C:)
    if (
        cleaned.startswith("/")
        or (len(cleaned) >= 2 and cleaned[1] == ":")
        or os.path.isabs(raw_target)
    ):
        raise ValueError(f"задача #{task_id}: небезопасный путь {raw_target!r}")

    # Сжимаем дублирующиеся слэши (// -> /)
    cleaned = re.sub(r"/+", "/", cleaned)

    # Удаляем безопасный префикс текущей директории './'
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]

    # Удаляем завершающие слэши
    cleaned = cleaned.rstrip("/")

    # Проверяем на пустую строку после очистки
    if not cleaned:
        raise ValueError(f"задача #{task_id}: пустой target_file")

    parts = cleaned.split("/")
    # Запрещаем выход вверх по дереву каталогов ('..') или пустые/точечные сегменты
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"задача #{task_id}: небезопасный путь {raw_target!r}")

    # Авто-дополнение имени файла, если указана папка или имя без расширения
    last_segment = parts[-1]
    is_test_task = any(kw in desc.lower() for kw in ("тест", "test", "unittest", "pytest")) or "test" in cleaned.lower()

    if "." not in last_segment:
        if last_segment in ("tests", "test"):
            # Модель указала папку tests/ или test вместо конкретного файла
            full_context = f"{goal} {desc}".lower()
            if any(w in full_context for w in ("strateg", "стратег")):
                target_name = "test_strategy.py"
            elif any(w in full_context for w in ("model", "модел")):
                target_name = "test_models.py"
            else:
                target_name = "test_suite.py"
            cleaned = f"{cleaned}/{target_name}"
        elif is_test_task:
            cleaned = f"{cleaned}.py"
        else:
            cleaned = f"{cleaned}.py"

    return cleaned


def validate_plan(plan: dict) -> dict:
    """Проверяет контракт плана и запрещает запись задач за пределы проекта."""
    if not isinstance(plan, dict):
        raise ValueError("план должен быть JSON-объектом")
    goal = plan.get("project_goal")
    tasks = plan.get("tasks")
    if not isinstance(goal, str) or not goal.strip():
        raise ValueError("project_goal должен быть непустой строкой")
    if not isinstance(tasks, list) or not tasks:
        raise ValueError("tasks должен содержать хотя бы одну задачу")

    normalized_tasks = []
    seen_ids = set()
    for task in tasks:
        if not isinstance(task, dict):
            raise ValueError("каждая задача должна быть объектом")
        task_id = task.get("id")
        description = task.get("description")
        target_file = task.get("target_file")
        if isinstance(task_id, bool) or not isinstance(task_id, int) or task_id <= 0:
            raise ValueError("id задачи должен быть положительным целым числом")
        if task_id in seen_ids:
            raise ValueError(f"повторяющийся id задачи: {task_id}")
        if not isinstance(description, str) or not description.strip():
            raise ValueError(f"задача #{task_id}: пустое description")

        normalized_path = _sanitize_target_file(
            target_file, task_id=task_id, desc=description, goal=goal
        )
        seen_ids.add(task_id)
        normalized_tasks.append({
            "id": task_id,
            "description": description.strip(),
            "target_file": normalized_path,
            "status": task.get("status", "pending"),
        })
    return {"project_goal": goal.strip(), "tasks": normalized_tasks}


def save_validated_plan(plan: dict) -> dict:
    """Атомарно сохраняет только план, прошедший проверку схемы."""
    normalized = validate_plan(plan)
    temp_path = "plan.json.tmp"
    with open(temp_path, "w", encoding="utf-8") as plan_file:
        json.dump(normalized, plan_file, ensure_ascii=False, indent=2)
    os.replace(temp_path, "plan.json")
    return normalized

def get_kimi_command() -> list[str]:
    kimi_bin = shutil.which("kimi")
    if not kimi_bin:
        default_kimi = os.path.expanduser(r"~\.kimi-code\bin\kimi.exe")
        if os.path.isfile(default_kimi):
            kimi_bin = default_kimi
    if kimi_bin and os.path.isfile(kimi_bin):
        return [kimi_bin]

    js_entry = os.path.expandvars(r"%APPDATA%\npm\node_modules\@moonshot-ai\kimi-code\dist\main.mjs")
    if os.path.isfile(js_entry):
        node_bin = shutil.which("node") or r"C:\Program Files\nodejs\node.exe"
        if os.path.isfile(node_bin):
            return [node_bin, js_entry]
        return ["node", js_entry]

    return [kimi_bin or "kimi"]

def _load_project_memory() -> str:
    mem_file = "project_memory.json"
    if not os.path.exists(mem_file):
        mem_file = ".project_memory.json"
    if os.path.exists(mem_file):
        try:
            with open(mem_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            notes = data.get("notes", "").strip()
            history = data.get("history", [])
            parts = []
            if notes:
                parts.append(f"Контекст, стек и правила проекта:\n{notes}")
            if history:
                approved = [h for h in history if h.get("status") == "APPROVED"]
                if approved:
                    hist_str = "\n".join(f"- {h.get('goal', '')} ({h.get('date', '')})" for h in approved[-5:])
                    parts.append(f"Ранее реализованные цели проекта:\n{hist_str}")
            if parts:
                return "\nПАМЯТЬ ПРОЕКТА (Долгосрочный контекст и соглашения):\n" + "\n\n".join(parts) + "\n\n"
        except Exception:
            pass
    return ""

def _build_architect_prompt(user_goal: str) -> str:
    mem_ctx = _load_project_memory()
    if len(mem_ctx) > 4000:
        mem_ctx = mem_ctx[:3900] + "\n... [память проекта сокращена] ...\n\n"

    max_prompt_chars = 22000
    template_overhead = 2300 + len(mem_ctx)
    max_goal_chars = max(4000, max_prompt_chars - template_overhead)
    safe_goal = user_goal
    if len(safe_goal) > max_goal_chars:
        head = int(max_goal_chars * 0.65)
        tail = max_goal_chars - head - 60
        safe_goal = (
            safe_goal[:head]
            + "\n... [середина ТЗ сокращена под лимит CLI Windows] ...\n"
            + (safe_goal[-tail:] if tail > 0 else "")
        )

    prompt = (
        "SECTION 1: UNBREAKABLE CORE DIRECTIVE.\n"
        "SECTION 2: CORE PRINCIPLES OF OPERATION (KISS, DRY, FACTUAL SUPREMACY, TDD FIRST).\n"
        "SECTION 3: PERSONA 'ABSOLUTE'. Direct, literal, zero pleasantries, no emojis. Всегда на русском языке.\n\n"
        f"{mem_ctx}"
        f"Ты главный архитектор ПО (Senior Principal Architect). Твоя задача: спроектировать безупречную архитектуру задачи:\n{safe_goal}\n\n"
        "ПРАВИЛА АРХИТЕКТУРНОЙ ДЕКОМПОЗИЦИИ (TDD ПОДХОД):\n"
        "1. Разбей задачу на 2-8 конкретных, строго изолированных шагов (СТРОГО 1 целевой файл на 1 задачу в tasks):\n"
        "   - Шаг 1+: Контракты, конфигурация, модели данных, статические каталоги и строгая типизация.\n"
        "   - Шаг тестов: Модульные тесты unittest (tests/test_*.py) с проверкой позитивных кейсов, исключений (assertRaises) и краевых случаев.\n"
        "   - Последующие шаги: Отдельная задача на каждый модуль реализации и точку входа CLI.\n"
        "2. В поле 'description' каждой задачи напиши ИСЧЕРПЫВАЮЩУЮ спецификацию для воркера:\n"
        "   - Точные имена классов, методов и функций.\n"
        "   - Сигнатуры со строгой типизацией аргументов и возвращаемых значений.\n"
        "   - Обязательные проверки краевых случаев и типы возбуждаемых исключений (ValueError, TypeError).\n"
        "   - Если задача - тесты: укажи конкретные проверяемые тест-кейсы.\n"
        "3. КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНЫ: заглушки ('// ... existing code ...', 'pass', 'TODO'), неполные решения, знаки доллара и оверинжиниринг.\n\n"
        "4. СТРОГИЕ ПРАВИЛА ДЛЯ ПОЛЯ target_file (КРИТИЧЕСКИ ВАЖНО):\n"
        "   - Поле 'target_file' ОБЯЗАНО быть точным относительным путем к ОДНОМУ КОНКРЕТНОМУ ФАЙЛУ (с расширением .py).\n"
        "   - КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО указывать пути к директориям (например 'tests/', 'tests', 'src/').\n"
        "   - Для шага модульных тестов ВСЕГДА указывай конкретный файл внутри каталога tests, например: 'tests/test_strategy.py' или 'tests/test_engine.py'.\n\n"
        "5. РЕЖИМ ПЛАНИРОВАНИЯ (БЕЗ ЧТЕНИЯ ФАЙЛОВ):\n"
        "   - НЕ читай файлы проекта, НЕ ищи файлы и НЕ запускай команды в терминале.\n"
        "   - Сразу верни ТОЛЬКО готовый JSON одним ответом без пояснений и без markdown-обертки:\n"
        "{\n"
        '  "project_goal": "Краткая формулировка цели проекта",\n'
        '  "tasks": [\n'
        '    {"id": 1, "description": "Контракты, модели данных и строгая типизация", "target_file": "models.py"},\n'
        '    {"id": 2, "description": "Модульные тесты unittest для проверки моделей и логики", "target_file": "tests/test_strategy.py"},\n'
        '    {"id": 3, "description": "Реализация бизнес-логики и стратегии", "target_file": "strategy.py"}\n'
        "  ]\n"
        "}"
    )
    return prompt

def generate_plan_with_kimi(user_goal: str, allow_fallback: bool = False) -> dict | None:
    print(f"\n[Архитектор] Kimi K3.1 Pro (Kimi Code) проектирует архитектуру задачи: '{user_goal[:180]}...'")

    prompt = _build_architect_prompt(user_goal)

    cmd = get_kimi_command() + [
        "-p",
        prompt,
        "--model",
        "kimi-code/k3.1-pro",
        "--output-format",
        "text"
    ]

    start_time = time.time()
    startupinfo = subprocess.STARTUPINFO() if sys.platform == "win32" else None
    if startupinfo:
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = 0

    kimi_env = os.environ.copy()
    kimi_env["KIMI_CODE_TRUST_WORKSPACE"] = "1"
    kimi_env["NODE_NO_WARNINGS"] = "1"
    kimi_env["PYTHONIOENCODING"] = "utf-8"
    kimi_env["PYTHONUTF8"] = "1"

    try:
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            env=kimi_env,
            startupinfo=startupinfo,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
    except FileNotFoundError:
        print("\n[Ошибка] Kimi Code CLI не найден в PATH. Установите: npm install -g @moonshot-ai/kimi-code")
        if allow_fallback:
            return None
        sys.exit(1)
    except Exception as e:
        print(f"\n[Ошибка] Не удалось запустить Kimi Code CLI: {e}")
        if allow_fallback:
            return None
        sys.exit(1)

    stdout = _wait_planner_process(
        process,
        "[Архитектор] Kimi K3.1 Pro планирует архитектуру",
        inactivity_timeout_seconds=300,
    )
    total_time = int(time.time() - start_time)

    if process.returncode != 0 or "планировщик завис" in str(stdout).lower():
        err_text = str(stdout).lower()
        if "auth_error" in err_text or "subscription" in err_text or "usage limit" in err_text or "5-hour" in err_text:
            print("\n[Лимит/Авторизация] Исчерпан лимит или отсутствует подписка Kimi Code.")
        elif "планировщик завис" in err_text:
            print("\n[Тайм-аут активности] Kimi Code перестал отвечать и был остановлен.")
        else:
            print(f"\n[Ошибка] Вызов Kimi Code завершился с кодом: {process.returncode}")
        print(stdout[:700].strip())
        if allow_fallback:
            return None
        sys.exit(1)

    plan = parse_json_from_output(stdout)
    if not plan:
        print("\n[Ошибка] Kimi Code вернул невалидный JSON.")
        print("Ответ модели:\n", stdout[:700].strip())
        if allow_fallback:
            return None
        sys.exit(1)

    try:
        normalized = save_validated_plan(plan)
    except (OSError, ValueError) as exc:
        print(f"\n[Ошибка] Kimi Code вернул некорректный план: {exc}")
        if allow_fallback:
            return None
        return {}

    print(f"\n[Успешно] Архитектурный план сформирован Kimi K3.1 Pro за {total_time} сек")
    return normalized

def generate_plan_with_claude(user_goal: str, allow_fallback: bool = False) -> dict | None:
    print(f"\n[Архитектор] Claude Sonnet 5.5 проектирует архитектуру задачи: '{user_goal[:180]}...'")

    prompt = _build_architect_prompt(user_goal)

    cmd = [
        "claude",
        "-p",
        prompt,
        "--model",
        "sonnet",
        "--dangerously-skip-permissions",
        "--effort",
        "medium"
    ]

    clean_env = os.environ.copy()
    clean_env.pop("ANTHROPIC_BASE_URL", None)

    start_time = time.time()
    startupinfo = subprocess.STARTUPINFO() if sys.platform == "win32" else None
    if startupinfo:
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = 0

    try:
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            env=clean_env,
            startupinfo=startupinfo,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
    except Exception as e:
        print(f"\n[Ошибка] Не удалось запустить Claude CLI: {e}")
        if allow_fallback:
            return None
        sys.exit(1)

    stdout = _wait_planner_process(
        process,
        "[Архитектор] Claude Sonnet 5.5 планирует архитектуру",
        inactivity_timeout_seconds=300,
    )
    total_time = int(time.time() - start_time)

    if process.returncode != 0 or "планировщик завис" in str(stdout).lower():
        err_text = str(stdout).lower()
        if any(k in err_text for k in ["limit", "quota", "429", "resets", "exceeded"]):
            if any(w in err_text for w in ["week", "weekly"]):
                print("\n[Лимит] Недельный лимит Claude Sonnet 5.5 исчерпан")
            else:
                print("\n[Лимит] 5-часовой лимит Claude Sonnet 5.5 исчерпан")
        elif any(k in err_text for k in ["oauth", "failed to authenticate", "not logged in"]):
            print("\n[Авторизация] Сессия Claude CLI не авторизована или истекла.")
        else:
            print(f"\n[Ошибка] Вызов Claude Sonnet 5.5 завершился с кодом: {process.returncode}")
        print(stdout[:700].strip())
        if allow_fallback:
            return None
        sys.exit(1)

    plan = parse_json_from_output(stdout)
    if not plan:
        print("\n[Ошибка] Claude Sonnet 5.5 вернул невалидный JSON.")
        print("Ответ модели:\n", stdout[:700].strip())
        if allow_fallback:
            return None
        sys.exit(1)

    try:
        normalized = save_validated_plan(plan)
    except (OSError, ValueError) as exc:
        print(f"\n[Ошибка] Claude вернул некорректный план: {exc}")
        if allow_fallback:
            return None
        return {}

    print(f"\n[Успешно] Архитектурный план сформирован Claude Sonnet 5.5 за {total_time} сек")
    return normalized

def generate_plan_with_gemini(user_goal: str, model: str = DEFAULT_ARCHITECT_MODEL) -> dict:
    if _is_pro_pool_model(model):
        try:
            switch_to_pro_slot()
        except Exception:
            pass
    print(f"\n[Архитектор] {model} проектирует задачу: '{user_goal[:180]}...'")

    prompt = _build_architect_prompt(user_goal)

    for attempt in range(3):
        cmd = [
            "agy",
            "-p",
            prompt,
            "--model",
            model,
            "--dangerously-skip-permissions",
            "--print-timeout",
            "0",
            "--disable-slash-commands",
            "--output-format",
            "stream-json",
        ]
        start_time = time.time()
        startupinfo = subprocess.STARTUPINFO() if sys.platform == "win32" else None
        if startupinfo:
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = 0

        agy_env = os.environ.copy()
        agy_env["NODE_NO_WARNINGS"] = "1"
        agy_env["PYTHONIOENCODING"] = "utf-8"
        agy_env["PYTHONUTF8"] = "1"

        try:
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=agy_env,
                startupinfo=startupinfo,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            )
        except Exception as e:
            print(f"\n[Ошибка] Сбой запуска agy CLI: {e}")
            return {}

        stdout = _wait_planner_process(
            process,
            f"[Архитектор] {model} составляет план",
            inactivity_timeout_seconds=300,
        )
        total_time = int(time.time() - start_time)
        try:
            record_slot_request()
        except Exception:
            pass

        err_text = str(stdout).lower()
        was_hung = any(k in err_text for k in ["планировщик завис", "нет активности"])
        eligibility_blocked = is_eligibility_error(stdout)

        if eligibility_blocked:
            print("\n[Ошибка] Gemini недоступен в текущей локации (Eligibility check failed).")
            set_fatal_pipeline_error(
                "eligibility",
                "Gemini недоступен в текущей локации (Eligibility check failed). Переключите локацию VPN на Индию или США.",
            )
            return {}

        if is_auth_required_error(stdout):
            if _is_pro_pool_model(model):
                print("\n[Авторизация] PRO слот #4 требует повторного входа OAuth.")
                try:
                    record_slot_auth_error(4)
                except Exception:
                    pass
                return {}
            print("\n[Авторизация] Слот Gemini требует повторного входа OAuth. Переключаю слот...")
            try:
                cur = get_active_slot()
                record_slot_auth_error(cur)
                nxt = rotate_to_next_account()
            except Exception:
                cur, nxt = 1, 1
            if nxt != cur:
                time.sleep(1)
                continue
            return {}

        if process.returncode == 0 and not was_hung:
            plan = parse_json_from_output(stdout)
            if plan:
                try:
                    normalized = save_validated_plan(plan)
                except (OSError, ValueError) as exc:
                    print(f"\n[Ошибка] Gemini вернул некорректный план: {exc}")
                    if attempt == 2:
                        return {}
                    continue
                print(f"\n[Успешно] Архитектурный план сформирован {model} за {total_time} сек")
                return normalized
            else:
                print(f"\n[Ошибка] {model} вернул невалидный JSON.")
                if is_rate_limit_error(stdout):
                    if _is_pro_pool_model(model):
                        nxt_model = _next_pro_pool_model(model)
                        print(f"\n[Пул Pro] Квота {model} исчерпана, переключаюсь на независимый пул: {nxt_model}...")
                        model = nxt_model
                    else:
                        print("\n[Ротация] В ответе обнаружен лимит квоты, выполняю переключение аккаунта...")
                        try:
                            record_slot_rate_limit()
                        except Exception:
                            pass
                        rotate_to_next_account()
                    time.sleep(1)
                    continue
                extracted = _extract_text_from_stream_json(stdout)
                if extracted:
                    print(extracted[:700].strip())
                if attempt == 2:
                    return {}
        else:
            print(f"\n[Ошибка] Вызов {model} завершился с кодом: {process.returncode}")
            if is_rate_limit_error(stdout) or is_capacity_unavailable_error(stdout):
                if _is_pro_pool_model(model):
                    nxt_model = _next_pro_pool_model(model)
                    print(f"\n[Пул Pro] Лимит/ёмкость {model} исчерпаны, переключаюсь на независимый пул: {nxt_model}...")
                    model = nxt_model
                else:
                    print("\n[Ротация] Лимит/ёмкость слота исчерпаны, выполняю переключение аккаунта...")
                    try:
                        record_slot_rate_limit()
                    except Exception:
                        pass
                    rotate_to_next_account()
                time.sleep(1)
                continue
            elif was_hung:
                if _is_pro_pool_model(model):
                    nxt_model = _next_pro_pool_model(model)
                    print(f"\n[Пул Pro] Планировщик {model} завис, переключаюсь на независимый пул: {nxt_model}...")
                    model = nxt_model
                else:
                    print("\n[Ротация] Планировщик завис, выполняю переключение аккаунта...")
                    rotate_to_next_account()
                time.sleep(1)
                continue
            else:
                preview = format_cli_error_preview(stdout)
                if preview:
                    print(preview)
                break

    return {}

_AGY_ARCHITECT_MODELS = AGY_ARCHITECT_MODELS


def generate_plan(user_goal: str, architect: str = "kimi") -> dict:
    mode = architect.lower().strip()
    if mode in ["kimi", "kimi-code", "kimi-k3", "kimi-k3.1-pro"]:
        res = generate_plan_with_kimi(user_goal, allow_fallback=True)
        if res:
            return res
        print("\n[Резерв] Kimi вернул некорректный ответ. Автоматически переключаю Архитектора на Gemini Pro...")
        return generate_plan_with_gemini(user_goal, model=DEFAULT_ARCHITECT_MODEL)
    elif mode in ["gemini", "gemini-flash"]:
        return generate_plan_with_gemini(user_goal, model="gemini-4-hydrogen-high")
    elif mode in _AGY_ARCHITECT_MODELS:
        return generate_plan_with_gemini(user_goal, model=mode)
    elif mode in ["claude", "claude-sonnet"]:
        res = generate_plan_with_claude(user_goal, allow_fallback=True)
        if res:
            return res
        print("\n[Резерв] Claude недоступен. Автоматически переключаю Архитектора на Gemini Pro...")
        return generate_plan_with_gemini(user_goal, model=DEFAULT_ARCHITECT_MODEL)
    else:  # auto: каскад по независимым пулам Слота #4 -> Claude CLI -> Kimi
        for pro_model in ("gemini-4-neon-medium", "gemini-4-carbon-medium", "gemini-helium-medium", "claude-sonnet-5-5-medium"):
            plan = generate_plan_with_gemini(user_goal, model=pro_model)
            if plan:
                return plan
        plan = generate_plan_with_claude(user_goal, allow_fallback=True)
        if plan:
            return plan
        print("\n[Резерв] Пробую резервный планировщик Kimi...")
        return generate_plan_with_kimi(user_goal, allow_fallback=True) or {}

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1].strip():
        goal = sys.argv[1].strip()
        arch = sys.argv[2] if len(sys.argv) > 2 else "kimi"
        generate_plan(goal, architect=arch)
    else:
        print("✖ Ошибка: Укажите цель проекта в аргументах команды.")
        sys.exit(1)
