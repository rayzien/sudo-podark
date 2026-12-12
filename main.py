import os
import shutil
import socket
import subprocess
import sys
import threading
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_NAME = os.getenv("PROJECT_NAME", "DARK ZEUS")

DEFAULT_CONFIG_TEMPLATE = """# --- DARK ZEUS CONFIGURATION ---

# 1. Credentials
token=YOUR_DISCORD_USER_TOKEN
token_status=enabled
listener_id=self
prefix=.

# 2. Autocatcher Settings
catch_enabled=true
image_catch_enabled=true
pokemon_channel=

# 3. AI Vision Settings
huggingface_token=
huggingface_model=skshmjn/Pokemon-classifier-gen9-1025

# 4. Spammer / Trigger Settings (Optional)
spam_enabled=false
spam_channel_id=
spam_delay=45.0

# 5. Alerts
notifications_enabled=true

# 6. Optional Supabase Persistence & Crash Recovery
# Store SUPABASE_URL and SUPABASE_KEY in .env (locally) or Render Environment Variables (cloud)
"""


def is_termux():
    """Returns True when running inside Termux on Android."""
    return bool(os.environ.get("TERMUX_VERSION")) or "com.termux" in os.environ.get("PREFIX", "")


def is_container_env():
    """Returns True inside Docker or Render cloud deployments."""
    return os.environ.get("DOCKER") == "1" or os.environ.get("RENDER", "").lower() == "true"


def get_venv_python(venv_dir=None):
    """Returns the platform-specific Python executable inside .venv."""
    target_dir = venv_dir or os.path.join(BASE_DIR, ".venv")
    if os.name == "nt":
        return os.path.join(target_dir, "Scripts", "python.exe")
    return os.path.join(target_dir, "bin", "python")


def should_bootstrap_venv():
    """Returns True when main.py should create/sync .venv and re-exec inside it."""
    if is_container_env():
        return False
    if os.environ.get("DARK_BOOTSTRAPPED") == "1" or os.environ.get("DARK_WORKER") == "1":
        return False
    if sys.prefix != getattr(sys, "base_prefix", sys.prefix):
        return False
    return True


def build_bootstrap_install_plan():
    """Builds OS/platform-aware dependency installation plan for .venv bootstrap."""
    if is_termux():
        return {
            "use_system_site_packages": True,
            "install_pytorch": False,
            "termux_pkg_packages": ["python-pillow", "python-numpy", "libjpeg-turbo", "zlib"],
            "pip_packages": [
                "requests==2.31.0",
                "python-dotenv==1.0.0",
                "discum",
                "aiohttp",
                "watchdog",
            ],
        }
    return {
        "use_system_site_packages": False,
        "install_pytorch": True,
        "termux_pkg_packages": [],
        "pip_packages": [
            "requests==2.31.0",
            "python-dotenv==1.0.0",
            "Pillow",
            "discum",
            "aiohttp",
            "watchdog",
            "onnxruntime",
            "numpy",
        ],
    }


def hydrate_config_from_env(config_path=None):
    """Hydrates Discord/HF/Render settings from env vars into active config (keeps Supabase creds .env-only)."""
    from utils import _is_supabase_env_active, read_config, write_config

    target_path = config_path or os.path.join(BASE_DIR, "config.txt")
    cfg = {}
    if config_path is not None and os.path.exists(target_path):
        try:
            with open(target_path, "r", encoding="utf-8") as f:
                for line in f:
                    s = line.strip()
                    if s and not s.startswith("#") and "=" in s:
                        k, v = s.split("=", 1)
                        cfg[k.strip()] = v.strip()
        except Exception:
            cfg = {}
    elif config_path is None:
        cfg = read_config()

    updates = {}
    placeholders = {"", "YOUR_TOKEN_HERE", "YOUR_DISCORD_USER_TOKEN"}

    env_mappings = [
        ("token", ["DISCORD_TOKEN", "TOKEN"], True),
        ("pokemon_channel", ["POKEMON_CHANNEL"], True),
        ("listener_id", ["LISTENER_ID"], False),
        ("prefix", ["PREFIX"], False),
        ("huggingface_token", ["HF_TOKEN", "HUGGINGFACE_TOKEN"], True),
        ("huggingface_model", ["HUGGINGFACE_MODEL"], True),
    ]

    for cfg_key, env_names, fill_when_empty_only in env_mappings:
        env_val = ""
        for ename in env_names:
            candidate = os.environ.get(ename, "").strip()
            if candidate:
                env_val = candidate
                break
        if not env_val:
            continue
        cur_val = str(cfg.get(cfg_key, "") or "").strip()
        if fill_when_empty_only:
            if cur_val in placeholders or (cfg_key == "huggingface_model" and not cur_val):
                updates[cfg_key] = env_val
        elif cfg_key == "listener_id":
            if cur_val in ("", "self") and env_val != cur_val:
                updates[cfg_key] = env_val
        elif cfg_key not in cfg or not cur_val:
            updates[cfg_key] = env_val

    for url_env in ("RENDER_EXTERNAL_URL", "DASHBOARD_URL", "PUBLIC_URL"):
        ext_url = os.environ.get(url_env, "").strip().rstrip("/")
        if ext_url:
            updates["dashboard_url"] = ext_url
            break

    if updates:
        if config_path:
            merged = dict(cfg)
            merged.update(updates)
            with open(config_path, "w", encoding="utf-8") as f:
                for k, v in merged.items():
                    f.write(f"{k}={v}\n")
        else:
            write_config(updates)
    return updates


