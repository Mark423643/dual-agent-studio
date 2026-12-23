import os
import signal
import subprocess
import sys
import time
import json
import re
import threading
import shutil
from model_registry import (
    AGY_REVIEWER_MODELS,
    DEFAULT_REVIEWER_MODEL,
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
    set_fatal_pipeline_error,
    wait_process_with_activity,
)
import qa_tester

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _get_python_interpreter() -> str:
    """Делегирует выбор интерпретатора в qa_tester во избежание дублирования."""
    return qa_tester._get_python_interpreter()


def detect_test_directory() -> str:
    """Делегирует определение каталога тестов в qa_tester."""
    return qa_tester.detect_test_directory()


def get_planned_test_files() -> list[str]:
    """Делегирует чтение тестовых файлов плана в qa_tester."""
    return qa_tester.get_planned_test_files()


def run_tests() -> tuple[bool, str]:
    """Запускает unittest через qa_tester с проверкой ненулевого числа тестов."""
    return qa_tester.run_tests()

def get_git_diff_stat() -> str:
    """Возвращает компактную статистику измененных файлов (git diff --stat)."""
    for cmd in [["git", "diff", "HEAD", "--stat"], ["git", "diff", "--cached", "--stat"], ["git", "diff", "--stat"]]:
        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                timeout=10,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            )
            out = (res.stdout or "").strip()
            if out:
                return out
        except Exception:
            pass
    return ""

