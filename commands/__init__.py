"""
commands/__init__.py — Central Command Router, Message/Reply Tracker, and Dispatcher for Dark Zeus
"""
from collections import deque
import threading
import time

from utils import mask_secret, patch_discum_nonce
patch_discum_nonce()
from .help_command import get_help_manifest, handle_unknown_command
from .core_commands import (
    handle_ping,
    handle_status,
    handle_prefix,
    handle_say,
    handle_set,
    handle_hftoken,
    handle_custom,
    handle_cid,
    handle_uid,
    handle_addl,
    handle_dashboard,
)
from .catcher_commands import handle_dark, handle_cooldown, handle_stop
from .prompt_commands import handle_prompt_action
from .purge_commands import handle_purge
from .history_command import handle_history
from .channel_commands import handle_allow, handle_block


COMMAND_TRACKER = deque(maxlen=100)
_TRACKER_LOCK = threading.Lock()


def _sanitize_for_log(text, cmd=""):
    """Redacts secrets when tracking command messages in console/web logs."""
    val = str(text or "")
    parts = val.split()
    if cmd in ("hftoken", "hf") and len(parts) >= 2:
        return f"{parts[0]} {mask_secret(parts[1])}"
    if cmd == "set" and len(parts) >= 3 and parts[1].lower() in ("hftoken", "hf", "hf_token"):
        return f"{parts[0]} {parts[1]} {mask_secret(parts[2])}"
    return val


def get_command_tracker(limit=50):
    """Returns recent tracked command messages and their Discord replies (newest first)."""
    with _TRACKER_LOCK:
        items = list(COMMAND_TRACKER)
    items.reverse()
    return items[:max(1, int(limit or 50))]


def dispatch_command(cmd, args, content, prefix, state, token, channel_id, author_id, author_name, bot, update_state_func):
    """
    Routes incoming text command to the corresponding specialized command handler.
    Returns tuple: (lines, card_title, text_msg[, components[, auto_delete_delay]])
    """
    cmd = cmd.lower()

    if cmd == "help":
        query = args[1] if len(args) > 1 else None
        return get_help_manifest(prefix, query)

    elif cmd == "ping":
        return handle_ping(bot, token, channel_id, state)

    elif cmd == "status":
        return handle_status(bot, token, channel_id, state, args=args)

    elif cmd in ["history", "hist", "logs", "catches"]:
        return handle_history(bot, token, channel_id, args, state)

    elif cmd == "allow":
        return handle_allow(bot, token, channel_id, args, state, update_state_func)

    elif cmd == "block":
        return handle_block(bot, token, channel_id, args, state, update_state_func)

    elif cmd in ["prefix", "prefixx"]:
        return handle_prefix(bot, token, channel_id, state, args, update_state_func)

    elif cmd in ["say", "echo"]:
        return handle_say(bot, token, channel_id, content, prefix, args)

    elif cmd == "custom":
        return handle_custom(bot, token, channel_id, content, prefix, args, state, update_state_func)

    elif cmd == "set":
        return handle_set(bot, token, channel_id, args, state, update_state_func)

    elif cmd in ["hftoken", "hf"]:
        return handle_hftoken(bot, token, channel_id, args, state, update_state_func)

    elif cmd == "cid":
        return handle_cid(bot, token, channel_id)

    elif cmd == "uid":
        return handle_uid(bot, token, channel_id, author_id, args, prefix)

    elif cmd in ["addl", "addlistener"]:
        return handle_addl(bot, token, channel_id, args, state, update_state_func)

    elif cmd in ["dashboard", "dasbaord"]:
        return handle_dashboard(bot, token, channel_id, args, state, update_state_func)

    elif cmd == "dark":
        return handle_dark(bot, token, channel_id, state, update_state_func)

    elif cmd == "cooldown":
        return handle_cooldown(bot, token, channel_id, prefix)

    elif cmd == "stop":
        return handle_stop(bot, token, channel_id, update_state_func, prefix)

    elif cmd in ["purge", "purgeall"]:
        return handle_purge(bot, token, channel_id, author_id, args, state)

    elif cmd in ["yes", "accept"]:
        return handle_prompt_action("yes", bot, channel_id, prefix)

    elif cmd in ["no", "disagree"]:
        return handle_prompt_action("no", bot, channel_id, prefix)

    return handle_unknown_command(cmd, prefix)