def ensure_default_config(config_path=None):
    """Creates a starter config.txt only when local mode is used (not needed when Supabase .env is configured)."""
    if config_path is None:
        try:
            from utils import _is_supabase_env_active
            if _is_supabase_env_active():
                return False
        except Exception:
            pass
    target = config_path or os.path.join(BASE_DIR, "config.txt")
    if os.path.exists(target):
        return False
    with open(target, "w", encoding="utf-8") as f:
        f.write(DEFAULT_CONFIG_TEMPLATE)
    return True


def _is_port_busy(port):
    """Checks whether a TCP port is currently occupied."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.25)
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            return True
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as binder:
        try:
            binder.bind(("0.0.0.0", port))
            return False
        except OSError:
            return True


def find_available_port(preferred_port=8080, max_tries=20):
    """Returns preferred_port if free, otherwise the next available port."""
    for offset in range(max_tries):
        candidate = preferred_port + offset
        if not _is_port_busy(candidate):
            return candidate
    return preferred_port


def should_open_browser():
    """Returns True on desktop GUI sessions; False on Termux, containers, or headless Linux."""
    if is_container_env() or is_termux():
        return False
    if os.environ.get("DARK_NO_BROWSER") == "1":
        return False
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        return False
    return True


def _venv_has_modules(venv_py, modules):
    """Checks whether all given module names can be imported by venv_py."""
    check_code = "import " + ", ".join(modules)
    res = subprocess.run(
        [venv_py, "-c", check_code],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return res.returncode == 0


def _install_packages(venv_py, packages, extra_index_url=None):
    """Installs pip packages into venv_py using uv if present, falling back to pip."""
    if not packages:
        return True
    uv_bin = shutil.which("uv")
    env = os.environ.copy()
    env.setdefault("UV_HTTP_TIMEOUT", "300")

    if uv_bin:
        cmd = [uv_bin, "pip", "install", "--python", venv_py]
        if extra_index_url:
            cmd.extend(["--index-strategy", "unsafe-best-match", "--extra-index-url", extra_index_url])
        cmd.extend(packages)
        if subprocess.run(cmd, env=env).returncode == 0:
            return True

    pip_cmd = [venv_py, "-m", "pip", "install"]
    if extra_index_url:
        pip_cmd.extend(["--extra-index-url", extra_index_url])
    pip_cmd.extend(packages)
    return subprocess.run(pip_cmd, env=env).returncode == 0


def bootstrap_and_reexec():
    """Ensures .venv + dependencies exist on first run and re-execs inside .venv."""
    venv_dir = os.path.join(BASE_DIR, ".venv")
    venv_py = get_venv_python(venv_dir)
    plan = build_bootstrap_install_plan()

    if is_termux() and shutil.which("pkg"):
        if not os.path.exists(venv_py):
            print(f"[{PROJECT_NAME}] Termux detected. Installing native Python packages via pkg...")
            subprocess.run(["pkg", "install", "-y"] + plan["termux_pkg_packages"], check=False)
            subprocess.run(["pkg", "install", "-y", "python-onnxruntime"], check=False)

    if not os.path.exists(venv_py):
        print(f"[{PROJECT_NAME}] Creating isolated virtual environment at .venv...")
        uv_bin = shutil.which("uv")
        created = False
        if uv_bin:
            cmd = [uv_bin, "venv", "--seed", "--python", sys.executable, venv_dir]
            if plan["use_system_site_packages"]:
                cmd.append("--system-site-packages")
            created = subprocess.run(cmd).returncode == 0
        if not created:
            cmd = [sys.executable, "-m", "venv", venv_dir]
            if plan["use_system_site_packages"]:
                cmd.append("--system-site-packages")
            subprocess.run(cmd, check=True)

    core_imports = ["requests", "dotenv", "discum", "aiohttp", "watchdog"]
    if not is_termux():
        core_imports.extend(["PIL", "onnxruntime", "numpy"])

    if not _venv_has_modules(venv_py, core_imports):
        print(f"[{PROJECT_NAME}] Installing required dependencies into .venv...")
        ok = _install_packages(venv_py, plan["pip_packages"])
        if not ok:
            print(f"[{PROJECT_NAME}] [!] Failed to install core dependencies automatically.")
            sys.exit(1)

    if plan["install_pytorch"] and not _venv_has_modules(venv_py, ["torch", "transformers", "safetensors"]):
        print(f"[{PROJECT_NAME}] Installing local PyTorch + Transformers (CPU) into .venv...")
        ok = _install_packages(
            venv_py,
            ["torch", "transformers", "safetensors"],
            extra_index_url="https://download.pytorch.org/whl/cpu",
        )
        if not ok:
            print(f"[{PROJECT_NAME}] [WARN] PyTorch install failed; falling back to ONNX/hint engine.")

    env = os.environ.copy()
    env["DARK_BOOTSTRAPPED"] = "1"
    raise SystemExit(subprocess.call([venv_py] + sys.argv, env=env))


def _configure_console():
    """Enables ANSI colors cleanly on Windows without failing on Linux/Termux."""
    if os.name == "nt":
        os.system("color")
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass


_configure_console()

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE_DIR, ".env"))
except ImportError:
    pass

PROJECT_NAME = os.getenv("PROJECT_NAME", "DARK ZEUS")

try:
    from watchdog.observers import Observer
    from watchdog.events import FileSystemEventHandler
    WATCHDOG_INSTALLED = True
except ImportError:
    WATCHDOG_INSTALLED = False

try:
    import requests
    import discum
    DEPENDENCIES_INSTALLED = True
except ImportError as e:
    DEPENDENCIES_INSTALLED = False
    DEPENDENCY_ERROR = e

if DEPENDENCIES_INSTALLED:
    import utility_controller
    import i_catch
    import spawner
    import interaction_handler
    import web_server


def run_supervisor():
    print(r"""
    ██████╗  █████╗ ██████╗ ██╗  ██╗    ███████╗███████╗██╗   ██╗███████╗
    ██╔══██╗██╔══██╗██╔══██╗██║ ██╔╝    ╚══███╔╝██╔════╝██║   ██║██╔════╝
    ██║  ██║███████║██████╔╝█████╔╝       ███╔╝ █████╗  ██║   ██║███████╗
    ██║  ██║██╔══██║██╔══██╗██╔═██╗      ███╔╝  ██╔══╝  ██║   ██║╚════██║
    ██████╔╝██║  ██║██║  ██║██║  ██╗    ███████╗███████╗╚██████╔╝███████║
    ╚═════╝ ╚═╝  ╚═╝╚═╝  ╚═╝╚═╝  ╚═╝    ╚══════╝╚══════╝ ╚═════╝ ╚══════╝
    """)
    print(f"[{PROJECT_NAME}] SYSTEM OVERRIDE INITIATED... developed by rayzien")

    if not WATCHDOG_INSTALLED:
        print(f"[{PROJECT_NAME}] Watchdog unavailable; starting worker directly.")
        main_worker()
        return

    print(f"[{PROJECT_NAME}] SUPERVISOR MODE: Watchdog is actively monitoring files for seamless updates.")

    class Reloader(FileSystemEventHandler):
        def __init__(self):
            self.process = None
            self.last_reload = time.time()
            self.start_worker()

        def _kill_process_tree(self, proc):
            if not proc:
                return
            try:
                if proc.poll() is None:
                    if os.name == "nt":
                        subprocess.run(
                            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            check=False,
                        )
                    else:
                        proc.terminate()
                    proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

        def start_worker(self):
            env = os.environ.copy()
            env["DARK_WORKER"] = "1"
            env["DARK_BOOTSTRAPPED"] = "1"
            self.process = subprocess.Popen([sys.executable, __file__], env=env)

        def restart_worker(self):
            self._kill_process_tree(self.process)
            self.start_worker()

        def on_modified(self, event):
            norm = os.path.normpath(event.src_path)
            ignored = (f"{os.sep}.venv{os.sep}", f"{os.sep}.git{os.sep}", f"{os.sep}__pycache__{os.sep}", f"{os.sep}models{os.sep}")
            if any(part in norm for part in ignored):
                return
            if norm.endswith(".py") and time.time() - self.last_reload > 2.0:
                print(f"\n[{PROJECT_NAME}] WATCHDOG: File {os.path.basename(norm)} changed. Seamlessly applying updates...")
                self.last_reload = time.time()
                self.restart_worker()

    handler = Reloader()
    observer = Observer()
    observer.schedule(handler, path=BASE_DIR, recursive=True)
    observer.start()

    try:
        while True:
            if handler.process and handler.process.poll() is not None:
                print(f"[{PROJECT_NAME}] [ALWAYS-ON] Worker exited (code {handler.process.returncode}); restarting...")
                handler.start_worker()
            time.sleep(2)
    except KeyboardInterrupt:
        print(f"\n[{PROJECT_NAME}] SHUTDOWN SIGNAL RECEIVED.")
        observer.stop()
        handler._kill_process_tree(handler.process)
    observer.join()


ACTIVE_INSTANCES = {}  # slot_key -> {"token": str, "stop_event": Event, "bot": Any, "thread": Thread}
INSTANCES_LOCK = threading.Lock()
RECONCILE_EVENT = threading.Event()
_WAITING_LOGGED = {"done": False}


def collect_account_slots(cfg):
    """Extracts ordered enabled Discord token slots (`token`, `token2`, ...) from config."""
    def _sort_key(item):
        k = item[0]
        suf = k[len("token"):]
        return int(suf) if suf.isdigit() else 1

    slots = {}
    seen_vals = set()
    for k, v in sorted((cfg or {}).items(), key=_sort_key):
        if k.startswith("token") and not k.startswith("token_status") and isinstance(v, str):
            val = v.strip()
            if val and val not in ("YOUR_TOKEN_HERE", "YOUR_DISCORD_USER_TOKEN") and val not in seen_vals:
                status_key = "token_status" + k[len("token"):]
                if str(cfg.get(status_key, "enabled") or "enabled").strip().lower() == "enabled":
                    slots[k] = val
                    seen_vals.add(val)
    return slots


def _stop_slot_instance(slot_key, rec):
    import web_server
    try:
        rec["stop_event"].set()
        bot_obj = rec.get("bot")
        if bot_obj is not None and hasattr(bot_obj, "gateway"):
            try:
                bot_obj.gateway.close()
            except Exception:
                pass
        web_server.add_log(f"[REAL-TIME ACCOUNTS] Stopped account slot '{slot_key}' without restart.")
    except Exception:
        pass


def _start_slot_instance(slot_key, token, stop_event, instance_rec):
    import discum
    import i_catch
    import spawner
    import utility_controller
    import web_server
    from interaction_handler import interaction_handler

    backoff = 5
    while not stop_event.is_set():
        bot = None
        try:
            web_server.add_log(f"Booting node [{slot_key}]: {token[:10]}...")
            bot = discum.Client(token=token, log=False)
            instance_rec["bot"] = bot

            if slot_key == "token":
                interaction_handler.set_bot(bot)
            utility_controller.setup(bot, token, stop_event=stop_event)
            i_catch.setup(bot, token, stop_event=stop_event)
            spawner.setup(bot, token, stop_event=stop_event)

            web_server.add_log(f"Node [{slot_key}] {token[:10]} SECURED AND ONLINE.")
            bot.gateway.run()
            if stop_event.is_set():
                break
            web_server.add_log(f"Node [{slot_key}] {token[:10]} gateway disconnected; reconnecting in {backoff}s...")
        except Exception as e:
            if stop_event.is_set():
                break
            web_server.add_log(f"NODE CRASHED ([{slot_key}] {token[:10]}): {e} — reconnecting in {backoff}s...")
        if stop_event.wait(timeout=backoff):
            break
        backoff = min(backoff * 2, 30)


def reconcile_account_instances(starter_fn=None):
    """Synchronizes live Discord worker threads with the latest active account config without restart."""
    import web_server

    target_starter = starter_fn or _start_slot_instance
    cfg_now = web_server.read_config()
    desired = collect_account_slots(cfg_now)
    with INSTANCES_LOCK:
        # Stop removed, disabled, or edited tokens
        for existing_slot in list(ACTIVE_INSTANCES.keys()):
            rec = ACTIVE_INSTANCES[existing_slot]
            if existing_slot not in desired or desired[existing_slot] != rec["token"]:
                _stop_slot_instance(existing_slot, rec)
                ACTIVE_INSTANCES.pop(existing_slot, None)

        # Hot-start newly added or re-enabled tokens
        for slot_key, tok in desired.items():
            if slot_key not in ACTIVE_INSTANCES:
                ev = threading.Event()
                rec = {"token": tok, "stop_event": ev, "bot": None, "thread": None}
                thr = threading.Thread(target=target_starter, args=(slot_key, tok, ev, rec), daemon=True)
                rec["thread"] = thr
                ACTIVE_INSTANCES[slot_key] = rec
                web_server.add_log(f"[REAL-TIME ACCOUNTS] Hot-launching account slot '{slot_key}'...")
                thr.start()

        if not ACTIVE_INSTANCES and not _WAITING_LOGGED["done"]:
            web_server.add_log("No valid token configured or all accounts are on HOLD! Add/enable accounts in Profiles or Supabase zeus_config.")
            print(f"[{PROJECT_NAME}] Waiting for active account token in Profiles / Supabase zeus_config...")
            _WAITING_LOGGED["done"] = True
        elif ACTIVE_INSTANCES:
            _WAITING_LOGGED["done"] = False


def main_worker():
    _configure_console()
    os.chdir(BASE_DIR)

    if not DEPENDENCIES_INSTALLED:
        print(f"[!] CRITICAL: Missing dependency: {DEPENDENCY_ERROR}")
        print("[!] Run `python main.py` (outside worker mode) or install requirements.txt.")
        sys.exit(1)

    try:
        from utils import patch_discum_nonce
        patch_discum_nonce()
    except Exception:
        pass

    import web_server

    if DEPENDENCIES_INSTALLED:
        web_server.install_terminal_sync()
        try:
            import supabase
            if supabase.sync_startup_state():
                web_server.add_log("[SUPABASE] Synced remote crash-recovery state from zeus_* tables.")
        except Exception as sb_err:
            print(f"[{PROJECT_NAME}] [SUPABASE] Startup sync skipped: {sb_err}")
        try:
            hydrate_config_from_env()
        except Exception as env_err:
            print(f"[{PROJECT_NAME}] [ENV] Hydration skipped: {env_err}")

    preferred_port = int(os.environ.get("PORT", 8080))
    http_port = preferred_port if is_container_env() else find_available_port(preferred_port)
    if http_port != preferred_port:
        print(f"[{PROJECT_NAME}] Port {preferred_port} is busy; using free port {http_port}.")
    web_server.start_server(port=http_port, open_browser=should_open_browser())

    config = web_server.read_config()
    print(f"[{PROJECT_NAME}] [CONFIG SYNCED] Successfully read active configuration.")

    try:
        from utils import register_token_reconcile_callback
        register_token_reconcile_callback(RECONCILE_EVENT.set)
    except Exception:
        pass

    initial_slots = collect_account_slots(config)
    if initial_slots:
        web_server.add_log(f"Detected {len(initial_slots)} active account(s). Launching Pokétwo engine instances...")
    reconcile_account_instances()

    try:
        while True:
            RECONCILE_EVENT.wait(timeout=4.0)
            RECONCILE_EVENT.clear()
            reconcile_account_instances()
    except KeyboardInterrupt:
        sys.exit(0)


_INSTANCE_LOCK_FH = None


def _acquire_supervisor_lock():
    """Prevents multiple duplicate DARK ZEUS supervisor trees from fighting over Discord/Pokécoins."""
    global _INSTANCE_LOCK_FH
    lock_path = os.path.join(BASE_DIR, ".dark_zeus.lock")
    try:
        fh = open(lock_path, "a+", encoding="utf-8")
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        fh.seek(0)
        fh.truncate()
        fh.write(str(os.getpid()))
        fh.flush()
        _INSTANCE_LOCK_FH = fh
        return True
    except OSError:
        return False
    except Exception:
        return True


if __name__ == "__main__":
    os.chdir(BASE_DIR)
    if "--setup" in sys.argv:
        import setup_wizard
        setup_wizard.run_interactive_setup()
        sys.argv = [a for a in sys.argv if a != "--setup"]
    if ensure_default_config():
        print(f"[{PROJECT_NAME}] Created starter config.txt — add your token in config.txt or via the dashboard.")
    if os.environ.get("DARK_WORKER") == "1":
        main_worker()
    else:
        if should_bootstrap_venv():
            bootstrap_and_reexec()
        if not _acquire_supervisor_lock():
            print(f"[{PROJECT_NAME}] Another supervisor instance is already running. Exiting duplicate launcher cleanly.")
            sys.exit(0)
        run_supervisor()
