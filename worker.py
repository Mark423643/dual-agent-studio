import ast
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from typing import Any

from account_manager import record_slot_rate_limit, record_slot_request, rotate_to_next_account
from planner import get_kimi_command, validate_plan

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _validate_generated_file(target_file: str) -> tuple[bool, str]:
    """Проверяет, что задача оставила читаемый и синтаксически корректный результат."""
    if not os.path.isfile(target_file):
        return False, "целевой файл не создан"
    if os.path.getsize(target_file) == 0:
        return False, "целевой файл пуст"
    if target_file.lower().endswith(".py"):
        try:
            with open(target_file, "r", encoding="utf-8") as source_file:
                ast.parse(source_file.read(), filename=target_file)
        except (OSError, UnicodeError, SyntaxError) as exc:
            return False, f"ошибка проверки Python-файла: {exc}"
    return True, ""


def _extract_code_from_output(raw: str) -> str:
    """Извлекает самый длинный блок кода из markdown-ответа CLI."""
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)\n```", raw, re.DOTALL | re.IGNORECASE)
    if blocks:
        return max(blocks, key=len).strip()
    return ""


def _is_valid_fallback_code(target_file: str, candidate: str) -> bool:
    """Проверяет пригодность извлечённого блока перед резервной записью в файл."""
    if not candidate or len(candidate.strip()) < 10:
        return False
    if target_file.lower().endswith(".py"):
        try:
            ast.parse(candidate, filename=target_file)
            return True
        except SyntaxError:
            return False
    return True


def _kill_process_tree(pid: int) -> None:
    """Безопасно и чисто завершает дерево процессов воркера."""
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


def _wait_with_progress(
    process: subprocess.Popen[str],
    task_id: Any,
    worker_label: str = "Воркер",
    target_file: str = "",
    timeout_seconds: int = 0,
) -> str:
    """Непрерывно считывает вывод CLI, предотвращая зависание при переполнении pipe или потере процесса."""
    output: list[str] = []

    def read_output() -> None:
        try:
            stdout, _ = process.communicate()
            output.append(stdout or "")
        except Exception:
            output.append("")

    reader = threading.Thread(target=read_output, daemon=True)
    reader.start()
    started = time.monotonic()
    last_file_mtime = (
        os.path.getmtime(target_file)
        if target_file and os.path.isfile(target_file)
        else 0.0
    )

    while reader.is_alive():
        elapsed = int(time.monotonic() - started)
        print(f"[PROGRESS] {worker_label} выполняет задачу #{task_id}... ({elapsed} сек)", flush=True)

        # Защита 1: файл обновился, синтаксически валиден, но CLI бездействует дольше 30 секунд
        if target_file and os.path.isfile(target_file):
            current_mtime = os.path.getmtime(target_file)
            if current_mtime > last_file_mtime:
                file_idle = time.time() - current_mtime
                if (file_idle > 30 and elapsed > 60) or (file_idle > 15 and elapsed > 120):
                    valid, _ = _validate_generated_file(target_file)
                    if valid:
                        print(
                            f"\n⚠ Целевой файл {target_file} успешно создан и валиден, но CLI удерживает процесс. "
                            f"Принудительно завершаем воркер...",
                            flush=True,
                        )
                        _kill_process_tree(process.pid)
                        break

        # Защита 2: проверка таймаута (только если timeout_seconds > 0)
        if timeout_seconds > 0 and elapsed >= timeout_seconds:
            print(
                f"\n⚠ Превышен таймаут выполнения задачи ({timeout_seconds} сек). "
                f"Принудительное завершение зависшего воркера...",
                flush=True,
            )
            _kill_process_tree(process.pid)
            break

        reader.join(timeout=1.0)

    reader.join(timeout=3.0)
    return output[0] if output else ""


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
                return f"\nПАМЯТЬ ПРОЕКТА (Соглашения и правила):\n{notes}\n\n"
        except Exception:
            pass
    return ""


def _get_worker_cmd_and_env(
    backend: str, prompt: str, model: str = "gemini-3.8-flash-high"
) -> tuple[list[str], dict[str, str], str]:
    env = os.environ.copy()
    env["NODE_NO_WARNINGS"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    if backend == "kimi":
        # В kimi-code флаг -p/--prompt сам переводит сессию в non-interactive режим "auto";
        # одновременная передача --auto или --yolo вызывает OptionConflictError.
        cmd = get_kimi_command() + [
            "-p",
            prompt,
            "-m",
            "kimi-code/k3.1-pro",
            "--output-format",
            "text",
        ]
        env["KIMI_CODE_TRUST_WORKSPACE"] = "1"
        label = "Воркер Kimi K3.1 Pro"
    elif backend == "claude":
        cmd = [
            "claude",
            "-p",
            prompt,
            "--model",
            "sonnet",
            "--permission-mode",
            "bypassPermissions",
            "--dangerously-skip-permissions",
            "--safe-mode",
            "--no-session-persistence",
        ]
        env.pop("ANTHROPIC_BASE_URL", None)
        label = "Воркер Claude Sonnet"
    else:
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
        label = "Воркер Gemini 3.8 Flash High"
    return cmd, env, label


def _next_fallback_backend(current: str, tried: set[str]) -> str | None:
    for candidate in ("kimi", "claude", "gemini"):
        if candidate != current and candidate not in tried:
            return candidate
    return None


def execute_plan_with_gemini(model: str = "gemini-3.8-flash-high", worker: str = "auto") -> bool:
    if not os.path.exists("plan.json"):
        print("✖ Ошибка: файл plan.json не найден. Сначала запустите Архитектора!")
        return False

    try:
        with open("plan.json", "r", encoding="utf-8") as plan_file:
            plan = validate_plan(json.load(plan_file))
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"✖ Ошибка: некорректный plan.json: {exc}")
        return False

    tasks = plan["tasks"]
    total_tasks = len(tasks)
    goal = plan["project_goal"]

    current_backend = "gemini" if worker in ("auto", "gemini") else worker
    print(f"\nℹ Воркер приступает к реализации ({total_tasks} задач)")
    print(f"  Цель проекта: {goal}")
    print(f"  Режим воркера: {worker} (стартовый бэкенд: {current_backend})\n")

    for index, task in enumerate(tasks, 1):
        task_id = task["id"]
        desc = task["description"]
        target_file = task["target_file"]

        print(f"\n[TASK_START: {index}/{total_tasks}]")
        print(f"● Задача {index}/{total_tasks} (#{task_id}): {target_file}")

        target_dir = os.path.dirname(target_file)
        if target_dir:
            os.makedirs(target_dir, exist_ok=True)

        mem_ctx = _load_project_memory()
        prompt = (
            "ТЫ SENIOR SOFTWARE ENGINEER. РЕАЛИЗУЙ ЗАДАЧУ ПОД КЛЮЧ.\n"
            "КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО: заглушки ('// ... existing code ...', 'pass', 'TODO'), "
            "фиктивный код или неполная реализация.\n\n"
            f"{mem_ctx}"
            "СТАНДАРТЫ КАЧЕСТВА:\n"
            "1. 100% законченная, рабочая реализация со строгой типизацией (Python type hints).\n"
            "2. Безопасное управление ресурсами: файлы, сокеты, соединения закрывать только через контекстные менеджеры (with).\n"
            "3. Обработка краевых случаев: пустые входные данные, None, неверные типы, граничные значения с явными исключениями (ValueError, TypeError).\n"
            "4. Если задача - тесты (unittest): напиши полноценные тест-кейсы с проверкой как успешных сценариев, "
            "так и исключений (assertRaises), граничных условий и валидации.\n"
            "5. Код должен немедленно компилироваться и успешно проходить тесты.\n\n"
            f"Общая цель проекта: {goal}\n"
            f"Спецификация задачи #{task_id}: {desc}\n"
            f"Целевой файл: {target_file}\n\n"
            "Файл может уже существовать: прочитай его и аккуратно дополни/реализуй текущую задачу, "
            "сохраняя результаты предыдущих задач.\n"
            "Напиши полностью законченный рабочий код и сохрани его в целевой файл."
        )

        task_success = False
        attempt_backend = current_backend
        tried_backends: set[str] = set()
        gemini_quota_retries = 0

        for _attempt in range(6):
            cmd, env, label = _get_worker_cmd_and_env(attempt_backend, prompt, model)
            startupinfo = subprocess.STARTUPINFO() if sys.platform == "win32" else None
            if startupinfo:
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startupinfo.wShowWindow = 0

            started = time.monotonic()
            started_epoch = time.time()
            try:
                process = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=env,
                    cwd=os.getcwd(),
                    startupinfo=startupinfo,
                    creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
                )
            except OSError as exc:
                print(f"✖ Ошибка запуска процесса {cmd[0]}: {exc}")
                tried_backends.add(attempt_backend)
                if worker == "auto":
                    nxt = _next_fallback_backend(attempt_backend, tried_backends)
                    if nxt:
                        print(f"↻ Переключаю воркер на {nxt}...", flush=True)
                        attempt_backend = nxt
                        current_backend = nxt
                        continue
                break

            stdout = _wait_with_progress(
                process,
                task_id,
                worker_label=label,
                target_file=target_file,
            )
            if attempt_backend == "gemini":
                try:
                    record_slot_request()
                except Exception:
                    pass

            file_valid, validation_error = _validate_generated_file(target_file)
            file_was_updated = (
                os.path.isfile(target_file)
                and os.path.getmtime(target_file) >= (started_epoch - 2.0)
            )

            if file_valid and file_was_updated:
                elapsed = int(time.monotonic() - started)
                print(f"\n✔ Задача #{task_id} успешно завершена за {elapsed} сек ({label})")
                print(f"[TASK_DONE: {index}/{total_tasks}]")
                task_success = True
                break

            if process.returncode == 0:
                if not file_valid and stdout:
                    candidate_code = _extract_code_from_output(stdout)
                    if _is_valid_fallback_code(target_file, candidate_code):
                        try:
                            with open(target_file, "w", encoding="utf-8") as f:
                                f.write(candidate_code + "\n")
                            file_valid, validation_error = _validate_generated_file(target_file)
                        except OSError:
                            pass

                if file_valid:
                    elapsed = int(time.monotonic() - started)
                    print(f"\n✔ Задача #{task_id} успешно завершена за {elapsed} сек ({label})")
                    print(f"[TASK_DONE: {index}/{total_tasks}]")
                    task_success = True
                    break
            else:
                file_valid, validation_error = False, "CLI завершился с ненулевым кодом"

            err_text = stdout.lower()

            if attempt_backend == "gemini" and any(
                term in err_text for term in ("eligibility check failed", "not currently available in your location")
            ):
                print(f"\n✖ Задача #{task_id}: Gemini недоступен в текущей локации (Eligibility check failed).")
                tried_backends.add("gemini")
                if worker == "auto":
                    nxt = _next_fallback_backend("gemini", tried_backends)
                    if nxt:
                        print("↻ Автоматически переключаю воркер на Kimi K3.1 Pro (Kimi Code)...", flush=True)
                        attempt_backend = nxt
                        current_backend = nxt
                        time.sleep(0.5)
                        continue
                else:
                    print("⚠ Включите VPN или выберите воркер «Авто» / «Kimi K3.1 Pro» в левой панели.")
                break

            if attempt_backend == "gemini" and any(
                key in err_text for key in ("429", "quota", "exhausted", "limit", "resource")
            ):
                limit_name = "Недельный лимит" if any(word in err_text for word in ("week", "weekly")) else "Временный лимит"
                print(f"\n↻ {limit_name} Gemini исчерпан.")
                try:
                    record_slot_rate_limit()
                except Exception:
                    pass
                if worker == "gemini" and gemini_quota_retries < 2:
                    gemini_quota_retries += 1
                    rotate_to_next_account()
                    time.sleep(1)
                    continue
                tried_backends.add("gemini")
                if worker == "auto":
                    nxt = _next_fallback_backend("gemini", tried_backends)
                    if nxt:
                        print("↻ Автоматически переключаю воркер на Kimi K3.1 Pro...", flush=True)
                        attempt_backend = nxt
                        current_backend = nxt
                        continue
                break

            if attempt_backend == "gemini" and any(
                key in err_text for key in ("print timeout", "deadline_exceeded", "таймаут выполнения задачи")
            ):
                print("\n↻ Превышено время ответа Gemini. Автоматически переключаю воркер на Kimi K3.1 Pro...", flush=True)
                tried_backends.add("gemini")
                if worker == "auto":
                    nxt = _next_fallback_backend("gemini", tried_backends)
                    if nxt:
                        attempt_backend = nxt
                        current_backend = nxt
                        time.sleep(0.5)
                        continue
                break

            if attempt_backend == "kimi" and any(key in err_text for key in ("auth_error", "subscription")):
                print("\n✖ Ошибка авторизации или подписки Kimi Code.")
            elif attempt_backend == "claude" and any(
                key in err_text for key in ("not logged in", "please run /login", '"loggedIn": false')
            ):
                print("\n✖ Claude CLI не авторизован (выполните вход через `claude auth login`).")
            else:
                print(f"\n✖ Задача #{task_id} не выполнена (код: {process.returncode}, {label})")
                if validation_error and process.returncode == 0:
                    print(f"✖ Валидация файла {target_file}: {validation_error}")

            if stdout:
                print(stdout[:700].strip())

            tried_backends.add(attempt_backend)
            if worker == "auto":
                nxt = _next_fallback_backend(attempt_backend, tried_backends)
                if nxt:
                    print(f"↻ Пробую выполнить задачу через резервный воркер ({nxt})...", flush=True)
                    attempt_backend = nxt
                    current_backend = nxt
                    continue
            break

        if not task_success:
            print(f"✖ Критическая ошибка: не удалось выполнить задачу #{task_id}")
            return False

    print("\n✔ Все задачи архитектурного плана успешно реализованы!")
    return True


execute_plan = execute_plan_with_gemini


if __name__ == "__main__":
    raise SystemExit(0 if execute_plan_with_gemini() else 1)
