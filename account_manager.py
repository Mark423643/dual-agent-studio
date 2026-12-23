import os
import sys
import json
import shutil
import time
import subprocess
import tempfile
import ctypes
import re
import urllib.request
import threading
from datetime import datetime, timezone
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

# Персональные адреса не зашиты в приложение: слоты заполняет пользователь.
DEFAULT_ACCOUNTS = {"1": "", "2": "", "3": "", "4": ""}

# Скользящие временные окна (Antigravity CLI / Gemini 3.8 Flash High)
WINDOW_5H_SECONDS = 5 * 3600       # 5 часов = 18 000 сек
WINDOW_WEEK_SECONDS = 7 * 86400    # 7 дней = 604 800 сек
CAPACITY_5H = 50                   # Допустимый бюджет запросов за 5 часов
CAPACITY_WEEK = 350                # Допустимый бюджет запросов за неделю
_meta_lock = threading.RLock()


def _write_meta_atomic(meta: dict) -> bool:
    """Атомарно записывает accounts_meta.json через временный файл в PROFILES_DIR."""
    parent = os.path.dirname(META_FILE) or "."
    os.makedirs(parent, exist_ok=True)
    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=parent,
            prefix="accounts_meta_",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = tmp_file.name
            json.dump(meta, tmp_file, indent=2, ensure_ascii=False)
        os.replace(tmp_path, META_FILE)
        return True
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass
        return False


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
        advapi32.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(_WIN32_CREDENTIAL))]
        advapi32.CredReadW.restype = wintypes.BOOL
        advapi32.CredFree.argtypes = [ctypes.c_void_p]
        advapi32.CredFree.restype = None
        pcred = ctypes.POINTER(_WIN32_CREDENTIAL)()
        if advapi32.CredReadW('gemini:antigravity', 1, 0, ctypes.byref(pcred)):
            try:
                cred = pcred.contents
                return ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize)
            finally:
                advapi32.CredFree(pcred)
    except Exception:
        pass
    return b""


def _write_keyring_blob(blob: bytes) -> bool:
    """Записывает токен аккаунта в Windows Credential Manager для Antigravity CLI."""
    if sys.platform != "win32" or not blob:
        return False
    try:
        advapi32 = ctypes.windll.advapi32
        advapi32.CredWriteW.argtypes = [ctypes.POINTER(_WIN32_CREDENTIAL), wintypes.DWORD]
        advapi32.CredWriteW.restype = wintypes.BOOL
        blob_buf = ctypes.create_string_buffer(blob, len(blob))
        cred = _WIN32_CREDENTIAL()
        cred.Flags = 0
        cred.Type = 1  # CRED_TYPE_GENERIC
        cred.TargetName = 'gemini:antigravity'
        cred.Comment = None
        cred.CredentialBlobSize = len(blob)
        cred.CredentialBlob = ctypes.cast(blob_buf, ctypes.POINTER(ctypes.c_byte))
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


def _delete_keyring_blob() -> bool:
    """Удаляет активный токен 'gemini:antigravity' из Windows Credential Manager."""
    if sys.platform != "win32":
        return False
    try:
        advapi32 = ctypes.windll.advapi32
        advapi32.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        advapi32.CredDeleteW.restype = wintypes.BOOL
        return bool(advapi32.CredDeleteW("gemini:antigravity", 1, 0))
    except Exception:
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
    with _meta_lock:
        needs_save = False

        meta = {"active_slot": 4, "accounts": {}}
        if os.path.exists(META_FILE):
            try:
                with open(META_FILE, 'r', encoding='utf-8') as f:
                    meta = json.load(f)
            except Exception:
                meta = {"active_slot": 4, "accounts": {}}
                needs_save = True
        else:
            needs_save = True

        now = time.time()
        accounts = meta.setdefault("accounts", {})
        for s in range(1, 5):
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
            _write_meta_atomic(meta)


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


_cached_ls_conn = {"port": None, "csrf": None, "pid": None, "miss_time": 0.0}
_live_quota = {
    "email": "",
    "gemini_5h": 100,
    "gemini_week": 100,
    "gemini_5h_desc": "",
    "gemini_week_desc": "",
    "reset_str_5h": "Лимит полон",
    "reset_str_week": "7 дней",
    "argon_week": 100,
    "argon_week_desc": "",
    "reset_str_argon": "7 дней",
    "claude_5h": 100,
    "claude_week": 100,
    "claude_5h_desc": "",
    "claude_week_desc": "",
    "reset_str_claude_5h": "Лимит полон",
    "reset_str_claude_week": "7 дней",
    "user_plan": "Google AI Pro",
    "is_live": False,
    "time": 0.0
}
_quota_lock = threading.Lock()
_polling_started = False


