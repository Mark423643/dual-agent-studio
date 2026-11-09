import os
import subprocess
import sys
import time
import json
import threading
import shutil
from account_manager import rotate_to_next_account, record_slot_request, record_slot_rate_limit

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

def detect_test_directory() -> str:
    """Определяет директорию с тестами из plan.json или проверяет стандартные пути."""
    if os.path.exists("plan.json"):
        try:
            with open("plan.json", "r", encoding="utf-8") as f:
                plan = json.load(f)
            for task in plan.get("tasks", []):
                target = task.get("target_file", "")
                if "test" in os.path.basename(target).lower():
                    dirname = os.path.dirname(target)
                    if dirname and os.path.isdir(dirname):
                        return dirname
        except Exception:
            pass
    if os.path.isdir("calculator"):
        return "calculator"
    return "."

def run_tests() -> tuple[bool, str]:
    """Запускает unittest в фоне и возвращает кортеж: (прошли ли тесты, логи вывода)."""
    test_dir = detect_test_directory()
    print(f"ℹ Запуск автоматических тестов проекта (папка: '{test_dir}')...")
    res = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-v", "-s", test_dir],
        capture_output=True,
        text=True,
        encoding="utf-8",
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    )
    output = (res.stdout + "\n" + res.stderr).strip()
    return res.returncode == 0, output