def _schedule_delete(token, channel_id, message_id, delay):
    """Deletes a sent Discord message after delay seconds."""
    if not token or not message_id or delay <= 0:
        return

    def _del():
        time.sleep(delay)
        try:
            import requests
            requests.delete(
                f"https://discord.com/api/v9/channels/{channel_id}/messages/{message_id}",
                headers={"Authorization": token},
                timeout=5,
            )
        except Exception:
            pass

    threading.Thread(target=_del, daemon=True).start()


def _send_with_retry(bot, channel_id, text_msg):
    """Sends a command reply via discum and retries once if Discord returns HTTP 429."""
    resp = bot.sendMessage(channel_id, text_msg)
    status = getattr(resp, "status_code", None)
    if isinstance(status, int) and status == 429:
        retry_after = 1.5
        try:
            retry_after = min(float(resp.json().get("retry_after", 1.5)), 5.0)
        except Exception:
            pass
        time.sleep(retry_after + 0.1)
        resp = bot.sendMessage(channel_id, text_msg)
    return resp


def execute(content, prefix, state, token, channel_id, author_id, author_name, bot, update_state_func, message_id=""):
    """
    Parses command content, dispatches execution, sends Discord replies (with 429 retry),
    and tracks every command message and reply in COMMAND_TRACKER.
    """
    args = content[len(prefix):].split()
    if not args:
        return None

    cmd = args[0].lower()
    safe_in = _sanitize_for_log(content, cmd)
    in_log = f"CMD IN [ch:{channel_id}] {author_name} ({author_id}) msg_id={message_id or '-'}: {safe_in}"
    print(f"[CMD TRACK] {in_log}")
    try:
        from web_server import add_log
        add_log(in_log)
    except Exception:
        pass

    res = dispatch_command(
        cmd, args, content, prefix, state, token, channel_id, author_id, author_name, bot, update_state_func
    )

    auto_delete_delay = 0
    if len(res) == 5:
        _, _, text_msg, _, auto_delete_delay = res
    elif len(res) == 4:
        _, _, text_msg, _ = res
    elif len(res) == 3:
        _, _, text_msg = res
    else:
        return None

    record = {
        "ts": time.time(),
        "channel_id": str(channel_id),
        "author_id": str(author_id),
        "author_name": str(author_name),
        "command": cmd,
        "input_msg_id": str(message_id or ""),
        "input_content": safe_in,
        "reply_msg_id": "",
        "reply_status": None,
        "reply_preview": "",
    }

    if text_msg:
        try:
            resp = _send_with_retry(bot, channel_id, text_msg)
            status = getattr(resp, "status_code", None)
            record["reply_status"] = status if isinstance(status, int) else 200
            reply_id = ""
            if resp is not None and hasattr(resp, "json"):
                try:
                    raw_json = resp.json()
                    if isinstance(raw_json, dict) and isinstance(raw_json.get("id"), (str, int)):
                        reply_id = str(raw_json.get("id"))
                except Exception:
                    pass
            record["reply_msg_id"] = reply_id
            preview = " | ".join(line.strip() for line in text_msg.splitlines() if line.strip())[:140]
            record["reply_preview"] = preview

            if isinstance(status, int) and status not in (200, 201):
                print(f"[ZEUS COMMANDS] Discord send returned HTTP {status}: {getattr(resp, 'text', '')[:160]}")
            else:
                print(f"[CMD TRACK] REPLY [ch:{channel_id}] HTTP {record['reply_status']} msg_id={reply_id or '-'}: {preview}")
                try:
                    from web_server import add_log
                    add_log(f"CMD REPLY /{cmd} -> HTTP {record['reply_status']} (msg {reply_id or 'mock'}): {preview[:90]}")
                except Exception:
                    pass
                if auto_delete_delay > 0 and reply_id:
                    _schedule_delete(token, channel_id, reply_id, auto_delete_delay)
        except Exception as e:
            record["reply_status"] = "ERROR"
            record["reply_preview"] = str(e)[:140]
            print(f"[ZEUS COMMANDS] Text send error: {e}")

    with _TRACKER_LOCK:
        COMMAND_TRACKER.append(record)
    return record
