import os
import json
import re
import sys
import time
import asyncio
import threading
import webbrowser
from aiohttp import web
from utils import read_config, _CONFIG_RW_LOCK, clean_pokemon_name

# SIGNATURE: DEPLOYED_BY_RAYZIEN_SECURE_HASH_8F3B92

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INDEX_FILE = os.path.join(BASE_DIR, "pages", "index.html")

WS_CLIENTS = set()
LOGS = []
HISTORY_FILE = os.path.join(BASE_DIR, "history.json")
_config_lock = _CONFIG_RW_LOCK
CURRENT_ENGINE_STATE = {"state": "reset", "image_url": "", "ts": 0.0}
ACTIVE_PORT = int(os.environ.get("PORT", 8080))
PUBLIC_DASHBOARD_URL = ""
_RENDER_URL_CACHE = {"url": "", "ts": 0.0}


def _fetch_render_service_url_live():
    """Fetches the live public service URL from Render API when RENDER_API_KEY + service info exist."""
    now = time.time()
    if _RENDER_URL_CACHE["url"] and now - _RENDER_URL_CACHE["ts"] < 120:
        return _RENDER_URL_CACHE["url"]

    api_key = os.environ.get("RENDER_API_KEY", "").strip()
    if not api_key:
        return ""
    service_id = os.environ.get("RENDER_SERVICE_ID", "").strip()
    service_name = os.environ.get("RENDER_SERVICE_NAME", "").strip()
    headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
    try:
        import requests
        if service_id:
            r = requests.get(f"https://api.render.com/v1/services/{service_id}", headers=headers, timeout=5)
            if r.status_code == 200:
                url = (r.json().get("serviceDetails") or {}).get("url", "").strip().rstrip("/")
                if url:
                    _RENDER_URL_CACHE.update({"url": url, "ts": now})
                    return url
        if service_name:
            r = requests.get("https://api.render.com/v1/services?limit=20", headers=headers, timeout=5)
            if r.status_code == 200:
                for item in r.json():
                    svc = item.get("service") if isinstance(item, dict) else item
                    if isinstance(svc, dict) and svc.get("name") == service_name:
                        url = (svc.get("serviceDetails") or {}).get("url", "").strip().rstrip("/")
                        if url:
                            _RENDER_URL_CACHE.update({"url": url, "ts": now})
                            return url
    except Exception:
        pass
    return ""


def get_dashboard_url(config=None):
    """Resolves the live Render / public / tunnel / local dashboard URL in real time."""
    cfg = config if isinstance(config, dict) else read_config()
    for env_key in ("RENDER_EXTERNAL_URL", "DASHBOARD_URL", "PUBLIC_URL"):
        val = os.environ.get(env_key, "").strip().rstrip("/")
        if val:
            return val
    render_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
    if render_host:
        return f"https://{render_host.rstrip('/')}"
    live_render = _fetch_render_service_url_live()
    if live_render:
        return live_render
    if PUBLIC_DASHBOARD_URL:
        return PUBLIC_DASHBOARD_URL
    cfg_url = str(cfg.get("dashboard_url", "") or "").strip().rstrip("/")
    if cfg_url:
        return cfg_url
    try:
        import requests
        ng = requests.get("http://127.0.0.1:4040/api/tunnels", timeout=0.4)
        if ng.status_code == 200:
            for tun in ng.json().get("tunnels", []):
                pub = (tun.get("public_url") or "").strip().rstrip("/")
                if pub.startswith("https://"):
                    return pub
    except Exception:
        pass
    port = ACTIVE_PORT or int(os.environ.get("PORT", 8080))
    return f"http://localhost:{port}"

def load_history():
    if os.path.exists(HISTORY_FILE):
        try:
            entries = []
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if not content:
                    return []
                raw_list = json.loads(content) if content.startswith("[") else []
                if not content.startswith("["):
                    for line in content.splitlines():
                        line_str = line.strip()
                        if line_str:
                            try:
                                raw_list.append(json.loads(line_str))
                            except Exception:
                                pass
                for item in raw_list:
                    if isinstance(item, dict):
                        item["name"] = clean_pokemon_name(item.get("name", "Pokemon"))
                        if item.get("learned_name"):
                            item["learned_name"] = clean_pokemon_name(item["learned_name"])
                        entries.append(item)
            return entries
        except Exception as e:
            print(f"[HISTORY] Error loading history: {e}")
    return []

