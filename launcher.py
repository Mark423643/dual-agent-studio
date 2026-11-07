import os
import sys
import subprocess
import socket
import ctypes

def main():
    # Проверка: если приложение уже запущено (порт 39281 занят)
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.connect(("127.0.0.1", 39281))
        s.close()
        # Приложение уже активно — выводим его окно на передний план и выходим
        hwnd = ctypes.windll.user32.FindWindowW(None, "Dual Agent Studio Pro • Claude & Gemini Workspace")
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            ctypes.windll.user32.SetForegroundWindow(hwnd)
        sys.exit(0)
    except Exception:
        pass

    base_dir = r"C:\Users\user\Desktop\Project Claude code\Claude with gemini agents"
    pythonw = os.path.join(base_dir, ".venv", "Scripts", "pythonw.exe")
    app_py = os.path.join(base_dir, "app.py")

    # Очищаем переменные среды PyInstaller, чтобы pythonw запускался чисто в контексте .venv
    env = os.environ.copy()
    for var in ["PYTHONPATH", "PYTHONHOME", "_MEIPASS", "_MEIPASS2"]:
        env.pop(var, None)

    DETACHED_PROCESS = 0x00000008
    CREATE_NEW_PROCESS_GROUP = 0x00000200

    subprocess.Popen(
        [pythonw, app_py],
        cwd=base_dir,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    )

if __name__ == "__main__":
    main()
