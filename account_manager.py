import os
import sys
import json
import shutil
import time
import subprocess

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding="utf-8")

GEMINI_DIR = os.path.expanduser("~/.gemini")
CREDS_FILE = os.path.join(GEMINI_DIR, "oauth_creds.json")
CLI_TOKEN_FILE = os.path.join(GEMINI_DIR, "antigravity-cli", "antigravity-oauth-token")
ACCOUNTS_FILE = os.path.join(GEMINI_DIR, "google_accounts.json")
PROFILES_DIR = os.path.join(GEMINI_DIR, "account_profiles")
META_FILE = os.path.join(PROFILES_DIR, "accounts_meta.json")

DEFAULT_ACCOUNTS = {
    "1": "",
    "2": "",
    "3": ""
}

def init_storage():
    os.makedirs(PROFILES_DIR, exist_ok=True)
    needs_save = False

    meta = {"active_slot": 1, "accounts": {}}
    if os.path.exists(META_FILE):
        try:
            with open(META_FILE, 'r', encoding='utf-8') as f:
                meta = json.load(f)
        except Exception:
            meta = {"active_slot": 1, "accounts": {}}
            needs_save = True
    else:
        needs_save = True

    # Гарантируем заполнение 3 слотов аккаунтами пользователя
    accounts = meta.setdefault("accounts", {})
    for slot_str, default_email in DEFAULT_ACCOUNTS.items():
        if default_email and (slot_str not in accounts or not accounts[slot_str].get("name")):
            accounts[slot_str] = {
                "name": default_email,
                "email": default_email,
                "saved_at": int(time.time()),
                "status": "ready"
            }
            needs_save = True

        # Создаем файл профиля, если его нет
        slot_file = os.path.join(PROFILES_DIR, f"acc_{slot_str}.json")
        if not os.path.exists(slot_file):
            if os.path.exists(CREDS_FILE):
                try:
                    shutil.copy2(CREDS_FILE, slot_file)
                except Exception:
                    pass

        slot_cli_file = os.path.join(PROFILES_DIR, f"acc_{slot_str}_cli.json")
        if not os.path.exists(slot_cli_file) and os.path.exists(CLI_TOKEN_FILE):
            try:
                shutil.copy2(CLI_TOKEN_FILE, slot_cli_file)
            except Exception:
                pass

    if needs_save:
        with open(META_FILE, 'w', encoding='utf-8') as f:
            json.dump(meta, f, indent=2)

def get_current_email() -> str:
    if os.path.exists(ACCOUNTS_FILE):
        try:
            with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data.get("active", "")
        except Exception:
            return ""
    return ""

def save_current_account(slot: int, custom_name: str = "") -> bool:
    init_storage()
    email = get_current_email()
    if not os.path.exists(CREDS_FILE):
        print(f"✖ Ошибка: файл авторизации {CREDS_FILE} не найден.")
        return False

    slot_path = os.path.join(PROFILES_DIR, f"acc_{slot}.json")
    if os.path.exists(CREDS_FILE):
        shutil.copy2(CREDS_FILE, slot_path)

    slot_cli_path = os.path.join(PROFILES_DIR, f"acc_{slot}_cli.json")
    if os.path.exists(CLI_TOKEN_FILE):
        try:
            shutil.copy2(CLI_TOKEN_FILE, slot_cli_path)
        except Exception:
            pass
    
    with open(META_FILE, 'r', encoding="utf-8") as f:
        meta = json.load(f)

    acc_name = custom_name.strip() or email or DEFAULT_ACCOUNTS.get(str(slot), f"Google Account #{slot}")
    meta["accounts"][str(slot)] = {
        "name": acc_name,
        "email": email or acc_name,
        "saved_at": int(time.time()),
        "status": "ready"
    }

    with open(META_FILE, 'w', encoding='utf-8') as f:
        json.dump(meta, f, indent=2)

    print(f"✔ Аккаунт успешно сохранен в Слот #{slot} ({acc_name})")
    return True

