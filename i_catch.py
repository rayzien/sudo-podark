import gc
import os
import queue
import re
import requests
import time
import random
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dotenv import load_dotenv
from utils import (
    log_to_nexus,
    read_config,
    write_config,
    adjust_pokecoins,
    clean_pokemon_name,
    normalize_hint_token,
    get_self_id,
    is_render_env,
)
from utility_controller import get_node_state, update_node_state

# SIGNATURE: DEPLOYED_BY_RAYZIEN_SECURE_HASH_8F3B92

load_dotenv()
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
POKEMON_TXT_PATH = os.path.join(BASE_DIR, "pokemon.txt")
BANNED_HF_PATH = os.path.join(BASE_DIR, "banned_hf_models.txt")
POKETWO_ID = "716390085896962058"
PROJECT_NAME = os.getenv("PROJECT_NAME", "DARK ZEUS")
BALANCE_CHECK_INTERVAL = 21600  # Fixed once per 6 hours (in seconds)
RENDER_WAIT_MULTIPLIER = 1.10
RENDER_QUEUE_GAP_SECONDS = float(os.environ.get("RENDER_QUEUE_GAP_SECONDS", "2.0"))

_RENDER_SPAWN_QUEUE = None
_RENDER_QUEUE_STARTED = False
_RENDER_QUEUE_LOCK = threading.Lock()
_LAST_RENDER_AI_DONE_TS = 0.0
_RENDER_QUEUE_DEPTH = 0


def get_wait_multiplier():
    """Returns 1.10 when running on Render for steady cadence, otherwise 1.0."""
    return RENDER_WAIT_MULTIPLIER if is_render_env() else 1.0


def _ensure_render_queue_worker():
    global _RENDER_SPAWN_QUEUE, _RENDER_QUEUE_STARTED
    if _RENDER_QUEUE_STARTED:
        return
    with _RENDER_QUEUE_LOCK:
        if _RENDER_QUEUE_STARTED:
            return
        _RENDER_SPAWN_QUEUE = queue.SimpleQueue()

        def _queue_worker():
            global _LAST_RENDER_AI_DONE_TS, _RENDER_QUEUE_DEPTH
            while True:
                item = _RENDER_SPAWN_QUEUE.get()
                if item is None:
                    continue
                fn, args = item
                try:
                    if _LAST_RENDER_AI_DONE_TS > 0:
                        elapsed = time.time() - _LAST_RENDER_AI_DONE_TS
                        gap = RENDER_QUEUE_GAP_SECONDS - elapsed
                        if gap > 0:
                            print_and_log(
                                f"[{PROJECT_NAME}] [RENDER QUEUE] Cooling down {gap:.1f}s ({RENDER_QUEUE_GAP_SECONDS:.1f}s queue gap) before next AI check...",
                                "\033[93m",
                            )
                            time.sleep(gap)
                    fn(*args)
                except Exception as q_err:
                    print(f"[{PROJECT_NAME}] [RENDER QUEUE] Worker exception: {q_err}")
                finally:
                    _LAST_RENDER_AI_DONE_TS = time.time()
                    with _RENDER_QUEUE_LOCK:
                        _RENDER_QUEUE_DEPTH = max(0, _RENDER_QUEUE_DEPTH - 1)
                    gc.collect()

        threading.Thread(target=_queue_worker, daemon=True).start()
        _RENDER_QUEUE_STARTED = True


def enqueue_spawn_task(fn, *args):
    """On Render, serializes AI spawn classification through a single-worker FIFO queue (<400MB RAM)."""
    global _RENDER_QUEUE_DEPTH
    if is_render_env():
        _ensure_render_queue_worker()
        with _RENDER_QUEUE_LOCK:
            _RENDER_QUEUE_DEPTH += 1
            pos = _RENDER_QUEUE_DEPTH
        if pos > 1:
            print_and_log(
                f"[{PROJECT_NAME}] [RENDER QUEUE] Queued spawn request #{pos} ({RENDER_QUEUE_GAP_SECONDS:.1f}s gap).",
                "\033[96m",
            )
        _RENDER_SPAWN_QUEUE.put((fn, args))
    else:
        threading.Thread(target=fn, args=args, daemon=True).start()


def is_deployment_env():
    """Returns True when running in a deployment/constrained host (Render, Docker, Termux, or DARK_ENGINE=onnx)."""
    if is_render_env():
        return True
    if os.environ.get("DOCKER") == "1":
        return True
    if os.environ.get("TERMUX_VERSION"):
        return True
    if "com.termux" in os.environ.get("PREFIX", ""):
        return True
    if os.environ.get("DARK_ENGINE", "").lower() == "onnx":
        return True
    return False

DEFAULT_RENDER_AI_WAIT_SEC = 25.0
MIN_RENDER_AI_WAIT_SEC = 8.0
MAX_RENDER_AI_WAIT_SEC = 60.0
RENDER_AI_HEADROOM_SEC = 3.0

