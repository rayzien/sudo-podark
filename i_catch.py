import os
import re
import requests
import time
import random
import threading
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dotenv import load_dotenv
from utils import log_to_nexus, read_config, get_self_id
from utility_controller import get_node_state, update_node_state

# SIGNATURE: DEPLOYED_BY_RAYZIEN_SECURE_HASH_8F3B92

load_dotenv()
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
POKEMON_TXT_PATH = os.path.join(BASE_DIR, "pokemon.txt")
BANNED_HF_PATH = os.path.join(BASE_DIR, "banned_hf_models.txt")
POKETWO_ID = "716390085896962058"
PROJECT_NAME = os.getenv("PROJECT_NAME", "DARK ZEUS")
BALANCE_CHECK_INTERVAL = 21600  # Fixed once per 6 hours (in seconds)


def is_deployment_env():
    """Returns True when running in a deployment/constrained host (Docker, Render, Termux, or DARK_ENGINE=onnx)."""
    if os.environ.get("DOCKER") == "1":
        return True
    if os.environ.get("RENDER", "").lower() == "true":
        return True
    if os.environ.get("TERMUX_VERSION"):
        return True
    if "com.termux" in os.environ.get("PREFIX", ""):
        return True
    if os.environ.get("DARK_ENGINE", "").lower() == "onnx":
        return True
    return False

# Global cooldown tracker
LAST_CATCH_TIME = 0.0
LAST_SUCCESSFUL_CATCH_TIME = 0.0
LAST_HINT_TIME = 0.0
COOLDOWN_PERIOD = 0.0  # Allow sequential catches immediately
ACTIVE_CONFIRMATIONS = {}  # channel_id: {message_id, author_id, flags, yes_id, no_id, timestamp}
CHANNEL_IMAGES = {}
CHANNEL_IMAGE_BYTES = {}
RECENT_SENT_CATCHES = {}  # channel_id: timestamp
LATEST_SPAWN_PREDICTIONS = {}  # model_id: prediction

def print_and_log(msg, color_code=""):
    ui_msg = msg
    if color_code:
        print(f"{color_code}{msg}\033[0m")
    else:
        print(msg)
    try:
        from web_server import add_log
        add_log(ui_msg)
    except Exception:
        pass


def _remember_pokemon(channel_id, pokemon_name, img_url=""):
    """Stores newly observed Pokemon name in pokemon.txt and learns its spawn image hash.
    Returns (added_to_txt, learned_visual)."""
    clean = (pokemon_name or "").strip()
    if not clean or clean.lower() == "pokemon":
        return False, False

    added_txt = False
    learned_vis = False
    try:
        if os.path.exists(POKEMON_TXT_PATH):
            with open(POKEMON_TXT_PATH, "r", encoding="utf-8") as f:
                known = {line.strip().lower() for line in f if line.strip()}
        else:
            known = set()
        if clean.lower() not in known:
            with open(POKEMON_TXT_PATH, "a", encoding="utf-8") as f:
                f.write(f"\n{clean.lower()}")
            added_txt = True
            print_and_log(f"[{PROJECT_NAME}] [AUTO-LEARN] Added new Pokémon to pokemon.txt: {clean}", "\033[92m")
    except Exception as e:
        print(f"[{PROJECT_NAME}] Failed updating pokemon.txt: {e}")

    img_bytes = CHANNEL_IMAGE_BYTES.get(channel_id)
    if not img_bytes and img_url:
        try:
            r = requests.get(img_url, timeout=8)
            if r.status_code == 200:
                img_bytes = r.content
        except Exception:
            img_bytes = None
    if img_bytes:
        try:
            import visual_memory
            if visual_memory.learn_pokemon_image(img_bytes, clean):
                learned_vis = True
                print_and_log(f"[{PROJECT_NAME}] [MEMORY] Learned visual signature for {clean} (will auto-catch next time).", "\033[96m")
        except Exception as e:
            print(f"[{PROJECT_NAME}] Visual memory save error: {e}")
    return added_txt, learned_vis