def switch_account(slot: int) -> bool:
    init_storage()
    slot_path = os.path.join(PROFILES_DIR, f"acc_{slot}.json")
    if not os.path.exists(slot_path):
        # Если файла нет, копируем текущие учетные данные
        if os.path.exists(CREDS_FILE):
            shutil.copy2(CREDS_FILE, slot_path)
        else:
            print(f"✖ Ошибка: Данные для Слота #{slot} не найдены.")
            return False

    if os.path.exists(slot_path):
        shutil.copy2(slot_path, CREDS_FILE)

    slot_cli_path = os.path.join(PROFILES_DIR, f"acc_{slot}_cli.json")
    if os.path.exists(slot_cli_path):
        try:
            shutil.copy2(slot_cli_path, CLI_TOKEN_FILE)
        except Exception:
            pass

    with open(META_FILE, "r", encoding="utf-8") as f:
        meta = json.load(f)

    meta["active_slot"] = slot
    with open(META_FILE, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    acc_info = meta.get("accounts", {}).get(str(slot), {})
    acc_name = acc_info.get("name", DEFAULT_ACCOUNTS.get(str(slot), f"Google Account {slot}"))
    acc_email = acc_info.get("email", "") or acc_name

    if acc_email and "@" in acc_email:
        try:
            with open(ACCOUNTS_FILE, "w", encoding="utf-8") as f:
                json.dump({"active": acc_email, "old": []}, f, indent=2)
        except Exception:
            pass

    print(f"✔ Переключено на Слот #{slot} ({acc_name})")
    return True

def delete_slot(slot: int) -> bool:
    init_storage()
    slot_path = os.path.join(PROFILES_DIR, f"acc_{slot}.json")
    if os.path.exists(slot_path):
        try:
            os.remove(slot_path)
        except Exception:
            pass

    slot_cli_path = os.path.join(PROFILES_DIR, f"acc_{slot}_cli.json")
    if os.path.exists(slot_cli_path):
        try:
            os.remove(slot_cli_path)
        except Exception:
            pass

    with open(META_FILE, "r", encoding="utf-8") as f:
        meta = json.load(f)

    if str(slot) in meta.get("accounts", {}):
        del meta["accounts"][str(slot)]

    if meta.get("active_slot") == slot:
        remaining = [int(k) for k in meta.get("accounts", {}).keys()]
        meta["active_slot"] = remaining[0] if remaining else 1

    with open(META_FILE, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    print(f"✔ Слот #{slot} очищен")
    return True

def rename_slot(slot: int, new_name: str) -> bool:
    init_storage()
    if not new_name.strip():
        return False
    with open(META_FILE, "r", encoding="utf-8") as f:
        meta = json.load(f)
    if str(slot) in meta.get("accounts", {}):
        meta["accounts"][str(slot)]["name"] = new_name.strip()
        meta["accounts"][str(slot)]["email"] = new_name.strip()
        with open(META_FILE, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)
        return True
    return False

def get_account_status() -> list[dict]:
    init_storage()
    with open(META_FILE, "r", encoding="utf-8") as f:
        meta = json.load(f)

    active_slot = meta.get("active_slot", 1)
    status = []

    for slot in range(1, 4):
        slot_file = os.path.join(PROFILES_DIR, f"acc_{slot}.json")
        is_saved = os.path.exists(slot_file)
        info = meta.get("accounts", {}).get(str(slot), {})
        name = info.get("name", DEFAULT_ACCOUNTS.get(str(slot), f"Слот #{slot} (свободен)"))

        status.append({
            "slot": slot,
            "name": name,
            "email": info.get("email", name),
            "is_saved": is_saved or bool(info.get("name")),
            "is_active": (slot == active_slot),
            "status": "active" if (slot == active_slot) else "ready"
        })

    return status

def get_active_slot() -> int:
    init_storage()
    if os.path.exists(META_FILE):
        try:
            with open(META_FILE, "r", encoding="utf-8") as f:
                meta = json.load(f)
            return int(meta.get("active_slot", 1))
        except Exception:
            return 1
    return 1

def rotate_to_next_account() -> int:
    init_storage()
    with open(META_FILE, "r", encoding="utf-8") as f:
        meta = json.load(f)

    current_slot = meta.get("active_slot", 1)
    current_name = meta.get("accounts", {}).get(str(current_slot), {}).get("name", f"Слот #{current_slot}")
    
    for offset in range(1, 3):
        next_slot = (current_slot - 1 + offset) % 3 + 1
        slot_file = os.path.join(PROFILES_DIR, f"acc_{next_slot}.json")
        if os.path.exists(slot_file) or str(next_slot) in meta.get("accounts", {}):
            next_name = meta.get("accounts", {}).get(str(next_slot), {}).get("name", f"Слот #{next_slot}")
            print(f"\n↻ Авто-ротация аккаунтов: переключение с #{current_slot} ({current_name}) на #{next_slot} ({next_name})")
            switch_account(next_slot)
            return next_slot

    print("\n⚠ Другие настроенные аккаунты Gemini не найдены для ротации")
    return current_slot

def authorize_slot_interactive(slot: int) -> bool:
    """Запускает авторизацию в отдельном консольном окне для привязки Google-аккаунта."""
    init_storage()
    switch_account(slot)
    print(f"\n🔑 Открываем окно авторизации Google для Слота #{slot}...")
    if sys.platform == "win32":
        cmd = f'start cmd.exe /c "title Авторизация Google Gemini Слот #{slot} && echo Открываем окно входа Google для Слота #{slot}... && agy models && echo. && echo Авторизация успешна! Нажмите любую клавишу для закрытия... && pause"'
        os.system(cmd)
    else:
        subprocess.run(["agy", "models"])
    return True

if __name__ == "__main__":
    print("\nМенеджер аккаунтов Gemini:")
    for acc in get_account_status():
        mark = " [АКТИВЕН]" if acc["is_active"] else ("[ГОТОВ]" if acc["is_saved"] else "[СВОБОДЕН]")
        print(f"Слот #{acc['slot']}: {acc['name']} -> {mark}")