# Global & per-channel cooldown trackers
LAST_CATCH_TIME = 0.0
LAST_SUCCESSFUL_CATCH_TIME = 0.0
LAST_HINT_TIME = 0.0
COOLDOWN_PERIOD = 0.0  # Allow sequential catches immediately
ACTIVE_CONFIRMATIONS = {}  # channel_id: {message_id, author_id, flags, yes_id, no_id, timestamp}
CHANNEL_IMAGES = {}
CHANNEL_IMAGE_BYTES = {}
RECENT_SENT_CATCHES = {}  # channel_id: timestamp
CHANNEL_LAST_SPAWN_TS = {}  # channel_id: timestamp
CHANNEL_AI_START_TS = {}  # channel_id: timestamp
CHANNEL_LAST_CAUGHT_TS = {}  # channel_id: timestamp
CHANNEL_LAST_HINT_TS = {}  # channel_id: timestamp
LATEST_SPAWN_PREDICTIONS = {}  # model_id: prediction


def get_render_ai_wait_sec(config=None):
    """Returns the learned Render-only per-catch AI wait budget (default 25.0s)."""
    cfg = config if config is not None else read_config()
    raw = str((cfg or {}).get("render_ai_wait_sec", "") or "").strip()
    if raw:
        try:
            val = float(raw)
            if val >= MIN_RENDER_AI_WAIT_SEC:
                return min(MAX_RENDER_AI_WAIT_SEC, round(val, 2))
        except ValueError:
            pass
    return DEFAULT_RENDER_AI_WAIT_SEC


def _schedule_fallback_hint(bot, ch_id, ref_ts, wait_s, message_text):
    """Schedules a channel-scoped fallback hint only if no catch/hint completed after ref_ts."""
    def _wait_and_hint():
        global LAST_HINT_TIME
        time.sleep(wait_s)
        last_caught = CHANNEL_LAST_CAUGHT_TS.get(ch_id, 0.0)
        last_hint = CHANNEL_LAST_HINT_TS.get(ch_id, 0.0)
        if last_caught < ref_ts and last_hint < ref_ts:
            print_and_log(message_text, "\033[93m")
            now_h = time.time()
            LAST_HINT_TIME = now_h
            CHANNEL_LAST_HINT_TS[ch_id] = now_h
            bot.sendMessage(ch_id, f"<@{POKETWO_ID}> h")

    threading.Thread(target=_wait_and_hint, daemon=True).start()


def record_render_ai_learning(elapsed_sec):
    """
    Render-only adaptive learning:
    Counts seconds taken per AI catch and updates Supabase `render_ai_wait_sec` / `render_ai_last_sec`.
    If elapsed < 25s, stores learned faster budget; if >= 25s, raises budget in Supabase for next catches.
    """
    if not is_render_env():
        return None
    measured = round(max(1.0, float(elapsed_sec)), 2)
    if measured < DEFAULT_RENDER_AI_WAIT_SEC:
        # Preserve a small +3s headroom so slight latency variance does not clip the next AI catch
        learned = min(DEFAULT_RENDER_AI_WAIT_SEC, max(MIN_RENDER_AI_WAIT_SEC, round(measured + RENDER_AI_HEADROOM_SEC, 2)))
        tag = f"< {int(DEFAULT_RENDER_AI_WAIT_SEC)}s"
    else:
        learned = min(MAX_RENDER_AI_WAIT_SEC, round(measured + RENDER_AI_HEADROOM_SEC, 2))
        tag = f">= {int(DEFAULT_RENDER_AI_WAIT_SEC)}s"
    print_and_log(
        f"[{PROJECT_NAME}] [RENDER LEARN] AI catch completed in {measured:.2f}s ({tag}) -> stored Supabase budget: {learned:.2f}s",
        "\033[96m",
    )
    return {"render_ai_last_sec": f"{measured:.2f}", "render_ai_wait_sec": f"{learned:.2f}"}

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


def _extract_full_embed_text(content, embeds):
    """Combines message text with embed titles, descriptions, fields, and footers for Pokécoin parsing."""
    parts = [str(content or "")]
    for embed in (embeds or []):
        if not isinstance(embed, dict):
            continue
        if embed.get("title"):
            parts.append(str(embed["title"]))
        if embed.get("description"):
            parts.append(str(embed["description"]))
        for fld in (embed.get("fields") or []):
            if isinstance(fld, dict):
                if fld.get("name"):
                    parts.append(str(fld["name"]))
                if fld.get("value"):
                    parts.append(str(fld["value"]))
        footer = embed.get("footer")
        if isinstance(footer, dict) and footer.get("text"):
            parts.append(str(footer["text"]))
    return " ".join(parts)


def parse_earned_pokecoins(full_text):
    """Sums all earned Pokécoin grants inside a Pokétwo catch or quest message."""
    total = 0
    for m in re.findall(r'(?:received|earned|\+)\s*\*?\*?([\d,]+)\*?\*?\s*pok[eé]coins?', str(full_text or ""), re.IGNORECASE):
        try:
            total += int(m.replace(",", ""))
        except ValueError:
            pass
    return total


