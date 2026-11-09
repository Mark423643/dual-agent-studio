import json
import subprocess
import sys
import os
import time
import shutil
import threading
from account_manager import rotate_to_next_account

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

def parse_json_from_output(raw: str) -> dict | None:
    raw = raw.strip()
    if "```" in raw:
        first = raw.find("```")
        last = raw.rfind("```")
        block = raw[first:last].split("\n", 1)[1] if "\n" in raw[first:last] else raw[first+3:last]
        raw = block.strip()
    try:
        return json.loads(raw)
    except Exception:
        # Fallback: find first '{' and last '}'
        start = raw.find("{")
        end = raw.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(raw[start:end+1])
            except Exception:
                pass
    return None

def get_kimi_command() -> list[str]:
    js_entry = os.path.expandvars(r"%APPDATA%\npm\node_modules\@moonshot-ai\kimi-code\dist\main.mjs")
    if os.path.exists(js_entry):
        return ["node", js_entry]
    exe = shutil.which("kimi")
    return [exe] if exe else ["kimi"]

def generate_plan_with_kimi(user_goal: str, allow_fallback: bool = False) -> dict | None:
    print(f"\n[Архитектор] Kimi K3.1 Pro (Kimi Code) проектирует архитектуру задачи: '{user_goal}'...")

    prompt = (
        "SECTION 1: THE UNBREAKABLE CORE DIRECTIVE.\n"
        "SECTION 2: CORE PRINCIPLES OF OPERATION (KISS, DRY, FACTUAL SUPREMACY).\n"
        "SECTION 3: PERSONA 'ABSOLUTE'. Direct, literal, zero pleasantries, no emojis.\n"
        "SECTION 6: OUTPUT FORMATTING RULES. Отвечай всегда на русском языке.\n\n"
        f"Ты главный архитектор ПО. Цель проекта: {user_goal}.\n"
        f"Декомпозируй эту задачу на конкретные шаги реализации кода (TDD подход).\n"
        f"Ответь СТРОГО валидным JSON без вступительного текста, без пояснений и без markdown кавычек:\n"
        f"{{\n"
        f'  "project_goal": "{user_goal}",\n'
        f'  "tasks": [\n'
        f'    {{"id": 1, "description": "...", "target_file": "..."}}\n'
        f"  ]\n"
        f"}}"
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
        print(f"\r[Архитектор] Kimi K3.1 Pro планирует архитектуру... Прошло: {elapsed} сек", end="", flush=True)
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

    with open("plan.json", "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)

    print(f"\n[Успешно] Архитектурный план сформирован Kimi K3.1 Pro за {total_time} сек")
    return plan

def generate_plan_with_claude(user_goal: str, allow_fallback: bool = False) -> dict | None: 
    print(f"\n[Архитектор] Claude Sonnet 5.5 проектирует архитектуру задачи: '{user_goal}'...")

    prompt = (
        "SECTION 1: THE UNBREAKABLE CORE DIRECTIVE.\n"
        "SECTION 2: CORE PRINCIPLES OF OPERATION (KISS, DRY).\n"
        "SECTION 3: PERSONA 'ABSOLUTE'. Direct, literal, zero filler. Отвечай всегда на русском языке.\n\n"
        f"Ты главный архитектор ПО. Цель проекта: {user_goal}.\n"
        f"Декомпозируй эту задачу на конкретные шаги реализации кода (TDD подход).\n"
        f"Ответь СТРОГО валидным JSON без лишних слов и без ```json блоков:\n"
        f"{{\n"
        f'  "project_goal": "{user_goal}",\n'
        f'  "tasks": [\n'
        f'    {{"id": 1, "description": "...", "target_file": "..."}}\n'
        f"  ]\n"
        f"}}"
    )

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
        print(f"\r[Архитектор] Claude Sonnet 5.5 планирует архитектуру... Прошло: {elapsed} сек", end="", flush=True)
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

    with open("plan.json", "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)

    print(f"\n[Успешно] Архитектурный план сформирован Claude Sonnet 5.5 за {total_time} сек")
    return plan

def generate_plan_with_gemini(user_goal: str, model: str = "gemini-3.8-flash-high") -> dict:
    print(f"\n[Архитектор] Gemini 3.8 Flash High проектирует задачу: '{user_goal}'...")

    prompt = (
        "SECTION 1: THE UNBREAKABLE CORE DIRECTIVE.\n"
        "SECTION 2: CORE PRINCIPLES OF OPERATION (KISS, DRY).\n"
        "SECTION 3: PERSONA 'ABSOLUTE'. Direct, literal, zero filler. Отвечай всегда на русском языке.\n\n"
        f"Ты главный системный архитектор ПО. Цель проекта: {user_goal}.\n"
        f"Декомпозируй эту задачу на конкретные, изолированные шаги реализации кода (TDD подход).\n"
        f"Ответь СТРОГО валидным JSON без вступительного текста, без пояснений и без markdown кавычек:\n"
        f"{{\n"
        f'  "project_goal": "{user_goal}",\n'
        f'  "tasks": [\n'
        f'    {{"id": 1, "description": "подробная спецификация задачи", "target_file": "путь/к/файлу.py"}}\n'
        f"  ]\n"
        f"}}"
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
            print(f"\n[Ошибка] Сбой запуска agy CLI: {e}")
            sys.exit(1)

        while process.poll() is None:
            elapsed = int(time.time() - start_time)
            print(f"\r[Архитектор] Gemini 3.8 Flash High составляет план... Прошло: {elapsed} сек", end="", flush=True)
            time.sleep(1)

        stdout, _ = process.communicate()
        total_time = int(time.time() - start_time)

        if process.returncode == 0:
            plan = parse_json_from_output(stdout)
            if plan:
                with open("plan.json", "w", encoding="utf-8") as f:
                    json.dump(plan, f, ensure_ascii=False, indent=2)
                print(f"\n[Успешно] Архитектурный план сформирован Gemini 3.8 Flash High за {total_time} сек")
                return plan
            else:
                print(f"\n[Ошибка] Gemini 3.8 Flash High вернул невалидный JSON.")
                if attempt == 2:
                    sys.exit(1)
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

    sys.exit(1)

def generate_plan(user_goal: str, architect: str = "auto") -> dict:
    mode = architect.lower().strip()
    if mode in ["kimi", "kimi-code", "kimi-k3", "kimi-k3.1-pro"]:
        res = generate_plan_with_kimi(user_goal, allow_fallback=False)
        return res if res is not None else {}
    elif mode in ["gemini", "gemini-3.8-flash-high", "gemini-flash"]:
        return generate_plan_with_gemini(user_goal)
    elif mode in ["claude", "claude-sonnet"]:
        res = generate_plan_with_claude(user_goal, allow_fallback=False)
        return res if res is not None else {}
    else:  # auto
        plan = generate_plan_with_kimi(user_goal, allow_fallback=True)
        if plan is not None:
            return plan
        plan = generate_plan_with_claude(user_goal, allow_fallback=True)
        if plan is not None:
            return plan
        print("\n[Внимание] Kimi и Claude недоступны (лимит исчерпан или подписка не подключена)")
        print("[Резерв] Автоматическое переключение на Архитектора: Gemini 3.8 Flash High")
        return generate_plan_with_gemini(user_goal)

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1].strip():
        goal = sys.argv[1].strip()
        arch = sys.argv[2] if len(sys.argv) > 2 else "auto"
        generate_plan(goal, architect=arch)
    else:
        print("✖ Ошибка: Укажите цель проекта в аргументах команды.")
        sys.exit(1)