def save_history():
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            for entry in STRUCTURED_LOGS:
                f.write(json.dumps(entry) + "\n")
    except Exception as e:
        print(f"[HISTORY] Error saving history: {e}")

STRUCTURED_LOGS = load_history()

_loop = None
_log_tls = threading.local()
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_RECENT_MANUAL_LOGS = []
_TERMINAL_SYNC_INSTALLED = False

def get_sf_time_str():
    from datetime import datetime, timezone, timedelta
    now_utc = datetime.now(timezone.utc)
    sf_time = now_utc - timedelta(hours=8)
    return sf_time.strftime("%H:%M:%S")

def _sync_supabase(method_name, *args):
    try:
        import supabase
        store = supabase.get_supabase_store()
        if store.is_configured():
            fn = getattr(store, method_name, None)
            if fn:
                supabase.run_async_sync(fn, *args)
    except Exception:
        pass

def add_log(msg, sync_remote=True):
    """Append a log entry and broadcast to all connected WebSocket clients."""
    clean_msg = _ANSI_RE.sub("", str(msg or "")).rstrip("\r\n")
    if not clean_msg:
        return
    t_str = get_sf_time_str()
    log_entry = {"time": t_str, "msg": clean_msg}
    LOGS.append(log_entry)
    if len(LOGS) > 1000:
        LOGS.pop(0)

    _RECENT_MANUAL_LOGS.append((time.time(), clean_msg))
    if len(_RECENT_MANUAL_LOGS) > 40:
        _RECENT_MANUAL_LOGS.pop(0)

    _broadcast(json.dumps({"type": "log", "data": log_entry}))
    if sync_remote:
        level = "ERROR" if any(k in clean_msg.upper() for k in ("ERROR", "FAIL", "CRASH", "ALERT")) else "INFO"
        _sync_supabase("push_log", t_str, clean_msg, level)

def clear_logs():
    global LOGS
    LOGS = []
    _broadcast(json.dumps({"type": "logs_cleared"}))
    _sync_supabase("clear_logs")

class _TerminalTeeStream:
    """Mirrors stdout/stderr terminal output cleanly into the live Web UI log stream."""

    def __init__(self, wrapped):
        self._wrapped = wrapped
        self._buf = ""

    def write(self, data):
        if self._wrapped:
            self._wrapped.write(data)
        if not data or getattr(_log_tls, "in_emit", False):
            return len(data) if data else 0
        self._buf += str(data)
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            clean = _ANSI_RE.sub("", line).strip()
            if not clean:
                continue
            now = time.time()
            if any((now - ts) < 1.0 and msg == clean for ts, msg in _RECENT_MANUAL_LOGS[-15:]):
                continue
            _log_tls.in_emit = True
            try:
                add_log(clean, sync_remote=True)
            finally:
                _log_tls.in_emit = False
        return len(data)

    def flush(self):
        if self._wrapped:
            self._wrapped.flush()

    def isatty(self):
        return bool(self._wrapped and getattr(self._wrapped, "isatty", lambda: False)())

    def __getattr__(self, item):
        return getattr(self._wrapped, item)

def install_terminal_sync():
    """Installs stdout/stderr tee so real terminal output syncs seamlessly with logs.html."""
    global _TERMINAL_SYNC_INSTALLED
    if _TERMINAL_SYNC_INSTALLED:
        return
    if not isinstance(sys.stdout, _TerminalTeeStream):
        sys.stdout = _TerminalTeeStream(sys.stdout)
    if not isinstance(sys.stderr, _TerminalTeeStream):
        sys.stderr = _TerminalTeeStream(sys.stderr)
    _TERMINAL_SYNC_INSTALLED = True