def parse_balance_pokecoins(full_text):
    """Extracts absolute Pokécoin balance from a Pokétwo balance message or embed."""
    txt = str(full_text or "")
    low = txt.lower()
    if "congratulations" in low or "you caught" in low:
        return None
    patterns = (
        r'(?:currently\s+have|have|balance|total)\s*(?::|\s)\s*\*?\*?([\d,]+)\*?\*?\s*pok[eé]coins?',
        r'pok[eé]coins?\s*[:\-]\s*\*?\*?([\d,]+)\*?\*?',
        r'pok[eé]coins?\s+\*?\*?([\d,]+)\*?\*?(?=\s|$|\n|shards)',
    )
    for pat in patterns:
        m = re.search(pat, txt, re.IGNORECASE)
        if m:
            clean_val = m.group(1).replace(",", "")
            if clean_val.isdigit():
                return clean_val
    return None


def _load_basic_pokemon():
    """Reads the static read-only baseline Pokemon list from pokemon.txt."""
    if not os.path.exists(POKEMON_TXT_PATH):
        return []
    try:
        with open(POKEMON_TXT_PATH, "r", encoding="utf-8") as f:
            return [line.strip() for line in f if line.strip()]
    except Exception:
        return []


def _load_merged_pokemon():
    """Merges read-only basic pokemon.txt entries with Supabase advanced dictionary species."""
    basic = _load_basic_pokemon()
    merged = list(basic)
    seen = {normalize_hint_token(p) for p in basic}
    try:
        import supabase
        for extra in supabase.get_cached_dictionary_names():
            tok = normalize_hint_token(extra)
            if tok and tok not in seen:
                seen.add(tok)
                merged.append(extra)
    except Exception:
        pass
    return merged


def _remember_pokemon(channel_id, pokemon_name, img_url="", record_dictionary=False, source="fled", details="", rarity=None):
    """Keeps pokemon.txt read-only, learns spawn visual signature, and records uncaught encounters in Supabase.
    Returns (added_to_dictionary, learned_visual)."""
    clean = clean_pokemon_name(pokemon_name)
    if not clean or clean.lower() == "pokemon":
        CHANNEL_IMAGE_BYTES.pop(channel_id, None)
        return False, False

    added_dict = False
    learned_vis = False
    dhash_val = ""

    img_bytes = CHANNEL_IMAGE_BYTES.pop(channel_id, None)
    if not img_bytes and img_url:
        try:
            r = requests.get(img_url, timeout=4)
            if r.status_code == 200:
                img_bytes = r.content
        except Exception:
            img_bytes = None
    if img_bytes:
        try:
            import visual_memory
            dhash_val = visual_memory.compute_image_dhash(img_bytes) or ""
            if visual_memory.learn_pokemon_image(img_bytes, clean):
                learned_vis = True
                print_and_log(f"[{PROJECT_NAME}] [MEMORY] Learned visual signature for {clean} (will auto-catch next time).", "\033[96m")
        except Exception as e:
            print(f"[{PROJECT_NAME}] Visual memory save error: {e}")

    if record_dictionary:
        try:
            import supabase
            basic_tokens = {normalize_hint_token(p) for p in _load_basic_pokemon()}
            is_new_species, entry = supabase.record_uncaught_pokemon(
                clean,
                rarity=rarity or get_rarity(clean),
                source=source,
                img_url=img_url,
                dhash=dhash_val,
                details=details,
                basic_hint_tokens=basic_tokens,
            )
            if entry:
                persisted = bool(entry.get("persisted"))
                added_dict = bool(is_new_species and persisted)
                if persisted:
                    if is_new_species:
                        print_and_log(f"[{PROJECT_NAME}] [AUTO-LEARN] Added new uncaught Pokémon to Supabase dictionary: {clean} ({entry.get('category', 'new_encounter')})", "\033[92m")
                    else:
                        print_and_log(f"[{PROJECT_NAME}] [DICTIONARY] Updated missed encounter in Supabase: {clean} (misses={entry.get('miss_count', 1)})", "\033[94m")
                elif is_new_species:
                    print_and_log(f"[{PROJECT_NAME}] [DICTIONARY] Cached uncaught Pokémon locally (Supabase offline): {clean}", "\033[94m")
        except Exception as e:
            print(f"[{PROJECT_NAME}] Supabase dictionary save error: {e}")

    return added_dict, learned_vis


