import os
import win32com.client

def create_desktop_shortcut():
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    shortcut_path = os.path.join(desktop, "Dual Agent Studio.lnk")

    project_dir = os.path.dirname(os.path.abspath(__file__))
    pythonw_path = os.path.join(project_dir, ".venv", "Scripts", "pythonw.exe")
    app_script_path = os.path.join(project_dir, "app.py")
    icon_path = os.path.join(project_dir, "icon.ico")

    shell = win32com.client.Dispatch("WScript.Shell")
    shortcut = shell.CreateShortCut(shortcut_path)
    shortcut.TargetPath = pythonw_path
    shortcut.Arguments = f'"{app_script_path}"'
    shortcut.WorkingDirectory = project_dir
    shortcut.Description = "Dual Agent Studio Pro - Claude & Gemini Coding Workspace"
    if os.path.exists(icon_path):
        shortcut.IconLocation = f"{icon_path},0"
    shortcut.save()

    print(f"[+] Ярлык успешно обновлен: {shortcut_path}")
    print(f"Target: {pythonw_path}")
    print(f"Args: {app_script_path}")
    print(f"WorkingDir: {project_dir}")
    print(f"Icon: {icon_path}")

if __name__ == "__main__":
    create_desktop_shortcut()