def add_log_structured(name, rarity, image_url="", details="", bot_source="POKETWO", status="success", learned_name=""):
    """Log a structured Pokétwo catch event and broadcast to clients."""
    t_str = get_sf_time_str()
    cleaned_name = clean_pokemon_name(name)
    cleaned_learned = clean_pokemon_name(learned_name) if learned_name else ""
    log_entry = {
        "time": t_str,
        "name": cleaned_name,
        "rarity": rarity,
        "image_url": image_url,
        "details": details,
        "bot_source": bot_source,
        "status": status
    }
    if learned_name:
        log_entry["learned_name"] = cleaned_learned
    STRUCTURED_LOGS.insert(0, log_entry) # Put new ones at the top
    if len(STRUCTURED_LOGS) > 1000:
        STRUCTURED_LOGS.pop()
        
    save_history()
    try:
        import supabase
        if supabase.is_history_supabase_enabled():
            _sync_supabase("push_history_entry", log_entry)
    except Exception:
        pass
    _broadcast(json.dumps({"type": "structured_log", "data": log_entry}))

def clear_history():
    global STRUCTURED_LOGS, CURRENT_ENGINE_STATE
    STRUCTURED_LOGS = []
    CURRENT_ENGINE_STATE = {"state": "reset", "image_url": "", "ts": 0.0}
    save_history()
    try:
        import supabase
        if supabase.is_history_supabase_enabled():
            _sync_supabase("clear_history")
    except Exception:
        pass
    _sync_supabase("save_runtime_state", "default", "reset", "", CURRENT_ENGINE_STATE)
    _broadcast(json.dumps({"type": "history_cleared"}))

def broadcast_engine_state(state, image_url=""):
    """Broadcast engine state to UI (detected, identified, catch_sent, caught, missed, reset)."""
    global CURRENT_ENGINE_STATE
    CURRENT_ENGINE_STATE = {"state": state, "image_url": image_url, "ts": time.time()}
    _sync_supabase("save_runtime_state", "default", state, image_url or "", CURRENT_ENGINE_STATE)
    _broadcast(json.dumps({"type": "engine_state", "data": state, "image_url": image_url}))

def broadcast_balance(coins, persist=True):
    """Broadcast Pokecoins balance to UI and optionally save to config atomically."""
    clean_val = str(coins)
    if persist:
        try:
            from utils import write_config as _u_write
            with _config_lock:
                _u_write({"pokecoins_balance": clean_val})
        except Exception:
            pass
    _broadcast(json.dumps({"type": "balance_update", "data": clean_val}))

def _broadcast(message):
    global _loop
    if _loop and WS_CLIENTS:
        try:
            asyncio.run_coroutine_threadsafe(_async_broadcast(message), _loop)
        except Exception:
            pass

async def _async_broadcast(message):
    global WS_CLIENTS
    disconnected = set()
    for ws in WS_CLIENTS.copy():
        try:
            await ws.send_str(message)
        except Exception:
            disconnected.add(ws)
    if disconnected:
        WS_CLIENTS -= disconnected

_SUPABASE_ENV_ONLY_KEYS = {"supabase_url", "supabase_key", "supabase_access_token", "supabase_enabled"}


def write_config(config_dict):
    """Save the updated configuration via utils (Supabase zeus_config when .env active, else config.txt).
    NOTE: Callers must hold _config_lock before calling this."""
    from utils import write_config as _utils_write_config, read_config as _utils_read_config

    sanitized = {k: v for k, v in (config_dict or {}).items() if k not in _SUPABASE_ENV_ONLY_KEYS}
    _utils_write_config(sanitized)
    _broadcast(json.dumps({"type": "config", "data": _utils_read_config()}))

# ── Watchdog — Monitor config.txt ────────────────────────────────────────────

def _start_watchdog():
    """Watch config.txt for changes and broadcast updates."""
    try:
        from watchdog.observers import Observer
        from watchdog.events import FileSystemEventHandler

        class ConfigWatcher(FileSystemEventHandler):
            def __init__(self):
                self._last_push = 0

            def on_modified(self, event):
                if event.src_path.replace("\\", "/").endswith("config.txt"):
                    now = time.time()
                    if now - self._last_push < 0.5:
                        return
                    self._last_push = now
                    time.sleep(0.1)
                    config = read_config()
                    _broadcast(json.dumps({"type": "config", "data": config}))

        observer = Observer()
        observer.schedule(ConfigWatcher(), BASE_DIR, recursive=False)
        observer.start()
        add_log("Watchdog monitoring config.txt for live changes.")
    except ImportError:
        add_log("WARNING: watchdog not installed. Live config reload disabled.")

