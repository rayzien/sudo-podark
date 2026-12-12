import os
import random
import time
from dotenv import load_dotenv
from utils import is_authorized, read_config, send_image_to_discord, write_config, get_self_id
from image_renderer import generate_glass_card

load_dotenv()

PROJECT_NAME = os.getenv("PROJECT_NAME", "DARK ZEUS")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ── Config-based State ──────────────────────────────────────────────────────

def _resolve_account_index(config, token):
    """Resolves account index (1, 2, 3, ...) for a Discord token in config."""
    if token:
        if token == config.get("token", ""):
            return 1
        for k, v in config.items():
            if k.startswith("token") and not k.startswith("token_status"):
                suffix = k[len("token"):]
                if suffix.isdigit() and v == token:
                    return int(suffix)
    return 1


def get_node_state(token=None):
    """Read current state from config.txt for any configured account (1..N)."""
    config = read_config()
    token_idx = _resolve_account_index(config, token)
    chan_key = "pokemon_channel" if token_idx == 1 else f"pokemon_channel{token_idx}"

    return {
        "prefix": config.get("prefix", "."),
        "catch_enabled": config.get("catch_enabled", "true") == "true",
        "pokemon_channel": config.get(chan_key, "") or config.get("pokemon_channel", ""),
        "listener_id": config.get("listener_id", "self"),
        "token": token or config.get("token", ""),
        "huggingface_token": config.get("huggingface_token", ""),
        "huggingface_model": config.get("huggingface_model", "skshmjn/Pokemon-classifier-gen9-1025"),
    }


def update_node_state(token, data):
    """Write updated values back to config.txt for the given token account."""
    config = read_config()
    token_idx = _resolve_account_index(config, token)
    chan_key = "pokemon_channel" if token_idx == 1 else f"pokemon_channel{token_idx}"

    key_map = {
        "catch_enabled": lambda v: "true" if v else "false",
        "prefix": str,
        "pokemon_channel": str,
        "listener_id": str,
        "huggingface_token": str,
        "huggingface_model": str,
    }
    updates = {}
    for k, v in data.items():
        target_key = chan_key if k == "pokemon_channel" else k
        if k in key_map:
            updates[target_key] = key_map[k](v)
        else:
            updates[target_key] = str(v)

    try:
        write_config(updates)
    except Exception as e:
        print(f"[{PROJECT_NAME}] Config write error: {e}")

# ── AFK Phrases & Auto-Responder ─────────────────────────────────────────────

AFK_COOLDOWNS = {}


def load_afk_phrases(phrases_path=None):
    """Loads varied auto-responder phrases from phrases.txt (or messages/phrases.txt)."""
    candidates = [phrases_path] if phrases_path else [
        os.path.join(BASE_DIR, "phrases.txt"),
        os.path.join(BASE_DIR, "messages", "phrases.txt"),
    ]
    for path in candidates:
        if path and os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    lines = [
                        ln.strip()
                        for ln in f
                        if ln.strip() and not ln.strip().startswith("#")
                    ]
                if lines:
                    return lines
            except Exception:
                pass
    return [
        "Busy catching right now, will reply shortly.",
        "AFK hunting Poketwo spawns, catch you soon.",
        "Stepped away from keyboard, leave a message and I will reply.",
    ]


def pick_afk_reply(config, token_idx=1, phrases_path=None):
    """Selects a phrase from phrases.txt (or custom multi-option afk_msg)."""
    phrases = load_afk_phrases(phrases_path)
    raw = str(config.get(f"afk_msg{token_idx}", "") or "").strip()
    generic = {"", "i'm currently away.", "im currently away.", "afk", "phrases", "phrases.txt"}
    if raw.lower() in generic:
        return random.choice(phrases)
    if "|" in raw or "\n" in raw:
        opts = [p.strip() for p in raw.replace("\n", "|").split("|") if p.strip()]
        if opts:
            return random.choice(opts)
    return raw


# ── Commands System ──────────────────────────────────────────────────────────
import commands

def on_message(resp, bot, token, stop_event=None):
    if stop_event is not None and stop_event.is_set():
        return
    if resp.event.message:
        msg = resp.parsed.auto()
        author = msg.get("author", {}) or {}
        author_id = author.get("id")
        author_name = author.get("username", "Unknown")
        channel_id = msg.get("channel_id")
        guild_id = msg.get("guild_id")
        content = (msg.get("content") or "").strip()

        bot_user_id = ""
        try:
            bot_user_id = (bot.gateway.session.user or {}).get("id", "")
        except Exception:
            pass

        # ── AFK Auto-Responder ──
        config = read_config()
        if config.get("afk_enabled", "false").lower() == "true" and not guild_id and not author.get("bot"):
            try:
                self_id = str(bot_user_id or "") or (get_self_id(token) if token else "")
                prefix_chk = config.get("prefix", ".") or "."
                is_cmd_from_auth = content.startswith(prefix_chk) and is_authorized(author_id, token, bot_user_id=self_id)
                if self_id and str(author_id) != str(self_id) and not is_cmd_from_auth:
                    token_idx = _resolve_account_index(config, token)
                    reply_msg = pick_afk_reply(config, token_idx=token_idx)
                    if reply_msg:
                        last_afk = AFK_COOLDOWNS.get(author_id, 0)
                        if time.time() - last_afk > 300:
                            bot.sendMessage(channel_id, reply_msg)
                            AFK_COOLDOWNS[author_id] = time.time()
                            try:
                                from web_server import add_log
                                add_log(f"[{self_id[:5]}...] AFK auto-responded to DM from {author_name}: {reply_msg[:60]}")
                            except Exception:
                                pass
            except Exception as afk_err:
                print(f"[{PROJECT_NAME}] AFK responder error: {afk_err}")

        state = get_node_state(token)
        prefix = (state.get("prefix") or ".").strip() or "."

        if not content.startswith(prefix):
            return

        if not is_authorized(author_id, token, bot_user_id=bot_user_id):
            return

        msg_id = str(msg.get("id", "") or "")
        commands.execute(
            content=content,
            prefix=prefix,
            state=state,
            token=token,
            channel_id=channel_id,
            author_id=author_id,
            author_name=author_name,
            bot=bot,
            update_state_func=update_node_state,
            message_id=msg_id,
        )

def setup(bot, token=None, stop_event=None):
    bot.gateway.command({"function": lambda resp: on_message(resp, bot, token, stop_event=stop_event), "name": "MESSAGE_CREATE"})

