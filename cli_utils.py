import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from typing import Any, Callable


_AUTH_PATTERNS = (
    "authentication required",
    "please visit the url to log in",
    "not logged in",
    "please run /login",
    '"loggedin": false',
    "oauth session expired",
    "failed to authenticate",
    "reauthenticate",
    "требуется авторизация",
)

_RATE_LIMIT_PHRASES = (
    "resource_exhausted",
    "resource exhausted",
    "quota_exhausted",
    "quota exhausted",
    "quota exceeded",
    "quota has been exhausted",
    "exhausted your capacity",
    "rate limit",
    "rate_limit",
    "too many requests",
    "usage limit",
    "5-hour usage limit",
    "5-hour limit",
    "weekly limit",
    "quota resets",
)

_ELIGIBILITY_PHRASES = (
    "eligibility check failed",
    "not currently available in your location",
)

_CAPACITY_UNAVAILABLE_PHRASES = (
    "no capacity available",
    "unavailable (code 503)",
    "service unavailable",
    "model is overloaded",
    "overloaded",
    "resource temporarily unavailable",
)


def kill_process_tree(pid: int) -> None:
    """Безопасно и детерминированно завершает дерево процессов CLI."""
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


def extract_stream_json_text(raw: str) -> str:
    """Извлекает итоговый ответ модели из потока stream-json либо возвращает исходный текст."""
    if not raw:
        return ""
    deltas: list[str] = []
    has_stream_events = False
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped.startswith("{"):
            continue
        try:
            data = json.loads(stripped)
        except Exception:
            continue
        if not isinstance(data, dict) or "event" not in data:
            continue
        has_stream_events = True
        event = data.get("event")
        if event == "result":
            res = data.get("result", {})
            if isinstance(res, dict) and isinstance(res.get("response"), str):
                return res["response"]
        elif event == "step_update":
            upd = data.get("step_update", {})
            if isinstance(upd, dict) and upd.get("step_type") == "agent_response":
                delta = upd.get("text_delta")
                if isinstance(delta, str):
                    deltas.append(delta)
    if has_stream_events and deltas:
        return "".join(deltas)
    return raw


def extract_error_text(raw: str) -> str:
    """Собирает диагностические и ошибочные сообщения, исключая метаданные init/tools."""
    if not raw:
        return ""
    parts: list[str] = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("{"):
            try:
                data = json.loads(stripped)
            except Exception:
                parts.append(stripped)
                continue
            if not isinstance(data, dict) or "event" not in data:
                parts.append(stripped)
                continue
            event = data.get("event")
            if event == "init":
                continue
            if event == "error":
                err_obj = data.get("error")
                if isinstance(err_obj, dict) and err_obj.get("message"):
                    parts.append(str(err_obj["message"]))
                elif err_obj:
                    parts.append(str(err_obj))
                else:
                    parts.append(json.dumps(data, ensure_ascii=False))
                continue
            if event == "result":
                res = data.get("result", {})
                if isinstance(res, dict):
                    status = str(res.get("status", "")).upper()
                    err_val = res.get("error") or res.get("message")
                    if err_val:
                        parts.append(str(err_val))
                    elif status and status != "SUCCESS":
                        resp = res.get("response")
                        if isinstance(resp, str):
                            parts.append(resp)
            continue
        parts.append(stripped)
    return "\n".join(parts)


def format_cli_error_preview(raw: str, max_chars: int = 700) -> str:
    """Возвращает компактное описание ошибки CLI без служебного init/tools-шума."""
    if not raw:
        return ""
    extracted = extract_error_text(raw).strip()
    if extracted:
        return extracted[-max_chars:].strip() if len(extracted) > max_chars else extracted
    non_init = [
        line.strip()
        for line in raw.splitlines()
        if line.strip() and not line.strip().startswith('{"event":"init"')
    ]
    if non_init:
        joined = "\n".join(non_init)
        return joined[-max_chars:].strip()
    return raw[-max_chars:].strip()


def is_auth_required_error(raw: str) -> bool:
    """Определяет сбой или сброс OAuth-авторизации CLI без ложных срабатываний."""
    err_text = extract_error_text(raw).lower()
    raw_low = raw.lower()
    return any(term in err_text or term in raw_low for term in _AUTH_PATTERNS)


def is_rate_limit_error(raw: str) -> bool:
    """Определяет реальное исчерпание лимита запросов (429/quota) строго по ошибкам, а не по метаданным tools."""
    err_text = extract_error_text(raw).lower()
    if not err_text:
        return False
    if re.search(r"\b429\b", err_text):
        return True
    return any(phrase in err_text for phrase in _RATE_LIMIT_PHRASES)


def is_capacity_unavailable_error(raw: str) -> bool:
    """Определяет временную перегрузку / отсутствие ёмкости модели на сервере (503 UNAVAILABLE)."""
    err_text = extract_error_text(raw).lower()
    if not err_text:
        return False
    if re.search(r"\b503\b", err_text) and ("unavailable" in err_text or "capacity" in err_text):
        return True
    return any(phrase in err_text for phrase in _CAPACITY_UNAVAILABLE_PHRASES)


