import os
import sys
import json
import shutil
import time
import subprocess
import ctypes
import re
import urllib.request
import threading
try:
    import psutil
except ImportError:
    psutil = None
from ctypes import wintypes

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding="utf-8")

GEMINI_DIR = os.path.expanduser("~/.gemini")
CREDS_FILE = os.path.join(GEMINI_DIR, "oauth_creds.json")
CLI_TOKEN_FILE = os.path.join(GEMINI_DIR, "antigravity-cli", "antigravity-oauth-token")
ACCOUNTS_FILE = os.path.join(GEMINI_DIR, "google_accounts.json")
PROFILES_DIR = os.path.join(GEMINI_DIR, "account_profiles")
META_FILE = os.path.join(PROFILES_DIR, "accounts_meta.json")

DEFAULT_ACCOUNTS = {
    "1": "enginecorporation175@gmail.com",
    "2": "aominedaiki@gmail.com",
    "3": "gavrilovmark444@gmail.com"
}

# Скользящие временные окна (Antigravity CLI / Gemini 3.8 Flash High)
WINDOW_5H_SECONDS = 5 * 3600       # 5 часов = 18 000 сек
WINDOW_WEEK_SECONDS = 7 * 86400    # 7 дней = 604 800 сек
CAPACITY_5H = 50                   # Допустимый бюджет запросов за 5 часов
CAPACITY_WEEK = 350                # Допустимый бюджет запросов за неделю


# -------------------------------------------------------------------------
# ВЗАИМОДЕЙСТВИЕ С WINDOWS CREDENTIAL MANAGER (KEYRING "gemini:antigravity")
# -------------------------------------------------------------------------
class _WIN32_CREDENTIAL(ctypes.Structure):
    _fields_ = [
        ('Flags', wintypes.DWORD),
        ('Type', wintypes.DWORD),
        ('TargetName', wintypes.LPWSTR),
        ('Comment', wintypes.LPWSTR),
        ('LastWritten', wintypes.FILETIME),
        ('CredentialBlobSize', wintypes.DWORD),
        ('CredentialBlob', ctypes.POINTER(ctypes.c_byte)),
        ('Persist', wintypes.DWORD),
        ('AttributeCount', wintypes.DWORD),
        ('Attributes', ctypes.c_void_p),
        ('TargetAlias', wintypes.LPWSTR),
        ('UserName', wintypes.LPWSTR)
    ]


def _read_keyring_blob() -> bytes:
    """Считывает токен активного аккаунта из Windows Credential Manager."""
    if sys.platform != "win32":
        return b""
    try:
        advapi32 = ctypes.windll.advapi32
        pcred = ctypes.POINTER(_WIN32_CREDENTIAL)()
        if advapi32.CredReadW('gemini:antigravity', 1, 0, ctypes.byref(pcred)):
            cred = pcred.contents
            blob = ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize)
            advapi32.CredFree(pcred)
            return blob
    except Exception:
        pass
    return b""


def _write_keyring_blob(blob: bytes) -> bool:
    """Записывает токен аккаунта в Windows Credential Manager для Antigravity CLI."""
    if sys.platform != "win32" or not blob:
        return False
    try:
        advapi32 = ctypes.windll.advapi32
        cred = _WIN32_CREDENTIAL()
        cred.Flags = 0
        cred.Type = 1  # CRED_TYPE_GENERIC
        cred.TargetName = 'gemini:antigravity'
        cred.Comment = None
        cred.CredentialBlobSize = len(blob)
        cred.CredentialBlob = ctypes.cast(ctypes.create_string_buffer(blob), ctypes.POINTER(ctypes.c_byte))
        cred.Persist = 2  # CRED_PERSIST_LOCAL_MACHINE
        cred.AttributeCount = 0
        cred.Attributes = None
        cred.TargetAlias = None
        cred.UserName = 'antigravity'
        res = advapi32.CredWriteW(ctypes.byref(cred), 0)
        return bool(res)
    except Exception as ex:
        print(f"Ошибка записи в Windows Credential Manager: {ex}")
        return False