# ── WebSocket Handler (aiohttp) ──────────────────────────────────────────────

async def ws_handler(request):
    """Handle WebSocket connections on /ws path."""
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    
    WS_CLIENTS.add(ws)
    add_log("Dashboard client connected. developed by rayzien (DARK ZEUS)")
    try:
        config = read_config()
        await ws.send_json({"type": "config", "data": config})
        await ws.send_json({"type": "logs", "data": LOGS[-200:]})
        await ws.send_json({"type": "structured_logs", "data": STRUCTURED_LOGS})
        await ws.send_json({"type": "balance_update", "data": config.get("pokecoins_balance", "0")})
        state_age = time.time() - CURRENT_ENGINE_STATE.get("ts", 0.0)
        cur_state = CURRENT_ENGINE_STATE.get("state")
        if cur_state in ("detected", "identified", "catch_sent") and state_age >= 15.0:
            CURRENT_ENGINE_STATE.update({"state": "reset", "image_url": "", "ts": 0.0})
        elif cur_state in ("caught", "missed") or (cur_state not in ("reset", "") and state_age < 15.0):
            await ws.send_json({
                "type": "engine_state",
                "data": cur_state,
                "image_url": CURRENT_ENGINE_STATE.get("image_url", ""),
            })

        async for msg in ws:
            if msg.type == web.WSMsgType.TEXT:
                try:
                    data = json.loads(msg.data)
                    msg_type = data.get("type")

                    if msg_type == "update_config":
                        delta = data.get("data", {})
                        with _config_lock:
                            write_config(delta)
                            config = read_config()
                        add_log(f"Config updated: {list(delta.keys())}")
                        # Broadcast to OTHER clients only (skip sender to prevent echo loop)
                        payload = json.dumps({"type": "config", "data": config})
                        for other_ws in WS_CLIENTS.copy():
                            if other_ws != ws:
                                try:
                                    await other_ws.send_str(payload)
                                except Exception:
                                    pass

                    elif msg_type == "get_config":
                        config = read_config()
                        await ws.send_json({"type": "config", "data": config})

                    elif msg_type == "react":
                        from interaction_handler import react_to_message
                        channel_id = data.get("channel_id")
                        message_id = data.get("message_id")
                        emoji = data.get("emoji")
                        result = react_to_message(channel_id, message_id, emoji)
                        await ws.send_json({"type": "action_result", "data": result})

                    elif msg_type == "click_button":
                        from interaction_handler import click_button
                        channel_id = data.get("channel_id")
                        message_id = data.get("message_id")
                        button_label = data.get("button_label", "")
                        custom_id = data.get("custom_id", "")
                        result = click_button(channel_id, message_id, button_label, custom_id)
                        await ws.send_json({"type": "action_result", "data": result})

                    elif msg_type == "clear_history":
                        clear_history()

                except Exception as e:
                    add_log(f"WS message error: {e}")
            elif msg.type in (web.WSMsgType.ERROR, web.WSMsgType.CLOSE):
                break
    except Exception:
        pass
    finally:
        WS_CLIENTS.discard(ws)
    
    return ws

# ── HTTP API Handlers (aiohttp) ──────────────────────────────────────────────

async def handle_index(request):
    """Serve the main dashboard page."""
    if os.path.exists(INDEX_FILE):
        return web.FileResponse(INDEX_FILE)
    return web.Response(text="<h1>pages/index.html not found</h1>", content_type="text/html")

async def handle_get_config(request):
    return web.json_response(read_config())

async def handle_post_config(request):
    try:
        data = await request.json()
        with _config_lock:
            write_config(data)
            config = read_config()
        return web.json_response({"status": "success", "config": config})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)

async def handle_get_logs(request):
    return web.json_response(LOGS[-200:])