_fatal_error_lock = threading.Lock()
_fatal_pipeline_error: tuple[str, str] | None = None


def clear_fatal_pipeline_error() -> None:
    """Сбрасывает флаг фатальной ошибки среды перед запуском конвейера."""
    global _fatal_pipeline_error
    with _fatal_error_lock:
        _fatal_pipeline_error = None


def set_fatal_pipeline_error(code: str, message: str) -> None:
    """Фиксирует фатальную ошибку среды (например, Eligibility check failed) для остановки итераций."""
    global _fatal_pipeline_error
    with _fatal_error_lock:
        _fatal_pipeline_error = (str(code), str(message))


def get_fatal_pipeline_error() -> tuple[str, str] | None:
    """Возвращает текущую фатальную ошибку среды или None."""
    with _fatal_error_lock:
        return _fatal_pipeline_error


def is_eligibility_error(raw: str) -> bool:
    """Определяет региональную блокировку Antigravity (Eligibility check failed)."""
    err_text = extract_error_text(raw).lower()
    return any(phrase in err_text for phrase in _ELIGIBILITY_PHRASES)


def wait_process_with_activity(
    process: Any,
    progress_label: str,
    inactivity_timeout_seconds: int = 300,
    poll_interval_print: float = 1.5,
    target_file: str = "",
    hang_marker: str = "процесс завис",
    kill_fn: Callable[[int], None] | None = None,
) -> str:
    """Потоково считывает stdout CLI, отслеживает активность, ловит OAuth-зависание и дожидается exit code."""
    terminate_tree = kill_fn or kill_process_tree
    output_chunks: list[str] = []
    state: dict[str, Any] = {
        "last_activity": time.monotonic(),
        "auth_required": False,
        "hung": False,
    }
    lock = threading.Lock()

    def read_output() -> None:
        try:
            stdout_stream = getattr(process, "stdout", None)
            if stdout_stream is not None and hasattr(stdout_stream, "readline"):
                for line in iter(stdout_stream.readline, ""):
                    with lock:
                        output_chunks.append(line)
                        state["last_activity"] = time.monotonic()
                        low = line.lower()
                        if "authentication required" in low or "please visit the url to log in" in low:
                            state["auth_required"] = True
            elif hasattr(process, "communicate"):
                out, _ = process.communicate()
                with lock:
                    output_chunks.append(out or "")
                    state["last_activity"] = time.monotonic()
        except Exception:
            pass

    reader = threading.Thread(target=read_output, daemon=True)
    reader.start()
    started = time.monotonic()
    last_print = 0.0

    normalized_target = os.path.normpath(target_file) if target_file else ""
    last_file_mtime = 0.0
    last_file_size = 0
    if normalized_target and os.path.isfile(normalized_target):
        try:
            last_file_mtime = os.path.getmtime(normalized_target)
            last_file_size = os.path.getsize(normalized_target)
        except OSError:
            pass

    while reader.is_alive():
        now = time.monotonic()
        elapsed = int(now - started)

        if normalized_target and os.path.isfile(normalized_target):
            try:
                curr_mtime = os.path.getmtime(normalized_target)
                curr_size = os.path.getsize(normalized_target)
                if curr_mtime != last_file_mtime or curr_size != last_file_size:
                    last_file_mtime = curr_mtime
                    last_file_size = curr_size
                    with lock:
                        state["last_activity"] = now
            except OSError:
                pass

        with lock:
            idle_duration = now - float(state["last_activity"])
            auth_needed = bool(state["auth_required"])

        if auth_needed:
            print(
                f"\n⚠ {progress_label}: CLI требует авторизацию OAuth. Прерываем ожидание...",
                flush=True,
            )
            with lock:
                output_chunks.append("\nошибка: требуется авторизация CLI")
            pid = getattr(process, "pid", None)
            if pid:
                terminate_tree(pid)
            break

        if now - last_print >= poll_interval_print:
            last_print = now
            idle_int = int(idle_duration)
            if idle_int > 5:
                print(
                    f"[PROGRESS] {progress_label}... ({elapsed} сек, ожидание активности: {idle_int} сек)",
                    flush=True,
                )
            else:
                print(f"[PROGRESS] {progress_label}... ({elapsed} сек, активен)", flush=True)

        if inactivity_timeout_seconds > 0 and idle_duration >= inactivity_timeout_seconds:
            print(
                f"\n⚠ Обнаружено зависание: нет активности более {int(idle_duration)} сек. Принудительно завершаем процесс...",
                flush=True,
            )
            with lock:
                state["hung"] = True
                output_chunks.append(
                    f"\nошибка: {hang_marker} (нет активности более {int(idle_duration)} сек)"
                )
            pid = getattr(process, "pid", None)
            if pid:
                terminate_tree(pid)
            break

        reader.join(timeout=0.5)

    reader.join(timeout=2.0)
    if hasattr(process, "wait"):
        try:
            process.wait(timeout=5)
        except Exception:
            pass
    return "".join(output_chunks)