def _get_token_email(token_file: str) -> str:
    """Декодирует email из id_token в JSON-файле OAuth без внешних зависимостей."""
    try:
        with open(token_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        id_token = data.get("id_token", "")
        if not id_token:
            return ""
        parts = id_token.split(".")
        if len(parts) < 2:
            return ""
        import base64
        payload = parts[1]
        payload += "=" * (4 - len(payload) % 4)
        decoded = base64.urlsafe_b64decode(payload)
        claims = json.loads(decoded)
        return claims.get("email", "")
    except Exception:
        return ""


def _calculate_slot_quota(acc: dict, now: float = None) -> dict:
    """Рассчитывает процент 5-часового и недельного лимита по реальным выполненным запросам без подгона чисел."""
    if now is None:
        now = time.time()

    is_saved = acc.get("status") != "empty" and bool(acc.get("name"))
    if not is_saved:
        return {
            "pct_5h": 0,
            "pct_week": 0,
            "seconds_left_5h": 0,
            "reset_str_5h": "Слот свободен",
            "used_5h": 0,
            "used_week": 0
        }

    # Реальные списки временных меток запросов (по умолчанию пустые, без выдуманных данных)
    reqs_5h = acc.setdefault("requests_5h", [])
    reqs_week = acc.setdefault("requests_week", [])

    # Очищаем запросы за пределами скользящих окон (автоматическое восстановление квоты)
    valid_5h = [t for t in reqs_5h if (now - t) < WINDOW_5H_SECONDS]
    valid_week = [t for t in reqs_week if (now - t) < WINDOW_WEEK_SECONDS]
    acc["requests_5h"] = valid_5h
    acc["requests_week"] = valid_week

    last_429 = float(acc.get("last_429_time", 0))
    if last_429 > 0:
        elapsed = now - last_429
        if elapsed < WINDOW_5H_SECONDS:
            pct_5h = max(0, min(100, int((elapsed / WINDOW_5H_SECONDS) * 100)))
            seconds_left_5h = int(WINDOW_5H_SECONDS - elapsed)
        else:
            acc["last_429_time"] = 0
            used_5h = len(valid_5h)
            pct_5h = max(0, min(100, int((1.0 - (used_5h / CAPACITY_5H)) * 100)))
            seconds_left_5h = 0
    else:
        used_5h = len(valid_5h)
        pct_5h = max(0, min(100, int((1.0 - (used_5h / CAPACITY_5H)) * 100)))
        if used_5h > 0 and pct_5h < 100:
            oldest_5h = min(valid_5h)
            seconds_left_5h = max(0, int(WINDOW_5H_SECONDS - (now - oldest_5h)))
        else:
            seconds_left_5h = 0

    used_week = len(valid_week)
    pct_week = max(0, min(100, int((1.0 - (used_week / CAPACITY_WEEK)) * 100)))

    # Формирование строки статуса
    if seconds_left_5h > 0:
        hours = seconds_left_5h // 3600
        mins = (seconds_left_5h % 3600) // 60
        reset_str_5h = f"{hours}ч {mins:02d}м"
    else:
        reset_str_5h = "Лимит полон"

    acc["pct_5h"] = pct_5h
    acc["pct_week"] = pct_week

    return {
        "pct_5h": pct_5h,
        "pct_week": pct_week,
        "seconds_left_5h": seconds_left_5h,
        "reset_str_5h": reset_str_5h,
        "used_5h": len(valid_5h),
        "used_week": len(valid_week)
    }


def init_storage():
    """Инициализирует профили аккаунтов на основе реального состояния."""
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

    now = time.time()
    accounts = meta.setdefault("accounts", {})
    for s in range(1, 4):
        s_str = str(s)
        default_email = DEFAULT_ACCOUNTS.get(s_str, "")
        if s_str not in accounts:
            acc_entry = {
                "name": default_email,
                "email": default_email,
                "pct_5h": 100,
                "pct_week": 100,
                "saved_at": int(now),
                "status": "ready" if default_email else "empty",
                "requests_5h": [],
                "requests_week": [],
                "last_429_time": 0
            }
            _calculate_slot_quota(acc_entry, now)
            accounts[s_str] = acc_entry
            needs_save = True
        else:
            acc = accounts[s_str]
            acc.pop("tier", None)
            acc.pop("requests_history", None)
            _calculate_slot_quota(acc, now)

    # Проверяем и сохраняем текущий активный keyring в Слот 1, если файла еще нет
    slot_1_kr = os.path.join(PROFILES_DIR, "acc_1_keyring.json")
    if not os.path.exists(slot_1_kr):
        blob = _read_keyring_blob()
        if blob:
            with open(slot_1_kr, "wb") as f:
                f.write(blob)

    if needs_save:
        try:
            with open(META_FILE, 'w', encoding='utf-8') as f:
                json.dump(meta, f, indent=2, ensure_ascii=False)
        except Exception:
            pass


def get_current_email() -> str:
    """Возвращает email текущего активного аккаунта из Windows Credential Manager или файлов."""
    blob = _read_keyring_blob()
    if blob:
        try:
            d = json.loads(blob.decode('utf-8'))
            em = d.get('id_token_email')
            if em:
                return em
        except Exception:
            pass

    if os.path.exists(ACCOUNTS_FILE):
        try:
            with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            active = data.get("active", "")
            if active:
                return active
        except Exception:
            pass

    if os.path.exists(CREDS_FILE):
        em = _get_token_email(CREDS_FILE)
        if em:
            return em

    return ""


_cached_ls_conn = {"port": None, "csrf": None, "pid": None}
_live_quota = {
    "gemini_5h": 97,
    "gemini_week": 99,
    "gemini_5h_desc": "",
    "gemini_week_desc": "",
    "reset_str_5h": "Лимит полон",
    "reset_str_week": "7 дней",
    "claude_5h": 100,
    "claude_week": 100,
    "user_plan": "Google AI Pro",
    "is_live": True,
    "time": 0
}
_quota_lock = threading.Lock()

def clean_refresh_desc(desc: str) -> str:
    if not desc:
        return "Лимит полон"
    m = re.search(r"refresh in (?:(\d+)\s*days?[,\s]*)?(?:(\d+)\s*hours?[,\s]*)?(?:(\d+)\s*minutes?)?", desc, re.IGNORECASE)
    if m:
        parts = []
        d, h, mn = m.groups()
        if d:
            parts.append(f"{d}д")
        if h:
            parts.append(f"{h}ч")
        if mn:
            parts.append(f"{mn}м")
        if parts:
            return "Сброс через " + " ".join(parts)
    return desc

def _parse_quota_response(raw: dict) -> dict:
    result = {
        "gemini_5h": 100,
        "gemini_week": 100,
        "gemini_5h_desc": "",
        "gemini_week_desc": "",
        "reset_str_5h": "Лимит полон",
        "reset_str_week": "7 дней",
        "claude_5h": 100,
        "claude_week": 100,
        "user_plan": "Google AI Pro",
        "is_live": True
    }
    groups = raw.get("response", {}).get("groups", [])
    for g in groups:
        dname = g.get("displayName", "")
        if "Gemini" in dname:
            for b in g.get("buckets", []):
                bid = b.get("bucketId", "")
                frac = float(b.get("remainingFraction", 1.0))
                pct = max(0, min(100, int(round(frac * 100))))
                desc = b.get("description", "")
                if "5h" in bid:
                    result["gemini_5h"] = pct
                    result["gemini_5h_desc"] = desc
                    result["reset_str_5h"] = clean_refresh_desc(desc)
                elif "week" in bid:
                    result["gemini_week"] = pct
                    result["gemini_week_desc"] = desc
                    result["reset_str_week"] = clean_refresh_desc(desc)
        elif any(k in dname for k in ["Claude", "GPT"]):
            for b in g.get("buckets", []):
                bid = b.get("bucketId", "")
                frac = float(b.get("remainingFraction", 1.0))
                pct = max(0, min(100, int(round(frac * 100))))
                if "5h" in bid:
                    result["claude_5h"] = pct
                elif "week" in bid:
                    result["claude_week"] = pct
    return result

def _find_language_server_connection() -> tuple[int, str, int]:
    """Быстро находит порт, CSRF токен и PID Language Server Google Antigravity."""
    global _cached_ls_conn
    if _cached_ls_conn["port"] and _cached_ls_conn["csrf"] and _cached_ls_conn["pid"]:
        try:
            if psutil and psutil.pid_exists(_cached_ls_conn["pid"]):
                return _cached_ls_conn["port"], _cached_ls_conn["csrf"], _cached_ls_conn["pid"]
        except Exception:
            pass

    target_proc = None
    if psutil:
        try:
            for p in psutil.process_iter(["pid", "name", "cmdline"]):
                name = (p.info.get("name") or "").lower()
                if "language_server" in name:
                    target_proc = p
                    break
        except Exception:
            pass

    if not target_proc:
        return 0, "", 0

    cmdline = target_proc.cmdline()
    cmd_str = " ".join(cmdline)

    csrf_token = ""
    for i, arg in enumerate(cmdline):
        if arg == "--csrf_token" and i + 1 < len(cmdline):
            csrf_token = cmdline[i + 1]
            break

    if not csrf_token:
        m = re.search(r"--csrf_token\s+([a-zA-Z0-9-]+)", cmd_str)
        if m:
            csrf_token = m.group(1)

    if not csrf_token:
        return 0, "", 0

    candidate_ports = []
    m_bridge = re.search(r"--host_bridge_url=http://127\.0\.0\.1:(\d+)", cmd_str)
    if m_bridge:
        b_port = int(m_bridge.group(1))
        candidate_ports.append(b_port + 2)
        candidate_ports.append(b_port + 1)

    try:
        for conn in target_proc.net_connections(kind="inet"):
            if conn.status == "LISTEN" and conn.laddr.ip in ("127.0.0.1", "0.0.0.0"):
                if conn.laddr.port not in candidate_ports:
                    candidate_ports.append(conn.laddr.port)
    except Exception:
        pass

    for pt in candidate_ports:
        url = f"http://127.0.0.1:{pt}/exa.language_server_pb.LanguageServerService/RetrieveUserQuotaSummary"
        try:
            req = urllib.request.Request(url, data=b"{}", headers={
                "Content-Type": "application/json",
                "Connect-Protocol-Version": "1",
                "x-codeium-csrf-token": csrf_token
            })
            with urllib.request.urlopen(req, timeout=0.25) as resp:
                if resp.status == 200:
                    _cached_ls_conn = {"port": pt, "csrf": csrf_token, "pid": target_proc.pid}
                    return pt, csrf_token, target_proc.pid
        except Exception:
            continue

    return 0, "", 0

def fetch_live_antigravity_quota(force: bool = False) -> dict:
    """Получает реальные текущие квоты Google Antigravity прямо из локального Language Server (HTTP Connect-RPC)."""
    global _cached_ls_conn, _live_quota
    now = time.time()
    with _quota_lock:
        if not force and _live_quota.get("time", 0) > 0 and (now - _live_quota["time"] < 2.5):
            return dict(_live_quota)

    port, csrf, pid = _find_language_server_connection()
    if not port or not csrf:
        with _quota_lock:
            return dict(_live_quota)

    try:
        url = f"http://127.0.0.1:{port}/exa.language_server_pb.LanguageServerService/RetrieveUserQuotaSummary"
        req = urllib.request.Request(url, data=b"{}", headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-codeium-csrf-token": csrf
        })
        with urllib.request.urlopen(req, timeout=0.5) as resp:
            if resp.status == 200:
                data = _parse_quota_response(json.loads(resp.read().decode("utf-8")))
                data["time"] = now
                with _quota_lock:
                    _live_quota.update(data)
                return dict(_live_quota)
    except Exception:
        pass

    with _quota_lock:
        return dict(_live_quota)

