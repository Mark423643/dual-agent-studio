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

from account_manager import (
    get_active_slot,
    record_slot_auth_error,
    record_slot_rate_limit,
    record_slot_request,
    rotate_to_next_account,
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
from model_registry import DEFAULT_WORKER_MODEL, WORKER_CAPACITY_FALLBACK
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


def _update_task_status_in_plan(task_id: Any, status: str) -> None:
    """Обновляет статус конкретной задачи в plan.json (pending, in_progress, done, failed)."""
    if not os.path.exists("plan.json"):
        return
    try:
        with open("plan.json", "r", encoding="utf-8") as f:
            plan = json.load(f)
        for t in plan.get("tasks", []):
            if str(t.get("id")) == str(task_id):
                t["status"] = status
        with open("plan.json", "w", encoding="utf-8") as f:
            json.dump(plan, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _extract_code_from_output(raw: str) -> str:
    """Извлекает самый длинный блок кода из markdown-ответа или stream-json CLI."""
    text = extract_stream_json_text(raw)
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)\n```", text, re.DOTALL | re.IGNORECASE)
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
    kill_process_tree(pid)


def _wait_with_progress(
    process: Any,
    task_id: Any,
    worker_label: str = "Воркер",
    target_file: str = "",
    inactivity_timeout_seconds: int = 500,
) -> str:
    """Считывает вывод воркера потоково, отслеживает активность и дожидается завершения."""
    return wait_process_with_activity(
        process,
        progress_label=f"{worker_label} выполняет задачу #{task_id}",
        inactivity_timeout_seconds=inactivity_timeout_seconds,
        poll_interval_print=2.0,
        target_file=target_file,
        hang_marker="воркер завис",
        kill_fn=_kill_process_tree,
    )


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
    backend: str, prompt: str, model: str = DEFAULT_WORKER_MODEL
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
            "--output-format",
            "stream-json",
        ]
        label = f"Воркер {model}"
    return cmd, env, label


_FLASH_CAPACITY_FALLBACK = WORKER_CAPACITY_FALLBACK


def _next_capacity_fallback_model(model: str) -> str | None:
    return _FLASH_CAPACITY_FALLBACK.get(model)


def _next_fallback_backend(current: str, tried: set[str], allow_kimi: bool = False) -> str | None:
    order = ("gemini", "claude") if not allow_kimi else ("gemini", "kimi", "claude")
    for candidate in order:
        if candidate != current and candidate not in tried:
            return candidate
    return None


def execute_plan_with_gemini(
    model: str = DEFAULT_WORKER_MODEL,
    worker: str = "auto",
    allow_kimi_fallback: bool = False,
) -> bool:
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

        _update_task_status_in_plan(task_id, "in_progress")
        print(f"\n[TASK_START: {index}/{total_tasks}]")
        print(f"● Задача {index}/{total_tasks} (#{task_id}): {target_file}")

        target_dir = os.path.dirname(target_file)
        if target_dir:
            os.makedirs(target_dir, exist_ok=True)

        mem_ctx = _load_project_memory()
        if len(mem_ctx) > 3000:
            mem_ctx = mem_ctx[:2900] + "\n... [память проекта сокращена] ...\n\n"
        safe_goal = goal[:6000] if len(goal) > 6000 else goal
        safe_desc = desc[:12000] if len(desc) > 12000 else desc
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
            "5. Код должен немедленно компилироваться и успешно проходить тесты. "
            "Не читай лишние файлы без необходимости и не запускай полный набор тестов всего репозитория (`unittest discover`) на обычных задачах — проверяй только синтаксис (`python -m py_compile`) или конкретный тестовый файл, если редактируешь тесты.\n\n"
            f"Общая цель проекта: {safe_goal}\n"
            f"Спецификация задачи #{task_id}: {safe_desc}\n"
            f"Целевой файл: {target_file}\n\n"
            "Файл может уже существовать: прочитай его и аккуратно дополни/реализуй текущую задачу, "
            "сохраняя результаты предыдущих задач.\n"
            "Напиши полностью законченный рабочий код и сохрани его в целевой файл."
        )

        task_success = False
        attempt_backend = "gemini" if worker == "auto" else current_backend
        active_model = model
        tried_backends: set[str] = set()
        gemini_quota_retries = 0
        gemini_capacity_retries = 0

        for _attempt in range(8):
            cmd, env, label = _get_worker_cmd_and_env(attempt_backend, prompt, active_model)
            startupinfo = subprocess.STARTUPINFO() if sys.platform == "win32" else None
            if startupinfo:
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startupinfo.wShowWindow = 0

            started = time.monotonic()
            prev_stat: tuple[int, int] | None = None
            if os.path.isfile(target_file):
                try:
                    st = os.stat(target_file)
                    prev_stat = (st.st_mtime_ns, st.st_size)
                except OSError:
                    prev_stat = None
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
                if worker == "auto" and allow_kimi_fallback:
                    nxt = _next_fallback_backend(attempt_backend, tried_backends, allow_kimi=True)
                    if nxt:
                        print(f"↻ Переключаю воркер на {nxt}...", flush=True)
                        attempt_backend = nxt
                        continue
                break

            stdout = _wait_with_progress(
                process,
                task_id,
                worker_label=label,
                target_file=target_file,
            )

            file_valid, validation_error = _validate_generated_file(target_file)
            file_was_updated = False
            if os.path.isfile(target_file):
                try:
                    curr_st = os.stat(target_file)
                    curr_stat = (curr_st.st_mtime_ns, curr_st.st_size)
                    file_was_updated = prev_stat is None or curr_stat != prev_stat
                except OSError:
                    file_was_updated = False
            worker_hung = "воркер завис" in str(stdout).lower()

            if file_valid and file_was_updated and process.returncode == 0 and not worker_hung:
                if attempt_backend == "gemini":
                    try:
                        record_slot_request()
                    except Exception:
                        pass
                elapsed = int(time.monotonic() - started)
                print(f"\n✔ Задача #{task_id} успешно завершена за {elapsed} сек ({label})")
                print(f"[TASK_DONE: {index}/{total_tasks}]")
                _update_task_status_in_plan(task_id, "done")
                task_success = True
                break

            if process.returncode == 0 and not worker_hung:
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
                    if attempt_backend == "gemini":
                        try:
                            record_slot_request()
                        except Exception:
                            pass
                    elapsed = int(time.monotonic() - started)
                    print(f"\n✔ Задача #{task_id} успешно завершена за {elapsed} сек ({label})")
                    print(f"[TASK_DONE: {index}/{total_tasks}]")
                    _update_task_status_in_plan(task_id, "done")
                    task_success = True
                    break
            else:
                file_valid, validation_error = False, "CLI завершился с ненулевым кодом"

            err_text = stdout.lower()

            if attempt_backend == "gemini" and is_eligibility_error(stdout):
                print(f"\n✖ Задача #{task_id}: Gemini недоступен в текущей локации (Eligibility check failed).")
                print("  Google Code Assist блокирует запросы: VPN подключен к европейской локации (Германия/Cloudflare),")
                print("  которая несовместима с индийской подпиской Jio на ваших аккаунтах Google AI Pro.")
                print("  Решение: переключите локацию в CheezyVPN на Индию или США.")
                tried_backends.add("gemini")
                if worker == "auto" and allow_kimi_fallback:
                    nxt = _next_fallback_backend("gemini", tried_backends, allow_kimi=True)
                    if nxt:
                        print("↻ Резервный запуск через Kimi K3.1 Pro (Kimi Code)...", flush=True)
                        attempt_backend = nxt
                        time.sleep(0.5)
                        continue
                else:
                    print("⚠ Автоматическое списание квоты Kimi Code заблокировано для защиты ваших лимитов.")
                set_fatal_pipeline_error(
                    "eligibility",
                    "Gemini недоступен в текущей локации (Eligibility check failed). Переключите локацию VPN на Индию или США.",
                )
                break

            if attempt_backend == "gemini" and is_auth_required_error(stdout):
                print("\n⚠ Слот Gemini требует повторного входа OAuth.")
                try:
                    cur = get_active_slot()
                    record_slot_auth_error(cur)
                except Exception:
                    cur = 1
                if gemini_quota_retries < 2:
                    gemini_quota_retries += 1
                    new_slot = rotate_to_next_account()
                    if new_slot != cur:
                        print(f"↻ Переключено на авторизованный слот #{new_slot}...", flush=True)
                        time.sleep(1)
                        continue
                tried_backends.add("gemini")
                if worker == "auto" and allow_kimi_fallback:
                    nxt = _next_fallback_backend("gemini", tried_backends, allow_kimi=True)
                    if nxt:
                        attempt_backend = nxt
                        time.sleep(0.5)
                        continue
                break

            if attempt_backend == "gemini" and is_rate_limit_error(stdout):
                limit_name = "Недельный лимит" if any(word in err_text for word in ("week", "weekly")) else "Временный лимит"
                print(f"\n↻ {limit_name} Gemini исчерпан.")
                try:
                    record_slot_rate_limit()
                except Exception:
                    pass
                if gemini_quota_retries < 2:
                    gemini_quota_retries += 1
                    new_slot = rotate_to_next_account()
                    print(f"↻ Авто-ротация аккаунта Gemini: переключено на слот #{new_slot}...", flush=True)
                    time.sleep(1)
                    continue
                tried_backends.add("gemini")
                if worker == "auto" and allow_kimi_fallback:
                    nxt = _next_fallback_backend("gemini", tried_backends, allow_kimi=True)
                    if nxt:
                        print(f"↻ Все слоты Gemini исчерпаны. Резервный запуск через Kimi K3.1 Pro...", flush=True)
                        attempt_backend = nxt
                        continue
                else:
                    print("⚠ Все слоты Gemini исчерпаны. Резервный расход Kimi заблокирован для защиты лимитов.")
                break

            if attempt_backend == "gemini" and is_capacity_unavailable_error(stdout):
                print(f"\n↻ На сервере нет свободной ёмкости для модели {active_model} (503 UNAVAILABLE).", flush=True)
                nxt_model = _next_capacity_fallback_model(active_model)
                if nxt_model:
                    print(f"↻ Понижаю модель воркера на {nxt_model}...", flush=True)
                    active_model = nxt_model
                    time.sleep(1)
                    continue
                if gemini_capacity_retries < 2:
                    gemini_capacity_retries += 1
                    new_slot = rotate_to_next_account()
                    print(f"↻ Пробую другой слот аккаунта (#{new_slot}) при перегрузке сервера...", flush=True)
                    time.sleep(1)
                    continue
                tried_backends.add("gemini")
                if worker == "auto" and allow_kimi_fallback:
                    nxt = _next_fallback_backend("gemini", tried_backends, allow_kimi=True)
                    if nxt:
                        print("↻ Все Flash-модели Gemini перегружены. Резервный запуск через Kimi K3.1 Pro...", flush=True)
                        attempt_backend = nxt
                        time.sleep(0.5)
                        continue
                else:
                    print("⚠ Все Flash-модели Gemini перегружены (503). Резервный расход Kimi заблокирован для защиты лимитов.")
                break

            if attempt_backend == "gemini" and any(
                key in err_text for key in ("завис", "нет активности", "deadline_exceeded", "print timeout")
            ):
                if gemini_quota_retries < 2:
                    gemini_quota_retries += 1
                    new_slot = rotate_to_next_account()
                    print(f"\n↻ Зафиксировано зависание Gemini на слоте. Пробую ротацию на слот #{new_slot}...", flush=True)
                    time.sleep(1)
                    continue
                tried_backends.add("gemini")
                if worker == "auto" and allow_kimi_fallback:
                    print(f"\n↻ Зафиксировано зависание Gemini на всех доступных слотах. Резервный запуск через Kimi K3.1 Pro...", flush=True)
                    nxt = _next_fallback_backend("gemini", tried_backends, allow_kimi=True)
                    if nxt:
                        attempt_backend = nxt
                        time.sleep(0.5)
                        continue
                else:
                    print("\n⚠ Зависание Gemini на слотах. Резервный расход Kimi заблокирован для защиты лимитов.")
                break

            if attempt_backend == "kimi" and any(key in err_text for key in ("auth_error", "subscription", "usage limit", "5-hour")):
                print("\n✖ Ошибка: исчерпан 5-часовой лимит запросов или отсутствует авторизация Kimi Code.")
            elif attempt_backend == "claude" and any(
                key in err_text
                for key in ("not logged in", "please run /login", '"loggedIn": false', "oauth", "failed to authenticate")
            ):
                print("\n✖ Claude CLI не авторизован (выполните вход через `claude auth login`).")
            else:
                print(f"\n✖ Задача #{task_id} не выполнена (код: {process.returncode}, {label})")
                if validation_error and process.returncode == 0:
                    print(f"✖ Валидация файла {target_file}: {validation_error}")

            if stdout:
                preview = format_cli_error_preview(stdout)
                if preview:
                    print(preview)

            tried_backends.add(attempt_backend)
            if worker == "auto" and allow_kimi_fallback:
                nxt = _next_fallback_backend(attempt_backend, tried_backends, allow_kimi=True)
                if nxt:
                    print(f"↻ Пробую выполнить задачу через резервный воркер ({nxt})...", flush=True)
                    attempt_backend = nxt
                    continue
            break

        if not task_success:
            _update_task_status_in_plan(task_id, "failed")
            print(f"✖ Критическая ошибка: не удалось выполнить задачу #{task_id}")
            return False

    print("\n✔ Все задачи архитектурного плана успешно реализованы!")
    return True


execute_plan = execute_plan_with_gemini


if __name__ == "__main__":
    raise SystemExit(0 if execute_plan_with_gemini() else 1)