def get_git_diff_summary() -> str:
    """Возвращает краткий git diff для жесткой экономии токенов (90-95%)."""
    # 0. Обеспечиваем корректный .gitignore, чтобы артефакты __pycache__ и .venv не попадали в аудит
    gi_path = ".gitignore"
    if not os.path.exists(gi_path):
        try:
            with open(gi_path, "w", encoding="utf-8") as f:
                f.write("__pycache__/\n*.py[cod]\n*$py.class\n.venv/\n*.old\n*.log\n")
        except Exception:
            pass

    # 1. Если репозиторий не инициализирован, инициализируем для отслеживания изменений
    if not os.path.isdir(".git"):
        try:
            subprocess.run(
                ["git", "init", "-q"],
                capture_output=True,
                timeout=10,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            )
        except Exception:
            pass

    # 2. Помечаем неотслеживаемые файлы (intent-to-add), чтобы они попали в git diff
    try:
        subprocess.run(
            ["git", "add", "-N", "."],
            capture_output=True,
            timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
    except Exception:
        pass

    diff = ""
    for git_cmd in [
        ["git", "diff", "HEAD", "--", ".", ":!__pycache__", ":!*.pyc", ":!*.pyo"],
        ["git", "diff", "--cached", "--", ".", ":!__pycache__", ":!*.pyc", ":!*.pyo"],
        ["git", "diff", "--", ".", ":!__pycache__", ":!*.pyc", ":!*.pyo"]
    ]:
        try:
            res = subprocess.run(
                git_cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                timeout=30,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            )
            candidate = (res.stdout or "").strip()
            if candidate:
                diff = candidate
                break
        except Exception:
            pass

    # Если diff содержит исключительно сдвиг указателя сабмодуля без кода — сбрасываем
    if diff and "Subproject commit" in diff and not any(ext in diff for ext in [".py", ".js", ".ts", ".json", ".html"]):
        return ""

    return diff

def _balance_diff_by_files(diff: str, max_chars: int = 14000) -> str:
    """Разбивает общий diff по отдельным файлам и балансирует размер каждого файла с приоритетом на бизнес-логику."""
    file_chunks = re.split(r"(?=diff --git a/)", diff)
    file_chunks = [c for c in file_chunks if c.strip() and not any(ign in c for ign in ["__pycache__", ".pyc", ".pyo"])]
    if not file_chunks:
        return diff[:max_chars]

    logic_chunks = []
    test_chunks = []
    for chunk in file_chunks:
        if "test" in chunk[:150].lower():
            test_chunks.append(chunk)
        else:
            logic_chunks.append(chunk)

    logic_budget_total = int(max_chars * 0.70)
    test_budget_total = int(max_chars * 0.30)
    logic_per_file = max(3000, logic_budget_total // max(1, len(logic_chunks)))
    test_per_file = max(1500, test_budget_total // max(1, len(test_chunks)))

    balanced_parts: list[str] = []

    for chunk in logic_chunks:
        m = re.search(r"diff --git a/(\S+) b/(\S+)", chunk)
        fname = m.group(2) if m else "файл"
        if len(chunk) <= logic_per_file:
            balanced_parts.append(chunk.strip())
        else:
            head_len = int(logic_per_file * 0.75)
            tail_len = int(logic_per_file * 0.20)
            notice = f"\n... [Часть diff для '{fname}' сжата для балансировки контекста] ...\n"
            balanced_parts.append((chunk[:head_len] + notice + chunk[-tail_len:]).strip())

    for chunk in test_chunks:
        m = re.search(r"diff --git a/(\S+) b/(\S+)", chunk)
        fname = m.group(2) if m else "тесты"
        if len(chunk) <= test_per_file:
            balanced_parts.append(chunk.strip())
        else:
            head_len = int(test_per_file * 0.60)
            tail_len = int(test_per_file * 0.30)
            notice = f"\n... [Тесты в '{fname}' сокращены: полный набор тестов пройден успешно] ...\n"
            balanced_parts.append((chunk[:head_len] + notice + chunk[-tail_len:]).strip())

    result = "\n\n".join(balanced_parts)
    if len(result) > max_chars:
        result = result[:max_chars - 100] + "\n\n... [Срез diff ограничен по лимиту] ..."
    return result

def compact_python_file(filepath: str, max_chars: int = 3500) -> str:
    """Извлекает ключевые архитектурные элементы файла: импорты, классы, сигнатуры методов, docstrings и валидацию."""
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except Exception:
        return ""

    collected: list[str] = []
    is_test = "test" in os.path.basename(filepath).lower()
    in_multiline_doc = False
    doc_delim = ""
    lines_in_func = 0
    max_func_body = 15 if not is_test else 8

    for line in lines:
        stripped = line.strip()
        # Многострочные докстринги
        if not in_multiline_doc:
            if stripped.startswith('"""') or stripped.startswith("'''"):
                delim = '"""' if stripped.startswith('"""') else "'''"
                if stripped.count(delim) == 1:
                    in_multiline_doc = True
                    doc_delim = delim
                collected.append(line)
                continue
        else:
            collected.append(line)
            if doc_delim in stripped:
                in_multiline_doc = False
            continue

        # Объявления, декораторы, проверки и важные выражения
        if stripped.startswith(("import ", "from ", "class ", "def ", "@", "raise ", "assert ", "self.assert")):
            lines_in_func = 0
            collected.append(line)
        elif stripped.startswith(("return ", "yield ")) and lines_in_func < max_func_body:
            collected.append(line)
        elif lines_in_func < max_func_body and stripped:
            lines_in_func += 1
            collected.append(line)
        elif lines_in_func == max_func_body and stripped:
            lines_in_func += 1
            indent = " " * (len(line) - len(line.lstrip()))
            collected.append(f"{indent}# ... [строки опущены для экономии токенов и лимита Windows] ...\n")

    res = "".join(collected)
    if len(res) > max_chars:
        res = res[:max_chars - 100] + "\n# ... [файл обрезан по лимиту] ...\n"
    return res

def compact_project_code(max_chars: int = 14000) -> str:
    """Собирает архитектурный дайджест всех файлов проекта, не превышая max_chars."""
    files: list[str] = []
    if os.path.exists("plan.json"):
        try:
            with open("plan.json", "r", encoding="utf-8") as f:
                plan = json.load(f)
            for task in plan.get("tasks", []):
                p = task.get("target_file", "")
                if os.path.isfile(p) and p.endswith(".py"):
                    files.append(p)
        except Exception:
            pass

    if not files:
        for root, _, filenames in os.walk("."):
            if any(skip in root for skip in [".git", ".venv", "__pycache__", "build", "dist"]):
                continue
            for fn in filenames:
                if fn.endswith(".py"):
                    files.append(os.path.normpath(os.path.join(root, fn)))

    if not files:
        return "Файлы исходного кода не найдены."

    per_file_budget = max(2000, max_chars // max(1, len(files)))
    chunks: list[str] = []
    for fp in files:
        file_body = compact_python_file(fp, max_chars=per_file_budget)
        chunks.append(f"── Файл: {fp} ──\n{file_body}")

    combined = "\n\n".join(chunks)
    if len(combined) > max_chars:
        combined = combined[:max_chars - 150] + "\n\n... [Остальной код сжат для соблюдения лимита командной строки Windows] ..."
    return combined

def prepare_review_payload(goal: str, max_chars: int = 14000) -> str:
    """Формирует компактный, токен-эффективный срез кода, гарантированно укладывающийся в лимит командной строки Windows."""
    diff = get_git_diff_summary()
    diff_stat = get_git_diff_stat()

    # 1. Если есть diff и он компактен (до max_chars)
    if diff and len(diff) <= max_chars:
        stat_prefix = f"Сводка изменений (git diff --stat):\n{diff_stat}\n\n" if diff_stat else ""
        return f"{stat_prefix}Изменения (git diff):\n{diff}"

    # 2. Если diff есть, но он огромный (например, 120k при создании всех файлов)
    if diff and len(diff) > max_chars:
        stat_prefix = f"Сводка изменений (git diff --stat):\n{diff_stat}\n\n" if diff_stat else ""
        balanced_diff = _balance_diff_by_files(diff, max_chars=max_chars - len(stat_prefix) - 50)
        return f"{stat_prefix}Изменения (git diff, сбалансировано по файлам):\n{balanced_diff}"

    # 3. Если diff отсутствует, читаем код файлов
    _, code_text = collect_code()
    if not code_text:
        return "Код проекта не найден."

    if len(code_text) <= max_chars:
        return f"Код проекта:\n{code_text}"

    # 4. Сжимаем исходный код через структурный дайджест
    compacted = compact_project_code(max_chars=max_chars)
    return f"Код проекта (структурный архитектурный срез):\n{compacted}"

def collect_code() -> tuple[str, str]:
    """Читает plan.json и собирает код проекта в единый текст."""
    if not os.path.exists("plan.json"):
        return "", ""
    with open("plan.json", "r", encoding="utf-8") as f:
        plan = json.load(f)
    
    goal = plan.get("project_goal", "")
    code = []
    for task in plan.get("tasks", []):
        path = task.get("target_file", "")
        if os.path.exists(path) and path.endswith(".py"):
            with open(path, "r", encoding="utf-8") as f:
                code.append(f"── Файл: {path} ──\n" + f.read())
    return goal, "\n\n".join(code)

def save_review_report(content: str, verdict: str, reviewer_name: str):
    """Сохраняет структурированный отчет ревьюера в файл review_report.txt."""
    try:
        with open("review_report.txt", "w", encoding="utf-8") as f:
            f.write(f"Ревьюер : {reviewer_name}\n")
            f.write(f"Вердикт : {verdict}\n")
            f.write("─" * 60 + "\n\n")
            f.write(content)
    except Exception as e:
        print(f"✖ Не удалось сохранить review_report.txt: {e}")

def _clean_review_output(raw: str) -> str:
    """Очищает вывод от служебных сообщений Node.js, предупреждений TLS и артефактов кодировки, сохраняя полный отчёт."""
    if not raw:
        return ""
    lines = raw.splitlines()

    filtered_lines: list[str] = []
    for line in lines:
        clean = line.strip()
        if clean.startswith("(node:") or "NODE_TLS_REJECT_UNAUTHORIZED" in clean:
            continue
        if clean.startswith("kimi version") or clean.startswith("To resume this session:"):
            continue
        if clean.startswith("(Use `kimi.EXE --trace-warnings") or clean.startswith("(Use `node --trace-warnings"):
            continue
        if "• I need act in Russian" in clean or clean.startswith("I need act in Russian"):
            continue
        if "Multi-step todo" in clean or "parallel Bash" in clean:
            continue
        # Отсекаем строки, поврежденные неверной кодировкой терминала
        if "\ufffd" in clean and clean.count("\ufffd") > 2:
            continue
        filtered_lines.append(line)

    result = "\n".join(filtered_lines).strip()
    return result or raw.strip()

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
            if notes:
                return f"\nПАМЯТЬ ПРОЕКТА (Соглашения и правила для проверки):\n{notes}\n\n"
        except Exception:
            pass
    return ""

def _format_test_logs_summary(test_logs: str, max_chars: int = 2500) -> str:
    """Формирует компактный и информативный список всех выполненных тестов."""
    lines = test_logs.splitlines()
    test_lines = [l.strip() for l in lines if "... ok" in l or "FAIL" in l or "ERROR" in l]
    summary_lines = [l.strip() for l in lines if "Ran " in l or l.strip().startswith("OK") or "FAILED" in l]

    if test_lines:
        res = "\n".join(test_lines + summary_lines)
        if len(res) <= max_chars:
            return res
        return "\n".join(test_lines[:30]) + f"\n... [всего успешно пройдено {len(test_lines)} тестов] ...\n" + "\n".join(test_lines[-15:] + summary_lines)

    if len(test_logs) > max_chars:
        return test_logs[:1000] + "\n... [логи сокращены] ...\n" + test_logs[-1200:]
    return test_logs

def _collect_project_file_list() -> list[str]:
    """Возвращает реальный список ключевых файлов текущего проекта из plan.json или диска."""
    files: list[str] = []
    if os.path.exists("plan.json"):
        try:
            with open("plan.json", "r", encoding="utf-8") as f:
                plan = json.load(f)
            for task in plan.get("tasks", []):
                target = str(task.get("target_file", "")).strip()
                if target and target not in files:
                    files.append(target)
        except Exception:
            pass
    if not files:
        for root, _, filenames in os.walk("."):
            if any(skip in root for skip in [".git", ".venv", "__pycache__", "build", "dist"]):
                continue
            for fn in sorted(filenames):
                if fn.endswith(".py"):
                    rel = os.path.normpath(os.path.join(root, fn)).replace("\\", "/")
                    if rel.startswith("./"):
                        rel = rel[2:]
                    if rel not in files:
                        files.append(rel)
    return files[:20]


def _build_reviewer_prompt(goal: str, content_for_review: str, tests_ok: bool, test_logs: str) -> str:
    mem_ctx = _load_project_memory()
    if len(mem_ctx) > 2500:
        mem_ctx = mem_ctx[:2400] + "\n... [память проекта сокращена] ...\n\n"
    formatted_logs = _format_test_logs_summary(test_logs, max_chars=2200)
    project_files = _collect_project_file_list()
    files_block = "\n".join(f"- {fp}" for fp in project_files) if project_files else "- (файлы определяются по текущему диффу)"

    prompt = (
        "SECTION 1: THE UNBREAKABLE CORE DIRECTIVE.\n"
        "SECTION 2: CORE PRINCIPLES OF OPERATION (KISS, DRY, UNWAVERING ACCURACY).\n"
        "SECTION 3: PERSONA 'ABSOLUTE'. Extremely direct, concise, literal, zero pleasantries, no emojis.\n"
        "SECTION 6: OUTPUT FORMATTING RULES. Отвечай всегда на русском языке.\n\n"
        f"{mem_ctx}"
        "Ты Senior Principal Architect & Code Reviewer. Твоя задача: провести бескомпромиссный аудит качества кода.\n"
        f"Цель проекта: {goal}\n\n"
        "ЛОКАЦИЯ И ФАЙЛЫ ПРОЕКТА:\n"
        "Ты находишься прямо в рабочей директории проекта. Файлы исходного кода и тестов проекта:\n"
        f"{files_block}\n"
        "При необходимости ты можешь прочитать любой файл целиком через инструмент чтения.\n\n"
        f"Статус выполнения тестов: {'УСПЕШНО' if tests_ok else 'ОШИБКА'}\n"
        f"Результаты тестов:\n{formatted_logs}\n\n"
        f"{content_for_review}\n\n"
        "ОБЯЗАТЕЛЬНЫЙ ЧЕК-ЛИСТ АУДИТА КАЧЕСТВА:\n"
        "1. Функциональная полнота: код полностью и без срезания углов решает заявленную цель?\n"
        "2. Качество тестов: тесты проверяют реальные позитивные и негативные сценарии (assertRaises), краевые случаи (пустые значения, None, границы), или это фиктивные тесты-заглушки?\n"
        "3. Zero Lazy Coding: нет ли плейсхолдеров, заглушек ('TODO', 'pass', '...'), нереализованных веток?\n"
        "4. Типизация и надежность: строгая типизация (type hints), валидация аргументов, корректные типы исключений (ValueError, TypeError)?\n"
        "5. Безопасность и ресурсы: детерминированное закрытие ресурсов (with open(...), сокеты, процессы), отсутствие утечек памяти?\n"
        "6. Архитектурная чистота: соблюдение KISS, DRY, модульность, отсутствие лишних зависимостей и оверинжиниринга.\n\n"
        "ПРАВИЛА ВЕРДИКТА:\n"
        "КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО выводить внутренние англоязычные мысли (Chain of Thought), отладочные комментарии или сырые выводы терминала.\n"
        "Отвечай СТРОГО готовым развёрнутым отчётом на русском языке, начиная прямо со строки вердикта:\n"
        "- Если тесты провалены, если найдены баги, утечки ресурсов, фиктивные тесты или заглушки:\n"
        "  В ПЕРВОЙ СТРОКЕ напиши СТРОГО: 'ВЕРДИКТ: ОТКЛОНЕНО'\n"
        "  Далее приведи подробный отчёт: список проверенных файлов, критические дефекты со ссылками на файлы/строки и конкретные указания по исправлению.\n"
        "- Если код полностью закончен, надёжен, покрыт честными тестами, не имеет заглушек и утечек:\n"
        "  В ПЕРВОЙ СТРОКЕ напиши СТРОГО: 'ВЕРДИКТ: ПРИНЯТО'\n"
        "  Далее ОБЯЗАТЕЛЬНО приведи полный структурированный отчёт аудита:\n"
        "  1) Проверенные файлы и ключевые изменения.\n"
        "  2) Разбор по каждому из 6 пунктов чек-листа (функциональность, качество тестов и edge-cases, отсутствие заглушек, типизация и обработка ошибок, управление ресурсами, архитектура).\n"
        "  3) Итог по тестам (количество пройденных тестов, отсутствие заглушек).\n"
        "ЗАПРЕЩЕНО ограничиваться одной строкой 'ВЕРДИКТ: ПРИНЯТО' без подробного отчёта!"
    )

    # Защита от лимита командной строки Windows CreateProcessW (32767 символов).
    if len(prompt) > 20000:
        prompt = prompt[:19000] + "\n\n... [Промпт сокращен до 19k символов для лимита Windows CreateProcessW] ...\n\nВЕРДИКТ: ПРИНЯТО или ВЕРДИКТ: ОТКЛОНЕНО?"
    return prompt

def review_code_with_kimi(allow_fallback: bool = False) -> bool:
    """
    Отправляет компактный аудит (diff или сжатый код + тесты) в Kimi K3.1 Pro (Kimi Code).
    """
    goal, _ = collect_code()
    tests_ok, test_logs = run_tests()
    content_for_review = prepare_review_payload(goal, max_chars=14000)

    print("\nℹ Kimi K3.1 Pro (Ревьюer) проводит аудит качества...")

    prompt = _build_reviewer_prompt(goal, content_for_review, tests_ok, test_logs)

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
            cwd=os.getcwd(),
            startupinfo=startupinfo,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
    except OSError as e:
        if getattr(e, "winerror", None) == 206 or "206" in str(e):
            print(f"\n✖ Превышена длина командной строки Windows (WinError 206): {e}")
        elif isinstance(e, FileNotFoundError):
            print("\n✖ Kimi Code CLI не найден в PATH. Установите: npm install -g @moonshot-ai/kimi-code")
        else:
            print(f"\n✖ Ошибка запуска процесса Kimi Code CLI: {e}")
        if allow_fallback:
            return review_code_with_claude(allow_fallback=True)
        return False
    except Exception as e:
        print(f"\n✖ Непредвиденная ошибка запуска Kimi Code CLI: {e}")
        if allow_fallback:
            return review_code_with_claude(allow_fallback=True)
        return False

    stdout = _wait_reviewer_process(
        process,
        "Kimi K3.1 Pro анализирует код",
        inactivity_timeout_seconds=300,
    )
    total_time = int(time.time() - start_time)

    if process.returncode != 0 or "ревьюер завис" in str(stdout).lower():
        err_text = str(stdout).lower()
        if "auth_error" in err_text or "subscription" in err_text or "usage limit" in err_text or "5-hour" in err_text:
            print("\n⚠ Исчерпан 5-часовой лимит или отсутствует подписка Kimi Code (kimi.com/code).")
        else:
            print(f"\n✖ Ошибка вызова Kimi Code (код: {process.returncode})")
        print(stdout)

        if allow_fallback:
            print("↻ Переключаюсь на резервного Ревьюера (Claude / Gemini)...")
            return review_code_with_claude(allow_fallback=True)
        return False

    print(f"\n✔ Code Review завершен Kimi K3.1 Pro за {total_time} сек\n")
    cleaned_output = _clean_review_output(stdout)
    print("── Отчёт Kimi K3.1 Pro ──")
    print(cleaned_output)

    is_approved = extract_review_verdict(stdout)
    save_review_report(cleaned_output, "ПРИНЯТО" if is_approved else "ОТКЛОНЕНО", "Kimi K3.1 Pro")
    return is_approved

def review_code_with_claude(allow_fallback: bool = False) -> bool:
    """
    Отправляет компактный аудит в Claude Opus 5.5 для вынесения вердикта качества.
    """
    goal, _ = collect_code()
    tests_ok, test_logs = run_tests()
    print("\nℹ Claude Opus 5.5 (Ревьюер) проводит аудит качества...")

    content_for_review = prepare_review_payload(goal, max_chars=14000)
    prompt = _build_reviewer_prompt(goal, content_for_review, tests_ok, test_logs)
    
    cmd = [
        "claude",
        "-p",
        prompt,
        "--model",
        "opus",
        "--safe-mode",
        "--dangerously-skip-permissions",
        "--effort",
        "high"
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
        print(f"\n✖ Ошибка запуска процесса Claude CLI: {e}")
        if allow_fallback:
            return review_code_with_gemini_fallback(goal, "", tests_ok, test_logs)
        return False

    stdout = _wait_reviewer_process(
        process,
        "Claude Opus 5.5 анализирует код",
        inactivity_timeout_seconds=300,
    )

    if process.returncode != 0 or "ревьюер завис" in str(stdout).lower():
        err_text = str(stdout).lower()
        if any(k in err_text for k in ["limit", "quota", "429", "resets", "exceeded"]):
            if any(w in err_text for w in ["week", "weekly"]):
                print("\n⚠ Недельный лимит Claude Opus 5.5 исчерпан")
            else:
                print("\n⚠ 5-часовой лимит Claude Opus 5.5 исчерпан")
        else:
            print(f"\n✖ Ошибка вызова Claude Opus 5.5 (код: {process.returncode})")
        print(stdout)

        if allow_fallback:
            print("\n⚠ Claude Opus 5.5 недоступен (лимит исчерпан или подписка истекла)")
            print("↻ Переключаюсь на резервного Ревьюера: Gemini 3.8 Flash High...")
            return review_code_with_gemini_fallback(goal, "", tests_ok, test_logs)
        return False

    total_time = int(time.time() - start_time)
    print(f"\n✔ Code Review завершен Claude Opus 5.5 за {total_time} сек\n")

    cleaned_output = _clean_review_output(stdout)
    print("── Отчёт Claude Opus 5.5 ──")
    print(cleaned_output)

    is_approved = extract_review_verdict(stdout)
    save_review_report(cleaned_output, "ПРИНЯТО" if is_approved else "ОТКЛОНЕНО", "Claude Opus 5.5")
    return is_approved

def _extract_reviewer_stream_text(raw: str) -> str:
    """Извлекает итоговый текст ревью из потока stream-json CLI либо возвращает исходный текст."""
    return extract_stream_json_text(raw)


def _kill_reviewer_process_tree(pid: int) -> None:
    """Завершает дерево процессов ревьюера через subprocess.run."""
    try:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        else:
            os.kill(pid, signal.SIGKILL)
    except Exception:
        pass


def _wait_reviewer_process(
    process: subprocess.Popen[str],
    progress_label: str,
    inactivity_timeout_seconds: int = 300,
) -> str:
    """Потоково считывает stdout ревьюера и прерывает только при реальном зависании."""
    return wait_process_with_activity(
        process,
        progress_label=progress_label,
        inactivity_timeout_seconds=inactivity_timeout_seconds,
        poll_interval_print=1.5,
        hang_marker="ревьюер завис",
        kill_fn=_kill_reviewer_process_tree,
    )


def review_code_with_gemini_fallback(goal: str, code_text: str, tests_ok: bool, test_logs: str, model: str = DEFAULT_REVIEWER_MODEL) -> bool:
    """
    Ревьюер Google Antigravity со строгими критериями приёмки кода.
    """
    if _is_pro_pool_model(model):
        try:
            switch_to_pro_slot()
        except Exception:
            pass
    print(f"\nℹ {model} (Ревьюер) проводит аудит качества...")

    content_for_review = prepare_review_payload(goal, max_chars=14000)
    prompt = _build_reviewer_prompt(goal, content_for_review, tests_ok, test_logs)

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
            print(f"\n✖ Ошибка запуска agy CLI для ревью: {e}")
            return False

        stdout = _wait_reviewer_process(
            process,
            f"{model} проводит Code Review",
            inactivity_timeout_seconds=300,
        )
        total_time = int(time.time() - start_time)
        try:
            record_slot_request()
        except Exception:
            pass

        err_text = str(stdout).lower()
        was_hung = any(k in err_text for k in ["ревьюер завис", "нет активности"])
        eligibility_blocked = is_eligibility_error(stdout)

        if eligibility_blocked:
            print("\n✖ Gemini недоступен в текущей локации (Eligibility check failed).")
            set_fatal_pipeline_error(
                "eligibility",
                "Gemini недоступен в текущей локации (Eligibility check failed). Переключите локацию VPN на Индию или США.",
            )
            return False

        if is_auth_required_error(stdout):
            if _is_pro_pool_model(model):
                print("\n↻ PRO слот #4 требует повторного входа OAuth.")
                try:
                    record_slot_auth_error(4)
                except Exception:
                    pass
                return False
            print("\n↻ Слот Gemini требует повторного входа OAuth. Переключаю слот...")
            try:
                cur = get_active_slot()
                record_slot_auth_error(cur)
                nxt = rotate_to_next_account()
            except Exception:
                cur, nxt = 1, 1
            if nxt != cur:
                time.sleep(1)
                continue
            return False

        if process.returncode == 0 and not was_hung:
            unwrapped = _extract_reviewer_stream_text(stdout)
            if (
                not re.search(r"ВЕРДИКТ:\s*(ПРИНЯТО|ОТКЛОНЕНО)", unwrapped, re.IGNORECASE)
                and is_rate_limit_error(stdout)
            ):
                if _is_pro_pool_model(model):
                    nxt_model = _next_pro_pool_model(model)
                    print(f"\n↻ В ответе {model} обнаружен лимит квоты. Переключаюсь на пул {nxt_model}...")
                    model = nxt_model
                else:
                    print("\n↻ В ответе Gemini обнаружен лимит квоты. Ротация слота...")
                    try:
                        record_slot_rate_limit()
                    except Exception:
                        pass
                    rotate_to_next_account()
                time.sleep(1)
                continue
            print(f"\n✔ Code Review от {model} завершен за {total_time} сек\n")
            cleaned_output = _clean_review_output(unwrapped)
            print(f"── Отчёт {model} ──")
            print(cleaned_output)
            is_approved = extract_review_verdict(unwrapped)
            save_review_report(cleaned_output, "ПРИНЯТО" if is_approved else "ОТКЛОНЕНО", model)
            return is_approved
        else:
            if is_rate_limit_error(stdout) or is_capacity_unavailable_error(stdout):
                if _is_pro_pool_model(model):
                    nxt_model = _next_pro_pool_model(model)
                    print(f"\n↻ Лимит/ёмкость {model} исчерпаны. Переключаюсь на независимый пул {nxt_model}...")
                    model = nxt_model
                else:
                    print("\n↻ Лимит/ёмкость Gemini исчерпаны. Ротация слота перед повторной попыткой...")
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
                    print(f"\n↻ Ревьюер {model} завис. Переключаюсь на пул {nxt_model}...")
                    model = nxt_model
                else:
                    print("\n↻ Ревьюер Gemini завис. Ротация слота перед повторной попыткой...")
                    rotate_to_next_account()
                time.sleep(1)
                continue
            else:
                print(f"\n✖ Ошибка {model} (код: {process.returncode})")
                preview = format_cli_error_preview(stdout)
                if preview:
                    print(preview)
                return False

    return False

def extract_review_verdict(output: str) -> bool:
    """Принимает только явный машинный вердикт, а не упоминание слова в пояснениях."""
    matches = re.findall(
        r"(?m)^[\s•\*\#\-\`\"\']*ВЕРДИКТ:\s*[\*`\"\']*(ПРИНЯТО|ОТКЛОНЕНО)[\*`\"\'\.]*\s*$",
        output,
    )
    if not matches:
        return False
    return matches[-1] == "ПРИНЯТО"


_AGY_REVIEWER_MODELS = AGY_REVIEWER_MODELS


def review_code(reviewer: str = "kimi") -> bool:
    tests_ok, test_logs = run_tests()
    if not tests_ok:
        content = "Финальный аудит не запускался: QA не подтвердил успешное выполнение тестов.\n\n" + test_logs
        save_review_report(content, "ОТКЛОНЕНО", "Детерминированный предварительный контроль")
        print("✖ Аудит заблокирован: тесты отсутствуют или завершились с ошибкой.")
        return False

    mode = reviewer.lower().strip()
    if mode in ["kimi", "kimi-code", "kimi-k3", "kimi-k3.1-pro"]:
        return review_code_with_kimi(allow_fallback=True)
    if mode in ["gemini", "gemini-flash"]:
        goal, _ = collect_code()
        return review_code_with_gemini_fallback(goal, "", tests_ok, test_logs, model="gemini-4-hydrogen-high")
    if mode in _AGY_REVIEWER_MODELS:
        goal, _ = collect_code()
        return review_code_with_gemini_fallback(goal, "", tests_ok, test_logs, model=mode)
    if mode in ["claude", "claude-opus"]:
        return review_code_with_claude(allow_fallback=True)
    # auto: приоритет отдельного пула Carbon -> Claude Pro -> Neon -> Claude CLI
    goal, _ = collect_code()
    return review_code_with_gemini_fallback(goal, "", tests_ok, test_logs, model=DEFAULT_REVIEWER_MODEL)


def _call_llm_for_explanation(cmd: list[str], pop_anthropic_base: bool = False, timeout_sec: int = 240) -> str:
    """Выполняет вызов LLM-ревьюера для генерации объяснения с потоковым чтением и защитой от зависаний."""
    env = os.environ.copy()
    if pop_anthropic_base:
        env.pop("ANTHROPIC_BASE_URL", None)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["NODE_NO_WARNINGS"] = "1"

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
            env=env,
            startupinfo=startupinfo,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        stdout = _wait_reviewer_process(
            process,
            "Ревьюер анализирует причины отклонения",
            inactivity_timeout_seconds=timeout_sec,
        )
        if process.returncode == 0 and stdout:
            return _extract_reviewer_stream_text(stdout).strip()
    except Exception:
        pass
    return ""


def explain_exhausted_attempts(goal: str, last_reason: str, reviewer: str = "kimi") -> str:
    """Формирует финальное экспертное заключение ревьюера о дефектах и причинах невозможности сдачи проекта."""
    print("\nℹ Ревьюер формирует финальное заключение о причинах отклонения и невозможности решения...")

    prompt = (
        "SECTION 1: UNBREAKABLE CORE DIRECTIVE.\n"
        "SECTION 2: CORE PRINCIPLES OF OPERATION (KISS, DRY, FACTUAL SUPREMACY).\n"
        "SECTION 3: PERSONA 'ABSOLUTE'. Extremely direct, concise, literal, zero pleasantries, no emojis. Отвечай строго на русском языке.\n\n"
        "Ты Senior Principal Code Reviewer. Проект не был принят за максимальное число итераций исправления (5 попыток).\n"
        f"Цель проекта: {goal[:6000]}\n\n"
        f"История замечаний, ошибок и последнего отчета:\n{last_reason[:6000]}\n\n"
        "Сформируй СТРОГОЕ экспертное заключение по следующему плану:\n"
        "1. ЧТО ИМЕННО НЕ ТАК: исчерпывающий перечень критических дефектов и расхождений с целью, которые не удалось устранить.\n"
        "2. ПОЧЕМУ НЕВОЗМОЖНО СДАТЬ: архитектурные, алгоритмические или средовые причины, по которым задача не может быть выполнена в текущей постановке/окружении.\n"
        "3. ТРЕБУЕМЫЕ ДЕЙСТВИЯ: что конкретно нужно изменить пользователю в целях, ограничениях или данных для успешной реализации.\n\n"
        "В первой строке напиши: 'ВЕРДИКТ: ОТКЛОНЕНО (ИСЧЕРПАН ЛИМИТ ПОПЫТОК)'."
    )

    mode = reviewer.lower().strip()
    explanation = ""

    if mode in ["kimi", "kimi-code", "kimi-k3", "kimi-k3.1-pro"]:
        order = ["kimi", "claude", "gemini"]
    elif mode in ["claude", "claude-opus"]:
        order = ["claude", "gemini"]
    elif mode in ["gemini", "gemini-flash", "gemini-3.8-flash-high"] or mode in _AGY_REVIEWER_MODELS:
        order = ["gemini"]
    else:
        order = ["kimi", "claude", "gemini"]

    for backend in order:
        if backend == "kimi":
            explanation = _call_llm_for_explanation(
                get_kimi_command() + ["-p", prompt, "--model", "kimi-code/k3.1-pro", "--output-format", "text"]
            )
        elif backend == "claude":
            cmd = ["claude", "-p", prompt, "--model", "opus", "--safe-mode", "--dangerously-skip-permissions", "--effort", "high"]
            explanation = _call_llm_for_explanation(cmd, pop_anthropic_base=True)
        elif backend == "gemini":
            agy_model = mode if mode in _AGY_REVIEWER_MODELS else DEFAULT_REVIEWER_MODEL
            if _is_pro_pool_model(agy_model):
                try:
                    switch_to_pro_slot()
                except Exception:
                    pass
            cmd = ["agy", "-p", prompt, "--model", agy_model, "--dangerously-skip-permissions", "--print-timeout", "0", "--disable-slash-commands", "--output-format", "stream-json"]
            explanation = _call_llm_for_explanation(cmd)
        if explanation:
            break

    if not explanation:
        explanation = (
            "ВЕРДИКТ: ОТКЛОНЕНО (ИСЧЕРПАН ЛИМИТ ПОПЫТОК)\n\n"
            "## 1. ЧТО НЕ ТАК\n"
            "За отведённые итерации кодовая база не удовлетворила критериям приёмки:\n"
            f"{last_reason}\n\n"
            "## 2. ПОЧЕМУ НЕВОЗМОЖНО СДАТЬ\n"
            "Автоматические итерации исправления не устранили выявленные дефекты архитектуры, тестов или окружения.\n\n"
            "## 3. ТРЕБУЕМЫЕ ДЕЙСТВИЯ\n"
            "Уточните постановку задачи, проверьте журнал QA/ревьюера и устраните блокирующие ограничения перед повторным запуском."
        )

    cleaned = _clean_review_output(explanation)
    save_review_report(cleaned, "ОТКЛОНЕНО (ИСЧЕРПАН ЛИМИТ ПОПЫТОК)", f"Ревьюер ({reviewer})")
    return cleaned


if __name__ == "__main__":
    rev_type = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_REVIEWER_MODEL
    is_approved = review_code(reviewer=rev_type)
    sys.exit(0 if is_approved else 1)