def get_git_diff_summary() -> str:
    """Возвращает краткий git diff для жесткой экономии токенов (90-95%)."""
    try:
        res = subprocess.run(
            ["git", "diff", "HEAD~1"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
        diff = res.stdout.strip()
        if diff:
            return diff
    except Exception:
        pass
    try:
        res = subprocess.run(
            ["git", "diff"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
        return res.stdout.strip()
    except Exception:
        return ""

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

def get_kimi_command() -> list[str]:
    js_entry = os.path.expandvars(r"%APPDATA%\npm\node_modules\@moonshot-ai\kimi-code\dist\main.mjs")
    if os.path.exists(js_entry):
        return ["node", js_entry]
    exe = shutil.which("kimi")
    return [exe] if exe else ["kimi"]

def review_code_with_kimi(allow_fallback: bool = False) -> bool:
    """
    Отправляет компактный аудит (diff или код + тесты) в Kimi K3.1 Pro (Kimi Code).
    """
    goal, code_text = collect_code()
    tests_ok, test_logs = run_tests()
    diff_text = get_git_diff_summary()

    # Токен-эффективность: если есть git diff, отправляем его для экономии 90-95% токенов
    if diff_text:
        content_for_review = f"Изменения (git diff):\n{diff_text}"
    else:
        content_for_review = f"Код проекта:\n{code_text}"

    print("\nℹ Kimi K3.1 Pro (Ревьюер) проводит аудит качества...")

    prompt = (
        "SECTION 1: THE UNBREAKABLE CORE DIRECTIVE.\n"
        "SECTION 2: CORE PRINCIPLES OF OPERATION (KISS, DRY, UNWAVERING ACCURACY).\n"
        "SECTION 3: PERSONA 'ABSOLUTE'. Extremely direct, concise, literal, zero pleasantries, no emojis.\n"
        "SECTION 6: OUTPUT FORMATTING RULES. Отвечай всегда на русском языке.\n\n"
        f"Ты Senior Principal Architect. Проведи строгое Code Review.\n"
        f"Цель проекта: {goal}\n\n"
        f"Статус тестов: {'УСПЕШНО' if tests_ok else 'ОШИБКА'}\n"
        f"Логи тестов:\n{test_logs[:2000]}\n\n"
        f"{content_for_review}\n\n"
        "В первой строке ответа напиши СТРОГО один вердикт: 'ВЕРДИКТ: ПРИНЯТО' или 'ВЕРДИКТ: ОТКЛОНЕНО'.\n"
        "Далее структурированно по пунктам (KISS/DRY) опиши плюсы, минусы и архитектурные рекомендации."
    )

    cmd = get_kimi_command() + [
        "-p",
        prompt,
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

    try:
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            stdin=subprocess.DEVNULL,
            env=kimi_env,
            startupinfo=startupinfo,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
    except FileNotFoundError:
        print("\n✖ Kimi Code CLI не найден в PATH. Установите: npm install -g @moonshot-ai/kimi-code")
        if allow_fallback:
            return review_code_with_claude(allow_fallback=True)
        return False
    except Exception as e:
        print(f"\n✖ Ошибка запуска процесса Kimi Code CLI: {e}")
        if allow_fallback:
            return review_code_with_claude(allow_fallback=True)
        return False

    stdout_buffer = []
    def read_output():
        out, _ = process.communicate()
        stdout_buffer.append(out)

    reader_thread = threading.Thread(target=read_output)
    reader_thread.start()

    while reader_thread.is_alive():
        elapsed = int(time.time() - start_time)
        print(f"\r  Kimi K3.1 Pro анализирует код... Прошло: {elapsed} сек", end="", flush=True)
        time.sleep(1)

    reader_thread.join()
    stdout = stdout_buffer[0] if stdout_buffer else ""
    total_time = int(time.time() - start_time)

    if process.returncode != 0:
        err_text = str(stdout).lower()
        if "auth_error" in err_text or "subscription" in err_text:
            print("\n⚠ Подписка Kimi Code не активирована или требуется авторизация (kimi.com/code).")
        else:
            print(f"\n✖ Ошибка вызова Kimi Code (код: {process.returncode})")
        print(stdout)

        if allow_fallback:
            print("↻ Переключаюсь на резервного Ревьюера (Claude / Gemini)...")
            return review_code_with_claude(allow_fallback=True)
        return False

    print(f"\n✔ Code Review завершен Kimi K3.1 Pro за {total_time} сек\n")
    print("── Отчёт Kimi K3.1 Pro ──")
    print(stdout)

    is_approved = "ВЕРДИКТ: ПРИНЯТО" in stdout
    save_review_report(stdout, "ПРИНЯТО" if is_approved else "ОТКЛОНЕНО", "Kimi K3.1 Pro")
    return is_approved

def review_code_with_claude(allow_fallback: bool = False) -> bool:
    """
    Отправляет код и логи тестов в Claude Opus 5.5 для вынесения вердикта качества.
    """
    goal, code_text = collect_code()
    tests_ok, test_logs = run_tests()
    print("\nℹ Claude Opus 5.5 (Ревьюер) проводит аудит качества...")

    prompt = (
        "SECTION 1: THE UNBREAKABLE CORE DIRECTIVE.\n"
        "SECTION 2: CORE PRINCIPLES OF OPERATION (KISS, DRY).\n"
        "SECTION 3: PERSONA 'ABSOLUTE'. Direct, literal, zero filler. Отвечай всегда на русском языке.\n\n"
        f"Ты Senior Principal Architect. Проведи строгое Code Review работы Gemini.\n"
        f"Цель проекта: {goal}\n\n"
        f"Статус тестов: {'УСПЕШНО' if tests_ok else 'ОШИБКА'}\n"
        f"Логи тестов:\n{test_logs}\n\n"
        f"Код проекта:\n{code_text}\n\n"
        f"В первой строке ответа напиши СТРОГО один вердикт: 'ВЕРДИКТ: ПРИНЯТО' или 'ВЕРДИКТ: ОТКЛОНЕНО'.\n"
        f"Далее подробно опиши плюсы, минусы и архитектурные рекомендации."
    )
    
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
            stdin=subprocess.DEVNULL,
            env=clean_env,
            startupinfo=startupinfo,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
    except Exception as e:
        print(f"\n✖ Ошибка запуска процесса Claude CLI: {e}")
        if allow_fallback:
            return review_code_with_gemini_fallback(goal, code_text, tests_ok, test_logs)
        return False

    stdout_buffer = []
    def read_output():
        out, _ = process.communicate()
        stdout_buffer.append(out)
        
    thread = threading.Thread(target=read_output)
    thread.start()

    while thread.is_alive():
        elapsed = int(time.time() - start_time)
        print(f"\r  Claude Opus 5.5 анализирует код... Прошло: {elapsed} сек", end="", flush=True)
        time.sleep(1)

    thread.join()
    stdout = stdout_buffer[0] if stdout_buffer else ""

    if process.returncode != 0:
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
            return review_code_with_gemini_fallback(goal, code_text, tests_ok, test_logs)
        return False

    total_time = int(time.time() - start_time)
    print(f"\n✔ Code Review завершен Claude Opus 5.5 за {total_time} сек\n")

    print("── Отчёт Claude Opus 5.5 ──")
    print(stdout)

    is_approved = "ВЕРДИКТ: ПРИНЯТО" in stdout
    save_review_report(stdout, "ПРИНЯТО" if is_approved else "ОТКЛОНЕНО", "Claude Opus 5.5")
    return is_approved

def review_code_with_gemini_fallback(goal: str, code_text: str, tests_ok: bool, test_logs: str, model: str = "gemini-3.8-flash-high") -> bool:
    """
    Ревьюер Gemini 3.8 Flash High со строгими критериями приёмки кода.
    """
    print(f"\nℹ Gemini 3.8 Flash High (Ревьюер) проводит аудит качества...")

    prompt = (
        "SECTION 1: THE UNBREAKABLE CORE DIRECTIVE.\n"
        "SECTION 2: CORE PRINCIPLES OF OPERATION (KISS, DRY).\n"
        "SECTION 3: PERSONA 'ABSOLUTE'. Direct, literal, zero filler. Отвечай всегда на русском языке.\n\n"
        f"Ты Senior Principal Architect. Проведи строгое Code Review работы воркера.\n"
        f"Цель проекта: {goal}\n\n"
        f"Статус тестов: {'УСПЕШНО' if tests_ok else 'ОШИБКА'}\n"
        f"Логи тестов:\n{test_logs}\n\n"
        f"Код проекта:\n{code_text}\n\n"
        f"В первой строке ответа напиши СТРОГО один вердикт: 'ВЕРДИКТ: ПРИНЯТО' или 'ВЕРДИКТ: ОТКЛОНЕНО'.\n"
        f"Далее подробно опиши плюсы, минусы и архитектурные рекомендации."
    )

    cmd = [
        "agy",
        "-p",
        prompt,
        "--model",
        model,
        "--dangerously-skip-permissions"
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
                startupinfo=startupinfo,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            )
        except Exception as e:
            print(f"\n✖ Ошибка запуска agy CLI для ревью: {e}")
            return False

        while process.poll() is None:
            elapsed = int(time.time() - start_time)
            print(f"\r  Gemini 3.8 Flash High проводит Code Review... Прошло: {elapsed} сек", end="", flush=True)
            time.sleep(1)

        stdout, _ = process.communicate()
        total_time = int(time.time() - start_time)
        try:
            record_slot_request()
        except Exception:
            pass

        if process.returncode == 0:
            print(f"\n✔ Code Review от Gemini 3.8 Flash High завершен за {total_time} сек\n")
            print("── Отчёт Gemini 3.8 Flash High ──")
            print(stdout)
            is_approved = "ВЕРДИКТ: ПРИНЯТО" in stdout
            save_review_report(stdout, "ПРИНЯТО" if is_approved else "ОТКЛОНЕНО", "Gemini 3.8 Flash High")
            return is_approved
        else:
            err_text = str(stdout).lower()
            if any(k in err_text for k in ["429", "quota", "exhausted", "limit", "resource"]):
                print("\n↻ Лимит Gemini исчерпан. Ротация слота перед повторной попыткой...")
                try:
                    record_slot_rate_limit()
                except Exception:
                    pass
                rotate_to_next_account()
                time.sleep(1)
                continue
            else:
                print(f"\n✖ Ошибка Gemini 3.8 Flash High (код: {process.returncode})")
                print(stdout)
                return False

    return False

def review_code(reviewer: str = "auto") -> bool:
    mode = reviewer.lower().strip()
    if mode in ["kimi", "kimi-code", "kimi-k3", "kimi-k3.1-pro"]:
        return review_code_with_kimi(allow_fallback=False)
    elif mode in ["gemini", "gemini-flash", "gemini-3.8-flash-high"]:
        goal, code_text = collect_code()
        tests_ok, test_logs = run_tests()
        return review_code_with_gemini_fallback(goal, code_text, tests_ok, test_logs)
    elif mode in ["claude", "claude-opus"]:
        return review_code_with_claude(allow_fallback=False)
    else:  # auto
        # Сначала пробуем Kimi, затем Claude, затем Gemini
        ok = review_code_with_kimi(allow_fallback=True)
        return ok

if __name__ == "__main__":
    rev_type = sys.argv[1] if len(sys.argv) > 1 else "auto"
    is_approved = review_code(reviewer=rev_type)
    sys.exit(0 if is_approved else 1)
