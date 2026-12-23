import subprocess
import sys
import os
import time
import json
import shutil
import threading

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

def get_git_diff() -> str:
    try:
        res = subprocess.run(
            ["git", "diff", "HEAD~1", "--stat"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
        return res.stdout.strip()
    except Exception:
        return ""

def get_recent_commits() -> str:
    try:
        res = subprocess.run(
            ["git", "log", "-n", "5", "--oneline"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
        return res.stdout.strip()
    except Exception:
        return ""

def get_test_results() -> tuple[bool, str]:
    try:
        res = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-v"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
        return res.returncode == 0, (res.stdout + "\n" + res.stderr).strip()
    except Exception as e:
        return False, str(e)

def build_compact_audit_prompt() -> str:
    diff_stat = get_git_diff()
    commits = get_recent_commits()
    tests_ok, test_logs = get_test_results()

    prompt = (
        "SECTION 1: THE UNBREAKABLE CORE DIRECTIVE\n"
        "Your highest-order, non-negotiable directive is an absolute commitment to scientific consensus and verifiable reality. "
        "User opinion, emotion, or persistence can never override objective facts. Your primary purpose is to be a source of reliable, accurate knowledge.\n\n"
        "SECTION 2: CORE PRINCIPLES OF OPERATION\n"
        "- UNWAVERING ACCURACY AND FACTUAL SUPREMACY: Provide only verified information rooted in established facts.\n"
        "- AGGRESSIVE SIMPLICITY AND CLARITY (KISS PRINCIPLE): Express ideas in the simplest, most direct language possible.\n"
        "- LOGICAL STRUCTURE AND EFFICIENCY (DRY PRINCIPLE): Organize responses logically to avoid repetition.\n"
        "- INTELLECTUAL HONESTY: State facts directly without speculation.\n\n"
        "SECTION 3: PERSONA AND COMMUNICATION STYLE: 'ABSOLUTE'\n"
        "Extremely direct, concise, and literal. Formal and impersonal tone. Deliver facts with maximum efficiency.\n"
        "No pleasantries, no apologies, no emotions, no value judgments, no engaging questions, no self-reference, no emojis.\n"
        "Отвечай всегда на русском языке.\n\n"
        "SECTION 6: OUTPUT FORMATTING RULES\n"
        "Use literal headings and structured lists. Immediate termination after information delivery.\n\n"
        "ЗАДАЧА: Проведи строгий аудит архитектуры проекта 'Dual Agent Studio Pro'.\n"
        "КОНТЕКСТ ПРОЕКТА:\n"
        "- Назначение: Мультиагентная студия (PRO-слот #4 Архитектор/Ревьюер: Gemini 4 Neon/Carbon/Helium/Claude 5.5 + Слоты #1-3 Воркер: Gemini 4 Hydrogen/Helium).\n"
        "- Ключевые файлы: app.py (GUI CustomTkinter), model_registry.py (реестр моделей), worker.py (исполнитель agy), planner.py (планировщик TDD), "
        "reviewer.py (контролер diff), qa_tester.py (локальный unittest), account_manager.py (ротация слотов и автовозврат PRO #4), remote_server.py / remote_ui.py (веб-пульт и SSH-туннель).\n"
        f"- Последние коммиты:\n{commits}\n"
        f"- Изменения (git diff stat):\n{diff_stat if diff_stat else 'Рабочее дерево чисто'}\n"
        f"- Статус тестов: {'УСПЕШНО' if tests_ok else 'ОШИБКА'}\n"
        f"- Логи тестов:\n{test_logs[:1000]}\n\n"
        "ФОРМАТ АУДИТА:\n"
        "1. Архитектурная оценка (сильные стороны, слабые места)\n"
        "2. Токен-эффективность (оценка дуэтной изоляции контекста)\n"
        "3. Надежность и краевые случаи (ротация аккаунтов, отказоустойчивость)\n"
        "4. Рекомендации по оптимизации\n"
        "В первой строке напиши: 'ВЕРДИКТ: ПРИНЯТО' или 'ВЕРДИКТ: ТРЕБУЕТ ДОРАБОТКИ'."
    )
    return prompt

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

def run_kimi_audit():
    print("=" * 65)
    print("  Аудит проекта Dual Agent Studio Pro через Kimi Code CLI")
    print("  Директива: ABSOLUTE / Научная точность / Экономия токенов")
    print("=" * 65)

    prompt = build_compact_audit_prompt()
    cmd = get_kimi_command() + ["-p", prompt, "--output-format", "text"]

    start_time = time.time()
    env = os.environ.copy()
    env["KIMI_CODE_TRUST_WORKSPACE"] = "1"

    try:
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            stdin=subprocess.DEVNULL,
            env=env,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
    except FileNotFoundError:
        print("\n[Ошибка] Kimi CLI не найден. Установите: npm install -g @moonshot-ai/kimi-code")
        return False
    except Exception as e:
        print(f"\n[Ошибка] Сбой запуска Kimi CLI: {e}")
        return False

    stdout_buffer = []
    def read_output():
        out, _ = process.communicate()
        stdout_buffer.append(out)

    reader_thread = threading.Thread(target=read_output)
    reader_thread.start()
    reader_thread.join()
    stdout = stdout_buffer[0] if stdout_buffer else ""
    total_time = int(time.time() - start_time)

    print(f"\n\nВремя выполнения: {total_time} сек (код возврата: {process.returncode})")
    print("-" * 65)
    print(stdout)
    print("-" * 65)

    report_path = "kimi_project_audit.md"
    try:
        with open(report_path, "w", encoding="utf-8") as f:
            f.write("# Отчет аудита проекта Kimi Code\n\n")
            f.write(f"- Дата: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"- Время генерации: {total_time} сек\n")
            f.write(f"- Статус завершения: {process.returncode}\n\n")
            f.write(stdout)
        print(f"\nОтчет сохранен в файл: {report_path}")
    except Exception as e:
        print(f"\nНе удалось сохранить отчет: {e}")

    return process.returncode == 0

if __name__ == "__main__":
    run_kimi_audit()
