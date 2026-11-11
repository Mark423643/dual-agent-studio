import json
import subprocess
import sys
import os
import time
import shutil
import threading
import re
from account_manager import rotate_to_next_account

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

def parse_json_from_output(raw: str) -> dict | None:
    """Извлекает первый валидный JSON-объект даже из смешанного вывода CLI."""
    decoder = json.JSONDecoder()
    for start, char in enumerate(raw):
        if char != "{":
            continue
        try:
            value, _end = decoder.raw_decode(raw[start:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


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
    return (
        "SECTION 1: UNBREAKABLE CORE DIRECTIVE.\n"
        "SECTION 2: CORE PRINCIPLES OF OPERATION (KISS, DRY, FACTUAL SUPREMACY, TDD FIRST).\n"
        "SECTION 3: PERSONA 'ABSOLUTE'. Direct, literal, zero pleasantries, no emojis. Всегда на русском языке.\n\n"
        f"{mem_ctx}"
        f"Ты главный архитектор ПО (Senior Principal Architect). Твоя задача: спроектировать безупречную архитектуру задачи: '{user_goal}'.\n\n"
        "ПРАВИЛА АРХИТЕКТУРНОЙ ДЕКОМПОЗИЦИИ (TDD ПОДХОД):\n"
        "1. Разбей задачу на 2-4 конкретных, строго изолированных шага:\n"
        "   - Шаг 1: Контракты, структуры данных, модели и типизация (typing).\n"
        "   - Шаг 2: Модульные тесты unittest: позитивные тесты, негативные тесты (assertRaises), проверка краевых случаев (пустые значения, None, границы, невалидные типы).\n"
        "   - Шаг 3: Полная реализация логики (production-grade, zero placeholders, контекстные менеджеры with, обработка ошибок).\n"
        "   - Шаг 4 (при необходимости): Интеграция / фасад / запуск.\n"
        "2. В поле 'description' каждой задачи напиши ИСЧЕРПЫВАЮЩУЮ спецификацию для воркера:\n"
        "   - Точные имена классов, методов и функций.\n"
        "   - Сигнатуры со строгой типизацией аргументов и возвращаемых значений.\n"
        "   - Обязательные проверки краевых случаев и типы возбуждаемых исключений (ValueError, TypeError).\n"
        "   - Если задача - тесты: укажи конкретные проверяемые тест-кейсы.\n"
        "3. КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНЫ: заглушки ('// ... existing code ...', 'pass', 'TODO'), неполные решения и оверинжиниринг.\n\n"
        "4. СТРОГИЕ ПРАВИЛА ДЛЯ ПОЛЯ target_file (КРИТИЧЕСКИ ВАЖНО):\n"
        "   - Поле 'target_file' ОБЯЗАНО быть точным относительным путем к КОНКРЕТНОМУ ИСПОЛНЯЕМОМУ ФАЙЛУ (с расширением .py).\n"
        "   - КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО указывать пути к директориям (например 'tests/', 'tests', 'src/').\n"
        "   - Для шага модульных тестов ВСЕГДА указывай конкретный файл внутри каталога tests, например: 'tests/test_strategy.py' или 'tests/test_module.py'.\n\n"
        "Ответь СТРОГО валидным JSON без вступительного текста, без пояснений и без markdown кавычек:\n"
        "{\n"
        f'  "project_goal": "{user_goal}",\n'
        '  "tasks": [\n'
        '    {"id": 1, "description": "Контракты, модели данных и строгая типизация", "target_file": "models.py"},\n'
        '    {"id": 2, "description": "Модульные тесты unittest для проверки моделей и логики", "target_file": "tests/test_strategy.py"},\n'
        '    {"id": 3, "description": "Реализация бизнес-логики и стратегии", "target_file": "strategy.py"}\n'
        '  ]\n'
        "}"
    )

def generate_plan_with_kimi(user_goal: str, allow_fallback: bool = False) -> dict | None:
    print(f"\n[Архитектор] Kimi K3.1 Pro (Kimi Code) проектирует архитектуру задачи: '{user_goal}'...")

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

    stdout_buffer = []
    def read_output():
        out, _ = process.communicate()
        stdout_buffer.append(out)

    reader_thread = threading.Thread(target=read_output)
    reader_thread.start()
    while reader_thread.is_alive():
        elapsed = int(time.time() - start_time)
        print(f"[PROGRESS] [Архитектор] Kimi K3.1 Pro планирует архитектуру... ({elapsed} сек)", flush=True)
        if elapsed >= 300:
            print("\n⚠ Превышен таймаут планирования Kimi Code (300 сек). Завершаем процесс...", flush=True)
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
            except Exception:
                pass
            break
        time.sleep(1)
    reader_thread.join()
    stdout = stdout_buffer[0] if stdout_buffer else ""
    total_time = int(time.time() - start_time)

    if process.returncode != 0:
        err_text = str(stdout).lower()
        if "auth_error" in err_text or "subscription" in err_text:
            print("\n[Лимит/Авторизация] Подписка Kimi Code не активирована или требуется авторизация.")
            print("Для использования Kimi Code оформите тариф Plus на сайте kimi.com/code или выполните kimi login.")
        else:
            print(f"\n[Ошибка] Вызов Kimi Code завершился с кодом: {process.returncode}")
        print(stdout)
        if allow_fallback:
            return None
        sys.exit(1)

    plan = parse_json_from_output(stdout)
    if not plan:
        print("\n[Ошибка] Kimi Code вернул невалидный JSON.")
        print("Ответ модели:\n", stdout)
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
    print(f"\n[Архитектор] Claude Sonnet 5.5 проектирует архитектуру задачи: '{user_goal}'...")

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

    while process.poll() is None:
        elapsed = int(time.time() - start_time)
        print(f"[PROGRESS] [Архитектор] Claude Sonnet 5.5 планирует архитектуру... ({elapsed} сек)", flush=True)
        if elapsed >= 300:
            print("\n⚠ Превышен таймаут планирования Claude (300 сек). Завершаем процесс...", flush=True)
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
            except Exception:
                pass
            break
        time.sleep(1)
    stdout, _ = process.communicate()
    total_time = int(time.time() - start_time)

    if process.returncode != 0:
        err_text = str(stdout).lower()
        if any(k in err_text for k in ["limit", "quota", "429", "resets", "exceeded"]):
            if any(w in err_text for w in ["week", "weekly"]):
                print("\n[Лимит] Недельный лимит Claude Sonnet 5.5 исчерпан")
            else:
                print("\n[Лимит] 5-часовой лимит Claude Sonnet 5.5 исчерпан")
        else:
            print(f"\n[Ошибка] Вызов Claude Sonnet 5.5 завершился с кодом: {process.returncode}")
        print(stdout)
        if allow_fallback:
            return None
        sys.exit(1)
    
    plan = parse_json_from_output(stdout)
    if not plan:
        print("\n[Ошибка] Claude Sonnet 5.5 вернул невалидный JSON.")
        print("Ответ модели:\n", stdout)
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

def generate_plan_with_gemini(user_goal: str, model: str = "gemini-3.8-flash-high") -> dict:
    print(f"\n[Архитектор] Gemini 3.8 Flash High проектирует задачу: '{user_goal}'...")

    prompt = _build_architect_prompt(user_goal)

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
    ]

    for attempt in range(3):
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
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                startupinfo=startupinfo,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            )
        except Exception as e:
            print(f"\n[Ошибка] Сбой запуска agy CLI: {e}")
            sys.exit(1)

        while process.poll() is None:
            elapsed = int(time.time() - start_time)
            print(f"[PROGRESS] [Архитектор] Gemini 3.8 Flash High составляет план... ({elapsed} сек)", flush=True)
            if elapsed >= 300:
                print("\n⚠ Превышен таймаут планирования Gemini (300 сек). Завершаем процесс...", flush=True)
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
                except Exception:
                    pass
                break
            time.sleep(1)
        stdout, _ = process.communicate()
        total_time = int(time.time() - start_time)

        if process.returncode == 0:
            plan = parse_json_from_output(stdout)
            if plan:
                try:
                    normalized = save_validated_plan(plan)
                except (OSError, ValueError) as exc:
                    print(f"\n[Ошибка] Gemini вернул некорректный план: {exc}")
                    if attempt == 2:
                        return {}
                    continue
                print(f"\n[Успешно] Архитектурный план сформирован Gemini 3.8 Flash High за {total_time} сек")
                return normalized
            else:
                print("\n[Ошибка] Gemini 3.8 Flash High вернул невалидный JSON.")
                if attempt == 2:
                    return {}
        else:
            err_text = str(stdout).lower()
            print(f"\n[Ошибка] Вызов Gemini 3.8 Flash High завершился с кодом: {process.returncode}")
            if any(k in err_text for k in ["429", "quota", "exhausted", "limit", "resource"]):
                print("\n[Ротация] Лимит слота исчерпан, выполняю переключение аккаунта...")
                rotate_to_next_account()
                time.sleep(1)
                continue
            else:
                print(stdout)
                break

    return {}

