"""
core_commands.py — Core text utility & configuration commands
(.ping, .status, .prefix, .say, .set, .hftoken, .cid, .uid)
"""
from utils import is_render_env, mask_secret, read_config, write_config


def _persist_config_updates(token, update_state_func, updates):
    """Updates both node state and config.txt safely."""
    if update_state_func:
        update_state_func(token, updates)
    try:
        from web_server import _config_lock
        with _config_lock:
            write_config(updates)
    except Exception:
        write_config(updates)


def _get_vision_engine_label():
    from i_catch import is_deployment_env

    if is_render_env():
        return "Render Safe (HF Router + Memory-Guarded ONNX, 10s FIFO Queue, +30% Wait)"
    if is_deployment_env():
        return "ONNX (Deployment)"
    return "PyTorch Local (Gen 1-9) + ONNX Fallback"


def handle_ping(bot, token, channel_id, state):
    engine = _get_vision_engine_label()
    lines = [
        "Connection: ONLINE",
        "Gateway: ACTIVE & RESPONSIVE",
        f"Vision Engine: {engine}",
    ]
    text_msg = (
        f"> **PONG! Node is ONLINE**\n"
        f"> **Vision Engine:** `{engine}`"
    )
    return lines, "Latency Monitor", text_msg


def _parse_history_count(args, default=5):
    """Extracts requested history count from subcommands like `status history las 5` or `status history last 10`."""
    for item in args[2:]:
        token_str = item.strip()
        if token_str.isdigit():
            return max(1, min(int(token_str), 50))
    return default


def _format_status_history(logs, count):
    """Formats caught, couldn't catch, and newly added/learned names for the last N entries."""
    recent = logs[:count]
    if not recent:
        lines = ["No catch/encounter history recorded yet."]
        text_msg = (
            f"> ### **DARK ZEUS — STATUS HISTORY (Last {count})**\n"
            f"> **Caught:** `None`  •  **Couldn't Catch:** `None`  •  **Added New Name:** `None`"
        )
        return lines, f"STATUS HISTORY (LAST {count})", text_msg

    caught_names = []
    missed_names = []
    added_names = []
    entry_lines = []

    for entry in recent:
        name = (entry.get("name") or "Unknown").strip()
        status = (entry.get("status") or "success").lower()
        details = str(entry.get("details") or "").strip()
        learned = (entry.get("learned_name") or "").strip()

        if status == "success":
            caught_names.append(name)
            tag = "CAUGHT"
        else:
            missed_names.append(name)
            tag = "COULDN'T CATCH"

        if learned and learned not in added_names:
            added_names.append(learned)

        lvl_suffix = f" (Lvl {details})" if details.isdigit() else ""
        added_suffix = f" • +Added New: {learned}" if learned else ""
        entry_lines.append(f"[{tag}] {name}{lvl_suffix}{added_suffix}")

    caught_str = ", ".join(caught_names) if caught_names else "None"
    missed_str = ", ".join(missed_names) if missed_names else "None"
    added_str = ", ".join(added_names) if added_names else "None"

    lines = [
        f"Caught ({len(caught_names)}): {caught_str}",
        f"Couldn't Catch ({len(missed_names)}): {missed_str}",
        f"Added New Name ({len(added_names)}): {added_str}",
    ] + entry_lines[:10]

    header_block = (
        f"> ### **DARK ZEUS — STATUS HISTORY (Last {len(recent)})**\n"
        f"> **Caught ({len(caught_names)}):** {caught_str}\n"
        f"> **Couldn't Catch ({len(missed_names)}):** {missed_str}\n"
        f"> **Added New Name ({len(added_names)}):** {added_str}"
    )

    detail_rows = []
    char_budget = 1850 - len(header_block)
    shown = 0
    for row in entry_lines:
        formatted = f"> • `{row}`"
        if len("\n".join(detail_rows)) + len(formatted) + 1 > char_budget:
            remaining = len(entry_lines) - shown
            detail_rows.append(f"> *...and {remaining} more item(s).*")
            break
        detail_rows.append(formatted)
        shown += 1

    text_msg = header_block + ("\n> \n" + "\n".join(detail_rows) if detail_rows else "")
    return lines, f"STATUS HISTORY (LAST {len(recent)})", text_msg


