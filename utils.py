import itertools
import os
import random
import threading
import time
from dotenv import load_dotenv

load_dotenv()

PROJECT_NAME = os.getenv("PROJECT_NAME", "DARK ZEUS")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

_NONCE_COUNTER = itertools.count()
_NONCE_LOCK = threading.Lock()
_SUPABASE_ENV_ONLY_KEYS = {"supabase_url", "supabase_key", "supabase_access_token", "supabase_enabled"}
_REMOTE_CFG_CACHE = {"data": None, "ts": 0.0}
_REMOTE_CFG_LOCK = threading.Lock()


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
                    clean = {k: v for k, v in remote.items() if k and k not in _SUPABASE_ENV_ONLY_KEYS}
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


def write_config(config_dict):
    """Saves configuration to Supabase zeus_config (.env mode) or config.txt (local fallback). Never writes Supabase creds into config.txt."""
    config_path = os.path.join(BASE_DIR, "config.txt")
    updates = {k: str(v) for k, v in (config_dict or {}).items() if k and k not in _SUPABASE_ENV_ONLY_KEYS}
    current = {k: str(v) for k, v in read_config().items() if k and k not in _SUPABASE_ENV_ONLY_KEYS}
    current.update(updates)

    if _is_supabase_env_active():
        set_cached_remote_config(current)
        try:
            import supabase
            store = supabase.get_supabase_store()
            if store.is_configured():
                supabase.run_async_sync(lambda: store.push_config(dict(current)))
        except Exception as e:
            print(f"[{PROJECT_NAME}] Supabase config sync error: {e}")
        # Keep existing config.txt synchronized only if user already has one locally; do not require/create it
        if os.path.exists(config_path):
            try:
                with open(config_path, "w", encoding="utf-8") as f:
                    for k, v in current.items():
                        f.write(f"{k}={v}\n")
            except Exception:
                pass
        return

    try:
        with open(config_path, "w", encoding="utf-8") as f:
            for k, v in current.items():
                f.write(f"{k}={v}\n")
    except Exception as e:
        print(f"[{PROJECT_NAME}] Config write error: {e}")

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

    if listener_id == "self":
        return bool(self_id) and user_id == self_id
    elif listener_id == "":
        return False
    else:
        allowed = [i.strip() for i in listener_id.split(",") if i.strip()]
        if "self" in allowed and self_id:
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