def generate_plan(user_goal: str, architect: str = "kimi") -> dict:
    mode = architect.lower().strip()
    if mode in ["kimi", "kimi-code", "kimi-k3", "kimi-k3.1-pro"]:
        res = generate_plan_with_kimi(user_goal, allow_fallback=True)
        if res:
            return res
        print("\n[Резерв] Kimi вернул некорректный ответ. Автоматически переключаю Архитектора на Gemini 3.8 Flash High...")
        return generate_plan_with_gemini(user_goal)
    elif mode in ["gemini", "gemini-3.8-flash-high", "gemini-flash"]:
        return generate_plan_with_gemini(user_goal)
    elif mode in ["claude", "claude-sonnet"]:
        res = generate_plan_with_claude(user_goal, allow_fallback=True)
        if res:
            return res
        print("\n[Резерв] Claude недоступен. Автоматически переключаю Архитектора на Gemini 3.8 Flash High...")
        return generate_plan_with_gemini(user_goal)
    else:  # auto
        plan = generate_plan_with_kimi(user_goal, allow_fallback=True)
        if plan:
            return plan
        plan = generate_plan_with_claude(user_goal, allow_fallback=True)
        if plan:
            return plan
        print("\n[Внимание] Kimi и Claude недоступны (лимит исчерпан или подписка не подключена)")
        print("[Резерв] Автоматическое переключение на Архитектора: Gemini 3.8 Flash High")
        return generate_plan_with_gemini(user_goal)

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1].strip():
        goal = sys.argv[1].strip()
        arch = sys.argv[2] if len(sys.argv) > 2 else "kimi"
        generate_plan(goal, architect=arch)
    else:
        print("✖ Ошибка: Укажите цель проекта в аргументах команды.")
        sys.exit(1)