def handle_status(bot, token, channel_id, state, args=None):
    from web_server import load_history

    logs = load_history()
    if args and len(args) >= 2 and args[1].lower() in ("history", "hist", "logs"):
        count = _parse_history_count(args, default=5)
        return _format_status_history(logs, count)

    config = read_config()

    prefix = state.get("prefix", ".") or config.get("prefix", ".")
    catch_status = "ENGAGED (ONLINE)" if state.get("catch_enabled", True) else "OFFLINE / HALTED"
    hf_model = state.get("huggingface_model") or config.get("huggingface_model", "skshmjn/Pokemon-classifier-gen9-1025")
    hf_masked = mask_secret(state.get("huggingface_token") or config.get("huggingface_token", ""))
    target_chans = state.get("pokemon_channel") or config.get("pokemon_channel", "") or "ALL CHANNELS"
    pokecoins = config.get("pokecoins_balance", "0")
    engine_mode = _get_vision_engine_label()

    total = len(logs)
    successful = len([l for l in logs if l.get("status") == "success"])
    failed = len([l for l in logs if l.get("status") == "failed"])
    rare = len([l for l in logs if l.get("rarity") in ["RARE", "LEGENDARY", "SHINY"]])
    ratio = round((successful / total * 100), 1) if total > 0 else 0.0

    lines = [
        f"ENGINE STATUS: {catch_status}",
        f"VISION MODE: {engine_mode}",
        f"MODEL: {hf_model}",
        f"HF TOKEN: {hf_masked}",
        f"SYSTEM PREFIX: {prefix}",
        f"SUCCESSFUL CATCHES: {successful} | FAILED: {failed} | RARE: {rare} ({ratio}%)",
        f"VAULT BALANCE: {pokecoins} POKECOINS",
        f"LISTENING TARGET: {target_chans}",
    ]

    text_msg = (
        f"> ### **DARK ZEUS — SYSTEM STATUS**\n"
        f"> **Engine:** `{catch_status}`  •  **Mode:** `{engine_mode}`\n"
        f"> **Model:** `{hf_model}`  •  **HF Token:** `{hf_masked}`\n"
        f"> **Prefix:** `{prefix}`  •  **Channels:** `{target_chans}`\n"
        f"> **Catches:** `{successful}`  •  **Failed:** `{failed}`  •  **Rare:** `{rare}` (`{ratio}%`)\n"
        f"> **Vault Balance:** `{pokecoins}` Pokécoins"
    )

    return lines, "SYSTEM DASHBOARD STATUS", text_msg


def handle_prefix(bot, token, channel_id, state, args, update_state_func):
    current_prefix = state.get("prefix", ".")
    if len(args) >= 2:
        new_prefix = args[1].strip()[:3]
        if not new_prefix:
            return None, None, f"> **Error:** Prefix cannot be empty. Usage: `{current_prefix}prefix <char>`"
        _persist_config_updates(token, update_state_func, {"prefix": new_prefix})
        lines = [
            f"System prefix: updated to {new_prefix}",
            f"Usage: commands now require {new_prefix}",
        ]
        text_msg = (
            f"> **Prefix Updated!**\n"
            f"> Active command prefix is now **`{new_prefix}`** (try `{new_prefix}help`)."
        )
        return lines, "Config Synced", text_msg

    lines = [
        f"Current Prefix: {current_prefix}",
        f"Usage: {current_prefix}prefix <new_prefix>",
    ]
    text_msg = (
        f"> **Current Prefix:** `{current_prefix}`\n"
        f"> **Usage:** `{current_prefix}prefix <new_prefix>` *(example: `{current_prefix}prefix !`)*"
    )
    return lines, "Prefix Config", text_msg


def handle_say(bot, token, channel_id, content, prefix, args):
    cmd_word = args[0] if args else "say"
    say_text = content[len(prefix) + len(cmd_word):].strip()
    if say_text:
        return None, None, say_text

    lines = [
        "[ COMMAND USAGE: SAY ]",
        f"Syntax: {prefix}say <message>",
    ]
    text_msg = (
        f"> **Usage:** `{prefix}say <message>`\n"
        f"> **Example:** `{prefix}say Hello World`"
    )
    return lines, "Command Guidance", text_msg