def clean_refresh_desc(desc: str) -> str:
    if not desc:
        return ""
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


def _format_reset_info(desc: str, reset_iso: str, pct: int, fallback: str) -> str:
    cleaned = clean_refresh_desc(desc)
    if cleaned:
        return cleaned
    if pct >= 100:
        return fallback
    if reset_iso:
        try:
            reset_dt = datetime.fromisoformat(reset_iso.replace("Z", "+00:00"))
            delta_sec = int((reset_dt - datetime.now(timezone.utc)).total_seconds())
            if delta_sec > 0:
                days = delta_sec // 86400
                hours = (delta_sec % 86400) // 3600
                mins = (delta_sec % 3600) // 60
                parts = []
                if days:
                    parts.append(f"{days}д")
                if hours:
                    parts.append(f"{hours}ч")
                if mins and not days:
                    parts.append(f"{mins}м")
                if parts:
                    return "Сброс через " + " ".join(parts)
        except Exception:
            pass
    return fallback


def _parse_quota_response(raw: dict) -> dict:
    result = {
        "gemini_5h": 100,
        "gemini_week": 100,
        "gemini_5h_desc": "",
        "gemini_week_desc": "",
        "reset_str_5h": "Лимит полон",
        "reset_str_week": "7 дней",
        "argon_week": 100,
        "argon_week_desc": "",
        "reset_str_argon": "7 дней",
        "claude_5h": 100,
        "claude_week": 100,
        "claude_5h_desc": "",
        "claude_week_desc": "",
        "reset_str_claude_5h": "Лимит полон",
        "reset_str_claude_week": "7 дней",
        "user_plan": "Google AI Pro",
        "is_live": True
    }
    groups = raw.get("response", {}).get("groups", [])
    for g in groups:
        dname = str(g.get("displayName", ""))
        low = dname.lower()
        if any(tag in low for tag in ("argon", "carbon", "orchestrator")):
            for b in g.get("buckets", []):
                bid = str(b.get("bucketId", "")).lower()
                window = str(b.get("window", "")).lower()
                frac = float(b.get("remainingFraction", 1.0))
                pct = max(0, min(100, int(round(frac * 100))))
                desc = str(b.get("description", ""))
                reset_iso = str(b.get("resetTime", ""))
                if "week" in bid or window == "weekly" or not result["argon_week_desc"]:
                    result["argon_week"] = pct
                    result["argon_week_desc"] = desc
                    result["reset_str_argon"] = _format_reset_info(desc, reset_iso, pct, "7 дней")
        elif any(tag in low for tag in ("gemini", "hydrogen", "helium", "neon")):
            for b in g.get("buckets", []):
                bid = str(b.get("bucketId", "")).lower()
                window = str(b.get("window", "")).lower()
                frac = float(b.get("remainingFraction", 1.0))
                pct = max(0, min(100, int(round(frac * 100))))
                desc = str(b.get("description", ""))
                reset_iso = str(b.get("resetTime", ""))
                if "5h" in bid or window == "5h":
                    result["gemini_5h"] = pct
                    result["gemini_5h_desc"] = desc
                    result["reset_str_5h"] = _format_reset_info(desc, reset_iso, pct, "Лимит полон")
                elif "week" in bid or window == "weekly":
                    result["gemini_week"] = pct
                    result["gemini_week_desc"] = desc
                    result["reset_str_week"] = _format_reset_info(desc, reset_iso, pct, "7 дней")
        elif "claude" in low or "gpt" in low:
            for b in g.get("buckets", []):
                bid = str(b.get("bucketId", "")).lower()
                window = str(b.get("window", "")).lower()
                frac = float(b.get("remainingFraction", 1.0))
                pct = max(0, min(100, int(round(frac * 100))))
                desc = str(b.get("description", ""))
                reset_iso = str(b.get("resetTime", ""))
                if "5h" in bid or window == "5h":
                    result["claude_5h"] = pct
                    result["claude_5h_desc"] = desc
                    result["reset_str_claude_5h"] = _format_reset_info(desc, reset_iso, pct, "Лимит полон")
                elif "week" in bid or window == "weekly":
                    result["claude_week"] = pct
                    result["claude_week_desc"] = desc
                    result["reset_str_claude_week"] = _format_reset_info(desc, reset_iso, pct, "7 дней")
    return result


