import argparse
import os
import sys
import json
import time

from account_manager import switch_to_pro_slot, switch_to_worker_slot
from cli_utils import clear_fatal_pipeline_error, get_fatal_pipeline_error
from model_registry import (
    DEFAULT_ARCHITECT_MODEL,
    DEFAULT_REVIEWER_MODEL,
    ORCHESTRATOR_PRO_CHOICES,
    ORCHESTRATOR_WORKER_CHOICES,
)
from planner import generate_plan
from qa_tester import run_qa_suite
from reviewer import review_code, explain_exhausted_attempts
from worker import execute_plan_with_gemini

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    except TypeError:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _record_to_project_memory(
    goal: str,
    approved: bool = True,
    attempts: int = 1,
    failure_reason: str = "",
) -> None:
    mem_file = "project_memory.json"
    data = {
        "project_name": os.path.basename(os.getcwd()) or "Project",
        "notes": "",
        "decisions": [],
        "history": [],
    }
    if os.path.exists(mem_file):
        try:
            with open(mem_file, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, dict):
                    data.update(loaded)
        except Exception:
            pass
    history = data.get("history", [])
    entry = {
        "goal": goal,
        "date": time.strftime("%Y-%m-%d %H:%M"),
        "status": "APPROVED" if approved else "REJECTED",
        "attempts": attempts,
    }
    if not approved and failure_reason:
        entry["reason"] = failure_reason[:300]
    history.append(entry)
    data["history"] = history[-30:]
    try:
        with open(mem_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def _read_last_review_report() -> str:
    """Считывает последний отчет ревьюера из review_report.txt."""
    if os.path.exists("review_report.txt"):
        try:
            with open("review_report.txt", "r", encoding="utf-8") as f:
                content = f.read().strip()
                if content:
                    return content
        except Exception:
            pass
    return "Ревьюер отклонил код без подробного описания причин."


def run_dual_agent_pipeline(
    user_goal: str,
    architect: str = DEFAULT_ARCHITECT_MODEL,
    worker: str = "auto",
    qa_model: str = "gemini",
    reviewer: str = DEFAULT_REVIEWER_MODEL,
    project_dir: str = "",
    max_attempts: int = 5,
    allow_kimi_fallback: bool = False,
) -> bool:
    """Последовательно выполняет планирование, реализацию, QA и аудит с итеративным циклом доработки."""
    if project_dir and os.path.isdir(project_dir):
        os.chdir(project_dir)
    print("[PHASE:START]")
    print("─" * 60)
    print("Студия мультиагентной разработки")
    print(f"Цель проекта: {user_goal}")
    print(f"Рабочая папка: {os.getcwd()}")
    print(f"Архитектор: {architect} | Воркер: {worker} | QA: {qa_model} | Ревьюер: {reviewer}")
    print(f"Максимальное число итераций: {max_attempts}")
    print("─" * 60)
    started = time.monotonic()

    attempt = 0
    is_approved = False
    last_rejection_reason = ""
    clear_fatal_pipeline_error()

    try:
        while attempt < max_attempts:
            attempt += 1
            print(f"\n{'=' * 60}")
            print(f"▶ ИТЕРАЦИЯ {attempt}/{max_attempts}")
            print(f"{'=' * 60}")

            print("\n[PHASE:PLANNING]")
            if attempt == 1:
                plan = generate_plan(user_goal, architect=architect)
            else:
                rejection_tail = last_rejection_reason[:6000]
                corrective_goal = (
                    f"{user_goal}\n\n"
                    f"ВНИМАНИЕ! Предыдущая итерация #{attempt - 1} была отклонена со следующими замечаниями:\n"
                    f"{rejection_tail}\n\n"
                    f"Сформируй уточненный план исправления дефектов (TDD), устраняющий ВСЕ указанные выше ошибки."
                )
                plan = generate_plan(corrective_goal, architect=architect)

            if not plan:
                print(f"✖ Ошибка: Архитектор не смог сформировать корректный план на итерации {attempt}.")
                print("[PHASE:PLANNING:FAILED]")
                fatal_err = get_fatal_pipeline_error()
                if fatal_err is not None:
                    last_rejection_reason = fatal_err[1]
                    print(f"✖ Повторные итерации отключены: {fatal_err[1]}")
                    break
                last_rejection_reason = "Архитектор не смог сформировать корректный план задач."
                if attempt >= max_attempts:
                    break
                continue

            print("\n[PHASE:GENERATION]")
            if worker != "kimi" and worker != "claude":
                try:
                    switch_to_worker_slot()
                except Exception:
                    pass
            if worker.startswith("gemini-"):
                gen_ok = execute_plan_with_gemini(
                    model=worker,
                    worker="gemini",
                    allow_kimi_fallback=allow_kimi_fallback,
                )
            else:
                gen_ok = execute_plan_with_gemini(
                    worker=worker,
                    allow_kimi_fallback=allow_kimi_fallback,
                )
            if not gen_ok:
                print(f"✖ Ошибка: Воркер не завершил реализацию на итерации {attempt}.")
                print("[PHASE:GENERATION:FAILED]")
                fatal_err = get_fatal_pipeline_error()
                if fatal_err is not None:
                    last_rejection_reason = fatal_err[1]
                    print(f"✖ Повторные итерации отключены: {fatal_err[1]}")
                    break
                last_rejection_reason = "Воркер не завершил реализацию задач из plan.json."
                if attempt >= max_attempts:
                    break
                continue

            print("\n[PHASE:QA]")
            qa_ok, qa_report = run_qa_suite(qa_model=qa_model)
            if not qa_ok:
                print(f"✖ QA не пройден на итерации {attempt}. Финальная приёмка заблокирована.")
                print("[PHASE:QA:FAILED]")
                last_rejection_reason = f"Ошибки прогона тестов (QA):\n{qa_report}"
                if attempt >= max_attempts:
                    break
                continue

            print("[PHASE:QA:PASSED]")

            print("\n[PHASE:REVIEW]")
            is_approved = review_code(reviewer=reviewer)
            if is_approved:
                print(f"\n✔ Ревьюер ПРИНЯЛ проект на итерации {attempt} из {max_attempts}!")
                break

            fatal_err = get_fatal_pipeline_error()
            if fatal_err is not None:
                last_rejection_reason = fatal_err[1]
                print("[PHASE:REVIEW:FAILED]")
                print(f"✖ Повторные итерации отключены: {fatal_err[1]}")
                break

            last_rejection_reason = _read_last_review_report()
            print("[PHASE:REVIEW:FAILED]")
            print(f"\n⚠ Ревьюер ОТКЛОНИЛ работу на итерации {attempt}/{max_attempts}.")
            if attempt < max_attempts:
                print("↻ Переход к следующей итерации исправления...")

        total_time = int(time.monotonic() - started)
        print("\n" + "─" * 60)
        if is_approved:
            _record_to_project_memory(user_goal, approved=True, attempts=attempt)
            print(f"✔ Проект принят на итерации {attempt}/{max_attempts}. Общее время конвейера: {total_time} сек")
            print("[PHASE:COMPLETE:APPROVED]")
        else:
            fatal_err = get_fatal_pipeline_error()
            if fatal_err is not None:
                _record_to_project_memory(user_goal, approved=False, attempts=attempt, failure_reason=fatal_err[1])
                print(f"✖ Конвейер остановлен на итерации {attempt}/{max_attempts} из-за ошибки среды. Общее время: {total_time} сек")
                print(f"✖ Причина: {fatal_err[1]}")
                print("[PHASE:COMPLETE:REJECTED]")
            else:
                _record_to_project_memory(user_goal, approved=False, attempts=attempt, failure_reason=last_rejection_reason)
                print(f"✖ Проект не принят ревьюером после {attempt} итераций. Общее время конвейера: {total_time} сек")
                print("\n" + "=" * 60)
                print("ФИНАЛЬНЫЙ АНАЛИЗ РЕВЬЮЕРА (ЧТО НЕ ТАК И ПОЧЕМУ НЕВОЗМОЖНО СДАТЬ):")
                print("=" * 60)
                diagnosis = explain_exhausted_attempts(user_goal, last_rejection_reason, reviewer=reviewer)
                print(diagnosis)
                print("[PHASE:COMPLETE:REJECTED]")
        print("─" * 60)
        return is_approved
    finally:
        try:
            switch_to_pro_slot()
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Dual Agent Studio Pipeline Runner")
    parser.add_argument("goal", nargs="?", default="", help="Цель проекта")
    parser.add_argument("--goal-file", default="", help="Путь к файлу с целью проекта")
    _PRO_MODEL_CHOICES = list(ORCHESTRATOR_PRO_CHOICES)
    parser.add_argument("--architect", default=DEFAULT_ARCHITECT_MODEL, choices=_PRO_MODEL_CHOICES)
    parser.add_argument(
        "--worker",
        default="auto",
        choices=list(ORCHESTRATOR_WORKER_CHOICES),
    )
    parser.add_argument("--qa", default="gemini", choices=["gemini"])
    parser.add_argument("--reviewer", default=DEFAULT_REVIEWER_MODEL, choices=_PRO_MODEL_CHOICES)
    parser.add_argument("--project-dir", default="", help="Рабочая папка проекта")
    parser.add_argument("--max-attempts", type=int, default=5, help="Максимальное число итераций исправления (по умолчанию 5)")
    parser.add_argument("--protect-kimi-quota", action="store_true", default=True, help="Запретить автопереход на Kimi при сбое воркера")
    parser.add_argument("--allow-kimi-fallback", action="store_true", default=False, help="Разрешить автопереход на Kimi при сбое воркера")
    args = parser.parse_args(argv)

    if args.project_dir and os.path.isdir(args.project_dir):
        os.chdir(args.project_dir)

    target_goal = args.goal.strip()
    if args.goal_file and os.path.isfile(args.goal_file):
        try:
            with open(args.goal_file, "r", encoding="utf-8") as gf:
                file_goal = gf.read().strip()
                if file_goal:
                    target_goal = file_goal
        except Exception as exc:
            print(f"⚠ Ошибка чтения файла цели {args.goal_file}: {exc}")

    if not target_goal and sys.stdin is not None and sys.stdin.isatty():
        try:
            target_goal = input("Введите цель проекта: ").strip()
        except EOFError:
            pass
    if not target_goal:
        print("✖ Ошибка: цель проекта не может быть пустой.")
        return 1

    can_fallback_kimi = bool(args.allow_kimi_fallback and not args.protect_kimi_quota)
    approved = run_dual_agent_pipeline(
        target_goal,
        architect=args.architect,
        worker=args.worker,
        qa_model=args.qa,
        reviewer=args.reviewer,
        project_dir=args.project_dir,
        max_attempts=args.max_attempts,
        allow_kimi_fallback=can_fallback_kimi,
    )
    return 0 if approved else 1


if __name__ == "__main__":
    raise SystemExit(main())
