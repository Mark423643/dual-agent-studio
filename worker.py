import json
import os
import subprocess
import sys
import time
from account_manager import rotate_to_next_account, record_slot_request, record_slot_rate_limit

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

def execute_plan_with_gemini(model: str = "gemini-3.8-flash-high") -> bool:
    if not os.path.exists("plan.json"):
        print("✖ Ошибка: файл plan.json не найден. Сначала запустите Архитектора!")
        return False

    with open("plan.json", "r", encoding="utf-8") as f:
        plan = json.load(f)

    tasks = plan.get("tasks", [])
    total_tasks = len(tasks)
    goal = plan.get("project_goal", "")

    print(f"\nℹ Gemini 3.8 Flash High (Воркер) приступает к генерации кода ({total_tasks} задач)")
    print(f"  Цель проекта: {goal}\n")

    for index, task in enumerate(tasks, 1):
        task_id = task["id"]
        desc = task["description"]
        target_file = task["target_file"]

        print(f"\n[TASK_START: {index}/{total_tasks}]")
        print(f"● Задача {index}/{total_tasks} (#{task_id}): {target_file}")

        if os.path.exists(target_file):
            print(f"ℹ Файл '{target_file}' уже существует, пропускаю задачу #{task_id}")
            print(f"[TASK_DONE: {index}/{total_tasks}]")
            continue

        target_dir = os.path.dirname(target_file)
        if target_dir and not os.path.exists(target_dir):
            os.makedirs(target_dir, exist_ok=True)

        prompt = (
            f"Общая цель проекта: {goal}\n\n"
            f"Текущая задача: {desc}\n"
            f"Целевой файл: {target_file}\n"
            f"Напиши полностью рабочий, готовый код и сохрани его в целевой файл."
        )

        cmd = [
            "agy",
            "-p",
            prompt,
            "--model",
            model,
            "--dangerously-skip-permissions"
        ]
        
        task_success = False

        for attempt in range(3):
            startupinfo = subprocess.STARTUPINFO() if sys.platform == "win32" else None
            if startupinfo:
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startupinfo.wShowWindow = 0

            start_time = time.time()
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
                print(f"✖ Ошибка запуска процесса agy: {e}")
                break
            
            while process.poll() is None:
                elapsed = int(time.time() - start_time)
                print(f"\r  Gemini 3.8 Flash High пишет код задачи #{task_id}... Прошло: {elapsed} сек", end="", flush=True)
                time.sleep(1)

            stdout, _ = process.communicate()
            local_time = int(time.time() - start_time)
            try:
                record_slot_request()
            except Exception:
                pass

            if process.returncode == 0:
                print(f"\n✔ Задача #{task_id} успешно завершена за {local_time} сек")
                print(f"[TASK_DONE: {index}/{total_tasks}]")
                task_success = True
                break
            else:
                print(f"\n✖ Задача #{task_id} не выполнена (код: {process.returncode})")
                err_text = str(stdout).lower()
                if any(k in err_text for k in ["429", "quota", "exhausted", "limit", "resource"]):
                    if any(w in err_text for w in ["week", "weekly"]):
                        limit_name = "Недельный лимит"
                    else:
                        limit_name = "5-часовой лимит"
                    print(f"\n↻ {limit_name} Gemini исчерпан. Выполняю переключение аккаунта...")
                    try:
                        record_slot_rate_limit()
                    except Exception:
                        pass
                    rotate_to_next_account()
                    time.sleep(1)
                    continue
                else:
                    print(stdout)
                    break

        if not task_success:
            print(f"✖ Критическая ошибка: не удалось выполнить задачу #{task_id}")
            return False

    print("\n✔ Все задачи архитектурного плана успешно реализованы воркером Gemini 3.8 Flash High!")
    return True

if __name__ == "__main__":
    execute_plan_with_gemini()