def handle_hftoken(bot, token, channel_id, args, state, update_state_func):
    prefix = state.get("prefix", ".")
    if len(args) < 2:
        current = state.get("huggingface_token") or read_config().get("huggingface_token", "")
        masked = mask_secret(current)
        text_msg = (
            f"> **Hugging Face Token:** `{masked}`\n"
            f"> **Update:** `{prefix}hftoken <hf_your_token>`"
        )
        return [f"HF Token: {masked}"], "HF Token", text_msg

    new_hf = args[1].strip()
    if any(ch.isspace() for ch in new_hf) or "=" in new_hf or not new_hf.startswith("hf_"):
        text_msg = (
            f"> **Invalid Token Format**\n"
            f"> Hugging Face tokens must start with `hf_` and contain no spaces."
        )
        return ["Invalid HF token format"], "HF Token Error", text_msg

    _persist_config_updates(token, update_state_func, {"huggingface_token": new_hf})
    masked = mask_secret(new_hf)
    text_msg = (
        f"> **Hugging Face Token Updated!**\n"
        f"> Saved `{masked}` (live-synced to runtime & Supabase)."
    )
    return [f"HF Token saved: {masked}"], "HF Token Updated", text_msg


def handle_set(bot, token, channel_id, args, state, update_state_func):
    prefix = state.get("prefix", ".")
    if len(args) < 2:
        text_msg = (
            f"> ### **CONFIG COMMAND (`{prefix}set`)**\n"
            f"> `{prefix}set cid` — Set target catching channel to this channel (`{channel_id}`)\n"
            f"> `{prefix}set cid <id1,id2>` — Set specific channel/guild ID(s)\n"
            f"> `{prefix}set cid all` — Clear channel filter (listen everywhere)\n"
            f"> `{prefix}set hftoken <hf_...>` — Update Hugging Face token\n"
            f"> `{prefix}set prefix <char>` — Update command prefix"
        )
        return ["Set command usage"], "Set Config", text_msg

    sub = args[1].lower().strip()
    if sub in ("cid", "channel", "channels"):
        raw_val = " ".join(args[2:]).strip() if len(args) > 2 else str(channel_id)
        if raw_val.lower() in ("all", "clear", "none", "*"):
            new_cid = ""
            label = "ALL CHANNELS (filter cleared)"
        else:
            cleaned = [c.strip() for c in raw_val.split(",") if c.strip()]
            new_cid = ",".join(cleaned)
            label = new_cid

        _persist_config_updates(token, update_state_func, {"pokemon_channel": new_cid})
        text_msg = (
            f"> **Target Channel Updated!**\n"
            f"> `pokemon_channel` set to **`{label}`**."
        )
        return [f"pokemon_channel={label}"], "Channel Configured", text_msg

    if sub in ("hftoken", "hf", "hf_token"):
        return handle_hftoken(bot, token, channel_id, [args[0]] + args[2:], state, update_state_func)

    if sub == "prefix":
        return handle_prefix(bot, token, channel_id, state, [args[0]] + args[2:], update_state_func)

    if sub in ("dashboard", "url", "link"):
        return handle_dashboard(bot, token, channel_id, [args[0]] + args[2:], state, update_state_func)

    if sub in ("listener", "listeners"):
        return handle_addl(bot, token, channel_id, [args[0]] + args[2:], state, update_state_func)

    text_msg = (
        f"> **Unknown `{prefix}set` option:** `{sub}`\n"
        f"> Try `{prefix}set cid`, `{prefix}set hftoken <token>`, `{prefix}set prefix <char>`, `{prefix}set dashboard <url>`, or `{prefix}set listener <uid>`."
    )
    return [f"Unknown set option: {sub}"], "Set Error", text_msg