SPECIAL_SPECIES = ["mew", "celebi", "jirachi", "deoxys", "phione", "manaphy", "darkrai", "shaymin", "arceus", "victini", "keldeo", "meloetta", "genesect", "diancie", "hoopa", "volcanion", "magearna", "marshadow", "zeraora", "meltan", "melmetal", "zarude", "calyrex", "articuno", "zapdos", "moltres", "mewtwo", "raikou", "entei", "suicune", "lugia", "ho-oh", "regirock", "regice", "registeel", "latias", "latios", "kyogre", "groudon", "rayquaza", "uxie", "mesprit", "azelf", "dialga", "palkia", "heatran", "regigigas", "giratina", "cresselia", "cobalion", "terrakion", "virizion", "tornadus", "thundurus", "reshiram", "zekrom", "landorus", "kyurem", "xerneas", "yveltal", "zygarde", "type: null", "silvally", "tapu koko", "tapu lele", "tapu bulu", "tapu fini", "cosmog", "cosmoem", "solgaleo", "lunala", "nihilego", "buzzwole", "pheromosa", "xurkitree", "celesteela", "kartana", "guzzlord", "necrozma", "poipole", "naganadel", "stakataka", "blacephalon", "zamazenta", "zacian", "eternatus", "kubfu", "urshifu", "regieleki", "regidrago", "glastrier", "spectrier", "enamorus"]

def get_rarity(name):
    name_lower = name.lower()
    if "shiny" in name_lower: return "SHINY"
    for s in SPECIAL_SPECIES:
        if s in name_lower: return "LEGENDARY"
    return "COMMON"