def _find_language_server_connection() -> tuple[int, str, int]:
    """Быстро находит порт, CSRF токен и PID Language Server Google Antigravity."""
    global _cached_ls_conn
    now = time.monotonic()
    if _cached_ls_conn["port"] and _cached_ls_conn["csrf"] and _cached_ls_conn["pid"]:
        try:
            if psutil and psutil.pid_exists(_cached_ls_conn["pid"]):
                return _cached_ls_conn["port"], _cached_ls_conn["csrf"], _cached_ls_conn["pid"]
        except Exception:
            pass
    elif now - float(_cached_ls_conn.get("miss_time", 0.0)) < 15.0:
        return 0, "", 0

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
        _cached_ls_conn["miss_time"] = time.monotonic()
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
                    _cached_ls_conn = {"port": pt, "csrf": csrf_token, "pid": target_proc.pid, "miss_time": 0.0}
                    return pt, csrf_token, target_proc.pid
        except Exception:
            continue

    _cached_ls_conn["miss_time"] = time.monotonic()
    return 0, "", 0


def _fetch_ls_user_status(port: int, csrf: str) -> tuple[str, str]:
    """Определяет email и тариф аккаунта, авторизованного в текущем Language Server."""
    try:
        url = f"http://127.0.0.1:{port}/exa.language_server_pb.LanguageServerService/GetUserStatus"
        req = urllib.request.Request(url, data=b"{}", headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-codeium-csrf-token": csrf,
        })
        with urllib.request.urlopen(req, timeout=0.5) as resp:
            if resp.status == 200:
                payload = json.loads(resp.read().decode("utf-8"))
                user_st = payload.get("userStatus", {})
                email = str(user_st.get("email", "")).strip()
                plan_raw = str(
                    user_st.get("planStatus", {}).get("planInfo", {}).get("planName", "")
                ).strip()
                if plan_raw.lower() == "pro":
                    plan_name = "Google AI Pro"
                elif plan_raw.lower() == "ultra":
                    plan_name = "Google AI Ultra"
                elif plan_raw:
                    plan_name = f"Google AI {plan_raw}"
                else:
                    plan_name = "Google AI Free"
                return email, plan_name
    except Exception:
        pass
    return "", ""


def fetch_live_antigravity_quota(force: bool = False) -> dict:
    """Получает реальные текущие квоты Google Antigravity прямо из локального Language Server (HTTP Connect-RPC)."""
    global _cached_ls_conn, _live_quota
    now = time.time()
    with _quota_lock:
        if not force and _live_quota.get("time", 0) > 0 and (now - _live_quota["time"] < 4.0):
            return dict(_live_quota)

    port, csrf, _pid = _find_language_server_connection()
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
        with urllib.request.urlopen(req, timeout=0.6) as resp:
            if resp.status == 200:
                data = _parse_quota_response(json.loads(resp.read().decode("utf-8")))
                ls_email, ls_plan = _fetch_ls_user_status(port, csrf)
                if ls_email:
                    data["email"] = ls_email
                if ls_plan:
                    data["user_plan"] = ls_plan
                data["time"] = now
                with _quota_lock:
                    _live_quota.update(data)
                return dict(_live_quota)
    except Exception:
        _cached_ls_conn = {"port": None, "csrf": None, "pid": None, "miss_time": 0.0}

    with _quota_lock:
        return dict(_live_quota)


def _live_quota_polling_worker():
    """Фоновый поток для периодического (каждые 4 сек) опроса квот Antigravity без задержек в GUI."""
    while True:
        try:
            fetch_live_antigravity_quota(force=True)
        except Exception:
            pass
        time.sleep(4.0)


def start_live_quota_polling() -> None:
    """Запускает фоновый опрос Live Connect-RPC один раз за жизненный цикл приложения."""
    global _polling_started
    with _quota_lock:
        if _polling_started:
            return
        _polling_started = True
    threading.Thread(
        target=_live_quota_polling_worker,
        daemon=True,
        name="antigravity-quota-poll",
    ).start()


