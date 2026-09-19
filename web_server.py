import os
import json
import time
import asyncio
import threading
import webbrowser
from aiohttp import web
from utils import read_config

# SIGNATURE: DEPLOYED_BY_RAYZIEN_SECURE_HASH_8F3B92

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INDEX_FILE = os.path.join(BASE_DIR, "pages", "index.html")

WS_CLIENTS = set()
LOGS = []
HISTORY_FILE = os.path.join(BASE_DIR, "history.json")
_config_lock = threading.Lock()

def load_history():
    if os.path.exists(HISTORY_FILE):
        try:
            entries = []
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if not content:
                    return []
                if content.startswith("["):
                    return json.loads(content)
                for line in content.splitlines():
                    line_str = line.strip()
                    if line_str:
                        try:
                            entries.append(json.loads(line_str))
                        except Exception: pass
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

def get_sf_time_str():
    from datetime import datetime, timezone, timedelta
    now_utc = datetime.now(timezone.utc)
    sf_time = now_utc - timedelta(hours=8)
    return sf_time.strftime("%H:%M:%S")

def add_log(msg):
    """Append a log entry and broadcast to all connected WebSocket clients."""
    global _loop
    t_str = get_sf_time_str()
    log_entry = {"time": t_str, "msg": msg}
    LOGS.append(log_entry)
    if len(LOGS) > 500:
        LOGS.pop(0)
    
    _broadcast(json.dumps({"type": "log", "data": log_entry}))

def add_log_structured(name, rarity, image_url="", details="", bot_source="POKETWO", status="success"):
    """Log a structured Pokétwo catch event and broadcast to clients."""
    t_str = get_sf_time_str()
    log_entry = {
        "time": t_str,
        "name": name,
        "rarity": rarity,
        "image_url": image_url,
        "details": details,
        "bot_source": bot_source,
        "status": status
    }
    STRUCTURED_LOGS.insert(0, log_entry) # Put new ones at the top
    if len(STRUCTURED_LOGS) > 1000:
        STRUCTURED_LOGS.pop()
        
    save_history()
    _broadcast(json.dumps({"type": "structured_log", "data": log_entry}))

def clear_history():
    global STRUCTURED_LOGS
    STRUCTURED_LOGS = []
    save_history()
    _broadcast(json.dumps({"type": "history_cleared"}))

def broadcast_engine_state(state, image_url=""):
    """Broadcast engine state to UI (detected, catch_sent, caught)"""
    _broadcast(json.dumps({"type": "engine_state", "data": state, "image_url": image_url}))

def broadcast_balance(coins):
    """Broadcast Pokecoins balance to UI and save to config."""
    try:
        with _config_lock:
            config = read_config()
            config["pokecoins_balance"] = str(coins)
            write_config(config)
    except: pass
    _broadcast(json.dumps({"type": "balance_update", "data": str(coins)}))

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

def write_config(config_dict):
    """Save the updated configuration config back to file.
    NOTE: Callers must hold _config_lock before calling this."""
    config_path = os.path.join(BASE_DIR, "config.txt")
    try:
        with open(config_path, "w", encoding="utf-8") as f:
            for k, v in config_dict.items():
                f.write(f"{k}={v}\n")
    except Exception as e:
        print(f"[PROJECT DARK] [ERROR] Config write error: {e}")
        add_log(f"Config write error: {e}")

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
    add_log("Dashboard client connected. developed by rayzien (v4.0.0)")
    add_log("⭐ Support the developer by checking out Premium! (/pages/premium.html)")
    try:
        config = read_config()
        await ws.send_json({"type": "config", "data": config})
        await ws.send_json({"type": "logs", "data": LOGS[-50:]})
        await ws.send_json({"type": "structured_logs", "data": STRUCTURED_LOGS})
        await ws.send_json({"type": "balance_update", "data": config.get("pokecoins_balance", "0")})

        async for msg in ws:
            if msg.type == web.WSMsgType.TEXT:
                try:
                    data = json.loads(msg.data)
                    msg_type = data.get("type")

                    if msg_type == "update_config":
                        with _config_lock:
                            config = read_config()
                            config.update(data.get("data", {}))
                            write_config(config)
                        add_log(f"Config updated: {list(data.get('data', {}).keys())}")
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
            config = read_config()
            config.update(data)
            write_config(config)
        return web.json_response({"status": "success", "config": config})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)

async def handle_get_logs(request):
    return web.json_response(LOGS[-50:])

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

async def handle_root_file(request):
    """Serve safe root-level static files (images, favicon)."""
    name = request.match_info.get('name', '')
    allowed = {'logo.png', 'favicon.ico', 'response.png', 'pokemon.txt'}
    if name in allowed:
        fpath = os.path.join(BASE_DIR, name)
        if os.path.exists(fpath):
            return web.FileResponse(fpath)
    raise web.HTTPNotFound()

# ── CORS Middleware ───────────────────────────────────────────────────────────

@web.middleware
async def cors_middleware(request, handler):
    if request.method == 'OPTIONS':
        response = web.Response(status=200)
        response.headers['Access-Control-Allow-Origin'] = '*'
        response.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
        response.headers['Access-Control-Allow-Headers'] = 'Content-Type'
        return response
    
    response = await handler(request)
    response.headers['Access-Control-Allow-Origin'] = '*'
    return response

# ── Start Everything (Single Port) ───────────────────────────────────────────

def start_server(port=8080, open_browser=True):
    """Start unified HTTP + WebSocket server on a single port using aiohttp."""
    global _loop

    # 1. Start watchdog
    _start_watchdog()

    # 2. Build aiohttp app
    app = web.Application(middlewares=[cors_middleware])

    # WebSocket endpoint
    app.router.add_get('/ws', ws_handler)

    # API endpoints
    app.router.add_get('/api/config', handle_get_config)
    app.router.add_post('/api/config', handle_post_config)
    app.router.add_get('/api/logs', handle_get_logs)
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

    # Root-level static files (logo, favicon, etc.) — must be LAST
    app.router.add_get('/{name}', handle_root_file)

    # 3. Run server in background thread
    async def run():
        global _loop
        _loop = asyncio.get_event_loop()
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, "0.0.0.0", port)
        await site.start()
        add_log(f"Dashboard live at http://localhost:{port}")
        add_log(f"WebSocket available at ws://localhost:{port}/ws")
        await asyncio.Future()  # Run forever

    def server_thread():
        for attempt in range(10):
            try:
                asyncio.run(run())
                break
            except Exception as e:
                add_log(f"Server start failed (attempt {attempt+1}/10): {e}. Retrying in 2s...")
                time.sleep(2)

    threading.Thread(target=server_thread, daemon=True).start()

    # 4. Open browser
    if open_browser:
        time.sleep(0.5)
        webbrowser.open(f"http://localhost:{port}")
        add_log("Browser opened automatically.")