def query_huggingface(image_bytes, hf_token, model_id, content_type="image/png"):
    """Queries Hugging Face router endpoint for image classification, failing fast on unsupported/auth errors."""
    endpoints = [
        f"https://router.huggingface.co/hf-inference/models/{model_id}"
    ]
    headers = {
        "Authorization": f"Bearer {hf_token}" if hf_token else "",
        "Content-Type": content_type,
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    for api_url in endpoints:
        for attempt in range(2):
            try:
                response = requests.post(api_url, headers=headers, data=image_bytes, timeout=6)
                if response.status_code in (400, 401, 402, 403, 404):
                    return None
                res = response.json()
                if isinstance(res, dict) and "error" in res:
                    err_msg = res.get("error", "")
                    if "loading" in err_msg.lower():
                        est_time = min(float(res.get("estimated_time", 5.0)), 10.0)
                        print(f"[{PROJECT_NAME}] Hugging Face model is loading. Waiting {est_time}s (Attempt {attempt+1}/2)...")
                        time.sleep(est_time)
                        continue
                    return None
                return res
            except Exception as e:
                err_str = str(e)
                if "getaddrinfo failed" in err_str or "NameResolutionError" in err_str:
                    return "DNS_ERROR"
                time.sleep(0.5)
    return None

def classify_pokemon(image_url, hf_token, primary_model):
    """Downloads spawn image and classifies it via local PyTorch (PC) or ONNX (deployment), falling back to HF."""
    try:
        response = requests.get(image_url, timeout=10)
        if response.status_code != 200:
            return None

        img_bytes = response.content
        content_type = response.headers.get("Content-Type", "image/png")
        if not content_type or "/" not in content_type:
            content_type = "image/png"

        # 0. Check learned visual memory first so missed/fled Pokemon are caught automatically next time
        try:
            import visual_memory
            learned = visual_memory.lookup_pokemon_image(img_bytes)
            if learned:
                print(f"\033[92m[{PROJECT_NAME}] [MEMORY] Matched previously seen Pokemon: {learned}\033[0m")
                return [learned]
        except Exception as e:
            print(f"[{PROJECT_NAME}] Visual memory lookup error: {e}")

        valid_pokemon = set()
        if os.path.exists(POKEMON_TXT_PATH):
            with open(POKEMON_TXT_PATH, "r", encoding="utf-8") as f:
                valid_pokemon = {p.lower().strip() for p in f.read().splitlines() if p.strip()}

        # 1. Local PC -> PyTorch first (full Gen 1-9 support), with ONNX fallback
        if not is_deployment_env():
            try:
                import pytorch_classifier
                pt_result = pytorch_classifier.classify_image(img_bytes, model_id=primary_model)
                if pt_result:
                    return [pt_result.lower().strip()]
            except Exception as e:
                print(f"[{PROJECT_NAME}] PyTorch classification error: {e}")

        # 2. Deployment (Docker/Render/Termux) or local PyTorch fallback -> ONNX
        try:
            import onnx_classifier
            onnx_result = onnx_classifier.classify_image(img_bytes)
            if onnx_result:
                return [onnx_result.lower().strip()]
        except Exception as e:
            print(f"[{PROJECT_NAME}] ONNX classification error: {e}")

        # 3. Hugging Face Router fallback when local classifiers are unavailable
        if not hf_token:
            return None

        candidates = []
        banned_models = set()
        try:
            if os.path.exists(BANNED_HF_PATH):
                with open(BANNED_HF_PATH, "r", encoding="utf-8") as f:
                    banned_models = {line.strip() for line in f if line.strip()}
        except Exception:
            pass

        models_to_try = []
        if primary_model:
            if primary_model == "imjeffharris/pokemon_classifier":
                primary_model = "imjeffhi/pokemon_classifier"
            models_to_try.append(primary_model)

        backup_models = [
            "imjeffhi/pokemon_classifier",
            "skshmjn/Pokemon-classifier-gen9-1025",
            "imzynoxprince/pokemons-image-classifier-gen1-gen9",
            "JJMack/pokemon_gen1_9_classifier",
            "dima806/pokemon-image-classification",
            "mtmptr/pokemon_classifier"
        ]

        if all(m in banned_models for m in backup_models):
            banned_models = set()
            try:
                os.remove(BANNED_HF_PATH)
            except Exception:
                pass

        for m in backup_models:
            if m not in models_to_try and m not in banned_models:
                models_to_try.append(m)

        def query_single_model(model_id):
            res = query_huggingface(img_bytes, hf_token, model_id, content_type=content_type)
            if res == "DNS_ERROR" or res is None or not isinstance(res, list):
                return None
            for pred in res[:3]:
                pred_name = pred.get("label", "").lower().strip()
                if "_" in pred_name:
                    pred_name = pred_name.split("_")[-1]
                if not valid_pokemon or pred_name in valid_pokemon:
                    return (pred_name, pred.get("score", 0), model_id)
            return None

        global LATEST_SPAWN_PREDICTIONS
        LATEST_SPAWN_PREDICTIONS.clear()

        try:
            with ThreadPoolExecutor(max_workers=3) as executor:
                futures = {executor.submit(query_single_model, m): m for m in models_to_try[:5]}
                for future in as_completed(futures, timeout=10):
                    try:
                        result = future.result(timeout=1)
                        if result:
                            candidates.append(result)
                            LATEST_SPAWN_PREDICTIONS[result[2]] = result[0]
                            print(f"\033[92m[{PROJECT_NAME}] [HF] {result[2].split('/')[-1]} -> {result[0]} ({result[1]:.2f})\033[0m")
                    except Exception:
                        pass
        except Exception:
            pass

        if candidates:
            name_counts = Counter(c[0] for c in candidates)
            unique_names = list(name_counts.keys())
            unique_names.sort(
                key=lambda name: (name_counts[name], max(c[1] for c in candidates if c[0] == name)),
                reverse=True,
            )
            print(f"\033[92m[{PROJECT_NAME}] [AI] Selected candidates for catch attempt: {unique_names}\033[0m")
            return unique_names

    except Exception as e:
        print(f"[{PROJECT_NAME}] Image classification exception: {e}")
    return None


def _normalize_hint_token(text):
    """Normalizes spaces, dots, and hyphens into '-' while keeping '_' wildcards intact."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    text = text.replace("\\_", "_").strip()
    text = re.sub(r"[.\s'-]+", "-", text)
    return text.strip("-")


def extract_hint_matches(content, all_pokes):
    """Matches a Poketwo hint message (including multi-word and punctuated names) against pokemon.txt."""
    m = re.search(r"the pok[eé]mon is\s+(.+?)[.!]?\s*$", content, re.IGNORECASE)
    if not m:
        return []
    raw_hint = m.group(1).strip()
    norm_hint = _normalize_hint_token(raw_hint)
    if not norm_hint:
        return []

    regex = re.compile(f"^{re.escape(norm_hint).replace('_', '.')}$", re.IGNORECASE)
    matches = []
    seen = set()
    for p in all_pokes:
        norm_p = _normalize_hint_token(p)
        if regex.match(norm_p) and p not in seen:
            seen.add(p)
            matches.append(p)
    return matches


def try_click_catch_button(bot, msg, channel_id):
    """Clicks the catch button immediately if present on the spawn message."""
    try:
        components = msg.get("components", [])
        for action_row in components:
            for component in action_row.get("components", []):
                if component.get("type") == 2:  # Button component
                    label = component.get("label", "").lower()
                    custom_id = component.get("custom_id", "")
                    if "catch" in label or "c" == label:
                        from interaction_handler import get_bot
                        b = get_bot() or bot
                        b.click(
                            msg.get("author", {}).get("id", ""),
                            channel_id,
                            msg.get("id", ""),
                            msg.get("flags", 0),
                            custom_id,
                            2
                        )
                        RECENT_SENT_CATCHES[channel_id] = time.time()
                        log_to_nexus("Button Catch", "COMMON", "", details="Clicked catch button", bot_source="POKETWO")
                        return True
    except Exception as e:
        print(f"[{PROJECT_NAME}] [BUTTON] Click error: {e}")
    return False

def on_message(resp, bot, token):
    global LAST_CATCH_TIME, LAST_SUCCESSFUL_CATCH_TIME, LAST_HINT_TIME, ACTIVE_CONFIRMATIONS
    
    if resp.event.message:
        msg = resp.parsed.auto()
        author_id = msg.get("author", {}).get("id")
        content = msg.get("content", "")
        channel_id = msg.get("channel_id")
        
        state = get_node_state(token)
        config = read_config()
        target_channels_str = state.get("pokemon_channel", "").strip()
        guild_id = msg.get("guild_id")
        
        # Enforce listening strictly to the configured Pokemon Channels or Guilds
        if target_channels_str:
            allowed = [c.strip() for c in target_channels_str.split(",") if c.strip()]
            if channel_id not in allowed and str(guild_id) not in allowed:
                return
        
        # Captcha Security Failsafe Scanner
        if author_id == POKETWO_ID and ("verify" in content.lower() or "captcha" in content.lower() or ("http" in content.lower() and "link" in content.lower())):
            try:
                from web_server import add_log
                update_node_state(token, {"catch_enabled": False, "spam_enabled": False})
                add_log(f"ALERT: Captcha detected! Link: {content} — AUTO-HALTED ALL ENGINES FOR SECURITY.")
            except Exception as e:
                print(f"[{PROJECT_NAME}] Failed to halt on captcha: {e}")
        
        # Prompt Confirmation Scanner
        if author_id == POKETWO_ID and msg.get("components"):
            yes_id = None
            no_id = None
            for row in msg.get("components", []):
                for component in row.get("components", []):
                    if component.get("type") == 2:
                        label = component.get("label", "").lower()
                        custom_id = component.get("custom_id", "")
                        style = component.get("style")
                        if "yes" in label or "confirm" in label or "accept" in label or style == 3:
                            yes_id = custom_id
                        if "no" in label or "cancel" in label or "deny" in label or style == 4:
                            no_id = custom_id
            if yes_id or no_id:
                ACTIVE_CONFIRMATIONS[channel_id] = {
                    "message_id": msg.get("id"),
                    "author_id": msg.get("author", {}).get("id"),
                    "flags": msg.get("flags", 0),
                    "yes_id": yes_id,
                    "no_id": no_id,
                    "timestamp": time.time()
                }

        # Detection of Catch Confirmation
        if author_id == POKETWO_ID and "congratulations" in content.lower():
            LAST_SUCCESSFUL_CATCH_TIME = time.time()
            try:
                from web_server import _config_lock
                from utils import write_config
                with _config_lock:
                    c = read_config()
                    c["spam_paused_until"] = "0"
                    write_config(c)
            except Exception: pass
            try:
                # re is imported at top-level
                level = "?"
                pokemon_name = "Pokemon"
                
                # Match "caught a Level 42 Timburr..." case-insensitively
                match = re.search(r"caught\s+a\s+[lL]evel\s+(\d+)\s+([^!\n]+)", content)
                if match:
                    level = match.group(1).strip()
                    raw_name = match.group(2).strip()
                    # Clean raw_name: remove gender tags (:female:, :male:), IV percentage e.g. (36.02%), and trailing dots/exclamations
                    clean_name = re.sub(r'<a?:[^:>]+:\d+>|:(?:female|male):', '', raw_name, flags=re.IGNORECASE)
                    clean_name = re.sub(r'\([\d\.\%]+\)', '', clean_name)
                    pokemon_name = clean_name.strip()
                else:
                    # Fallback split attempt
                    if "caught a level" in content.lower():
                        name_part = content.lower().split("caught a level")[1].split("!")[0].strip()
                        parts = name_part.split()
                        if parts and parts[0].isdigit():
                            level = parts[0]
                            pokemon_name = " ".join(parts[1:])
                        else:
                            pokemon_name = name_part

                rarity = get_rarity(pokemon_name)
                
                # Verification & Banning
                global LATEST_SPAWN_PREDICTIONS
                if LATEST_SPAWN_PREDICTIONS:
                    bad_models = []
                    for model_id, pred in LATEST_SPAWN_PREDICTIONS.items():
                        if pred != pokemon_name.lower():
                            bad_models.append(model_id)
                    
                    if bad_models:
                        try:
                            with open(BANNED_HF_PATH, "a", encoding="utf-8") as bf:
                                for bm in bad_models:
                                    bf.write(f"{bm}\n")
                                    print_and_log(f"[{PROJECT_NAME}] [VERIFIER] Model {bm.split('/')[-1]} guessed '{LATEST_SPAWN_PREDICTIONS[bm]}' but it was '{pokemon_name}'. Model struck off list!", "\033[91m")
                        except Exception as e:
                            print(f"Error banning models: {e}")
                    LATEST_SPAWN_PREDICTIONS.clear()
                
                # Bulletproof Self Identification
                from utils import get_self_info
                info = get_self_info(token) if token else {}
                u_id = info.get("id", "")
                u_name = info.get("username", "").lower()
                u_gname = info.get("global_name", "").lower()

                cnt_lower = content.lower()
                is_self = False

                if u_id and (u_id in content or f"<@{u_id}>" in content or f"<@!{u_id}>" in content):
                    is_self = True
                elif u_name and (f"@{u_name}" in cnt_lower or u_name in cnt_lower):
                    is_self = True
                elif u_gname and (f"@{u_gname}" in cnt_lower or u_gname in cnt_lower):
                    is_self = True
                elif time.time() - RECENT_SENT_CATCHES.get(channel_id, 0) < 20:
                    is_self = True

                status_str = "success" if is_self else "failed"
                
                try:
                    from web_server import broadcast_engine_state
                    broadcast_engine_state("caught" if is_self else "missed", pokemon_name)
                except Exception:
                    pass
                
                img_url = CHANNEL_IMAGES.get(channel_id, "")
                # Learn revealed Pokemon species & spawn artwork so missed catches succeed next time
                added_txt, _ = _remember_pokemon(channel_id, pokemon_name, img_url)
                learned_label = pokemon_name if added_txt else ""
                print_and_log(f"[{PROJECT_NAME}] [METRICS LOG] Catch result: {pokemon_name} (Lvl {level}, {rarity}) - Status: {status_str.upper()}", "\033[92m" if is_self else "\033[91m")
                log_to_nexus(pokemon_name, rarity, token, img_url, details=level, bot_source="POKETWO", status=status_str, learned_name=learned_label)

                # Real-Time Pokécoin Balance Update from Catch Message & Embeds
                full_text = content
                for embed in msg.get("embeds", []):
                    full_text += " " + embed.get("title", "") + " " + embed.get("description", "")
                
                coin_match = re.search(r'(?:received|earned|\+)\s*([\d,]+)\s*pokécoins?', full_text, re.IGNORECASE)
                if coin_match and is_self:
                    try:
                        earned_coins = int(coin_match.group(1).replace(',', ''))
                        cur_cfg = read_config()
                        old_bal = int(cur_cfg.get("pokecoins_balance", "0") or 0)
                        new_bal = old_bal + earned_coins
                        cur_cfg["pokecoins_balance"] = str(new_bal)
                        from utils import write_config
                        write_config(cur_cfg)
                        from web_server import broadcast_balance
                        broadcast_balance(str(new_bal))
                        print_and_log(f"[{PROJECT_NAME}] [POKECOINS] Earned +{earned_coins} Pokécoins! Total Balance: {new_bal} Pokécoins", "\033[92m")
                    except Exception as coin_err:
                        print(f"Error accumulating pokecoins: {coin_err}")

            except Exception as e:
                print_and_log(f"[{PROJECT_NAME}] Error logging catch to nexus: {e}", "\033[91m")

        # Pokecoins Balance Response Listener
        if author_id == POKETWO_ID:
            full_text = content
            for embed in msg.get("embeds", []):
                full_text += " " + embed.get("title", "") + " " + embed.get("description", "")
            
            if "pokécoin" in full_text.lower() or "pokecoin" in full_text.lower() or "balance" in full_text.lower():
                bal_match = re.search(r'(?:have|balance|total)\s*(?::|\s)\s*\*?\*?([\d,]+)\*?\*?\s*pokécoins?', full_text, re.IGNORECASE)
                if bal_match:
                    clean_bal = bal_match.group(1).replace(',', '')
                    if clean_bal.isdigit():
                        try:
                            cur_cfg = read_config()
                            cur_cfg["pokecoins_balance"] = clean_bal
                            from utils import write_config
                            write_config(cur_cfg)
                            from web_server import broadcast_balance
                            broadcast_balance(clean_bal)
                            print_and_log(f"[{PROJECT_NAME}] [POKECOINS] Live Balance updated: {clean_bal} Pokécoins", "\033[92m")
                        except Exception as e:
                            print(f"Error broadcasting balance: {e}")

        # Wrong Pokemon Guessed
        if author_id == POKETWO_ID and "that is the wrong" in content.lower():
            print_and_log(f"[{PROJECT_NAME}] Wrong guess detected! Requesting hint after delay...", "\033[93m")
            def send_delayed_hint():
                global LAST_HINT_TIME
                time.sleep(2.5)
                LAST_HINT_TIME = time.time()
                bot.sendMessage(channel_id, f"<@{POKETWO_ID}> h")
            threading.Thread(target=send_delayed_hint, daemon=True).start()

        # Hint Solver with Detailed Candidate & Command Logging
        if author_id == POKETWO_ID and "the pokémon is" in content.lower():
            try:
                print_and_log(f"[{PROJECT_NAME}] [HINT RECEIVED] Raw message: {content}", "\033[93m")

                with open(POKEMON_TXT_PATH, "r", encoding="utf-8") as f:
                    all_pokes = [p.strip() for p in f.read().splitlines() if p.strip()]

                matches = extract_hint_matches(content, all_pokes)
                if matches:
                    print_and_log(f"[{PROJECT_NAME}] [HINT MATCHES] Found {len(matches)} candidate(s): {matches[:5]}{'...' if len(matches)>5 else ''}", "\033[96m")
                    guess = random.choice(matches)
                    print_and_log(f"[{PROJECT_NAME}] [HINT SOLVER] Selected candidate: {guess}. Dispatching catch...", "\033[92m")
                    try:
                        from web_server import broadcast_engine_state
                        broadcast_engine_state("identified", guess)
                    except Exception:
                        pass

                    global LAST_CATCH_TIME
                    LAST_CATCH_TIME = time.time()

                    def send_hint_catch(p_guess, c_id):
                        time.sleep(2.0)
                        cmd_text = f"<@{POKETWO_ID}> c {p_guess}"
                        bot.sendMessage(c_id, cmd_text)
                        RECENT_SENT_CATCHES[c_id] = time.time()
                        print_and_log(f"[{PROJECT_NAME}] [HINT SENT] Catch command sent: {cmd_text}", "\033[92m")

                    threading.Thread(target=send_hint_catch, args=(guess, channel_id), daemon=True).start()
                else:
                    print_and_log(f"[{PROJECT_NAME}] [HINT SOLVER] No Pokémon in dictionary matched hint: {content}", "\033[91m")
            except Exception as e:
                print_and_log(f"[{PROJECT_NAME}] Hint solver error: {e}", "\033[91m")

        # Fled Pokemon Tracker & Auto-Learning
        if author_id == POKETWO_ID:
            fled_matches = []
            if "fled" in content.lower() and "wild" in content.lower():
                fled_matches.append(content)
            for embed in msg.get("embeds", []):
                t = embed.get("title", "")
                d = embed.get("description", "")
                if "fled" in t.lower() and "wild" in t.lower():
                    fled_matches.append(t)
                if "fled" in d.lower() and "wild" in d.lower():
                    fled_matches.append(d)
                    
            for text_to_check in fled_matches:
                try:
                    match = re.search(r"wild\s+([^.\n!]+)\s+fled", text_to_check, re.IGNORECASE)
                    if match:
                        fled_raw = match.group(1).strip()
                        fled_name = re.sub(r'[*_\\]', '', fled_raw).strip().title()
                        if fled_name:
                            print_and_log(f"[{PROJECT_NAME}] [FLED DETECTED] Wild {fled_name} fled!", "\033[93m")
                            
                            try:
                                from web_server import _config_lock
                                from utils import write_config
                                with _config_lock:
                                    c = read_config()
                                    c["spam_paused_until"] = "0"
                                    write_config(c)
                            except Exception: pass
                            
                            try:
                                from web_server import broadcast_engine_state
                                broadcast_engine_state("missed", fled_name)
                            except Exception:
                                pass

                            try:
                                img_url = CHANNEL_IMAGES.get(channel_id, "")
                                added_txt, learned_vis = _remember_pokemon(channel_id, fled_name, img_url)
                                learned_label = fled_name if (added_txt or learned_vis) else ""
                                log_to_nexus(fled_name, get_rarity(fled_name), token, img_url, text_to_check, bot_source="POKETWO", status="failed", learned_name=learned_label)
                            except Exception:
                                pass
                            break
                except Exception as flee_err:
                    print(f"[{PROJECT_NAME}] Flee extraction error: {flee_err}")


        # AI Image Catching Logic
        embeds = msg.get("embeds", [])
        if author_id == POKETWO_ID and embeds:
            for embed in embeds:
                url = embed.get("image", {}).get("url", "") or embed.get("thumbnail", {}).get("url", "")
                title = embed.get("title", "").lower()
                desc = embed.get("description", "").lower()
                
                is_spawn_embed = "wild pokémon has appeared" in title or "guess the pokémon" in desc
                
                if is_spawn_embed and url:
                    CHANNEL_IMAGES[channel_id] = url
                    image_catch_active = config.get("image_catch_enabled", "true") != "false"
                    if not state.get("catch_enabled", True) or not image_catch_active:
                        return

                    hf_token = state.get("huggingface_token", "").strip()
                    hf_model = state.get("huggingface_model", "skshmjn/Pokemon-classifier-gen9-1025").strip()

                    print_and_log(f"[{PROJECT_NAME}] Spawn detected. Starting AI classification sequence...", "\033[96m")

                    # Pause the spawner for 25s so the spawn doesn't get buried
                    try:
                        from web_server import _config_lock
                        from utils import write_config
                        with _config_lock:
                            c = read_config()
                            c["spam_paused_until"] = str(time.time() + 25.0)
                            write_config(c)
                    except Exception:
                        pass

                    try:
                        from web_server import broadcast_engine_state
                        broadcast_engine_state("detected", url)
                    except Exception:
                        pass

                    def _process_spawn(spawn_url, tok, model_name, c_id):
                        try:
                            img_resp = requests.get(spawn_url, timeout=10)
                            if img_resp.status_code == 200:
                                CHANNEL_IMAGE_BYTES[c_id] = img_resp.content
                        except Exception:
                            pass
                        pokemon_names = classify_pokemon(spawn_url, tok, model_name)
                        if pokemon_names:
                            catch_delay = 2.0
                            print_and_log(f"[{PROJECT_NAME}] [AI] Identified candidates: {pokemon_names}. Waiting {catch_delay:.2f}s to catch...", "\033[92m")
                            try:
                                from web_server import broadcast_engine_state
                                broadcast_engine_state("identified", pokemon_names[0])
                            except Exception:
                                pass

                            time.sleep(catch_delay)

                            global LAST_CATCH_TIME
                            for p_name in pokemon_names:
                                bot.sendMessage(c_id, f"<@{POKETWO_ID}> c {p_name}")
                                RECENT_SENT_CATCHES[c_id] = time.time()
                                LAST_CATCH_TIME = time.time()
                                print_and_log(f"[{PROJECT_NAME}] [AI] CATCH sent for: {p_name}", "\033[92m")
                                time.sleep(1.0)

                            try:
                                from web_server import broadcast_engine_state
                                broadcast_engine_state("catch_sent")
                            except Exception:
                                pass

                            def timeout_hint(spawn_time, ch_id):
                                global LAST_HINT_TIME
                                time.sleep(8.0)
                                if LAST_SUCCESSFUL_CATCH_TIME < spawn_time and LAST_HINT_TIME < spawn_time:
                                    print_and_log(f"[{PROJECT_NAME}] 8s passed without catch confirmation. Dispatching fallback hint...", "\033[93m")
                                    LAST_HINT_TIME = time.time()
                                    bot.sendMessage(ch_id, f"<@{POKETWO_ID}> h")

                            threading.Thread(target=timeout_hint, args=(LAST_CATCH_TIME, c_id), daemon=True).start()
                        else:
                            print_and_log(f"[{PROJECT_NAME}] Could not identify Pokemon from image. Waiting 8s before fallback hint...", "\033[93m")

                            def delayed_fallback_hint(ch_id, spawn_time):
                                global LAST_HINT_TIME
                                time.sleep(8.0)
                                if LAST_SUCCESSFUL_CATCH_TIME < spawn_time and LAST_HINT_TIME < spawn_time:
                                    print_and_log(f"[{PROJECT_NAME}] 8s elapsed. Sending fallback hint command...", "\033[93m")
                                    LAST_HINT_TIME = time.time()
                                    bot.sendMessage(ch_id, f"<@{POKETWO_ID}> h")

                            threading.Thread(target=delayed_fallback_hint, args=(c_id, time.time()), daemon=True).start()

                    threading.Thread(target=_process_spawn, args=(url, hf_token, hf_model, channel_id), daemon=True).start()

        # Immediate button click catching
        if author_id == POKETWO_ID and msg.get("components"):
            button_catch_active = config.get("catch_enabled", "true") != "false"
            if state.get("catch_enabled", True) and button_catch_active:
                curr_time = time.time()
                if curr_time - LAST_CATCH_TIME >= COOLDOWN_PERIOD:
                    if try_click_catch_button(bot, msg, channel_id):
                        LAST_CATCH_TIME = time.time()

def should_send_balance_check(config=None, now=None):
    """Returns True when at least BALANCE_CHECK_INTERVAL (6 hours) elapsed since last balance check."""
    cfg = config if config is not None else read_config()
    ts = now if now is not None else time.time()
    try:
        last_ts = float(cfg.get("last_balance_check", "0") or 0)
    except (ValueError, TypeError):
        last_ts = 0.0
    return (ts - last_ts) >= BALANCE_CHECK_INTERVAL


def record_balance_check(now=None):
    """Persists timestamp of last balance command so restarts preserve the fixed 6h cadence."""
    ts = int(now if now is not None else time.time())
    try:
        from web_server import _config_lock
        from utils import write_config
        with _config_lock:
            cur = read_config()
            cur["last_balance_check"] = str(ts)
            write_config(cur)
    except Exception:
        pass


def run_balance_checker(bot, token=None):
    time.sleep(15)
    while True:
        sleep_seconds = 300
        try:
            config = read_config()
            now = time.time()
            if should_send_balance_check(config, now=now):
                state = get_node_state(token) if token else {}
                target_chan = state.get("pokemon_channel") or config.get("pokemon_channel", "").strip()
                if target_chan:
                    chan_id = target_chan.split(",")[0].strip()
                    if chan_id:
                        record_balance_check(now=now)
                        print_and_log(f"[{PROJECT_NAME}] [POKECOINS] Requesting fixed 6h balance check via <@{POKETWO_ID}> bal...", "\033[94m")
                        bot.sendMessage(chan_id, f"<@{POKETWO_ID}> bal")
                        sleep_seconds = BALANCE_CHECK_INTERVAL
            else:
                try:
                    last_ts = float(config.get("last_balance_check", "0") or 0)
                except (ValueError, TypeError):
                    last_ts = 0.0
                remaining = max(30, BALANCE_CHECK_INTERVAL - (now - last_ts))
                sleep_seconds = min(remaining, 300)
        except Exception as e:
            print(f"[POKECOINS] Error sending bal command: {e}")
        time.sleep(sleep_seconds)

def _prewarm_deployment_onnx():
    """Pre-loads ONNX session on Render/Docker startup so the first spawn matches immediately."""
    try:
        import onnx_classifier
        ok = onnx_classifier.init_onnx_models()
        if ok:
            print_and_log(f"[{PROJECT_NAME}] [ONNX] Deployment vision model warmed up and ready.")
    except Exception as e:
        print(f"[{PROJECT_NAME}] [ONNX] Pre-warm skipped: {e}")


def setup(bot, token=None):
    mode_label = "DEPLOYMENT ONNX" if is_deployment_env() else "LOCAL PYTORCH + ONNX FALLBACK"
    print(f"\033[96m[{PROJECT_NAME}] I_CATCH MODULE ARMED ({mode_label}).\033[0m")
    if is_deployment_env():
        threading.Thread(target=_prewarm_deployment_onnx, daemon=True).start()
    bot.gateway.command({"function": lambda resp: on_message(resp, bot, token), "name": "MESSAGE_CREATE"})

    threading.Thread(target=run_balance_checker, args=(bot, token), daemon=True).start()

