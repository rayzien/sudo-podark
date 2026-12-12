"""
supabase.py — Optional Supabase Persistence & Crash-Recovery Layer for DARK ZEUS
All database tables use an isolated `zeus_` prefix so shared Supabase projects remain untouched.
"""
from datetime import datetime, timezone
import json
import os
import re
import threading
from urllib.parse import urlparse

from dotenv import load_dotenv
import requests

from utils import clean_pokemon_name, normalize_hint_token, normalize_pokemon_label, read_config, read_local_config

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SUPABASE_TABLES = [
    "zeus_config",
    "zeus_history",
    "zeus_visual_memory",
    "zeus_logs",
    "zeus_runtime_state",
    "zeus_dictionary",
]

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS public.zeus_config (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS public.zeus_history (
    id BIGSERIAL PRIMARY KEY,
    event_time TEXT NOT NULL DEFAULT '',
    pokemon_name TEXT NOT NULL DEFAULT '',
    rarity TEXT NOT NULL DEFAULT 'COMMON',
    image_url TEXT NOT NULL DEFAULT '',
    details TEXT NOT NULL DEFAULT '',
    bot_source TEXT NOT NULL DEFAULT 'POKETWO',
    status TEXT NOT NULL DEFAULT 'success',
    learned_name TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS public.zeus_visual_memory (
    dhash TEXT PRIMARY KEY,
    pokemon_name TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS public.zeus_logs (
    id BIGSERIAL PRIMARY KEY,
    log_time TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL DEFAULT '',
    level TEXT NOT NULL DEFAULT 'INFO',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS public.zeus_runtime_state (
    node_key TEXT PRIMARY KEY,
    engine_state TEXT NOT NULL DEFAULT 'reset',
    last_pokemon TEXT NOT NULL DEFAULT '',
    checkpoint_json TEXT NOT NULL DEFAULT '{}',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS public.zeus_dictionary (
    pokemon_key TEXT PRIMARY KEY,
    display_name TEXT NOT NULL DEFAULT '',
    hint_token TEXT NOT NULL DEFAULT '',
    rarity TEXT NOT NULL DEFAULT 'COMMON',
    category TEXT NOT NULL DEFAULT 'uncaught',
    source TEXT NOT NULL DEFAULT 'fled',
    miss_count INTEGER NOT NULL DEFAULT 1,
    last_image_url TEXT NOT NULL DEFAULT '',
    last_dhash TEXT NOT NULL DEFAULT '',
    details TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE public.zeus_config ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.zeus_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.zeus_visual_memory ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.zeus_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.zeus_runtime_state ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.zeus_dictionary ENABLE ROW LEVEL SECURITY;
""".strip()

_CONFIG_SKIP_KEYS = {"supabase_url", "supabase_key", "supabase_access_token", "supabase_enabled"}
_SYNC_LOCK = threading.Lock()
_DICTIONARY_LOCK = threading.Lock()
_DICTIONARY_CACHE = {}


def extract_project_ref(supabase_url):
    """Extracts the project ref slug from https://<ref>.supabase.co."""
    if not supabase_url:
        return ""
    host = urlparse(supabase_url.strip()).netloc
    return host.split(".")[0] if host else ""


def ensure_zeus_schema(access_token, project_ref=None, supabase_url=""):
    """Creates all 6 isolated `zeus_*` tables via Supabase Management API SQL."""
    ref = project_ref or extract_project_ref(supabase_url)
    if not access_token or not ref:
        return False, "Missing access token or project ref"

    resp = requests.post(
        f"https://api.supabase.com/v1/projects/{ref}/database/query",
        headers={
            "Authorization": f"Bearer {access_token.strip()}",
            "Content-Type": "application/json",
        },
        json={"query": SCHEMA_SQL},
        timeout=15,
    )
    if resp.status_code in (200, 201):
        return True, "zeus_* schema ready"
    return False, f"HTTP {resp.status_code}: {resp.text[:200]}"


def is_history_supabase_enabled():
    """Caught Pokemon history defaults to local history.json cleanly unless SUPABASE_SYNC_HISTORY=true."""
    return os.environ.get("SUPABASE_SYNC_HISTORY", "false").strip().lower() in ("1", "true", "yes")


class SupabaseStore:
    """Lightweight REST client syncing DARK ZEUS state to Supabase `zeus_*` tables."""

    def __init__(self, url=None, api_key=None, access_token=None, enabled=None):
        cfg = read_local_config()
        self.url = (url if url is not None else os.environ.get("SUPABASE_URL") or cfg.get("supabase_url", "")).strip().rstrip("/")
        self.api_key = (api_key if api_key is not None else os.environ.get("SUPABASE_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or cfg.get("supabase_key", "")).strip()
        self.access_token = (access_token if access_token is not None else os.environ.get("SUPABASE_ACCESS_TOKEN") or cfg.get("supabase_access_token", "")).strip()
        if enabled is not None:
            self.enabled = bool(enabled)
        else:
            raw_flag = (os.environ.get("SUPABASE_ENABLED") or cfg.get("supabase_enabled", "true")).strip().lower()
            self.enabled = raw_flag not in ("false", "0", "off", "no")

    def is_configured(self):
        return bool(self.enabled and self.url and self.api_key)

    def _headers(self, prefer=None):
        headers = {
            "apikey": self.api_key,
            "Content-Type": "application/json",
        }
        if not self.api_key.startswith("sb_publishable_"):
            headers["Authorization"] = f"Bearer {self.api_key}"
        if prefer:
            headers["Prefer"] = prefer
        return headers

    def _rest(self, table):
        return f"{self.url}/rest/v1/{table}"

    def health_check(self):
        if not self.is_configured():
            return False
        try:
            r = requests.get(
                f"{self._rest('zeus_runtime_state')}?select=node_key&limit=1",
                headers=self._headers(),
                timeout=6,
            )
            return r.status_code == 200
        except Exception:
            return False

    # ── Config (`zeus_config`) ───────────────────────────────────────────────

    def pull_config(self):
        if not self.is_configured():
            return {}
        try:
            r = requests.get(
                f"{self._rest('zeus_config')}?select=key,value",
                headers=self._headers(),
                timeout=8,
            )
            if r.status_code == 200:
                rows = r.json()
                return {
                    str(row["key"]): str(row.get("value", ""))
                    for row in rows
                    if isinstance(row, dict) and row.get("key")
                }
        except Exception:
            pass
        return {}

    def push_config(self, cfg_dict):
        if not self.is_configured() or not isinstance(cfg_dict, dict):
            return False
        payload = [
            {"key": str(k), "value": str(v)}
            for k, v in cfg_dict.items()
            if k and k not in _CONFIG_SKIP_KEYS
        ]
        if not payload:
            return True
        try:
            r = requests.post(
                self._rest("zeus_config"),
                headers=self._headers(prefer="resolution=merge-duplicates,return=minimal"),
                json=payload,
                timeout=8,
            )
            return r.status_code in (200, 201, 204)
        except Exception:
            return False

    def delete_config_keys(self, keys):
        """Deletes removed account/setting keys from Supabase zeus_config in real time."""
        target_keys = [str(k).strip() for k in (keys or []) if str(k).strip() and str(k) not in _CONFIG_SKIP_KEYS]
        if not self.is_configured() or not target_keys:
            return False
        try:
            from urllib.parse import quote
            quoted = ",".join(quote(k, safe="") for k in target_keys)
            r = requests.delete(
                f"{self._rest('zeus_config')}?key=in.({quoted})",
                headers=self._headers(prefer="return=minimal"),
                timeout=8,
            )
            return r.status_code in (200, 201, 204)
        except Exception:
            return False

    # ── Catch History (`zeus_history`) ───────────────────────────────────────

    def pull_history(self, limit=1000):
        if not self.is_configured():
            return []
        try:
            r = requests.get(
                f"{self._rest('zeus_history')}?select=event_time,pokemon_name,rarity,image_url,details,bot_source,status,learned_name&order=id.desc&limit={int(limit)}",
                headers=self._headers(),
                timeout=10,
            )
            if r.status_code == 200:
                from utils import clean_pokemon_name
                out = []
                for row in r.json():
                    item = {
                        "time": row.get("event_time", ""),
                        "name": clean_pokemon_name(row.get("pokemon_name", "Pokemon")),
                        "rarity": row.get("rarity", "COMMON"),
                        "image_url": row.get("image_url", ""),
                        "details": row.get("details", ""),
                        "bot_source": row.get("bot_source", "POKETWO"),
                        "status": row.get("status", "success"),
                    }
                    if row.get("learned_name"):
                        item["learned_name"] = clean_pokemon_name(row["learned_name"])
                    out.append(item)
                return out
        except Exception:
            pass
        return []

    def push_history_entry(self, entry):
        if not self.is_configured() or not isinstance(entry, dict):
            return False
        row = {
            "event_time": str(entry.get("time", "")),
            "pokemon_name": str(entry.get("name", "Pokemon")),
            "rarity": str(entry.get("rarity", "COMMON")),
            "image_url": str(entry.get("image_url", "")),
            "details": str(entry.get("details", "")),
            "bot_source": str(entry.get("bot_source", "POKETWO")),
            "status": str(entry.get("status", "success")),
            "learned_name": str(entry.get("learned_name", "")),
        }
        try:
            r = requests.post(
                self._rest("zeus_history"),
                headers=self._headers(prefer="return=minimal"),
                json=row,
                timeout=8,
            )
            return r.status_code in (200, 201, 204)
        except Exception:
            return False

    def push_history_batch(self, entries, batch_size=200):
        if not self.is_configured() or not entries:
            return False
        ok_all = True
        rows = [
            {
                "event_time": str(e.get("time", "")),
                "pokemon_name": str(e.get("name", "Pokemon")),
                "rarity": str(e.get("rarity", "COMMON")),
                "image_url": str(e.get("image_url", "")),
                "details": str(e.get("details", "")),
                "bot_source": str(e.get("bot_source", "POKETWO")),
                "status": str(e.get("status", "success")),
                "learned_name": str(e.get("learned_name", "")),
            }
            for e in entries if isinstance(e, dict)
        ]
        for start in range(0, len(rows), batch_size):
            chunk = rows[start:start + batch_size]
            try:
                r = requests.post(
                    self._rest("zeus_history"),
                    headers=self._headers(prefer="return=minimal"),
                    json=chunk,
                    timeout=15,
                )
                if r.status_code not in (200, 201, 204):
                    ok_all = False
            except Exception:
                ok_all = False
        return ok_all

    def clear_history(self):
        if not self.is_configured():
            return False
        try:
            r = requests.delete(
                f"{self._rest('zeus_history')}?id=gt.0",
                headers=self._headers(),
                timeout=8,
            )
            return r.status_code in (200, 204)
        except Exception:
            return False

    # ── Visual Memory (`zeus_visual_memory`) ─────────────────────────────────

    def pull_visual_memory(self):
        if not self.is_configured():
            return {}
        try:
            r = requests.get(
                f"{self._rest('zeus_visual_memory')}?select=dhash,pokemon_name",
                headers=self._headers(),
                timeout=10,
            )
            if r.status_code == 200:
                return {
                    str(row["dhash"]): str(row["pokemon_name"])
                    for row in r.json()
                    if row.get("dhash") and row.get("pokemon_name")
                }
        except Exception:
            pass
        return {}

    def push_visual_memory(self, dhash, pokemon_name):
        if not self.is_configured() or not dhash or not pokemon_name:
            return False
        try:
            r = requests.post(
                self._rest("zeus_visual_memory"),
                headers=self._headers(prefer="resolution=merge-duplicates,return=minimal"),
                json={"dhash": str(dhash), "pokemon_name": str(pokemon_name)},
                timeout=8,
            )
            return r.status_code in (200, 201, 204)
        except Exception:
            return False

    # ── Logs (`zeus_logs`) ───────────────────────────────────────────────────

    def pull_logs(self, limit=200):
        if not self.is_configured():
            return []
        try:
            r = requests.get(
                f"{self._rest('zeus_logs')}?select=log_time,message,level&order=id.desc&limit={int(limit)}",
                headers=self._headers(),
                timeout=8,
            )
            if r.status_code == 200:
                rows = r.json()
                rows.reverse()
                return [{"time": row.get("log_time", ""), "msg": row.get("message", "")} for row in rows]
        except Exception:
            pass
        return []

    def push_log(self, log_time, message, level="INFO"):
        if not self.is_configured() or not message:
            return False
        try:
            r = requests.post(
                self._rest("zeus_logs"),
                headers=self._headers(prefer="return=minimal"),
                json={"log_time": str(log_time), "message": str(message)[:2000], "level": str(level)},
                timeout=5,
            )
            return r.status_code in (200, 201, 204)
        except Exception:
            return False

    def clear_logs(self):
        if not self.is_configured():
            return False
        try:
            r = requests.delete(
                f"{self._rest('zeus_logs')}?id=gt.0",
                headers=self._headers(),
                timeout=8,
            )
            return r.status_code in (200, 204)
        except Exception:
            return False

    # ── Runtime State (`zeus_runtime_state`) ─────────────────────────────────

    def save_runtime_state(self, node_key, engine_state, last_pokemon="", checkpoint=None):
        if not self.is_configured():
            return False
        try:
            payload = {
                "node_key": str(node_key or "default"),
                "engine_state": str(engine_state or "reset"),
                "last_pokemon": str(last_pokemon or ""),
                "checkpoint_json": json.dumps(checkpoint or {}),
            }
            r = requests.post(
                self._rest("zeus_runtime_state"),
                headers=self._headers(prefer="resolution=merge-duplicates,return=minimal"),
                json=payload,
                timeout=6,
            )
            return r.status_code in (200, 201, 204)
        except Exception:
            return False

    def load_runtime_state(self, node_key="default"):
        if not self.is_configured():
            return {}
        try:
            r = requests.get(
                f"{self._rest('zeus_runtime_state')}?node_key=eq.{node_key}&select=node_key,engine_state,last_pokemon,checkpoint_json&limit=1",
                headers=self._headers(),
                timeout=6,
            )
            if r.status_code == 200 and r.json():
                return r.json()[0]
        except Exception:
            pass
        return {}

    # ── Advanced Pokemon Dictionary (`zeus_dictionary`) ──────────────────────

    def pull_dictionary(self, limit=2000):
        if not self.is_configured():
            return []
        try:
            r = requests.get(
                f"{self._rest('zeus_dictionary')}?select=pokemon_key,display_name,hint_token,rarity,category,source,miss_count,last_image_url,last_dhash,details&order=updated_at.desc&limit={int(limit)}",
                headers=self._headers(),
                timeout=10,
            )
            if r.status_code == 200:
                rows = r.json()
                if isinstance(rows, list):
                    return [row for row in rows if isinstance(row, dict) and row.get("pokemon_key")]
        except Exception:
            pass
        return []

    def upsert_dictionary_entry(self, entry):
        if not self.is_configured() or not isinstance(entry, dict):
            return False
        pokemon_key = str(entry.get("pokemon_key", "")).strip()
        if not pokemon_key:
            return False
        try:
            miss_count = int(entry.get("miss_count", 1) or 1)
        except (ValueError, TypeError):
            miss_count = 1
        payload = {
            "pokemon_key": pokemon_key,
            "display_name": str(entry.get("display_name", "")),
            "hint_token": str(entry.get("hint_token", "")),
            "rarity": str(entry.get("rarity", "COMMON")),
            "category": str(entry.get("category", "uncaught")),
            "source": str(entry.get("source", "fled")),
            "miss_count": miss_count,
            "last_image_url": str(entry.get("last_image_url", "")),
            "last_dhash": str(entry.get("last_dhash", "")),
            "details": str(entry.get("details", ""))[:500],
            "updated_at": str(entry.get("updated_at") or datetime.now(timezone.utc).isoformat()),
        }
        try:
            r = requests.post(
                self._rest("zeus_dictionary"),
                headers=self._headers(prefer="resolution=merge-duplicates,return=minimal"),
                json=payload,
                timeout=8,
            )
            return r.status_code in (200, 201, 204)
        except Exception:
            return False


def clear_dictionary_cache():
    """Clears the in-memory advanced dictionary cache."""
    with _DICTIONARY_LOCK:
        _DICTIONARY_CACHE.clear()


def seed_dictionary_cache(entries):
    """Populates the in-memory advanced dictionary cache from pulled rows."""
    if not isinstance(entries, (list, tuple)):
        return
    with _DICTIONARY_LOCK:
        for row in entries:
            if not isinstance(row, dict):
                continue
            key = str(row.get("pokemon_key", "")).strip().lower()
            if not key or key == "pokemon":
                continue
            _DICTIONARY_CACHE[key] = dict(row)


def get_cached_dictionary_entries():
    """Returns a snapshot list of cached advanced dictionary entries."""
    with _DICTIONARY_LOCK:
        return [dict(v) for v in _DICTIONARY_CACHE.values()]


def get_cached_dictionary_names():
    """Returns unique display names stored in the cached Supabase dictionary."""
    names = []
    seen = set()
    with _DICTIONARY_LOCK:
        for row in _DICTIONARY_CACHE.values():
            name = str(row.get("display_name") or row.get("pokemon_key") or "").strip()
            low = name.lower()
            if name and low != "pokemon" and low not in seen:
                seen.add(low)
                names.append(name)
    return names


def _classify_dictionary_category(pokemon_key, hint_token, basic_hint_tokens=None):
    """Categorizes an uncaught encounter relative to the read-only basic pokemon.txt list."""
    if basic_hint_tokens and hint_token in basic_hint_tokens:
        return "basic_missed"
    low = pokemon_key.lower()
    if any(reg in low for reg in ("alolan", "galarian", "hisuian", "paldean")):
        return "regional"
    if "-mega" in low or low.startswith("mega ") or " mega" in low:
        return "mega"
    return "new_encounter"


def record_uncaught_pokemon(
    name,
    rarity="COMMON",
    source="fled",
    img_url="",
    dhash="",
    details="",
    basic_hint_tokens=None,
):
    """
    Records an uncaught/skipped/fled Pokemon encounter in the in-memory cache and Supabase `zeus_dictionary`.
    Returns (is_new_species_entry, entry_dict_or_none).
    """
    display_name = clean_pokemon_name(name)
    pokemon_key = normalize_pokemon_label(display_name)
    if not pokemon_key or pokemon_key == "pokemon":
        return False, None

    hint_token = normalize_hint_token(display_name)
    category = _classify_dictionary_category(pokemon_key, hint_token, basic_hint_tokens=basic_hint_tokens)
    clean_url = str(img_url or "").strip()
    clean_hash = str(dhash or "").strip()
    clean_details = str(details or "").strip()[:500]

    with _DICTIONARY_LOCK:
        existing = _DICTIONARY_CACHE.get(pokemon_key)
        is_new_species = existing is None and category != "basic_missed"
        prev_count = int(existing.get("miss_count", 0) or 0) if existing else 0
        entry = {
            "pokemon_key": pokemon_key,
            "display_name": display_name,
            "hint_token": hint_token,
            "rarity": str(rarity or "COMMON").upper(),
            "category": category,
            "source": str(source or "fled"),
            "miss_count": prev_count + 1,
            "last_image_url": clean_url or (existing.get("last_image_url", "") if existing else ""),
            "last_dhash": clean_hash or (existing.get("last_dhash", "") if existing else ""),
            "details": clean_details or (existing.get("details", "") if existing else ""),
        }
        _DICTIONARY_CACHE[pokemon_key] = entry

    persisted = False
    try:
        store = get_supabase_store()
        if store.is_configured():
            persisted = True
            run_async_sync(store.upsert_dictionary_entry, dict(entry))
    except Exception:
        persisted = False

    out_entry = dict(entry)
    out_entry["persisted"] = persisted
    return is_new_species, out_entry


def get_supabase_store():
    """Returns a configured SupabaseStore instance from current env/config."""
    return SupabaseStore()


_SYNC_QUEUE = None
_SYNC_WORKER_STARTED = False
_REAL_THREAD = threading.Thread


def _ensure_sync_worker():
    global _SYNC_QUEUE, _SYNC_WORKER_STARTED
    if _SYNC_WORKER_STARTED:
        return
    with _SYNC_LOCK:
        if _SYNC_WORKER_STARTED:
            return
        import queue
        _SYNC_QUEUE = queue.SimpleQueue()

        def _worker():
            while True:
                task = _SYNC_QUEUE.get()
                if task is None:
                    continue
                fn, args, kwargs = task
                try:
                    fn(*args, **kwargs)
                except Exception:
                    pass

        _REAL_THREAD(target=_worker, daemon=True).start()
        _SYNC_WORKER_STARTED = True


def run_async_sync(fn, *args, **kwargs):
    """Queues Supabase sync operations sequentially in FIFO order to prevent out-of-order overwrites."""
    _ensure_sync_worker()
    _SYNC_QUEUE.put((fn, args, kwargs))


def sync_startup_state():
    """
    Pulls persisted state from Supabase (`zeus_*`) into local files on boot so crash/restart
    resumes seamlessly right where DARK ZEUS left off.
    """
    store = get_supabase_store()
    if not store.is_configured():
        return False

    if store.access_token:
        ensure_zeus_schema(store.access_token, supabase_url=store.url)

    # 1. Merge remote config + seed local config.txt keys if present (config.txt not required in Supabase mode)
    from utils import invalidate_remote_config_cache, set_cached_remote_config

    invalidate_remote_config_cache()
    remote_cfg = {k: v for k, v in store.pull_config().items() if k not in _CONFIG_SKIP_KEYS}
    local_cfg = {k: v for k, v in read_local_config().items() if k not in _CONFIG_SKIP_KEYS}
    placeholders = {"", "YOUR_TOKEN_HERE", "YOUR_DISCORD_USER_TOKEN"}
    if remote_cfg:
        merged = dict(remote_cfg)
        for k, v in local_cfg.items():
            # Supabase zeus_config is authoritative on restart/crash; only fill placeholders if missing
            if k and (k not in merged or (k == "token" and merged.get(k, "") in placeholders)) and v not in placeholders:
                merged[k] = v
        for num_key in ("spam_sent_count", "last_balance_check"):
            try:
                lv = int(float(local_cfg.get(num_key, "0") or 0))
                rv = int(float(remote_cfg.get(num_key, "0") or 0))
                if lv > rv:
                    merged[num_key] = str(lv)
            except (ValueError, TypeError):
                pass
        set_cached_remote_config(merged)
        missing_in_remote = {
            k: v for k, v in merged.items()
            if k not in _CONFIG_SKIP_KEYS and remote_cfg.get(k) != v
        }
        if missing_in_remote:
            store.push_config(missing_in_remote)
    elif local_cfg:
        set_cached_remote_config(local_cfg)
        store.push_config(local_cfg)

    # 2. Restore visual memory (`zeus_visual_memory` <-> `learned_pokemon.json`)
    try:
        import visual_memory
        remote_mem = store.pull_visual_memory()
        local_mem = visual_memory.load_learned_db()
        if remote_mem:
            combined = dict(remote_mem)
            combined.update(local_mem)
            tmp = visual_memory.DEFAULT_DB_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(combined, f, indent=2)
            os.replace(tmp, visual_memory.DEFAULT_DB_PATH)
        for dh, name in local_mem.items():
            if dh not in remote_mem:
                store.push_visual_memory(dh, name)
    except Exception:
        pass

    # 3. Restore advanced uncaught Pokemon dictionary (`zeus_dictionary`)
    try:
        remote_dict = store.pull_dictionary(limit=2000)
        if isinstance(remote_dict, list) and remote_dict:
            seed_dictionary_cache(remote_dict)
    except Exception:
        pass

    # 4. Restore runtime logs (and optional history only when SUPABASE_SYNC_HISTORY=true; history.json is primary)
    try:
        import web_server
        if is_history_supabase_enabled():
            remote_hist = store.pull_history(limit=1000)
            if remote_hist and not web_server.STRUCTURED_LOGS:
                web_server.STRUCTURED_LOGS[:] = remote_hist
                web_server.save_history()
            elif web_server.STRUCTURED_LOGS and not remote_hist:
                store.push_history_batch(list(reversed(web_server.STRUCTURED_LOGS)))

        remote_logs = store.pull_logs(limit=200)
        if remote_logs:
            existing_set = {(l.get("time"), l.get("msg")) for l in web_server.LOGS}
            for item in remote_logs:
                if (item.get("time"), item.get("msg")) not in existing_set:
                    web_server.LOGS.append(item)
            if len(web_server.LOGS) > 1000:
                web_server.LOGS[:] = web_server.LOGS[-1000:]
        elif web_server.LOGS:
            for item in web_server.LOGS[-50:]:
                store.push_log(item.get("time", ""), item.get("msg", ""), "INFO")
    except Exception:
        pass

    try:
        store.load_runtime_state("default")
    except Exception:
        pass

    return True
