import sys
import time
import argparse
from planner import generate_plan
from worker import execute_plan_with_gemini
from qa_tester import run_qa_suite
from reviewer import review_code

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

def run_dual_agent_pipeline(user_goal: str, architect: str = "auto", qa_model: str = "gemini", reviewer: str = "auto") -> bool:
    """
    Главный сквозной 4-этапный конвейер:
    1. Kimi K3.1 Pro / Claude Sonnet (Архитектор) проектирует plan.json (с fallback на Gemini)
    2. Gemini 3.8 Flash High (Воркер) генерирует код с авто-ротацией 3 PRO-аккаунтов
    3. Gemini 3.8 Flash High (Тестировщик / QA) проводит прогон тестов и анализ покрытия
    4. Kimi K3.1 Pro / Claude Opus (Ревьюер) проводит аудит качества и финальную приёмку
    """
    print("[PHASE:START]")
    print("─" * 60)
    print("⚡ Студия Мульти-Агентов: Kimi / Claude + Gemini 3.8 Flash High")
    print(f"ℹ Цель проекта: {user_goal}")
    print(f"ℹ Архитектор: {architect} | Воркер: Gemini 3.8 | QA: {qa_model} | Ревьюер: {reviewer}")
    print("─" * 60)
    start_time = time.time()

    # 1. Этап планирования
    print("\n[PHASE:PLANNING]")
    plan = generate_plan(user_goal, architect=architect)
    if not plan:
        print("✖ Ошибка: Архитектор не смог сформировать план.")
        print("[PHASE:COMPLETE:REJECTED]")
        return False

    # 2. Этап генерации кода воркером
    print("\n[PHASE:GENERATION]")
    success = execute_plan_with_gemini(model="gemini-3.8-flash-high")
    if not success:
        print("✖ Ошибка: Воркер Gemini 3.8 Flash High не завершил реализацию.")
        print("[PHASE:COMPLETE:REJECTED]")
        return False

    # 3. Этап тестирования и QA
    print("\n[PHASE:QA]")
    qa_ok, qa_report = run_qa_suite(qa_model="gemini-3.8-flash-high")

    # 4. Этап аудита качества ревьюером
    print("\n[PHASE:REVIEW]")
    is_approved = review_code(reviewer=reviewer)

    total_time = int(time.time() - start_time)
    print("\n" + "─" * 60)
    if is_approved:
        print(f"✔ Проект успешно ПРИНЯТ! Общее время конвейера: {total_time} сек")
        print("[PHASE:COMPLETE:APPROVED]")
    else:
        print(f"✖ Проект ОТКЛОНЕН ревьюером. Общее время конвейера: {total_time} сек")
        print("[PHASE:COMPLETE:REJECTED]")
    print("─" * 60)
    return is_approved

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Dual Agent Studio Pipeline Runner")
    parser.add_argument("goal", nargs="?", default="", help="Цель проекта")
    parser.add_argument("--architect", default="auto", choices=["auto", "kimi", "claude", "gemini"], help="Архитектор плана")
    parser.add_argument("--qa", default="gemini", choices=["gemini", "claude"], help="QA Тестировщик")
    parser.add_argument("--reviewer", default="auto", choices=["auto", "kimi", "claude", "gemini"], help="Ревьюер кода")
    
    args = parser.parse_args()
    
    target_goal = args.goal.strip()
    if not target_goal:
        target_goal = input("Введите цель проекта: ").strip()

    if target_goal:
        approved = run_dual_agent_pipeline(target_goal, architect=args.architect, qa_model=args.qa, reviewer=args.reviewer)
        sys.exit(0 if approved else 1)
    else:
        print("✖ Ошибка: цель проекта не может быть пустой.")
        sys.exit(1)
