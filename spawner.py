import os
import time
import random
from utils import read_config
from web_server import add_log

# SIGNATURE: DEPLOYED_BY_RAYZIEN_SPECIALIZED_SPAWNER_8F3B92

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_NAME = os.getenv("PROJECT_NAME", "DARK ZEUS")


def resolve_target_channels(config, token=None):
    """Uses unified Profiles target channel (per-account pokemon_channel{N} or pokemon_channel), falling back to legacy spam_channel_id."""
    acct_raw = ""
    if token:
        from utility_controller import _resolve_account_index
        idx = _resolve_account_index(config, token)
        if idx > 1:
            acct_raw = config.get(f"pokemon_channel{idx}", "").strip()
    raw = (acct_raw or config.get("pokemon_channel") or config.get("spam_channel_id") or "").strip()
    return [c.strip() for c in raw.split(",") if c.strip()]


def run_spammer(bot, token, stop_event=None):
    """
    Dedicated Spammer / Spawner Module.
    Continuously syncs with config/Supabase to handle custom messages, infinity count, delays, and channel targets.
    """
    wordlist = []
    messages_file = os.path.join(BASE_DIR, "messages", "spam_messages.txt")
    if os.path.exists(messages_file):
        try:
            with open(messages_file, "r", encoding="utf-8") as f:
                wordlist = [line.strip() for line in f if line.strip()]
        except Exception:
            wordlist = []

    if not wordlist:
        wordlist = [
            "is anyone here?", "hello", "wow this is cool", "what pokemon are you looking for?",
            "catching legends!", "almost level up", "keep spamming guys", "nice caught",
            "let us spawn something", "hope it is shiny", "poketwo spawn rate is high today"
        ]

    initial_config = read_config()
    try:
        sent_count = int(initial_config.get("spam_sent_count", "0") or 0)
    except ValueError:
        sent_count = 0

    print(f"\033[95m[{PROJECT_NAME}] [SPAWNER] Dedicated Spammer Thread Initialized at sent_count={sent_count}. Loaded {len(wordlist)} fallback dictionary messages.\033[0m")
    add_log(f"[{PROJECT_NAME}] [SPAWNER] Thread Online (Resumed at count: {sent_count}).")

    def _should_stop():
        return bool(stop_event is not None and stop_event.is_set())

    def _sleep(sec):
        if stop_event is not None:
            return stop_event.wait(timeout=max(0.05, float(sec)))
        time.sleep(max(0.05, float(sec)))
        return False

    while not _should_stop():
        try:
            config = read_config()
            spam_enabled = config.get("spam_enabled", "false").lower() == "true"
            target_channels = resolve_target_channels(config, token=token)
            delay_raw = config.get("spam_delay", "45.0")
            try:
                delay = max(1.0, float(delay_raw))
            except ValueError:
                delay = 45.0

            try:
                sent_count = int(config.get("spam_sent_count", str(sent_count)) or 0)
            except ValueError:
                pass

            custom_msg = config.get("spam_custom_message", "").strip()
            spam_infinity = config.get("spam_infinity", "false").lower() == "true"

            try:
                max_count = int(config.get("spam_count", "0") or 0)
            except ValueError:
                max_count = 0

            if spam_infinity:
                max_count = 0

            paused_until = float(config.get("spam_paused_until", "0") or 0)
            if time.time() < paused_until:
                _sleep(2)
                continue

            if spam_enabled and target_channels:
                if max_count > 0 and sent_count >= max_count:
                    try:
                        from utils import write_config
                        write_config({"spam_enabled": "false", "spam_sent_count": str(sent_count)}, sync=True)
                        add_log(f"[{PROJECT_NAME}] [SPAWNER] Reached target count ({max_count}); paused.")
                    except Exception:
                        pass
                    _sleep(3)
                    continue

                if custom_msg:
                    custom_list = [m.strip() for m in custom_msg.replace("\n", ",").split(",") if m.strip()]
                    msg_content = random.choice(custom_list) if custom_list else custom_msg
                else:
                    msg_content = random.choice(wordlist)

                for chan_id in target_channels:
                    if _should_stop():
                        break
                    try:
                        bot.sendMessage(chan_id, msg_content)
                        sent_count += 1

                        try:
                            from utils import write_config
                            write_config({"spam_sent_count": str(sent_count)}, sync=(sent_count % 10 == 0))
                        except Exception:
                            pass

                        limit_str = "∞" if (spam_infinity or max_count == 0) else f"{max_count}"
                        log_msg = f"[{PROJECT_NAME}] [SPAWNER] Sent msg #{sent_count} ({limit_str}): {msg_content[:35]}"
                        print(f"\033[95m{log_msg}\033[0m")
                        add_log(log_msg)
                    except Exception as send_err:
                        print(f"\033[91m[{PROJECT_NAME}] [SPAWNER] Dispatch error to channel {chan_id}: {send_err}\033[0m")

                _sleep(delay)
            else:
                _sleep(3)
        except Exception as loop_err:
            print(f"\033[91m[{PROJECT_NAME}] [SPAWNER] Cycle exception: {loop_err}\033[0m")
            _sleep(5)


def setup(bot, token=None, stop_event=None):
    import threading
    print(f"\033[96m[{PROJECT_NAME}] SPAWNER MODULE ARMED & SYNCED WITH CONFIG.\033[0m")
    threading.Thread(target=run_spammer, args=(bot, token, stop_event), daemon=True).start()