SPECIAL_SPECIES = ["mew", "celebi", "jirachi", "deoxys", "phione", "manaphy", "darkrai", "shaymin", "arceus", "victini", "keldeo", "meloetta", "genesect", "diancie", "hoopa", "volcanion", "magearna", "marshadow", "zeraora", "meltan", "melmetal", "zarude", "calyrex", "articuno", "zapdos", "moltres", "mewtwo", "raikou", "entei", "suicune", "lugia", "ho-oh", "regirock", "regice", "registeel", "latias", "latios", "kyogre", "groudon", "rayquaza", "uxie", "mesprit", "azelf", "dialga", "palkia", "heatran", "regigigas", "giratina", "cresselia", "cobalion", "terrakion", "virizion", "tornadus", "thundurus", "reshiram", "zekrom", "landorus", "kyurem", "xerneas", "yveltal", "zygarde", "type: null", "silvally", "tapu koko", "tapu lele", "tapu bulu", "tapu fini", "cosmog", "cosmoem", "solgaleo", "lunala", "nihilego", "buzzwole", "pheromosa", "xurkitree", "celesteela", "kartana", "guzzlord", "necrozma", "poipole", "naganadel", "stakataka", "blacephalon", "zamazenta", "zacian", "eternatus", "kubfu", "urshifu", "regieleki", "regidrago", "glastrier", "spectrier", "enamorus"]

def get_rarity(name):
    name_lower = name.lower()
    if "shiny" in name_lower: return "SHINY"
    for s in SPECIAL_SPECIES:
        if s in name_lower: return "LEGENDARY"
    return "COMMON"

def _record_banned_hf_model(model_id):
    """Records an unsupported or consistently failing HF model ID once in banned_hf_models.txt."""
    if not model_id:
        return
    try:
        existing = set()
        if os.path.exists(BANNED_HF_PATH):
            with open(BANNED_HF_PATH, "r", encoding="utf-8") as bf:
                existing = {line.strip() for line in bf if line.strip()}
        if model_id not in existing:
            with open(BANNED_HF_PATH, "a", encoding="utf-8") as bf:
                bf.write(f"{model_id}\n")
    except Exception:
        pass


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
                if response.status_code in (400, 404, 410):
                    return "UNSUPPORTED"
                if response.status_code in (401, 402, 403):
                    return None
                res = response.json()
                if isinstance(res, dict) and "error" in res:
                    err_msg = res.get("error", "")
                    if "not supported" in err_msg.lower():
                        return "UNSUPPORTED"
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

        merged_pokes = _load_merged_pokemon()
        valid_pokemon = {p.lower().strip() for p in merged_pokes}
        valid_pokemon_tokens = {normalize_hint_token(p) for p in merged_pokes}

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

        if models_to_try and all(m in banned_models for m in models_to_try):
            return None

        for m in backup_models:
            if m not in models_to_try and m not in banned_models:
                models_to_try.append(m)

        def query_single_model(model_id):
            if model_id in banned_models:
                return None
            res = query_huggingface(img_bytes, hf_token, model_id, content_type=content_type)
            if res == "UNSUPPORTED":
                banned_models.add(model_id)
                _record_banned_hf_model(model_id)
                return None
            if res == "DNS_ERROR" or res is None or not isinstance(res, list):
                return None
            for pred in res[:3]:
                pred_name = pred.get("label", "").lower().strip()
                if "_" in pred_name:
                    pred_name = pred_name.split("_")[-1]
                if not valid_pokemon or pred_name in valid_pokemon or normalize_hint_token(pred_name) in valid_pokemon_tokens:
                    return (pred_name, pred.get("score", 0), model_id)
            return None

        global LATEST_SPAWN_PREDICTIONS
        LATEST_SPAWN_PREDICTIONS.clear()

        if is_render_env():
            render_batch = models_to_try[:3]
            for idx_m, m_id in enumerate(render_batch):
                result = query_single_model(m_id)
                if result:
                    candidates.append(result)
                    LATEST_SPAWN_PREDICTIONS[result[2]] = result[0]
                    print(f"\033[92m[{PROJECT_NAME}] [RENDER HF] {result[2].split('/')[-1]} -> {result[0]} ({result[1]:.2f})\033[0m")
                    break
                if idx_m < len(render_batch) - 1:
                    time.sleep(0.6)
        else:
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


_normalize_hint_token = normalize_hint_token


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

