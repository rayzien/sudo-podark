import itertools
import os
import random
import re
import threading
import time
import unicodedata
from dotenv import load_dotenv

load_dotenv()

PROJECT_NAME = os.getenv("PROJECT_NAME", "DARK ZEUS")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

_NONCE_COUNTER = itertools.count()
_NONCE_LOCK = threading.Lock()
_CONFIG_RW_LOCK = threading.RLock()
_SUPABASE_ENV_ONLY_KEYS = {"supabase_url", "supabase_key", "supabase_access_token", "supabase_enabled"}
_REMOTE_CFG_CACHE = {"data": None, "ts": 0.0}
_REMOTE_CFG_LOCK = threading.Lock()
_RECENT_LOCAL_WRITES = {}
_RECENT_LOCAL_DELETES = {}
_TOKEN_RECONCILE_CALLBACKS = []


def register_token_reconcile_callback(fn):
    """Registers a callback invoked immediately whenever token* or token_status* changes."""
    if callable(fn) and fn not in _TOKEN_RECONCILE_CALLBACKS:
        _TOKEN_RECONCILE_CALLBACKS.append(fn)


def _trigger_token_reconcile_if_needed(keys):
    if any(str(k).startswith("token") for k in (keys or ())):
        for fn in list(_TOKEN_RECONCILE_CALLBACKS):
            try:
                fn()
            except Exception:
                pass


def is_render_env():
    """Returns True when running on Render.com (explicitly detects Render environment)."""
    return (
        os.environ.get("RENDER", "").strip().lower() == "true"
        or bool(os.environ.get("RENDER_SERVICE_NAME", "").strip())
        or bool(os.environ.get("RENDER_SERVICE_ID", "").strip())
        or bool(os.environ.get("RENDER_EXTERNAL_URL", "").strip())
        or bool(os.environ.get("RENDER_INSTANCE_ID", "").strip())
    )