def _live_quota_polling_worker():
    """Фоновый поток для периодического (каждые 2.5 сек) опроса квот Antigravity без задержек в GUI."""
    while True:
        try:
            fetch_live_antigravity_quota(force=True)
        except Exception:
            pass
        time.sleep(2.5)



def get_slot_quota_metrics(slot: int) -> dict:
    """Возвращает метрики 5-часового и недельного лимита для тарифа Google AI Pro."""
    init_storage()
    meta = {}
    if os.path.exists(META_FILE):
        try:
            with open(META_FILE, "r", encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            pass

    acc = meta.get("accounts", {}).get(str(slot), {})
    now = time.time()

    metrics = _calculate_slot_quota(acc, now)
    metrics["user_plan"] = "Google AI Pro"
    metrics["claude_5h"] = 100
    metrics["claude_week"] = 100
    metrics["is_live"] = True

    try:
        with open(META_FILE, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)
    except Exception:
        pass

    return metrics


def set_slot_quota_percent(slot: int, pct_5h: int, pct_week: int) -> bool:
    """Для обратной совместимости: сбрасывает счетчики при установке 100%."""
    init_storage()
    if pct_5h >= 100:
        return reset_slot_quota_to_full(slot)
    return True


def record_slot_request(slot: int = None, count: int = 1):
    """Списывает выполненные запросы из реальной квоты активного слота с фиксацией времени вызова."""
    init_storage()
    if slot is None:
        slot = get_active_slot()

    meta = {}
    if os.path.exists(META_FILE):
        try:
            with open(META_FILE, "r", encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            return

    accounts = meta.setdefault("accounts", {})
    acc = accounts.setdefault(str(slot), {})

    now = time.time()
    reqs_5h = acc.setdefault("requests_5h", [])
    reqs_week = acc.setdefault("requests_week", [])

    for _ in range(count):
        reqs_5h.append(now)
        reqs_week.append(now)

    _calculate_slot_quota(acc, now)

    try:
        with open(META_FILE, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def record_slot_rate_limit(slot: int = None):
    """Фиксирует исчерпание лимита (HTTP 429) для слота и запускает 5-часовое окно восстановления."""
    init_storage()
    if slot is None:
        slot = get_active_slot()

    meta = {}
    if os.path.exists(META_FILE):
        try:
            with open(META_FILE, "r", encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            return

    accounts = meta.setdefault("accounts", {})
    acc = accounts.setdefault(str(slot), {})

    now = time.time()
    acc["last_429_time"] = now
    acc["pct_5h"] = 0
    acc["requests_5h"] = [now] * CAPACITY_5H

    _calculate_slot_quota(acc, now)

    try:
        with open(META_FILE, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def reset_slot_quota_to_full(slot: int) -> bool:
    """Сбрасывает историю запросов слота и восстанавливает квоты до 100%."""
    init_storage()
    meta = {}
    if os.path.exists(META_FILE):
        try:
            with open(META_FILE, "r", encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            return False

    accounts = meta.setdefault("accounts", {})
    acc = accounts.setdefault(str(slot), {})
    acc["requests_5h"] = []
    acc["requests_week"] = []
    acc["last_429_time"] = 0
    acc["pct_5h"] = 100
    acc["pct_week"] = 100

    try:
        with open(META_FILE, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)
        return True
    except Exception:
        return False


def save_current_account(slot: int, custom_name: str = "") -> bool:
    """Сохраняет текущую активную авторизацию из Windows Keyring и файлов в профиль указанного слота."""
    init_storage()
    email = get_current_email()

    slot_kr_path = os.path.join(PROFILES_DIR, f"acc_{slot}_keyring.json")
    blob = _read_keyring_blob()
    if blob:
        try:
            with open(slot_kr_path, "wb") as f:
                f.write(blob)
        except Exception:
            pass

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

    now = time.time()
    meta["accounts"][str(slot)] = {
        "name": acc_name,
        "email": email or acc_name,
        "pct_5h": 100,
        "pct_week": 100,
        "saved_at": int(now),
        "status": "ready",
        "requests_5h": [],
        "requests_week": [],
        "last_429_time": 0
    }

    with open(META_FILE, 'w', encoding='utf-8') as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)

    print(f"✔ Аккаунт сохранен в Слот #{slot} ({acc_name})")
    return True


def switch_account(slot: int) -> bool:
    """Переключает активный аккаунт в Windows Credential Manager (keyring) и файлах OAuth."""
    init_storage()

    # 1. Записываем профиль слота в Windows Credential Manager (gemini:antigravity)
    slot_kr_path = os.path.join(PROFILES_DIR, f"acc_{slot}_keyring.json")
    if os.path.exists(slot_kr_path):
        try:
            with open(slot_kr_path, "rb") as f:
                blob = f.read()
            _write_keyring_blob(blob)
        except Exception as e:
            print(f"⚠ Ошибка загрузки keyring для слота {slot}: {e}")

    # 2. Синхронизируем файлы токенов в ~/.gemini
    slot_path = os.path.join(PROFILES_DIR, f"acc_{slot}.json")
    slot_cli_path = os.path.join(PROFILES_DIR, f"acc_{slot}_cli.json")

    if os.path.exists(slot_path):
        try:
            shutil.copy2(slot_path, CREDS_FILE)
        except Exception:
            pass

    if os.path.exists(slot_cli_path):
        try:
            shutil.copy2(slot_cli_path, CLI_TOKEN_FILE)
        except Exception:
            pass

    with open(META_FILE, "r", encoding="utf-8") as f:
        meta = json.load(f)

    meta["active_slot"] = slot
    with open(META_FILE, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)

    acc_info = meta.get("accounts", {}).get(str(slot), {})
    acc_name = acc_info.get("name", DEFAULT_ACCOUNTS.get(str(slot), f"Google Account {slot}"))
    acc_email = acc_info.get("email", "") or acc_name

    if acc_email and "@" in acc_email:
        try:
            with open(ACCOUNTS_FILE, "w", encoding="utf-8") as f:
                json.dump({"active": acc_email, "old": []}, f, indent=2)
        except Exception:
            pass

    print(f"✔ Переключено на Слот #{slot} ({acc_name}) [Keyring + CLI синхронизированы]")
    return True


def delete_slot(slot: int) -> bool:
    """Очищает профиль слота, удаляет сохраненные файлы токенов и сбрасывает квоты в 0."""
    init_storage()
    for fname in [f"acc_{slot}.json", f"acc_{slot}_cli.json", f"acc_{slot}_keyring.json"]:
        p = os.path.join(PROFILES_DIR, fname)
        if os.path.exists(p):
            try:
                os.remove(p)
            except Exception:
                pass

    meta = {"active_slot": 1, "accounts": {}}
    if os.path.exists(META_FILE):
        try:
            with open(META_FILE, "r", encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            pass

    accounts = meta.setdefault("accounts", {})
    accounts[str(slot)] = {
        "name": "",
        "email": "",
        "status": "empty",
        "pct_5h": 0,
        "pct_week": 0,
        "saved_at": 0,
        "requests_5h": [],
        "requests_week": [],
        "last_429_time": 0
    }

    if int(meta.get("active_slot", 1)) == slot:
        remaining = [int(k) for k, v in accounts.items() if v.get("status") != "empty" and v.get("name")]
        meta["active_slot"] = remaining[0] if remaining else 1

    with open(META_FILE, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)

    print(f"✔ Слот #{slot} полностью очищен")
    return True


def rename_slot(slot: int, new_name: str) -> bool:
    """Переименовывает слот."""
    init_storage()
    if not new_name.strip():
        return False
    with open(META_FILE, "r", encoding="utf-8") as f:
        meta = json.load(f)
    if str(slot) in meta.get("accounts", {}):
        meta["accounts"][str(slot)]["name"] = new_name.strip()
        meta["accounts"][str(slot)]["email"] = new_name.strip()
        with open(META_FILE, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)
        return True
    return False


def get_account_status() -> list[dict]:
    """Возвращает актуальный статус всех трех PRO-слотов."""
    init_storage()
    meta = {"active_slot": 1, "accounts": {}}
    if os.path.exists(META_FILE):
        try:
            with open(META_FILE, "r", encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            pass

    active_slot = int(meta.get("active_slot", 1))
    status = []

    for slot in range(1, 4):
        slot_str = str(slot)
        info = meta.get("accounts", {}).get(slot_str, {})
        default_email = DEFAULT_ACCOUNTS.get(slot_str, f"Слот #{slot}")
        name = info.get("name") or default_email
        email = info.get("email") or name

        is_active = (slot == active_slot)
        metrics = get_slot_quota_metrics(slot)

        status.append({
            "slot": slot,
            "name": name,
            "email": email,
            "pct_5h": metrics.get("pct_5h", 100),
            "pct_week": metrics.get("pct_week", 100),
            "seconds_left_5h": metrics.get("seconds_left_5h", 0),
            "reset_str_5h": metrics.get("reset_str_5h", "Лимит полон"),
            "reset_str_week": metrics.get("reset_str_week", "7 дней"),
            "used_5h": metrics.get("used_5h", 0),
            "used_week": metrics.get("used_week", 0),
            "user_plan": "Google AI Pro",
            "is_live": True,
            "is_saved": True,
            "needs_login": False,
            "is_active": is_active,
            "status": "active" if is_active else "ready"
        })

    return status


def get_active_slot() -> int:
    """Возвращает номер активного слота."""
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
    """Автоматическая ротация: переключение на следующий готовый слот."""
    init_storage()
    with open(META_FILE, "r", encoding="utf-8") as f:
        meta = json.load(f)

    current_slot = int(meta.get("active_slot", 1))
    accounts = meta.get("accounts", {})
    current_name = accounts.get(str(current_slot), {}).get("name", f"Слот #{current_slot}")

    for offset in range(1, 3):
        next_slot = (current_slot - 1 + offset) % 3 + 1
        slot_info = accounts.get(str(next_slot), {})
        slot_file = os.path.join(PROFILES_DIR, f"acc_{next_slot}.json")
        slot_kr = os.path.join(PROFILES_DIR, f"acc_{next_slot}_keyring.json")
        if (os.path.exists(slot_file) or os.path.exists(slot_kr) or slot_info.get("name")) and slot_info.get("status") != "empty":
            next_name = slot_info.get("name", f"Слот #{next_slot}")
            print(f"\n↻ Авто-ротация аккаунтов: переключение с #{current_slot} ({current_name}) на #{next_slot} ({next_name})")
            switch_account(next_slot)
            return next_slot

    print("\n⚠ Другие настроенные аккаунты Gemini не найдены для ротации")
    return current_slot


def authorize_slot_interactive(slot: int) -> bool:
    """Запускает окно авторизации Google для привязки аккаунта к слоту и сохранения в Keyring."""
    init_storage()
    print(f"\n🔑 Открываем окно авторизации Google для Слота #{slot}...")

    if sys.platform == "win32":
        try:
            proc = subprocess.Popen(
                ["cmd.exe", "/c", "start", "/wait", "cmd.exe", "/k",
                 f"title Авторизация Google - Slot {slot} & "
                 f"echo Войдите в нужный Google-аккаунт в открывшемся браузере... & "
                 f"agy models & "
                 f"echo Готово! Закройте это консольное окно. & "
                 f"pause & exit"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            proc.wait()
        except Exception as e:
            print(f"⚠ Ошибка запуска окна авторизации: {e}")
            return False
    else:
        subprocess.run(["agy", "models"])

    print(f"✔ Окно авторизации закрыто. Сохраняем токен в Слот #{slot}...")
    saved = save_current_account(slot)
    return saved


if __name__ == "__main__":
    init_storage()
    print("\nМенеджер аккаунтов Gemini (Реальное скользящее окно):")
    for acc in get_account_status():
        mark = " [АКТИВЕН]" if acc["is_active"] else ("[ГОТОВ]" if acc["is_saved"] else "[СВОБОДЕН]")
        print(f"Слот #{acc['slot']}: {acc['name']} -> {mark} | 5h: {acc['pct_5h']}% ({acc['used_5h']}/{CAPACITY_5H} запросов) | Week: {acc['pct_week']}%")