def handle_custom(bot, token, channel_id, content, prefix, args, state, update_state_func):
    """
    Configures and starts custom auto-spammer messages with optional count limit.
    Usage:
      .custom <message> <count>  -> spam <message> for <count> messages
      .custom <message>          -> spam <message> infinitely
      .custom off                -> pause/disable spawner
    """
    cmd_word = args[0] if args else "custom"
    raw_body = content[len(prefix) + len(cmd_word):].strip()

    if not raw_body:
        text_msg = (
            f"> **Usage:** `{prefix}custom <message> [count]`\n"
            f"> **Examples:** `{prefix}custom sup 50` • `{prefix}custom hello world` • `{prefix}custom off`"
        )
        return ["Custom command usage"], "Custom Spammer", text_msg

    if raw_body.lower() in ("off", "stop", "disable"):
        _persist_config_updates(token, update_state_func, {"spam_enabled": "false"})
        return ["Spammer disabled"], "Custom Spammer", "> **Custom Spammer Stopped** (`spam_enabled=false`)."

    parts = raw_body.rsplit(None, 1)
    spam_msg = raw_body
    spam_count = "0"
    spam_infinity = "true"
    limit_label = "∞ (unlimited)"

    if len(parts) == 2:
        tail = parts[1].strip().lower()
        if tail in ("inf", "infinity", "unlimited"):
            spam_msg = parts[0].strip()
            spam_count = "0"
            spam_infinity = "true"
            limit_label = "∞ (unlimited)"
        elif tail.isdigit() and int(tail) > 0:
            spam_msg = parts[0].strip()
            spam_count = str(int(tail))
            spam_infinity = "false"
            limit_label = f"{spam_count} message(s)"

    if not spam_msg:
        return ["Custom message missing"], "Custom Spammer", f"> **Error:** Provide a message, e.g. `{prefix}custom sup 50`."

    cfg = read_config()
    updates = {
        "spam_custom_message": spam_msg,
        "spam_count": spam_count,
        "spam_infinity": spam_infinity,
        "spam_sent_count": "0",
        "spam_enabled": "true",
    }
    if not (cfg.get("pokemon_channel") or cfg.get("spam_channel_id") or "").strip():
        updates["spam_channel_id"] = str(channel_id)

    _persist_config_updates(token, update_state_func, updates)
    target_chan = updates.get("spam_channel_id") or cfg.get("pokemon_channel") or cfg.get("spam_channel_id", "")
    text_msg = (
        f"> **Custom Spammer Armed!**\n"
        f"> **Message:** `{spam_msg}`  •  **Count:** `{limit_label}`\n"
        f"> **Target Channel(s):** `{target_chan}`"
    )
    return [f"Custom spammer: {spam_msg} ({limit_label})"], "Custom Spammer", text_msg


def handle_cid(bot, token, channel_id):
    text_msg = f"> **Current Channel ID:** `{channel_id}`"
    return None, None, text_msg


def handle_uid(bot, token, channel_id, author_id, args, prefix):
    target_uid = author_id
    if len(args) > 1 and args[1].startswith("<@") and args[1].endswith(">"):
        target_uid = args[1].replace("<@", "").replace("!", "").replace(">", "")
    text_msg = f"> **User ID:** `{target_uid}`"
    return None, None, text_msg