async def handle_clear_logs(request):
    clear_logs()
    return web.json_response({"status": "cleared"})

async def handle_health(request):
    from utils import is_render_env, _is_supabase_env_active
    return web.json_response({
        "status": "ok",
        "project": os.getenv("PROJECT_NAME", "DARK ZEUS"),
        "port": ACTIVE_PORT,
        "dashboard_url": get_dashboard_url(),
        "render_mode": is_render_env(),
        "supabase_active": _is_supabase_env_active(),
    })

async def handle_get_commands(request):
    try:
        import commands
        return web.json_response(commands.get_command_tracker(limit=50))
    except Exception:
        return web.json_response([])

async def handle_get_history(request):
    return web.json_response(STRUCTURED_LOGS)

async def handle_interact_click(request):
    try:
        data = await request.json()
        from interaction_handler import click_button
        result = click_button(
            data.get("channel_id", ""),
            data.get("message_id", ""),
            data.get("button_label", ""),
            data.get("custom_id", ""),
        )
        return web.json_response(result)
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=500)

async def handle_interact_react(request):
    try:
        data = await request.json()
        from interaction_handler import react_to_message
        result = react_to_message(
            data.get("channel_id", ""),
            data.get("message_id", ""),
            data.get("emoji", ""),
        )
        return web.json_response(result)
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=500)

async def handle_discord_me(request):
    token = request.query.get("token", "")
    if not token:
        token = read_config().get("token", "")
    try:
        import requests as req
        r = await asyncio.to_thread(
            lambda: req.get("https://discord.com/api/v9/users/@me",
                          headers={"Authorization": token}, timeout=5)
        )
        return web.Response(body=r.content, content_type="application/json",
                          headers={"Access-Control-Allow-Origin": "*"})
    except Exception as e:
        return web.json_response({"error": str(e)})

async def handle_discord_user(request):
    user_id = request.query.get("id", "")
    token = read_config().get("token", "")
    try:
        import requests as req
        r = await asyncio.to_thread(
            lambda: req.get(f"https://discord.com/api/v9/users/{user_id}",
                          headers={"Authorization": token}, timeout=5)
        )
        return web.Response(body=r.content, content_type="application/json",
                          headers={"Access-Control-Allow-Origin": "*"})
    except Exception as e:
        return web.json_response({"error": str(e)})

async def handle_discord_guilds(request):
    token = request.query.get("token", "")
    if not token:
        token = read_config().get("token", "")
    try:
        import requests as req
        r = await asyncio.to_thread(
            lambda: req.get("https://discord.com/api/v9/users/@me/guilds",
                          headers={"Authorization": token}, timeout=5)
        )
        return web.Response(body=r.content, content_type="application/json",
                          headers={"Access-Control-Allow-Origin": "*"})
    except Exception as e:
        return web.json_response({"error": str(e)})

async def handle_discord_channels(request):
    token = request.query.get("token", "")
    if not token:
        token = read_config().get("token", "")
    guild_id = request.query.get("guild_id", "")
    try:
        import requests as req
        r = await asyncio.to_thread(
            lambda: req.get(f"https://discord.com/api/v9/guilds/{guild_id}/channels",
                          headers={"Authorization": token}, timeout=5)
        )
        return web.Response(body=r.content, content_type="application/json",
                          headers={"Access-Control-Allow-Origin": "*"})
    except Exception as e:
        return web.json_response({"error": str(e)})

ALLOWED_PAGES = {
    'index.html', 'history.html', 'settings.html', 'profiles.html',
    'interact.html', 'logs.html', 'about.html'
}

async def handle_root_file(request):
    """Serve safe root-level static files (images, favicon) and direct page aliases."""
    name = request.match_info.get('name', '')
    allowed = {'logo.png', 'favicon.ico', 'response.png', 'pokemon.txt'}
    if name in allowed:
        fpath = os.path.join(BASE_DIR, name)
        if os.path.exists(fpath):
            return web.FileResponse(fpath)
    if name in ALLOWED_PAGES:
        fpath = os.path.join(BASE_DIR, 'pages', name)
        if os.path.exists(fpath):
            return web.FileResponse(fpath)
    raise web.HTTPNotFound()

