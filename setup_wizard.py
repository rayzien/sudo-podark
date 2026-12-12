"""
setup_wizard.py — Zero-dependency interactive setup wizard for DARK ZEUS.
Runs cleanly on fresh Python installs (stdlib only) via setup_and_run.bat or `python main.py --setup`.
Supports both Supabase-first mode (.env only, no config.txt needed) and local config.txt mode.
"""
import json
import os
import sys
import urllib.error
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.join(BASE_DIR, ".env")
CONFIG_PATH = os.path.join(BASE_DIR, "config.txt")
SUPABASE_ENV_KEYS = ("SUPABASE_URL", "SUPABASE_KEY", "SUPABASE_ACCESS_TOKEN", "SUPABASE_ENABLED")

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


def _ask(prompt, default=""):
    suffix = f" [{default}]" if default else ""
    try:
        ans = input(f"{prompt}{suffix}: ").strip()
    except EOFError:
        return default
    return ans if ans else default


def _ask_yes_no(prompt, default=False):
    hint = "Y/n" if default else "y/N"
    try:
        ans = input(f"{prompt} [{hint}]: ").strip().lower()
    except EOFError:
        return default
    if not ans:
        return default
    return ans in ("y", "yes", "1", "true")


def read_env_file(path=None):
    target = path or ENV_PATH
    data = {}
    if os.path.exists(target):
        with open(target, "r", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s and not s.startswith("#") and "=" in s:
                    k, v = s.split("=", 1)
                    data[k.strip()] = v.strip()
    return data


def write_env_file(updates, path=None):
    target = path or ENV_PATH
    cur = read_env_file(target)
    cur.update({k: str(v) for k, v in updates.items() if k})
    with open(target, "w", encoding="utf-8") as f:
        for k, v in cur.items():
            f.write(f"{k}={v}\n")


def _extract_ref(url):
    from urllib.parse import urlparse
    host = urlparse((url or "").strip()).netloc
    return host.split(".")[0] if host else ""


def ensure_supabase_tables(url, key, access_token=""):
    if access_token and url:
        ref = _extract_ref(url)
        if ref:
            req = urllib.request.Request(
                f"https://api.supabase.com/v1/projects/{ref}/database/query",
                data=json.dumps({"query": SCHEMA_SQL}).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {access_token.strip()}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    if resp.status not in (200, 201):
                        return False, f"Schema HTTP {resp.status}"
            except Exception as e:
                return False, f"Schema error: {e}"

    req = urllib.request.Request(
        f"{url.rstrip('/')}/rest/v1/zeus_config?select=key&limit=1",
        headers={
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status == 200, f"HTTP {resp.status}"
    except urllib.error.HTTPError as he:
        return False, f"HTTP {he.code}: {he.read().decode('utf-8', 'ignore')[:160]}"
    except Exception as e:
        return False, str(e)


def push_config_to_supabase(url, key, cfg_dict):
    payload = [{"key": str(k), "value": str(v)} for k, v in cfg_dict.items() if k and not k.startswith("supabase_")]
    if not payload:
        return True
    req = urllib.request.Request(
        f"{url.rstrip('/')}/rest/v1/zeus_config",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates,return=minimal",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            return resp.status in (200, 201, 204)
    except Exception as e:
        print(f"[DARK ZEUS] Supabase push error: {e}")
        return False


def pull_config_from_supabase(url, key):
    req = urllib.request.Request(
        f"{url.rstrip('/')}/rest/v1/zeus_config?select=key,value",
        headers={
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status == 200:
                rows = json.loads(resp.read().decode("utf-8"))
                return {str(r["key"]): str(r.get("value", "")) for r in rows if r.get("key")}
    except Exception:
        pass
    return {}


def _read_local_config():
    cfg = {}
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s and not s.startswith("#") and "=" in s:
                    k, v = s.split("=", 1)
                    if not k.strip().startswith("supabase_"):
                        cfg[k.strip()] = v.strip()
    return cfg


def _write_local_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        for k, v in cfg.items():
            if not k.startswith("supabase_"):
                f.write(f"{k}={v}\n")


def run_interactive_setup():
    print("\n============================================================")
    print("  DARK ZEUS (rayzien/darkZeus) - INTERACTIVE SETUP WIZARD")
    print("============================================================\n")

    existing_env = read_env_file()
    existing_local = _read_local_config()
    cur_sb_url = existing_env.get("SUPABASE_URL", "") or os.environ.get("SUPABASE_URL", "")
    cur_sb_key = existing_env.get("SUPABASE_KEY", "") or os.environ.get("SUPABASE_KEY", "")
    cur_sb_pat = existing_env.get("SUPABASE_ACCESS_TOKEN", "") or os.environ.get("SUPABASE_ACCESS_TOKEN", "")

    print("Choose configuration backend:")
    print("  [1] Supabase Cloud (.env stores Supabase credentials only; NO config.txt required)")
    print("  [2] Local File (config.txt only; no Supabase database needed)")
    default_choice = "1" if (cur_sb_url and cur_sb_key) else "2"
    mode = _ask("Select mode (1 or 2)", default_choice)

    use_supabase = (mode == "1")
    sb_url = ""
    sb_key = ""
    base_cfg = {}

    if use_supabase:
        print("\n--- Step 1: Supabase Credentials (saved to .env only) ---")
        sb_url = _ask("Supabase URL (e.g. https://xxxx.supabase.co)", cur_sb_url)
        sb_key = _ask("Supabase Service Role / Secret Key (sb_secret_...)", cur_sb_key)
        sb_pat = _ask("Supabase Personal Access Token (optional, sbp_... for auto-tables)", cur_sb_pat)

        if not sb_url or not sb_key:
            print("[!] Supabase URL and Key are required for Mode 1. Falling back to local config.txt.")
            use_supabase = False
        else:
            write_env_file({
                "SUPABASE_URL": sb_url,
                "SUPABASE_KEY": sb_key,
                "SUPABASE_ACCESS_TOKEN": sb_pat,
                "SUPABASE_ENABLED": "true",
            })
            ok, detail = ensure_supabase_tables(sb_url, sb_key, sb_pat)
            if ok:
                print(f"[OK] Supabase connected and zeus_* tables verified ({detail}).")
                base_cfg = pull_config_from_supabase(sb_url, sb_key)
            else:
                print(f"[WARN] Supabase check returned: {detail}")
                base_cfg = dict(existing_local)
            if not base_cfg and existing_local:
                base_cfg = dict(existing_local)

    if not use_supabase:
        base_cfg = dict(existing_local)

    cur_tok = base_cfg.get("token", "")
    if cur_tok in ("YOUR_TOKEN_HERE", "YOUR_DISCORD_USER_TOKEN"):
        cur_tok = ""
    cur_chan = base_cfg.get("pokemon_channel", "")
    cur_listener = base_cfg.get("listener_id", "self") or "self"
    cur_prefix = base_cfg.get("prefix", ".") or "."
    cur_hf = base_cfg.get("huggingface_token", "")
    cur_spam = base_cfg.get("spam_enabled", "false") == "true"
    cur_spam_msg = base_cfg.get("spam_custom_message", "sup") or "sup"
    cur_spam_delay = base_cfg.get("spam_delay", "45.0") or "45.0"

    print("\n--- Step 2: Discord & Autocatcher Settings ---")
    tok_hint = f"(current: {cur_tok[:6]}...{cur_tok[-4:]})" if len(cur_tok) > 10 else ""
    new_tok = _ask(f"Discord User Token {tok_hint}".strip(), cur_tok)
    if new_tok:
        base_cfg["token"] = new_tok
        base_cfg.setdefault("token_status", "enabled")

    acc_idx = 2
    while _ask_yes_no(f"Add/configure Discord Account #{acc_idx}?", default=False):
        t_key = f"token{acc_idx}"
        c_key = f"pokemon_channel{acc_idx}"
        extra_tok = _ask(f"Discord Token for Account #{acc_idx}", base_cfg.get(t_key, ""))
        if extra_tok:
            base_cfg[t_key] = extra_tok
            base_cfg[f"token_status{acc_idx}"] = "enabled"
            extra_ch = _ask(f"Target Channel ID(s) for Account #{acc_idx}", base_cfg.get(c_key, ""))
            base_cfg[c_key] = extra_ch
        acc_idx += 1

    base_cfg["pokemon_channel"] = _ask("Target Channel ID(s) (comma-separated, blank for all)", cur_chan)
    base_cfg["listener_id"] = _ask("Authorized Listener UID(s) (comma-separated, e.g. self,123456)", cur_listener)
    base_cfg["prefix"] = _ask("Command Prefix", cur_prefix) or "."
    base_cfg["huggingface_token"] = _ask("Hugging Face Token (optional fallback, hf_...)", cur_hf)
    base_cfg["catch_enabled"] = "true" if _ask_yes_no("Enable Pokemon Autocatcher?", default=True) else "false"
    base_cfg.setdefault("image_catch_enabled", "true")
    base_cfg.setdefault("notifications_enabled", "true")
    base_cfg.setdefault("huggingface_model", "skshmjn/Pokemon-classifier-gen9-1025")

    enable_spam = _ask_yes_no("Enable Auto-Spammer?", default=cur_spam)
    base_cfg["spam_enabled"] = "true" if enable_spam else "false"
    if enable_spam:
        base_cfg["spam_custom_message"] = _ask("Spammer Message", cur_spam_msg)
        base_cfg["spam_delay"] = _ask("Delay Between Messages (seconds)", cur_spam_delay)
        base_cfg.setdefault("spam_infinity", "true")
        base_cfg.setdefault("spam_count", "0")

    if use_supabase and sb_url and sb_key:
        ok_push = push_config_to_supabase(sb_url, sb_key, base_cfg)
        print(f"[OK] Saved credentials to .env and pushed all bot config to Supabase zeus_config ({ok_push}).")
        print("[OK] No config.txt needed in Supabase mode.")
    else:
        _write_local_config(base_cfg)
        print(f"[OK] Saved local configuration to {CONFIG_PATH}.")

    print("\nSetup complete! Starting DARK ZEUS...\n")
    return True


if __name__ == "__main__":
    run_interactive_setup()
