import json
import os
import re
import shutil
import subprocess
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _get_python_interpreter() -> str:
    """Возвращает корректный Python-интерпретатор с поддержкой .venv и защиты от frozen exe."""
    # 1. Локальный .venv в текущей рабочей папке проекта
    local_venv = os.path.join(os.getcwd(), ".venv", "Scripts", "python.exe")
    if os.path.isfile(local_venv):
        return local_venv
    # 2. .venv рядом со скриптом
    script_dir = os.path.dirname(os.path.abspath(__file__))
    app_venv = os.path.join(script_dir, ".venv", "Scripts", "python.exe")
    if os.path.isfile(app_venv):
        return app_venv
    # 3. Если запущено внутри скомпилированного exe (DualAgentStudio.exe), находим реальный python.exe
    if getattr(sys, "frozen", False) or "dualagentstudio" in sys.executable.lower():
        real_py = shutil.which("python") or shutil.which("python3")
        if real_py and "dualagentstudio" not in real_py.lower():
            return real_py
        default_py = r"C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe"
        if os.path.isfile(default_py):
            return default_py
    return sys.executable


def get_planned_test_files() -> list[str]:
    """Возвращает список тестовых файлов, явно указанных в текущем plan.json."""
    if os.path.exists("plan.json"):
        try:
            with open("plan.json", "r", encoding="utf-8") as plan_file:
                plan = json.load(plan_file)
            planned: list[str] = []
            for task in plan.get("tasks", []):
                target = task.get("target_file", "")
                if "test" in os.path.basename(target).lower() and os.path.isfile(target):
                    planned.append(target)
            return planned
        except (OSError, UnicodeError, json.JSONDecodeError):
            pass
    return []


def detect_test_directory() -> str:
    """Возвращает каталог тестов из плана либо стандартный каталог tests."""
    if os.path.exists("plan.json"):
        try:
            with open("plan.json", "r", encoding="utf-8") as plan_file:
                plan = json.load(plan_file)
            for task in plan.get("tasks", []):
                target = task.get("target_file", "")
                if "test" in os.path.basename(target).lower():
                    dirname = os.path.dirname(target)
                    if dirname and os.path.isdir(dirname):
                        return dirname
        except (OSError, UnicodeError, json.JSONDecodeError):
            pass
    return "tests" if os.path.isdir("tests") else "."


def _extract_test_count(output: str) -> int | None:
    match = re.search(r"^Ran\s+(\d+)\s+tests?\b", output, re.MULTILINE)
    return int(match.group(1)) if match else None


def run_tests() -> tuple[bool, str]:
    """Запускает unittest и отклоняет как сбой, включая случай отсутствия тестов."""
    planned_tests = get_planned_test_files()
    test_dir = detect_test_directory()
    py_bin = _get_python_interpreter()
    if planned_tests:
        print(f"ℹ QA: запуск unittest для тестов плана ({', '.join(planned_tests)}) ({py_bin})...")
        cmd = [py_bin, "-m", "unittest", "-v"] + planned_tests
    else:
        print(f"ℹ QA: запуск unittest в каталоге '{test_dir}' ({py_bin})...")
        cmd = [py_bin, "-m", "unittest", "discover", "-v", "-s", test_dir]
    try:
        qa_env = os.environ.copy()
        qa_env["PYTHONIOENCODING"] = "utf-8"
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=300,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            env=qa_env,
        )
        output = (result.stdout + "\n" + result.stderr).strip()
        test_count = _extract_test_count(output)
        success = result.returncode == 0 and test_count is not None and test_count > 0
        if result.returncode == 0 and not success:
            output += "\nОшибка QA: не удалось подтвердить выполнение хотя бы одного теста."
        return success, output
    except subprocess.TimeoutExpired:
        return False, "Ошибка QA: превышен лимит выполнения тестов в 300 секунд."
    except OSError as exc:
        return False, f"Ошибка QA: не удалось запустить unittest: {exc}"


def run_qa_suite(qa_model: str = "gemini-3.8-flash-high") -> tuple[bool, str]:
    """Выполняет детерминированный QA и сохраняет только подтверждённые результаты."""
    print("\n" + "─" * 60)
    print("ЭТАП 3: ТЕСТИРОВАНИЕ И QA")
    print("─" * 60)

    success, test_output = run_tests()
    test_count = _extract_test_count(test_output)
    report_lines = [
        "=" * 60,
        "ОТЧЁТ QA: ДЕТЕРМИНИРОВАННЫЙ UNITTEST",
        f"Дата и время : {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"Статус тестов: {'ВСЕ ТЕСТЫ ПРОЙДЕНЫ (OK)' if success else 'ЕСТЬ ОШИБКИ (FAIL / ERROR)'}",
        f"Выполнено тестов: {test_count if test_count is not None else 'не определено'}",
        "=" * 60,
        "",
        "ВЫВОД UNITTEST:",
        test_output if test_output else "Вывод отсутствует.",
        "",
        "─" * 60,
        "ЗАКЛЮЧЕНИЕ QA:",
    ]

    if success:
        report_lines.append("✔ Все обнаруженные тесты завершились успешно.")
        report_lines.append("ℹ Процент покрытия не измерялся; дополнительные инструменты не запускались.")
        print("✔ QA: все обнаруженные тесты пройдены.")
    else:
        report_lines.append("✖ Тесты не выполнены или завершились с ошибками.")
        report_lines.append("⚠ Приёмка проекта заблокирована до устранения причины.")
        print("✖ QA: обнаружены ошибки или тесты отсутствуют.")

    qa_report = "\n".join(report_lines)
    with open("qa_report.txt", "w", encoding="utf-8") as report_file:
        report_file.write(qa_report)
    return success, qa_report


if __name__ == "__main__":
    ok, report = run_qa_suite()
    print("\n" + report)
    raise SystemExit(0 if ok else 1)
