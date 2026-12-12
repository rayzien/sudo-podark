"""
visual_memory.py — Lightweight Pillow-based perceptual dHash cache that remembers
missed/fled or other-caught Pokemon spawn images so they are caught automatically next time.
"""
import io
import json
import os
import threading
from PIL import Image

from onnx_classifier import normalize_pokemon_label

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "learned_pokemon.json")
_DB_LOCK = threading.Lock()


def compute_image_dhash(image_bytes):
    """Computes a 64-bit difference hash hex string for spawn image bytes using Pillow."""
    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("L").resize((9, 8), Image.BILINEAR)
        pixels = list(img.get_flattened_data() if hasattr(img, "get_flattened_data") else img.getdata())
        bits = 0
        for row in range(8):
            offset = row * 9
            for col in range(8):
                bits = (bits << 1) | (1 if pixels[offset + col] > pixels[offset + col + 1] else 0)
        return f"{bits:016x}"
    except Exception:
        return None


def _load_db(db_path):
    if not os.path.exists(db_path):
        return {}
    try:
        with open(db_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def load_learned_db(db_path=None):
    """Thread-safe reader for learned visual memory entries."""
    target_path = db_path or DEFAULT_DB_PATH
    with _DB_LOCK:
        return _load_db(target_path)


def learn_pokemon_image(image_bytes, pokemon_name, db_path=None):
    """Stores a spawn image dHash -> normalized Pokemon name mapping for future spawns."""
    target_path = db_path or DEFAULT_DB_PATH
    img_hash = compute_image_dhash(image_bytes)
    norm_name = normalize_pokemon_label(pokemon_name)
    if not img_hash or not norm_name or norm_name == "pokemon":
        return False

    with _DB_LOCK:
        db = _load_db(target_path)
        db[img_hash] = norm_name
        tmp = target_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(db, f, indent=2)
        os.replace(tmp, target_path)
    try:
        if db_path is None:
            import supabase
            store = supabase.get_supabase_store()
            if store.is_configured():
                supabase.run_async_sync(store.push_visual_memory, img_hash, norm_name)
    except Exception:
        pass
    return True


def lookup_pokemon_image(image_bytes, db_path=None, max_distance=6):
    """Finds a matching previously-learned Pokemon name within max_distance bits."""
    target_path = db_path or DEFAULT_DB_PATH
    img_hash = compute_image_dhash(image_bytes)
    if not img_hash:
        return None

    with _DB_LOCK:
        db = _load_db(target_path)
    if not db:
        return None

    if img_hash in db:
        return db[img_hash]

    target_int = int(img_hash, 16)
    best_name = None
    best_dist = max_distance + 1
    for known_hex, name in db.items():
        try:
            dist = (target_int ^ int(known_hex, 16)).bit_count()
            if dist < best_dist:
                best_dist = dist
                best_name = name
        except ValueError:
            continue
    return best_name if best_dist <= max_distance else None
