import ctypes
import os
import socket
import subprocess
import sys


def _activate_existing_window() -> None:
    if sys.platform != "win32":
        return
    try:
        hwnd = ctypes.windll.user32.FindWindowW(None, "Dual Agent Studio Pro")
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 9)
            ctypes.windll.user32.SetForegroundWindow(hwnd)
    except Exception:
        pass


def _already_running() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.35)
        try:
            sock.connect(("127.0.0.1", 39281))
            return True
        except OSError:
            return False


def main() -> int:
    if _already_running():
        _activate_existing_window()
        return 0

    base_dir = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
    app_path = os.path.join(base_dir, "app.py")
    if not os.path.isfile(app_path):
        ctypes.windll.user32.MessageBoxW(0, "Файл app.py не найден рядом с launcher.", "Dual Agent Studio", 16)
        return 1

    if sys.platform == "win32":
        pythonw = os.path.join(base_dir, ".venv", "Scripts", "pythonw.exe")
        interpreter = pythonw if os.path.isfile(pythonw) else "pythonw"
    else:
        interpreter = sys.executable

    env = os.environ.copy()
    for variable in ["PYTHONPATH", "PYTHONHOME", "_MEIPASS", "_MEIPASS2"]:
        env.pop(variable, None)
    env["PYTHONUTF8"] = "1"

    creation_flags = 0
    if sys.platform == "win32":
        creation_flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        [interpreter, app_path],
        cwd=base_dir,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        creationflags=creation_flags,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