def on_message(resp, bot, token, stop_event=None):
    global LAST_CATCH_TIME, LAST_SUCCESSFUL_CATCH_TIME, LAST_HINT_TIME, ACTIVE_CONFIRMATIONS
    if stop_event is not None and stop_event.is_set():
        return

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
            caught_now = time.time()
            LAST_SUCCESSFUL_CATCH_TIME = caught_now
            CHANNEL_LAST_CAUGHT_TS[channel_id] = caught_now
            cfg_updates = {"spam_paused_until": "0"}
            sync_urgent = False
            try:
                ai_start = CHANNEL_AI_START_TS.pop(channel_id, None)
                sent_at = RECENT_SENT_CATCHES.get(channel_id, 0.0)
                hint_at = CHANNEL_LAST_HINT_TS.get(channel_id, 0.0)
                if is_render_env() and ai_start and sent_at >= ai_start and hint_at < ai_start:
                    learned_fields = record_render_ai_learning(caught_now - ai_start)
                    if learned_fields:
                        cfg_updates.update(learned_fields)
                        sync_urgent = True
            except Exception as learn_err:
                print(f"[{PROJECT_NAME}] [RENDER LEARN] Error recording timing: {learn_err}")
            try:
                write_config(cfg_updates, sync=sync_urgent)
            except Exception:
                pass
            try:
                # re is imported at top-level
                level = "?"
                pokemon_name = "Pokemon"
                
                # Match "caught a Level 42 Timburr..." case-insensitively
                match = re.search(r"caught\s+a\s+[lL]evel\s+(\d+)\s+([^!\n]+)", content)
                if match:
                    level = match.group(1).strip()
                    raw_name = match.group(2).strip()
                    pokemon_name = clean_pokemon_name(raw_name)
                else:
                    # Fallback split attempt
                    if "caught a level" in content.lower():
                        name_part = content.lower().split("caught a level")[1].split("!")[0].strip()
                        parts = name_part.split()
                        if parts and parts[0].isdigit():
                            level = parts[0]
                            pokemon_name = clean_pokemon_name(" ".join(parts[1:]))
                        else:
                            pokemon_name = clean_pokemon_name(name_part)

                rarity = get_rarity(pokemon_name)
                
                # Verification & Banning
                global LATEST_SPAWN_PREDICTIONS
                if LATEST_SPAWN_PREDICTIONS:
                    bad_models = []
                    for model_id, pred in LATEST_SPAWN_PREDICTIONS.items():
                        if pred != pokemon_name.lower():
                            bad_models.append(model_id)
                    
                    if bad_models:
                        for bm in bad_models:
                            _record_banned_hf_model(bm)
                            print_and_log(f"[{PROJECT_NAME}] [VERIFIER] Model {bm.split('/')[-1]} guessed '{LATEST_SPAWN_PREDICTIONS[bm]}' but it was '{pokemon_name}'. Model struck off list!", "\033[91m")
                    LATEST_SPAWN_PREDICTIONS.clear()
                
                # Bulletproof Self Identification
                from utils import get_self_info
                info = get_self_info(token) if token else {}
                u_id = str(info.get("id", "") or "")
                if not u_id:
                    session_user = getattr(getattr(getattr(bot, "gateway", None), "session", None), "user", None)
                    if isinstance(session_user, dict):
                        u_id = str(session_user.get("id", "") or "")
                u_name = (info.get("username", "") or "").lower().strip()
                u_gname = (info.get("global_name", "") or "").lower().strip()

                cnt_lower = content.lower()
                is_self = False
                mentions = re.findall(r"<@!?(\d+)>", content)

                if u_id and mentions:
                    is_self = u_id in mentions
                elif u_id and re.search(rf"(?<!\d){re.escape(u_id)}(?!\d)", content):
                    is_self = True
                elif not mentions and u_name and re.search(rf"(?<!\w)@?{re.escape(u_name)}(?!\w)", cnt_lower):
                    is_self = True
                elif not mentions and u_gname and re.search(rf"(?<!\w)@?{re.escape(u_gname)}(?!\w)", cnt_lower):
                    is_self = True
                elif (not u_id or not mentions) and time.time() - RECENT_SENT_CATCHES.get(channel_id, 0) < 20:
                    is_self = True

                RECENT_SENT_CATCHES.pop(channel_id, None)

                status_str = "success" if is_self else "failed"
                
                try:
                    from web_server import broadcast_engine_state
                    broadcast_engine_state("caught" if is_self else "missed", pokemon_name)
                except Exception:
                    pass
                
                img_url = CHANNEL_IMAGES.pop(channel_id, "")
                # Learn revealed Pokemon species & spawn artwork; only record uncaught encounters to Supabase dictionary
                added_dict, learned_vis = _remember_pokemon(
                    channel_id,
                    pokemon_name,
                    img_url,
                    record_dictionary=(not is_self),
                    source="caught_by_other",
                    details=f"Caught by other user (Lvl {level})",
                    rarity=rarity,
                )
                learned_label = pokemon_name if (added_dict or (not is_self and learned_vis)) else ""
                print_and_log(f"[{PROJECT_NAME}] [METRICS LOG] Catch result: {pokemon_name} (Lvl {level}, {rarity}) - Status: {status_str.upper()}", "\033[92m" if is_self else "\033[91m")
                log_to_nexus(pokemon_name, rarity, token, img_url, details=level, bot_source="POKETWO", status=status_str, learned_name=learned_label)

                # Real-Time Pokécoin Balance Update from Catch Message & Embeds
                full_text = _extract_full_embed_text(content, msg.get("embeds", []))
                earned_coins = parse_earned_pokecoins(full_text)
                if earned_coins > 0 and is_self:
                    try:
                        new_bal = adjust_pokecoins(delta=earned_coins)
                        from web_server import broadcast_balance
                        broadcast_balance(str(new_bal), persist=False)
                        print_and_log(f"[{PROJECT_NAME}] [POKECOINS] Earned +{earned_coins} Pokécoins! Total Balance: {new_bal} Pokécoins", "\033[92m")
                    except Exception as coin_err:
                        print(f"Error accumulating pokecoins: {coin_err}")

            except Exception as e:
                print_and_log(f"[{PROJECT_NAME}] Error logging catch to nexus: {e}", "\033[91m")

        # Pokecoins Balance Response Listener
        if author_id == POKETWO_ID:
            full_text = _extract_full_embed_text(content, msg.get("embeds", []))
            low_full = full_text.lower()
            if "pokécoin" in low_full or "pokecoin" in low_full or "balance" in low_full:
                clean_bal = parse_balance_pokecoins(full_text)
                if clean_bal is not None:
                    try:
                        new_bal = adjust_pokecoins(absolute=clean_bal)
                        from web_server import broadcast_balance
                        broadcast_balance(str(new_bal), persist=False)
                        print_and_log(f"[{PROJECT_NAME}] [POKECOINS] Live Balance updated: {new_bal} Pokécoins", "\033[92m")
                    except Exception as e:
                        print(f"Error broadcasting balance: {e}")

        # Wrong Pokemon Guessed
        if author_id == POKETWO_ID and "that is the wrong" in content.lower():
            print_and_log(f"[{PROJECT_NAME}] Wrong guess detected! Requesting hint after delay...", "\033[93m")
            def send_delayed_hint():
                global LAST_HINT_TIME
                time.sleep(2.2 if is_render_env() else 2.5)
                now_h = time.time()
                LAST_HINT_TIME = now_h
                CHANNEL_LAST_HINT_TS[channel_id] = now_h
                bot.sendMessage(channel_id, f"<@{POKETWO_ID}> h")
            threading.Thread(target=send_delayed_hint, daemon=True).start()

        # Hint Solver with Detailed Candidate & Command Logging
        if author_id == POKETWO_ID and "the pokémon is" in content.lower():
            CHANNEL_LAST_HINT_TS[channel_id] = time.time()
            try:
                print_and_log(f"[{PROJECT_NAME}] [HINT RECEIVED] Raw message: {content}", "\033[93m")

                all_pokes = _load_merged_pokemon()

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
                        time.sleep(1.8 if is_render_env() else 2.0)
                        cmd_text = f"<@{POKETWO_ID}> c {p_guess}"
                        bot.sendMessage(c_id, cmd_text)
                        RECENT_SENT_CATCHES[c_id] = time.time()
                        print_and_log(f"[{PROJECT_NAME}] [HINT SENT] Catch command sent: {cmd_text}", "\033[92m")

                    threading.Thread(target=send_hint_catch, args=(guess, channel_id), daemon=True).start()
                else:
                    print_and_log(f"[{PROJECT_NAME}] [HINT SOLVER] No Pokémon in dictionary matched hint: {content}", "\033[91m")
            except Exception as e:
                print_and_log(f"[{PROJECT_NAME}] Hint solver error: {e}", "\033[91m")

        embeds = msg.get("embeds") or []
        msg_low = str(content or "").lower()
        has_spawn_embed = False
        if author_id == POKETWO_ID and embeds:
            for embed in embeds:
                if not isinstance(embed, dict):
                    continue
                t_low = str(embed.get("title") or "").lower()
                d_low = str(embed.get("description") or "").lower()
                u_val = str((embed.get("image") or {}).get("url") or (embed.get("thumbnail") or {}).get("url") or "")
                if u_val and (
                    "wild pokémon has appeared" in t_low
                    or "wild pokemon has appeared" in t_low
                    or "guess the pokémon" in d_low
                    or "guess the pokemon" in d_low
                    or "wild pokémon has appeared" in msg_low
                    or "wild pokemon has appeared" in msg_low
                ):
                    has_spawn_embed = True
                    break

        # Fled Pokemon Tracker & Auto-Learning
        if author_id == POKETWO_ID:
            fled_matches = []
            if "fled" in msg_low and "wild" in msg_low:
                fled_matches.append(str(content or ""))
            for embed in embeds:
                if not isinstance(embed, dict):
                    continue
                t = str(embed.get("title") or "")
                d = str(embed.get("description") or "")
                if "fled" in t.lower() and "wild" in t.lower():
                    fled_matches.append(t)
                if "fled" in d.lower() and "wild" in d.lower():
                    fled_matches.append(d)
                for fld in (embed.get("fields") or []):
                    if isinstance(fld, dict):
                        val = str(fld.get("value") or "")
                        if "fled" in val.lower() and "wild" in val.lower():
                            fled_matches.append(val)

            for text_to_check in fled_matches:
                try:
                    cleaned_text = re.sub(r'[*_\\]', '', text_to_check)
                    match = re.search(
                        r"(?:^|[.!,\n]\s*)(?:a\s+)?wild\s+(?!pok[eé]mon\b)([^\n]+?)\s+fled(?=\s*[.!,\n]|$)",
                        cleaned_text,
                        re.IGNORECASE,
                    )
                    if match:
                        fled_raw = match.group(1).strip()
                        fled_name = clean_pokemon_name(fled_raw)
                        if fled_name.islower():
                            fled_name = fled_name.title()
                        if fled_name and fled_name != "Pokemon":
                            print_and_log(f"[{PROJECT_NAME}] [FLED DETECTED] Wild {fled_name} fled!", "\033[93m")
                            RECENT_SENT_CATCHES.pop(channel_id, None)

                            try:
                                if has_spawn_embed and state.get("catch_enabled", True) and config.get("image_catch_enabled", "true") != "false":
                                    write_config({"spam_paused_until": str(time.time() + 25.0)})
                                else:
                                    write_config({"spam_paused_until": "0"})
                            except Exception:
                                pass

                            try:
                                from web_server import broadcast_engine_state
                                broadcast_engine_state("missed", fled_name)
                            except Exception:
                                pass

                            try:
                                img_url = CHANNEL_IMAGES.pop(channel_id, "")
                                added_dict, learned_vis = _remember_pokemon(
                                    channel_id,
                                    fled_name,
                                    img_url,
                                    record_dictionary=True,
                                    source="fled",
                                    details=text_to_check,
                                )
                                learned_label = fled_name if (added_dict or learned_vis) else ""
                                log_to_nexus(fled_name, get_rarity(fled_name), token, img_url, text_to_check, bot_source="POKETWO", status="failed", learned_name=learned_label)
                            except Exception:
                                pass
                            break
                except Exception as flee_err:
                    print(f"[{PROJECT_NAME}] Flee extraction error: {flee_err}")


        # AI Image Catching Logic
        if author_id == POKETWO_ID and embeds:
            for embed in embeds:
                if not isinstance(embed, dict):
                    continue
                url = str((embed.get("image") or {}).get("url") or (embed.get("thumbnail") or {}).get("url") or "")
                title = str(embed.get("title") or "").lower()
                desc = str(embed.get("description") or "").lower()
                
                is_spawn_embed = (
                    "wild pokémon has appeared" in title
                    or "wild pokemon has appeared" in title
                    or "guess the pokémon" in desc
                    or "guess the pokemon" in desc
                    or "wild pokémon has appeared" in msg_low
                    or "wild pokemon has appeared" in msg_low
                )

                if is_spawn_embed:
                    CHANNEL_IMAGE_BYTES.pop(channel_id, None)
                    if not url:
                        CHANNEL_IMAGES.pop(channel_id, None)
                        continue
                    CHANNEL_IMAGES[channel_id] = url
                    image_catch_active = config.get("image_catch_enabled", "true") != "false"
                    if not state.get("catch_enabled", True) or not image_catch_active:
                        return

                    hf_token = state.get("huggingface_token", "").strip()
                    hf_model = state.get("huggingface_model", "skshmjn/Pokemon-classifier-gen9-1025").strip()

                    print_and_log(f"[{PROJECT_NAME}] Spawn detected. Starting AI classification sequence...", "\033[96m")

                    spawn_detected_ts = time.time()
                    CHANNEL_LAST_SPAWN_TS[channel_id] = spawn_detected_ts
                    CHANNEL_AI_START_TS[channel_id] = spawn_detected_ts
                    render_budget = get_render_ai_wait_sec(config) if is_render_env() else 8.0
                    if is_render_env():
                        print_and_log(
                            f"[{PROJECT_NAME}] [RENDER LEARN] Active per-catch AI window: {render_budget:.2f}s (local untouched)",
                            "\033[96m",
                        )

                    wait_mult = get_wait_multiplier()
                    # Pause the spawner longer on Render so spawns aren't buried during the adaptive AI window
                    pause_duration = min(75.0, max(25.0 * wait_mult, render_budget + 5.0)) if is_render_env() else (25.0 * wait_mult)
                    try:
                        write_config({"spam_paused_until": str(spawn_detected_ts + pause_duration)}, sync=False)
                    except Exception:
                        pass

                    try:
                        from web_server import broadcast_engine_state
                        broadcast_engine_state("detected", url)
                    except Exception:
                        pass

                    def _process_spawn(spawn_url, tok, model_name, c_id, spawn_ts=spawn_detected_ts, budget_s=render_budget):
                        if stop_event is not None and stop_event.is_set():
                            return
                        on_render = is_render_env()
                        if on_render:
                            # Refresh learned budget from latest Supabase/config cache before classifying
                            budget_s = get_render_ai_wait_sec()
                            # Short CDN settle so AI runs first without starving before hint fallback
                            time.sleep(0.5)
                        # Re-read live credentials from Supabase/config so real-time HF edits apply even while queued
                        live_state = get_node_state(token)
                        tok = live_state.get("huggingface_token", tok).strip() or tok
                        model_name = live_state.get("huggingface_model", model_name).strip() or model_name
                        try:
                            img_resp = requests.get(spawn_url, timeout=10)
                            if img_resp.status_code == 200 and CHANNEL_IMAGES.get(c_id) == spawn_url:
                                CHANNEL_IMAGE_BYTES[c_id] = img_resp.content
                        except Exception:
                            pass
                        pokemon_names = classify_pokemon(spawn_url, tok, model_name)
                        if pokemon_names:
                            catch_delay = 1.5 if on_render else 2.0
                            print_and_log(f"[{PROJECT_NAME}] [AI] Identified candidates: {pokemon_names}. Waiting {catch_delay:.2f}s to catch...", "\033[92m")
                            try:
                                from web_server import broadcast_engine_state
                                broadcast_engine_state("identified", pokemon_names[0])
                            except Exception:
                                pass

                            time.sleep(catch_delay)

                            global LAST_CATCH_TIME
                            send_ts = 0.0
                            for idx_p, p_name in enumerate(pokemon_names):
                                # Record timestamps BEFORE sendMessage so fast Poketwo replies cannot trigger false hint timeouts
                                pre_send = time.time()
                                if send_ts == 0.0:
                                    send_ts = pre_send
                                RECENT_SENT_CATCHES[c_id] = pre_send
                                LAST_CATCH_TIME = pre_send
                                bot.sendMessage(c_id, f"<@{POKETWO_ID}> c {p_name}")
                                print_and_log(f"[{PROJECT_NAME}] [AI] CATCH sent for: {p_name}", "\033[92m")
                                if idx_p < len(pokemon_names) - 1:
                                    time.sleep(1.0)

                            try:
                                from web_server import broadcast_engine_state
                                broadcast_engine_state("catch_sent")
                            except Exception:
                                pass

                            if on_render:
                                remaining_s = max(6.0, budget_s - max(0.0, time.time() - spawn_ts))
                            else:
                                remaining_s = 8.0

                            _schedule_fallback_hint(
                                bot,
                                c_id,
                                spawn_ts,
                                remaining_s,
                                f"[{PROJECT_NAME}] {remaining_s:.1f}s passed without catch confirmation. Dispatching fallback hint...",
                            )
                        else:
                            if on_render:
                                hint_wait = max(6.0, budget_s - max(0.0, time.time() - spawn_ts))
                            else:
                                hint_wait = 8.0
                            print_and_log(f"[{PROJECT_NAME}] Could not identify Pokemon from image. Waiting {hint_wait:.1f}s before fallback hint...", "\033[93m")
                            _schedule_fallback_hint(
                                bot,
                                c_id,
                                spawn_ts,
                                hint_wait,
                                f"[{PROJECT_NAME}] {hint_wait:.1f}s elapsed. Sending fallback hint command...",
                            )

                    enqueue_spawn_task(_process_spawn, url, hf_token, hf_model, channel_id)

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
        write_config({"last_balance_check": str(ts)})
    except Exception:
        pass


