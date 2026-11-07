import os
import sys
import win32com.client
from win32com.propsys import propsys, pscon
from win32com.shell import shellcon

def create_desktop_shortcut():
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    shortcut_path = os.path.join(desktop, "Dual Agent Studio.lnk")

    project_dir = os.path.dirname(os.path.abspath(__file__))
    exe_path = os.path.join(project_dir, "DualAgentStudio.exe")
    icon_path = os.path.join(project_dir, "icon.ico")

    # Если exe существует - ярлык указывает прямо на него
    target_path = exe_path if os.path.exists(exe_path) else os.path.join(project_dir, ".venv", "Scripts", "pythonw.exe")
    args = "" if os.path.exists(exe_path) else f'"{os.path.join(project_dir, "app.py")}"'

    shell = win32com.client.Dispatch("WScript.Shell")
    shortcut = shell.CreateShortCut(shortcut_path)
    shortcut.TargetPath = target_path
    shortcut.Arguments = args
    shortcut.WorkingDirectory = project_dir
    shortcut.Description = "Dual Agent Studio Pro - Claude & Gemini Coding Workspace"
    if os.path.exists(icon_path):
        shortcut.IconLocation = f"{icon_path},0"
    shortcut.save()

    # Устанавливаем AppUserModelID для полной интеграции с панелью задач Windows и MyDockFinder
    try:
        store = propsys.SHGetPropertyStoreFromParsingName(
            shortcut_path, None, shellcon.GPS_READWRITE, propsys.IID_IPropertyStore
        )
        prop = propsys.PROPVARIANTType("antigravity.dualagentstudio")
        store.SetValue(pscon.PKEY_AppUserModel_ID, prop)
        store.Commit()
        print("[+] AppUserModelID ('antigravity.dualagentstudio') успешно привязан к ярлыку")
    except Exception as e:
        print(f"[-] Предупреждение: не удалось записать AppUserModelID: {e}")

    print(f"[+] Ярлык успешно обновлен: {shortcut_path}")
    print(f"Target: {target_path}")
    print(f"WorkingDir: {project_dir}")
    print(f"Icon: {icon_path}")

if __name__ == "__main__":
    create_desktop_shortcut()