def get_slot_quota_metrics(slot: int) -> dict:
    """Возвращает метрики лимитов слота, сопоставляя Live RPC строго с тем аккаунтом, который активен в IDE."""
    init_storage()
    with _meta_lock:
        meta = {}
        if os.path.exists(META_FILE):
            try:
                with open(META_FILE, "r", encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                pass

        acc = meta.get("accounts", {}).get(str(slot), {})
        now = time.time()
        before_snapshot = (
            len(acc.get("requests_5h", [])),
            len(acc.get("requests_week", [])),
            acc.get("last_429_time", 0),
            acc.get("pct_5h", 0),
            acc.get("pct_week", 0),
            acc.get("argon_week", None),
            acc.get("claude_5h", None),
            acc.get("claude_week", None),
        )
        metrics = _calculate_slot_quota(acc, now)
        slot_email = str(acc.get("email") or acc.get("name") or "").strip().lower()
        is_saved = acc.get("status") != "empty" and bool(acc.get("name"))

        metrics["argon_week"] = int(acc.get("argon_week", 100)) if is_saved else 0
        metrics["reset_str_argon"] = str(acc.get("reset_str_argon", "7 дней")) if is_saved else "Слот свободен"
        metrics["claude_5h"] = int(acc.get("claude_5h", 100)) if is_saved else 0
        metrics["claude_week"] = int(acc.get("claude_week", 100)) if is_saved else 0
        metrics["reset_str_claude_5h"] = str(acc.get("reset_str_claude_5h", "Лимит полон")) if is_saved else "Слот свободен"
        metrics["reset_str_claude_week"] = str(acc.get("reset_str_claude_week", "7 дней")) if is_saved else "Слот свободен"
        metrics["user_plan"] = str(acc.get("user_plan") or ("Google AI Pro" if slot == 4 else "Google Account"))
        metrics["is_live"] = False

        live = fetch_live_antigravity_quota(force=False)
        live_email = str(live.get("email", "")).strip().lower()
        if is_saved and live.get("is_live") and live_email and slot_email and live_email == slot_email:
            metrics["pct_5h"] = live.get("gemini_5h", metrics.get("pct_5h", 100))
            metrics["pct_week"] = live.get("gemini_week", metrics.get("pct_week", 100))
            metrics["reset_str_5h"] = live.get("reset_str_5h", metrics.get("reset_str_5h", "Лимит полон"))
            metrics["reset_str_week"] = live.get("reset_str_week", metrics.get("reset_str_week", "7 дней"))
            metrics["argon_week"] = live.get("argon_week", metrics["argon_week"])
            metrics["reset_str_argon"] = live.get("reset_str_argon", metrics["reset_str_argon"])
            metrics["claude_5h"] = live.get("claude_5h", metrics["claude_5h"])
            metrics["claude_week"] = live.get("claude_week", metrics["claude_week"])
            metrics["reset_str_claude_5h"] = live.get("reset_str_claude_5h", metrics["reset_str_claude_5h"])
            metrics["reset_str_claude_week"] = live.get("reset_str_claude_week", metrics["reset_str_claude_week"])
            metrics["user_plan"] = live.get("user_plan", metrics["user_plan"])
            metrics["is_live"] = True

            acc["pct_5h"] = metrics["pct_5h"]
            acc["pct_week"] = metrics["pct_week"]
            acc["argon_week"] = metrics["argon_week"]
            acc["claude_5h"] = metrics["claude_5h"]
            acc["claude_week"] = metrics["claude_week"]
            acc["user_plan"] = metrics["user_plan"]
            acc["reset_str_5h"] = metrics["reset_str_5h"]
            acc["reset_str_week"] = metrics["reset_str_week"]
            acc["reset_str_argon"] = metrics["reset_str_argon"]
            acc["reset_str_claude_5h"] = metrics["reset_str_claude_5h"]
            acc["reset_str_claude_week"] = metrics["reset_str_claude_week"]

        after_snapshot = (
            len(acc.get("requests_5h", [])),
            len(acc.get("requests_week", [])),
            acc.get("last_429_time", 0),
            acc.get("pct_5h", 0),
            acc.get("pct_week", 0),
            acc.get("argon_week", None),
            acc.get("claude_5h", None),
            acc.get("claude_week", None),
        )

        if acc and after_snapshot != before_snapshot:
            _write_meta_atomic(meta)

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
    with _meta_lock:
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
        _write_meta_atomic(meta)


def record_slot_rate_limit(slot: int = None):
    """Фиксирует исчерпание лимита (HTTP 429) для слота и запускает 5-часовое окно восстановления."""
    init_storage()
    if slot is None:
        slot = get_active_slot()

    with _meta_lock:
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
        _write_meta_atomic(meta)


def record_slot_auth_error(slot: int | None = None) -> None:
    """Фиксирует необходимость повторного входа OAuth для указанного слота."""
    init_storage()
    if slot is None:
        slot = get_active_slot()

    with _meta_lock:
        meta = {}
        if os.path.exists(META_FILE):
            try:
                with open(META_FILE, "r", encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                return
        accounts = meta.setdefault("accounts", {})
        acc = accounts.setdefault(str(slot), {})
        acc["needs_login"] = True
        _write_meta_atomic(meta)


def reset_slot_quota_to_full(slot: int) -> bool:
    """Сбрасывает историю запросов слота и восстанавливает квоты до 100%."""
    init_storage()
    with _meta_lock:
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
        acc["needs_login"] = False

        return _write_meta_atomic(meta)


def _sync_or_remove_file(src_path: str, dst_path: str) -> None:
    """Копирует файл токена, либо удаляет устаревший целевой файл при отсутствии источника."""
    if os.path.exists(src_path):
        parent = os.path.dirname(dst_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        try:
            shutil.copy2(src_path, dst_path)
        except Exception:
            pass
    elif os.path.exists(dst_path):
        try:
            os.remove(dst_path)
        except Exception:
            pass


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
    elif os.path.exists(slot_kr_path):
        try:
            os.remove(slot_kr_path)
        except Exception:
            pass

    slot_path = os.path.join(PROFILES_DIR, f"acc_{slot}.json")
    creds_email = _get_token_email(CREDS_FILE) if os.path.exists(CREDS_FILE) else ""
    if not creds_email or not email or creds_email.strip().lower() == email.strip().lower():
        _sync_or_remove_file(CREDS_FILE, slot_path)
    elif os.path.exists(slot_path):
        try:
            os.remove(slot_path)
        except Exception:
            pass

    slot_cli_path = os.path.join(PROFILES_DIR, f"acc_{slot}_cli.json")
    cli_email = _get_token_email(CLI_TOKEN_FILE) if os.path.exists(CLI_TOKEN_FILE) else ""
    if not cli_email or not email or cli_email.strip().lower() == email.strip().lower():
        _sync_or_remove_file(CLI_TOKEN_FILE, slot_cli_path)
    elif os.path.exists(slot_cli_path):
        try:
            os.remove(slot_cli_path)
        except Exception:
            pass

    with _meta_lock:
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
            "needs_login": False,
            "requests_5h": [],
            "requests_week": [],
            "last_429_time": 0
        }

        _write_meta_atomic(meta)

    print(f"✔ Аккаунт сохранен в Слот #{slot} ({acc_name})")
    return True


def switch_account(slot: int) -> bool:
    """Переключает активный аккаунт в Windows Credential Manager (keyring) и файлах OAuth."""
    init_storage()
    if slot not in (1, 2, 3, 4):
        return False

    slot_kr_path = os.path.join(PROFILES_DIR, f"acc_{slot}_keyring.json")
    slot_path = os.path.join(PROFILES_DIR, f"acc_{slot}.json")
    slot_cli_path = os.path.join(PROFILES_DIR, f"acc_{slot}_cli.json")

    with _meta_lock:
        meta = {"active_slot": 1, "accounts": {}}
        if os.path.exists(META_FILE):
            try:
                with open(META_FILE, "r", encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                pass

        acc_info = meta.get("accounts", {}).get(str(slot), {})
        has_profile = os.path.exists(slot_path) or os.path.exists(slot_kr_path) or os.path.exists(slot_cli_path)
        if not has_profile and acc_info.get("status") == "empty" and not acc_info.get("name"):
            return False

        # 1. Записываем профиль слота в Windows Credential Manager (gemini:antigravity)
        if os.path.exists(slot_kr_path):
            try:
                with open(slot_kr_path, "rb") as f:
                    blob = f.read()
                if blob and not _write_keyring_blob(blob):
                    print(f"⚠ Не удалось обновить Windows Credential Manager для слота {slot}")
            except Exception as e:
                print(f"⚠ Ошибка загрузки keyring для слота {slot}: {e}")
        else:
            _delete_keyring_blob()

        # 2. Синхронизируем файлы токенов в ~/.gemini (удаляя устаревшие, чтобы не смешивать аккаунты)
        _sync_or_remove_file(slot_path, CREDS_FILE)
        _sync_or_remove_file(slot_cli_path, CLI_TOKEN_FILE)

        meta["active_slot"] = slot
        _write_meta_atomic(meta)

        acc_name = acc_info.get("name", DEFAULT_ACCOUNTS.get(str(slot), f"Google Account {slot}"))
        acc_email = acc_info.get("email", "") or acc_name

    if acc_email and "@" in acc_email:
        try:
            with open(ACCOUNTS_FILE, "w", encoding="utf-8") as f:
                json.dump({"active": acc_email, "old": []}, f, indent=2)
        except Exception:
            pass

    with _quota_lock:
        _live_quota["time"] = 0.0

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

    with _meta_lock:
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

        _write_meta_atomic(meta)

    print(f"✔ Слот #{slot} полностью очищен")
    return True


def rename_slot(slot: int, new_name: str) -> bool:
    """Переименовывает слот."""
    init_storage()
    if not new_name.strip():
        return False
    with _meta_lock:
        with open(META_FILE, "r", encoding="utf-8") as f:
            meta = json.load(f)
        if str(slot) in meta.get("accounts", {}):
            meta["accounts"][str(slot)]["name"] = new_name.strip()
            meta["accounts"][str(slot)]["email"] = new_name.strip()
            return _write_meta_atomic(meta)
    return False


def get_account_status() -> list[dict]:
    """Возвращает актуальный статус всех четырёх слотов (включая PRO-слот #4)."""
    init_storage()
    with _meta_lock:
        meta = {"active_slot": 1, "accounts": {}}
        if os.path.exists(META_FILE):
            try:
                with open(META_FILE, "r", encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                pass

        active_slot = int(meta.get("active_slot", 1))
        status = []

        for slot in range(1, 5):
            slot_str = str(slot)
            info = meta.get("accounts", {}).get(slot_str, {})
            default_email = DEFAULT_ACCOUNTS.get(slot_str, "")
            raw_name = info.get("name") or default_email
            slot_file = os.path.join(PROFILES_DIR, f"acc_{slot}.json")
            slot_kr = os.path.join(PROFILES_DIR, f"acc_{slot}_keyring.json")
            slot_cli = os.path.join(PROFILES_DIR, f"acc_{slot}_cli.json")
            has_profile = os.path.exists(slot_file) or os.path.exists(slot_kr) or os.path.exists(slot_cli)
            is_saved = (info.get("status") != "empty") and (bool(raw_name) or has_profile)

            name = raw_name if is_saved else ""
            email = (info.get("email") or name) if is_saved else ""
            needs_login = bool(info.get("needs_login", False)) if is_saved else False
            is_active = is_saved and (slot == active_slot)
            metrics = get_slot_quota_metrics(slot)

            slot_status = "empty"
            if is_saved:
                if is_active:
                    slot_status = "needs_login" if needs_login else "active"
                elif needs_login:
                    slot_status = "needs_login"
                else:
                    slot_status = "ready"

            status.append({
                "slot": slot,
                "name": name,
                "email": email,
                "pct_5h": metrics.get("pct_5h", 100) if is_saved else 0,
                "pct_week": metrics.get("pct_week", 100) if is_saved else 0,
                "argon_week": metrics.get("argon_week", 100) if is_saved else 0,
                "claude_5h": metrics.get("claude_5h", 100) if is_saved else 0,
                "claude_week": metrics.get("claude_week", 100) if is_saved else 0,
                "seconds_left_5h": metrics.get("seconds_left_5h", 0) if is_saved else 0,
                "reset_str_5h": metrics.get("reset_str_5h", "Лимит полон") if is_saved else "Слот свободен",
                "reset_str_week": metrics.get("reset_str_week", "7 дней") if is_saved else "Слот свободен",
                "reset_str_argon": metrics.get("reset_str_argon", "7 дней") if is_saved else "Слот свободен",
                "reset_str_claude_5h": metrics.get("reset_str_claude_5h", "Лимит полон") if is_saved else "Слот свободен",
                "reset_str_claude_week": metrics.get("reset_str_claude_week", "7 дней") if is_saved else "Слот свободен",
                "used_5h": metrics.get("used_5h", 0) if is_saved else 0,
                "used_week": metrics.get("used_week", 0) if is_saved else 0,
                "user_plan": metrics.get("user_plan", "Google AI Pro" if slot == 4 else "Google Account"),
                "is_live": bool(metrics.get("is_live", False)),
                "is_pro_slot": slot == 4,
                "is_saved": is_saved,
                "needs_login": needs_login,
                "is_active": is_active,
                "status": slot_status,
            })

    return status


def get_active_slot() -> int:
    """Возвращает номер активного слота."""
    init_storage()
    if os.path.exists(META_FILE):
        try:
            with open(META_FILE, "r", encoding="utf-8") as f:
                meta = json.load(f)
            return int(meta.get("active_slot", 4))
        except Exception:
            return 4
    return 4


def rotate_to_next_account() -> int:
    """Автоматическая ротация: выбирает готовый слот Воркера (#1–#3) с наибольшим остатком квоты."""
    init_storage()
    with _meta_lock:
        with open(META_FILE, "r", encoding="utf-8") as f:
            meta = json.load(f)

        current_slot = int(meta.get("active_slot", 1))
        accounts = meta.get("accounts", {})
        current_name = accounts.get(str(current_slot), {}).get("name", f"Слот #{current_slot}")
        now = time.time()

        candidates: list[tuple[int, int, int, int, int, int, str]] = []
        search_slots = (
            [(current_slot - 1 + offset) % 3 + 1 for offset in range(1, 3)]
            if current_slot in (1, 2, 3)
            else [1, 2, 3]
        )
        for offset, next_slot in enumerate(search_slots, start=1):
            slot_info = dict(accounts.get(str(next_slot), {}))
            slot_file = os.path.join(PROFILES_DIR, f"acc_{next_slot}.json")
            slot_kr = os.path.join(PROFILES_DIR, f"acc_{next_slot}_keyring.json")
            slot_cli = os.path.join(PROFILES_DIR, f"acc_{next_slot}_cli.json")
            has_profile = os.path.exists(slot_file) or os.path.exists(slot_kr) or os.path.exists(slot_cli)
            if (has_profile or slot_info.get("name")) and slot_info.get("status") != "empty":
                needs_login = bool(slot_info.get("needs_login", False))
                metrics = _calculate_slot_quota(slot_info, now)
                pct_5h = int(metrics.get("pct_5h", 100))
                pct_week = int(metrics.get("pct_week", 100))
                next_name = slot_info.get("name", f"Слот #{next_slot}")
                candidates.append((
                    0 if needs_login else 1,
                    1 if pct_5h > 0 else 0,
                    pct_5h,
                    pct_week,
                    -offset,
                    next_slot,
                    next_name,
                ))

        if candidates:
            candidates.sort(reverse=True)
            auth_ok, _has_5h, _pct_5h, _pct_week, _neg_off, best_slot, best_name = candidates[0]
            if auth_ok == 0:
                print("\n⚠ Все резервные слоты Gemini требуют повторного входа OAuth")
                return current_slot
            print(f"\n↻ Авто-ротация аккаунтов: переключение с #{current_slot} ({current_name}) на #{best_slot} ({best_name})")
            switch_account(best_slot)
            return best_slot

        print("\n⚠ Другие настроенные аккаунты Gemini не найдены для ротации")
        return current_slot


def cycle_next_account() -> int:
    """Циклически переключает активный слот по кругу 1 -> 2 -> 3 -> 4 -> 1 среди готовых аккаунтов."""
    init_storage()
    with _meta_lock:
        current_slot = get_active_slot()
        statuses = {item["slot"]: item for item in get_account_status()}
        start_idx = current_slot if current_slot in (1, 2, 3, 4) else 4
        for offset in range(1, 5):
            next_slot = (start_idx - 1 + offset) % 4 + 1
            info = statuses.get(next_slot, {})
            if info.get("is_saved") and not info.get("needs_login"):
                if switch_account(next_slot):
                    return next_slot
        return current_slot


def switch_to_pro_slot() -> bool:
    """Переключается на выделенный PRO-слот #4 (Архитектор/Ревьюер/Antigravity App), если он авторизован."""
    statuses = {item["slot"]: item for item in get_account_status()}
    pro = statuses.get(4)
    if not pro or not pro.get("is_saved") or pro.get("needs_login"):
        return False
    pro_email = (pro.get("email") or pro.get("name") or "").strip().lower()
    curr_email = get_current_email().strip().lower()
    accounts_active = ""
    if os.path.exists(ACCOUNTS_FILE):
        try:
            with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
                accounts_active = str(json.load(f).get("active") or "").strip().lower()
        except Exception:
            pass
    if pro.get("is_active") and (not pro_email or (curr_email == pro_email and accounts_active == pro_email)):
        return True
    print(f"\n★ Переключение на PRO-слот #4 ({pro.get('email') or pro.get('name')}) для Архитектора/Ревьюера/Antigravity App...")
    return switch_account(4)


def switch_to_worker_slot() -> int:
    """Гарантирует активный рабочий слот из пула Воркеров (#1–#3), сохраняя квоту PRO-слота #4."""
    statuses = {item["slot"]: item for item in get_account_status()}
    active = get_active_slot()
    active_info = statuses.get(active, {})
    if active in (1, 2, 3) and active_info.get("is_saved") and not active_info.get("needs_login"):
        return active

    best_slot = 0
    best_score = (-1, -1, -1)
    for slot in (1, 2, 3):
        info = statuses.get(slot)
        if not info or not info.get("is_saved") or info.get("needs_login"):
            continue
        score = (
            1 if int(info.get("pct_5h", 0)) > 0 else 0,
            int(info.get("pct_5h", 0)),
            int(info.get("pct_week", 0)),
        )
        if score > best_score:
            best_score = score
            best_slot = slot

    if best_slot:
        info = statuses[best_slot]
        print(f"\n⚙ Переключение на рабочий слот Воркера #{best_slot} ({info.get('email') or info.get('name')})...")
        switch_account(best_slot)
        return best_slot
    return active


def _read_optional_bytes(path: str) -> bytes | None:
    if os.path.exists(path):
        try:
            with open(path, "rb") as f:
                return f.read()
        except Exception:
            return None
    return None


def _restore_optional_bytes(path: str, data: bytes | None) -> None:
    if data is not None:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        try:
            with open(path, "wb") as f:
                f.write(data)
        except Exception:
            pass
    elif os.path.exists(path):
        try:
            os.remove(path)
        except Exception:
            pass


def authorize_slot_interactive(slot: int) -> bool:
    """Очищает кэш текущей сессии, запускает чистый OAuth-вход в браузере и сохраняет токен в слот."""
    init_storage()
    print(f"\n🔑 Открываем окно авторизации Google для Слота #{slot}...")

    orig_blob = _read_keyring_blob()
    orig_files = {p: _read_optional_bytes(p) for p in (CREDS_FILE, CLI_TOKEN_FILE, ACCOUNTS_FILE)}

    # Очищаем текущий активный токен, чтобы agy гарантированно открыл браузер для нового входа.
    _delete_keyring_blob()
    for p in (CREDS_FILE, CLI_TOKEN_FILE, ACCOUNTS_FILE):
        if os.path.exists(p):
            try:
                os.remove(p)
            except Exception:
                pass

    batch_path = ""
    try:
        if sys.platform == "win32":
            with tempfile.NamedTemporaryFile("w", suffix=".cmd", encoding="utf-8", delete=False) as tf:
                tf.write(
                    "@echo off\r\n"
                    "chcp 65001 >nul\r\n"
                    f"title Авторизация Google - Слот #{slot}\r\n"
                    "echo Предыдущий кэш CLI временно очищен для чистого входа.\r\n"
                    "echo Сейчас откроется браузер — выберите нужный Google-аккаунт и подтвердите доступ.\r\n"
                    "echo.\r\n"
                    'agy -p "Reply strictly with OK" --model gemini-3.8-flash-high\r\n'
                    "if errorlevel 1 (\r\n"
                    "    echo.\r\n"
                    "    echo [!] Авторизация или проверка аккаунта завершилась с ошибкой ^(см. выше^).\r\n"
                    "    echo Нажмите любую клавишу, чтобы закрыть окно...\r\n"
                    "    pause >nul\r\n"
                    ") else (\r\n"
                    "    echo.\r\n"
                    "    echo [+] Аккаунт успешно авторизован и проверен!\r\n"
                    "    timeout /t 2 /nobreak >nul\r\n"
                    ")\r\n"
                )
                batch_path = tf.name

            proc = subprocess.Popen(
                ["cmd.exe", "/c", batch_path],
                creationflags=subprocess.CREATE_NEW_CONSOLE,
            )
            proc.wait()
        else:
            subprocess.run(["agy", "-p", "Reply strictly with OK", "--model", "gemini-3.8-flash-high"])
    except Exception as e:
        print(f"⚠ Ошибка запуска окна авторизации: {e}")
        if orig_blob:
            _write_keyring_blob(orig_blob)
        for p, data in orig_files.items():
            _restore_optional_bytes(p, data)
        return False
    finally:
        if batch_path and os.path.exists(batch_path):
            try:
                os.remove(batch_path)
            except Exception:
                pass

    new_blob = _read_keyring_blob()
    has_new_token = bool(new_blob) or os.path.exists(CLI_TOKEN_FILE) or os.path.exists(CREDS_FILE)
    if not has_new_token:
        print("⚠ Авторизация не завершена — восстанавливаем предыдущий активный аккаунт.")
        if orig_blob:
            _write_keyring_blob(orig_blob)
        for p, data in orig_files.items():
            _restore_optional_bytes(p, data)
        return False

    print(f"✔ Вход завершён. Сохраняем токен в Слот #{slot}...")
    saved = save_current_account(slot)
    if saved:
        switch_account(slot)
    return saved


if __name__ == "__main__":
    init_storage()
    print("\nМенеджер аккаунтов Gemini (Реальное скользящее окно):")
    for acc in get_account_status():
        mark = " [АКТИВЕН]" if acc["is_active"] else ("[ГОТОВ]" if acc["is_saved"] else "[СВОБОДЕН]")
        print(f"Слот #{acc['slot']}: {acc['name']} -> {mark} | 5h: {acc['pct_5h']}% ({acc['used_5h']}/{CAPACITY_5H} запросов) | Week: {acc['pct_week']}%")