def run_balance_checker(bot, token=None, stop_event=None):
    def _wait(sec):
        if stop_event is not None:
            return stop_event.wait(timeout=max(0.1, float(sec)))
        time.sleep(max(0.1, float(sec)))
        return False

    if _wait(15):
        return
    while not (stop_event is not None and stop_event.is_set()):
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
        if _wait(sleep_seconds):
            break

def _prewarm_deployment_onnx():
    """Pre-loads ONNX session on Render/Docker startup only if safe within container RAM."""
    try:
        import onnx_classifier
        ok = onnx_classifier.init_onnx_models()
        if ok:
            print_and_log(f"[{PROJECT_NAME}] [ONNX] Deployment vision model warmed up and ready.")
    except Exception as e:
        print(f"[{PROJECT_NAME}] [ONNX] Pre-warm skipped: {e}")


def setup(bot, token=None, stop_event=None):
    if is_render_env():
        mode_label = f"RENDER GEN9 INT8 (<400MB FIFO QUEUE, {RENDER_QUEUE_GAP_SECONDS:.1f}s GAP)"
    elif is_deployment_env():
        mode_label = "DEPLOYMENT ONNX"
    else:
        mode_label = "LOCAL PYTORCH + ONNX FALLBACK"
    print(f"\033[96m[{PROJECT_NAME}] I_CATCH MODULE ARMED ({mode_label}).\033[0m")
    if is_deployment_env() and not is_render_env():
        threading.Thread(target=_prewarm_deployment_onnx, daemon=True).start()
    elif is_render_env():
        threading.Thread(target=_prewarm_deployment_onnx, daemon=True).start()
    bot.gateway.command({"function": lambda resp: on_message(resp, bot, token, stop_event=stop_event), "name": "MESSAGE_CREATE"})

    threading.Thread(target=run_balance_checker, args=(bot, token, stop_event), daemon=True).start()