# ── CORS Middleware ───────────────────────────────────────────────────────────

@web.middleware
async def cors_middleware(request, handler):
    global PUBLIC_DASHBOARD_URL
    host = request.headers.get("X-Forwarded-Host") or request.headers.get("Host") or ""
    if host and not host.startswith(("127.0.0.1", "localhost", "0.0.0.0")):
        proto = (request.headers.get("X-Forwarded-Proto") or request.scheme or "https").split(",")[0].strip()
        PUBLIC_DASHBOARD_URL = f"{proto}://{host.split(',')[0].strip()}".rstrip("/")

    if request.method == 'OPTIONS':
        response = web.Response(status=200)
        response.headers['Access-Control-Allow-Origin'] = '*'
        response.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
        response.headers['Access-Control-Allow-Headers'] = 'Content-Type'
        return response
    
    response = await handler(request)
    response.headers['Access-Control-Allow-Origin'] = '*'
    if request.path == '/' or request.path.endswith(('.html', '.js', '.css')):
        response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    return response

# ── Start Everything (Single Port) ───────────────────────────────────────────

def build_app():
    """Builds and configures the aiohttp HTTP + WebSocket application."""
    app = web.Application(middlewares=[cors_middleware])

    # WebSocket endpoint
    app.router.add_get('/ws', ws_handler)

    # API endpoints
    app.router.add_get('/health', handle_health)
    app.router.add_get('/api/health', handle_health)
    app.router.add_get('/api/commands', handle_get_commands)
    app.router.add_get('/api/config', handle_get_config)
    app.router.add_post('/api/config', handle_post_config)
    app.router.add_get('/api/logs', handle_get_logs)
    app.router.add_post('/api/logs/clear', handle_clear_logs)
    app.router.add_get('/api/history', handle_get_history)
    app.router.add_post('/api/interact/click', handle_interact_click)
    app.router.add_post('/api/interact/react', handle_interact_react)
    app.router.add_get('/api/discord/me', handle_discord_me)
    app.router.add_get('/api/discord/user', handle_discord_user)
    app.router.add_get('/api/discord/guilds', handle_discord_guilds)
    app.router.add_get('/api/discord/channels', handle_discord_channels)

    # Root page handler
    app.router.add_get('/', handle_index)
    app.router.add_get('/index.html', handle_index)

    # Static file directories
    for subdir in ['pages', 'common', 'assets', 'messages']:
        dir_path = os.path.join(BASE_DIR, subdir)
        if os.path.isdir(dir_path):
            app.router.add_static(f'/{subdir}', dir_path)

    # Root-level static files and page aliases — must be LAST
    app.router.add_get('/{name}', handle_root_file)
    return app


def start_server(port=8080, open_browser=True):
    """Start unified HTTP + WebSocket server on a single port using aiohttp."""
    global _loop, ACTIVE_PORT
    ACTIVE_PORT = int(port or 8080)

    # 1. Start watchdog
    _start_watchdog()

    # 2. Build aiohttp app
    app = build_app()

    # 3. Run server in background thread
    async def run():
        global _loop
        _loop = asyncio.get_event_loop()
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, "0.0.0.0", port)
        await site.start()
        print(f"[DARK ZEUS] Dashboard live at http://localhost:{port}")
        add_log(f"Dashboard live at http://localhost:{port}")
        add_log(f"WebSocket available at ws://localhost:{port}/ws")
        await asyncio.Future()  # Run forever

    def server_thread():
        for attempt in range(10):
            try:
                asyncio.run(run())
                break
            except Exception as e:
                print(f"[DARK ZEUS] Server start failed (attempt {attempt+1}/10): {e}")
                add_log(f"Server start failed (attempt {attempt+1}/10): {e}. Retrying in 2s...")
                time.sleep(2)

    threading.Thread(target=server_thread, daemon=True).start()

    # 4. Open browser
    if open_browser:
        time.sleep(0.5)
        try:
            webbrowser.open(f"http://localhost:{port}")
            add_log("Browser opened automatically.")
        except Exception as e:
            add_log(f"Browser auto-open skipped: {e}")