def handle_addl(bot, token, channel_id, args, state, update_state_func):
    """
    Adds one or more listener Discord UID(s) to config.txt + Supabase (`listener_id`).
    Usage:
      .addl <uid | @mention> [uid2 ...]
      .addl                           -> list current authorized listeners
    """
    prefix = state.get("prefix", ".") or "."
    cfg = read_config()
    raw_existing = cfg.get("listener_id")
    if raw_existing is None:
        raw_existing = state.get("listener_id", "self")
    listeners = [x.strip() for x in str(raw_existing).split(",") if x.strip()]

    if len(args) < 2:
        cur_display = ", ".join(listeners) if listeners else "NONE"
        text_msg = (
            f"> ### **DARK ZEUS — AUTHORIZED LISTENERS**\n"
            f"> **Active `listener_id`:** `{cur_display}`\n"
            f"> **Add Listener:** `{prefix}addl <discord_uid>` *(or `@mention`)*"
        )
        return [f"Listeners: {cur_display}"], "Authorized Listeners", text_msg

    raw_tokens = []
    for part in args[1:]:
        for chunk in part.split(","):
            val = chunk.strip().replace("<@", "").replace("!", "").replace(">", "").strip()
            if val:
                raw_tokens.append(val)

    valid_inputs = []
    invalid_inputs = []
    for val in raw_tokens:
        if val.lower() == "self":
            valid_inputs.append("self")
        elif val.isdigit() and len(val) >= 10:
            valid_inputs.append(val)
        else:
            invalid_inputs.append(val)

    if not valid_inputs:
        text_msg = (
            f"> **Invalid Listener UID:** `{' '.join(invalid_inputs) or 'missing'}`\n"
            f"> Provide a valid numeric Discord user ID, mention, or `self`: `{prefix}addl 1579902970408214704`"
        )
        return ["Invalid listener UID"], "Listener Error", text_msg

    added = []
    already = []
    for uid in valid_inputs:
        if uid not in listeners:
            listeners.append(uid)
            added.append(uid)
        else:
            already.append(uid)

    updated_str = ",".join(listeners)
    if added:
        _persist_config_updates(token, update_state_func, {"listener_id": updated_str})

    lines = [
        f"Added Listeners: {', '.join(added) if added else 'None'}",
        f"Active listener_id: {updated_str}",
    ]
    note_line = f"\n> **Already Present:** `{', '.join(already)}`" if already else ""
    invalid_line = f"\n> **Ignored Invalid:** `{', '.join(invalid_inputs)}`" if invalid_inputs else ""
    title = "Listener Added & Synced" if added else "Listener Already Authorized"
    text_msg = (
        f"> ### **DARK ZEUS — {title.upper()}**\n"
        f"> **Added:** `{', '.join(added) if added else 'None'}`  •  **Total Authorized:** `{len(listeners)}`\n"
        f"> **Active `listener_id`:** `{updated_str}`"
        f"{note_line}{invalid_line}"
    )
    return lines, "Authorized Listeners", text_msg


def handle_dashboard(bot, token, channel_id, args, state, update_state_func):
    """
    Displays or sets the active Render / public / local dashboard URL.
    Usage:
      .dashboard                -> reply with active Render / public / local link
      .dashboard <https://...>  -> save custom dashboard link to config & Supabase
    """
    from web_server import ACTIVE_PORT, get_dashboard_url

    prefix = state.get("prefix", ".") or "."
    cfg = read_config()

    if len(args) >= 2:
        candidate = args[1].strip().rstrip("/")
        if candidate.lower() in ("clear", "reset", "local", "default"):
            _persist_config_updates(token, update_state_func, {"dashboard_url": ""})
            resolved = get_dashboard_url(read_config())
            text_msg = (
                f"> **Dashboard URL Override Cleared**\n"
                f"> **Active Link:** {resolved}"
            )
            return [f"Dashboard URL: {resolved}"], "Dashboard Link", text_msg

        if not candidate.startswith(("http://", "https://")):
            candidate = f"https://{candidate}"
        _persist_config_updates(token, update_state_func, {"dashboard_url": candidate})
        resolved = get_dashboard_url(read_config())
        text_msg = (
            f"> ### **DARK ZEUS — DASHBOARD URL UPDATED**\n"
            f"> **Saved Link:** {candidate}\n"
            f"> **Active Link:** {resolved}"
        )
        return [f"Dashboard URL saved: {candidate}"], "Dashboard Link", text_msg

    url = get_dashboard_url(cfg)
    ws_url = url.replace("https://", "wss://", 1).replace("http://", "ws://", 1).rstrip("/") + "/ws"
    env_label = "Render / Public URL" if not url.startswith(("http://localhost", "http://127.0.0.1")) else f"Local Server (port {ACTIVE_PORT})"
    lines = [
        f"Dashboard URL: {url}",
        f"WebSocket: {ws_url}",
        f"Endpoint Type: {env_label}",
    ]
    text_msg = (
        f"> ### **DARK ZEUS — DASHBOARD LINK**\n"
        f"> **URL:** {url}\n"
        f"> **WebSocket:** `{ws_url}`\n"
        f"> **Mode:** `{env_label}`  •  Set override anytime with `{prefix}dashboard <url>`"
    )
    return lines, "Dashboard Link", text_msg