def get_container_memory_mb():
    """Best-effort memory limit (MB) inside Linux cgroups/Render containers, or None on unrestricted desktop."""
    candidates = [
        "/sys/fs/cgroup/memory.max",
        "/sys/fs/cgroup/memory/memory.limit_in_bytes",
    ]
    for path in candidates:
        try:
            if os.path.exists(path):
                raw = open(path, "r", encoding="utf-8").read().strip()
                if raw and raw != "max" and raw.isdigit():
                    val = int(raw)
                    # Ignore kernel sentinel values (~8EB) meaning unlimited
                    if 0 < val < (1 << 50):
                        return max(64, int(val // (1024 * 1024)))
        except Exception:
            pass
    if is_render_env():
        try:
            return max(128, int(os.environ.get("RENDER_MEMORY_MB", "512")))
        except (ValueError, TypeError):
            return 512
    return None


def generate_discord_nonce(*_args, **_kwargs):
    """Generates a unique millisecond+counter Discord snowflake nonce to prevent same-second dedup."""
    with _NONCE_LOCK:
        seq = next(_NONCE_COUNTER) & 0x3FF
    ts_ms = int(time.time() * 1000) - 1420070400000
    rand_bits = random.randint(0, 0xFFF)
    return str((ts_ms << 22) | (rand_bits << 10) | seq)


def patch_discum_nonce():
    """Patches discum's integer-second calculateNonce to avoid same-second Discord message drops."""
    try:
        import discum.utils.nonce as _nonce_mod
        import discum.messages.messages as _msg_mod
        _nonce_mod.calculateNonce = generate_discord_nonce
        if hasattr(_msg_mod, "calculateNonce"):
            _msg_mod.calculateNonce = generate_discord_nonce
        return True
    except Exception:
        return False

def load_pokemon_list():
    """Load Pokémon names from local pokemon_list.txt."""
    try:
        list_path = os.path.join(BASE_DIR, "pokemon_list.txt")
        with open(list_path, "r", encoding="utf-8") as f:
            return [line.strip().lower() for line in f.readlines() if line.strip()]
    except FileNotFoundError:
        return []

def _is_supabase_env_active():
    """True when .env / process environment configures Supabase (so config.txt is optional)."""
    url = os.environ.get("SUPABASE_URL", "").strip()
    key = (os.environ.get("SUPABASE_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
    enabled = os.environ.get("SUPABASE_ENABLED", "true").strip().lower() not in ("false", "0", "off", "no")
    return bool(enabled and url and key)


def read_local_config(config_path=None):
    """Reads only the local config.txt file (never Supabase)."""
    config = {}
    target_path = config_path or os.path.join(BASE_DIR, "config.txt")
    if os.path.exists(target_path):
        try:
            with open(target_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if "=" in line:
                        key, val = line.split("=", 1)
                        k = key.strip()
                        if k and k not in _SUPABASE_ENV_ONLY_KEYS:
                            config[k] = val.strip()
        except Exception:
            pass
    return config


def set_cached_remote_config(cfg_dict):
    """Updates in-memory Supabase config cache."""
    if not isinstance(cfg_dict, dict):
        return
    clean = {k: str(v) for k, v in cfg_dict.items() if k and k not in _SUPABASE_ENV_ONLY_KEYS}
    with _REMOTE_CFG_LOCK:
        _REMOTE_CFG_CACHE["data"] = clean
        _REMOTE_CFG_CACHE["ts"] = time.time()


def invalidate_remote_config_cache():
    with _REMOTE_CFG_LOCK:
        _REMOTE_CFG_CACHE["data"] = None
        _REMOTE_CFG_CACHE["ts"] = 0.0


def read_config():
    """Reads configuration from Supabase zeus_config when .env enables Supabase; otherwise reads config.txt."""
    with _CONFIG_RW_LOCK:
        if _is_supabase_env_active():
            now = time.time()
            with _REMOTE_CFG_LOCK:
                if _REMOTE_CFG_CACHE["data"] is not None and (now - _REMOTE_CFG_CACHE["ts"]) < 3.0:
                    return dict(_REMOTE_CFG_CACHE["data"])
            try:
                import supabase
                store = supabase.get_supabase_store()
                if store.is_configured():
                    remote = store.pull_config()
                    if remote:
                        now_r = time.time()
                        clean = {k: v for k, v in remote.items() if k and k not in _SUPABASE_ENV_ONLY_KEYS}
                        with _REMOTE_CFG_LOCK:
                            for dk, dts in list(_RECENT_LOCAL_DELETES.items()):
                                if now_r - dts < 8.0:
                                    clean.pop(dk, None)
                                else:
                                    _RECENT_LOCAL_DELETES.pop(dk, None)
                            for lk, (lv, lts) in list(_RECENT_LOCAL_WRITES.items()):
                                if now_r - lts < 8.0:
                                    clean[lk] = lv
                                else:
                                    _RECENT_LOCAL_WRITES.pop(lk, None)
                        set_cached_remote_config(clean)
                        return dict(clean)
            except Exception:
                pass
        return read_local_config()

def mask_secret(value):
    """Returns a redacted preview of a token or secret for safe display."""
    val = (value or "").strip()
    if not val:
        return "NOT SET"
    if len(val) <= 10:
        return "*" * len(val)
    return f"{val[:6]}...{val[-4:]}"


def clean_pokemon_name(raw_name):
    """Strips Discord custom emoji tokens (<123>, <:unknown:123>), IVs, and gender/shiny glyphs cleanly."""
    name = str(raw_name or "").strip()
    if not name:
        return "Pokemon"
    # Normalize Nidoran gender symbols into Pokédex/Showdown suffixes before stripping general glyphs
    name = re.sub(r'\bnidoran\s*(?:\u2640\ufe0f?|:female:|<a?:female[^:>]*:\d+>)', 'Nidoran-F', name, flags=re.IGNORECASE)
    name = re.sub(r'\bnidoran\s*(?:\u2642\ufe0f?|:male:|<a?:male[^:>]*:\d+>)', 'Nidoran-M', name, flags=re.IGNORECASE)
    # Remove Discord custom emojis (<:name:id>, <a:name:id>, <:unknown:id>, <123456789>)
    name = re.sub(r'<a?:[^:>]*:\d+>|<\d+>', '', name)
    name = re.sub(r':(?:female|male|shiny|unknown):', '', name, flags=re.IGNORECASE)
    # Remove IV percentage suffixes like (54.30%)
    name = re.sub(r'\(\s*[\d.,]+\s*%\s*\)', '', name)
    # Remove gender/shiny/variation selector symbols
    name = re.sub(r'[\u2640\u2642\u2728\ufe0f\u200d]+', '', name)
    name = re.sub(r'\s+', ' ', name).strip(' .!,-')
    return name or "Pokemon"


def normalize_pokemon_label(label):
    """Normalizes model label text into a Poketwo-friendly species name."""
    if not label:
        return ""
    text = str(label).strip()
    text = text.replace("♀", "-f").replace("♂", "-m")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return " ".join(text.lower().split())


def normalize_hint_token(text):
    """Normalizes spaces, dots, colons, and hyphens into '-' while keeping '_' wildcards intact."""
    raw = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii").lower()
    raw = raw.replace("\\_", "_").strip()
    raw = re.sub(r"['’]+", "", raw)
    raw = re.sub(r"[.\s:-]+", "-", raw)
    return raw.strip("-")


def write_config(config_dict, sync=True):
    """Atomically merges updates into Supabase zeus_config (.env mode) or config.txt without clobbering unrelated keys.
    sync=True pushes credentials/settings directly and synchronously to Supabase so restarts never lose changes."""
    config_path = os.path.join(BASE_DIR, "config.txt")
    raw_updates = dict(config_dict or {})
    delete_keys = [
        str(k).strip()
        for k in (raw_updates.pop("_delete_keys", []) or [])
        if str(k).strip() and str(k).strip() not in _SUPABASE_ENV_ONLY_KEYS
    ]
    updates = {
        str(k): str(v)
        for k, v in raw_updates.items()
        if k and str(k) not in _SUPABASE_ENV_ONLY_KEYS
    }

    if delete_keys:
        delete_config_keys(delete_keys)
    if not updates:
        return read_config()

    # If Hugging Face token changed cleanly, reset temporary banned model list so new token tries all models
    if "huggingface_token" in updates and updates["huggingface_token"].strip():
        banned_path = os.path.join(BASE_DIR, "banned_hf_models.txt")
        if os.path.exists(banned_path):
            try:
                os.remove(banned_path)
            except Exception:
                pass

    with _CONFIG_RW_LOCK:
        if _is_supabase_env_active():
            with _REMOTE_CFG_LOCK:
                cached = dict(_REMOTE_CFG_CACHE["data"]) if _REMOTE_CFG_CACHE["data"] is not None else None
            current = cached if cached is not None else read_config()
            current = {k: str(v) for k, v in current.items() if k and k not in _SUPABASE_ENV_ONLY_KEYS}
            current.update(updates)
            now_w = time.time()
            with _REMOTE_CFG_LOCK:
                for uk, uv in updates.items():
                    _RECENT_LOCAL_DELETES.pop(uk, None)
                    _RECENT_LOCAL_WRITES[uk] = (uv, now_w)
            set_cached_remote_config(current)
            try:
                import supabase
                store = supabase.get_supabase_store()
                if store.is_configured():
                    delta_push = dict(updates)
                    if sync:
                        ok = store.push_config(delta_push)
                        if not ok:
                            supabase.run_async_sync(lambda d=delta_push: store.push_config(d))
                    else:
                        supabase.run_async_sync(lambda d=delta_push: store.push_config(d))
            except Exception as e:
                print(f"[{PROJECT_NAME}] Supabase config sync error: {e}")
            if os.path.exists(config_path):
                try:
                    with open(config_path, "w", encoding="utf-8") as f:
                        for k, v in current.items():
                            f.write(f"{k}={v}\n")
                except Exception:
                    pass
            _trigger_token_reconcile_if_needed(updates.keys())
            return dict(current)

        current = {k: str(v) for k, v in read_local_config(config_path).items() if k and k not in _SUPABASE_ENV_ONLY_KEYS}
        current.update(updates)
        try:
            with open(config_path, "w", encoding="utf-8") as f:
                for k, v in current.items():
                    f.write(f"{k}={v}\n")
        except Exception as e:
            print(f"[{PROJECT_NAME}] Config write error: {e}")
        _trigger_token_reconcile_if_needed(updates.keys())
        return dict(current)


def delete_config_keys(keys):
    """Deletes removed account/setting keys directly from cache, Supabase zeus_config, and config.txt."""
    target_keys = [str(k).strip() for k in (keys or []) if str(k).strip() and str(k).strip() not in _SUPABASE_ENV_ONLY_KEYS]
    if not target_keys:
        return read_config()
    config_path = os.path.join(BASE_DIR, "config.txt")
    with _CONFIG_RW_LOCK:
        if _is_supabase_env_active():
            with _REMOTE_CFG_LOCK:
                cached = dict(_REMOTE_CFG_CACHE["data"]) if _REMOTE_CFG_CACHE["data"] is not None else None
            current = cached if cached is not None else read_config()
            now_d = time.time()
            with _REMOTE_CFG_LOCK:
                for dk in target_keys:
                    current.pop(dk, None)
                    _RECENT_LOCAL_WRITES.pop(dk, None)
                    _RECENT_LOCAL_DELETES[dk] = now_d
            set_cached_remote_config(current)
            try:
                import supabase
                store = supabase.get_supabase_store()
                if store.is_configured():
                    store.delete_config_keys(target_keys)
            except Exception as e:
                print(f"[{PROJECT_NAME}] Supabase key delete error: {e}")
            if os.path.exists(config_path):
                try:
                    with open(config_path, "w", encoding="utf-8") as f:
                        for k, v in current.items():
                            f.write(f"{k}={v}\n")
                except Exception:
                    pass
            _trigger_token_reconcile_if_needed(target_keys)
            return dict(current)

        current = {k: str(v) for k, v in read_local_config(config_path).items() if k and k not in _SUPABASE_ENV_ONLY_KEYS}
        for dk in target_keys:
            current.pop(dk, None)
        try:
            with open(config_path, "w", encoding="utf-8") as f:
                for k, v in current.items():
                    f.write(f"{k}={v}\n")
        except Exception:
            pass
        _trigger_token_reconcile_if_needed(target_keys)
        return dict(current)


def adjust_pokecoins(delta=0, absolute=None):
    """Atomically increments or sets pokecoins_balance under _CONFIG_RW_LOCK, safe against spawner writes."""
    with _CONFIG_RW_LOCK:
        invalidate_remote_config_cache()
        cfg = read_config()
        if absolute is not None:
            new_bal = max(0, int(str(absolute).replace(",", "").strip() or 0))
        else:
            try:
                old_bal = int(str(cfg.get("pokecoins_balance", "0") or "0").replace(",", "").strip() or 0)
            except (ValueError, TypeError):
                old_bal = 0
            new_bal = max(0, old_bal + int(delta))
        write_config({"pokecoins_balance": str(new_bal)}, sync=True)
        return new_bal

self_info_cache = {}

def get_self_info(token):
    """Get Discord user details (id, username, global_name) for a given token."""
    if not token:
        return {"id": "", "username": "", "global_name": ""}
    if token in self_info_cache:
        return self_info_cache[token]
    try:
        import requests
        headers = {"Authorization": token, "User-Agent": "Mozilla/5.0"}
        r = requests.get("https://discord.com/api/v9/users/@me", headers=headers, timeout=5)
        if r.status_code == 200:
            data = r.json()
            info = {
                "id": str(data.get('id', '')),
                "username": str(data.get('username', '')),
                "global_name": str(data.get('global_name', '') or data.get('username', ''))
            }
            self_info_cache[token] = info
            return info
    except Exception:
        pass
    return {"id": "", "username": "", "global_name": ""}

def get_self_id(token):
    """Get the Discord user ID for a given token."""
    return get_self_info(token).get("id", "")

def is_authorized(user_id, token=None, bot_user_id=None):
    """
    Checks if a user is authorized based on config.txt listener_id setting.
    - listener_id=self -> only the bot's own user ID
    - listener_id=ID1,ID2 -> those specific IDs
    - listener_id= (empty) -> nobody (bot ignores all commands)
    """
    config = read_config()
    listener_id = config.get("listener_id", "self").strip()

    self_id = str(bot_user_id or "") or (get_self_id(token) if token else "")
    user_id = str(user_id)

    if listener_id.lower() == "self":
        return bool(self_id) and user_id == self_id
    elif listener_id == "":
        return False
    else:
        allowed = [
            i.strip().replace("<@", "").replace("!", "").replace(">", "").strip()
            for i in listener_id.split(",")
            if i.strip()
        ]
        if any(i.lower() == "self" for i in allowed) and self_id:
            allowed.append(self_id)
        return user_id in allowed

def is_developer(user_id):
    """Checks if a user is the Developer."""
    return str(user_id) == os.getenv("DEVELOPER_ID", "")

def log_to_nexus(name, rarity, account_id, image_url="", details="", bot_source="POKETWO", status="success", learned_name=""):
    """Dispatches a structured log entry to the WebSocket dashboard."""
    try:
        from web_server import add_log_structured
        add_log_structured(name, rarity, image_url, details, bot_source, status, learned_name=learned_name)
    except Exception:
        pass

def send_image_to_discord(token, channel_id, file_path, content="", components=None, auto_delete_delay=0):
    """Uploads a generated image directly to Discord API with optional interactive button components and auto-delete timer."""
    import requests, json, threading, time
    url = f"https://discord.com/api/v9/channels/{channel_id}/messages"
    headers = {"Authorization": token}
    try:
        with open(file_path, "rb") as f:
            files = {"file": ("response.png", f, "image/png")}
            payload = {}
            if content:
                payload["content"] = content
            if components:
                payload["components"] = components
            
            data = {"payload_json": json.dumps(payload)} if components else {"content": content}
            r = requests.post(url, headers=headers, files=files, data=data, timeout=10)
            if r.status_code not in [200, 201]:
                # Fallback simple POST
                f.seek(0)
                r = requests.post(url, headers=headers, files={"file": ("response.png", f, "image/png")}, data={"content": content}, timeout=10)
            
            if r.status_code in [200, 201] and auto_delete_delay > 0:
                try:
                    msg_id = r.json().get("id")
                    if msg_id:
                        def delayed_del():
                            time.sleep(auto_delete_delay)
                            try:
                                requests.delete(f"https://discord.com/api/v9/channels/{channel_id}/messages/{msg_id}", headers=headers, timeout=5)
                            except Exception: pass
                        threading.Thread(target=delayed_del, daemon=True).start()
                except Exception: pass

            return r.status_code in [200, 201]
    except Exception as e:
        print(f"[ZEUS] Error sending image file to Discord: {e}")
        return False
