import gc
import glob
import io
import json
import os
from PIL import Image

from utils import normalize_pokemon_label, is_render_env, get_container_memory_mb

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(BASE_DIR, "models")

# Global cache for ONNX sessions, label maps, and preprocessing configs
ONNX_SESSIONS = []
ONNX_LABELS = {}
ONNX_PREPROCESS = {}

DEFAULT_INT8_RELEASE_BASE = os.environ.get(
    "ONNX_RELEASE_BASE",
    "https://github.com/rayzien/darkZeus/releases/latest/download",
).strip().rstrip("/")
DEFAULT_INT8_MODEL_FILENAME = "pokemon_classifier_gen9_int8.onnx"
DEFAULT_ONNX_REPO = os.environ.get("ONNX_MODEL_REPO", "ash-ketchum-37884/pokemon-classifier-onnx")
ONNX_MIN_CONFIDENCE = float(os.environ.get("ONNX_MIN_CONFIDENCE", "0.20"))

DEFAULT_PREPROCESS = {
    "target_size": (224, 224),
    "mean": [0.485, 0.456, 0.406],
    "std": [0.229, 0.224, 0.225],
}


def _is_deployment_runtime():
    """True in Docker, Render, Termux, or when ONNX_AUTO_DOWNLOAD=true."""
    return (
        os.environ.get("RENDER", "").lower() == "true"
        or bool(os.environ.get("RENDER_SERVICE_NAME"))
        or os.environ.get("DOCKER") == "1"
        or bool(os.environ.get("TERMUX_VERSION"))
        or os.environ.get("ONNX_AUTO_DOWNLOAD", "").lower() == "true"
    )


def _download_artifact(url, local_path, timeout_s=180):
    """Downloads a remote ONNX/config artifact atomically via .tmp replacement."""
    import requests

    tmp_path = local_path + ".tmp"
    try:
        with requests.get(url, stream=True, timeout=timeout_s, allow_redirects=True) as resp:
            if resp.status_code != 200:
                print(f"[DARK ZEUS] [ONNX] Download failed ({url}): HTTP {resp.status_code}")
                return False
            with open(tmp_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        f.write(chunk)
        if os.path.getsize(tmp_path) == 0:
            os.remove(tmp_path)
            return False
        os.replace(tmp_path, local_path)
        return True
    except Exception as e:
        print(f"[DARK ZEUS] [ONNX] Failed downloading {url}: {e}")
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass
        return False


def ensure_onnx_model(repo_id=None, target_dir=None):
    """Ensures a memory-safe ONNX Pokemon model + sidecar configs exist for Render/Docker/PC."""
    dest_dir = target_dir or MODELS_DIR
    existing = sorted(
        set(
            glob.glob(os.path.join(BASE_DIR, "*.onnx"))
            + glob.glob(os.path.join(dest_dir, "*.onnx"))
        )
    )
    if any(can_load_onnx_safely(p)[0] for p in existing):
        return True

    if os.environ.get("ONNX_AUTO_DOWNLOAD", "").lower() in ("0", "false", "no", "off"):
        return False

    try:
        import requests  # noqa: F401
    except ImportError:
        return False

    os.makedirs(dest_dir, exist_ok=True)

    # 1. Prefer compact Gen 1-9 INT8 ONNX bundle (~84MB, <260MB peak RSS on Render Free)
    if not repo_id and DEFAULT_INT8_RELEASE_BASE:
        stem = os.path.splitext(DEFAULT_INT8_MODEL_FILENAME)[0]
        int8_path = os.path.join(dest_dir, DEFAULT_INT8_MODEL_FILENAME)
        int8_cfg = os.path.join(dest_dir, f"{stem}.config.json")
        int8_pre = os.path.join(dest_dir, f"{stem}.preprocessor_config.json")
        release_artifacts = [
            (f"{DEFAULT_INT8_RELEASE_BASE}/config.json", int8_cfg, 20),
            (f"{DEFAULT_INT8_RELEASE_BASE}/preprocessor_config.json", int8_pre, 20),
            (f"{DEFAULT_INT8_RELEASE_BASE}/{DEFAULT_INT8_MODEL_FILENAME}", int8_path, 180),
        ]
        print(f"[DARK ZEUS] [ONNX] Downloading Gen 1-9 INT8 ONNX model from {DEFAULT_INT8_RELEASE_BASE}...")
        ok_all = True
        for url, local_path, timeout_s in release_artifacts:
            if os.path.exists(local_path) and os.path.getsize(local_path) > 0:
                continue
            if not _download_artifact(url, local_path, timeout_s=timeout_s):
                ok_all = False
                break
        if ok_all and os.path.exists(int8_path) and can_load_onnx_safely(int8_path)[0]:
            print(f"[DARK ZEUS] [ONNX] Cached Gen 1-9 INT8 ONNX model ready in {dest_dir}")
            return True

    # 2. Fallback to Hugging Face ONNX repository if configured/needed
    repo = (repo_id or DEFAULT_ONNX_REPO).strip()
    if not repo:
        return False

    hf_artifacts = [
        ("config.json", os.path.join(dest_dir, "config.json"), 15),
        ("preprocessor_config.json", os.path.join(dest_dir, "preprocessor_config.json"), 15),
        ("onnx/model.onnx", os.path.join(dest_dir, "pokemon_classifier.onnx"), 180),
    ]
    print(f"[DARK ZEUS] [ONNX] Downloading ONNX model files from {repo}...")
    for remote_rel, local_path, timeout_s in hf_artifacts:
        if os.path.exists(local_path) and os.path.getsize(local_path) > 0:
            continue
        url = f"https://huggingface.co/{repo}/resolve/main/{remote_rel}"
        if not _download_artifact(url, local_path, timeout_s=timeout_s):
            return False

    onnx_ok = os.path.exists(os.path.join(dest_dir, "pokemon_classifier.onnx"))
    if onnx_ok:
        print(f"[DARK ZEUS] [ONNX] Cached ONNX model ready in {dest_dir}")
    return onnx_ok


# normalize_pokemon_label re-exported from utils above


def _find_model_sidecar(model_path, filename):
    """Finds stem-specific `<stem>.<filename>` first, then sibling/default `config.json`."""
    candidates = []
    if model_path:
        abs_m = os.path.abspath(model_path)
        model_dir = os.path.dirname(abs_m)
        stem = os.path.splitext(os.path.basename(abs_m))[0]
        candidates.append(os.path.join(model_dir, f"{stem}.{filename}"))
        candidates.append(os.path.join(model_dir, filename))
    candidates.append(os.path.join(MODELS_DIR, filename))
    candidates.append(os.path.join(BASE_DIR, filename))
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


def load_preprocessor_config(model_path=""):
    """Loads image size, mean, and std from sibling preprocessor_config.json if available."""
    cfg = {
        "target_size": DEFAULT_PREPROCESS["target_size"],
        "mean": list(DEFAULT_PREPROCESS["mean"]),
        "std": list(DEFAULT_PREPROCESS["std"]),
    }
    pre_path = _find_model_sidecar(model_path, "preprocessor_config.json")
    if not pre_path:
        return cfg
    try:
        with open(pre_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        size = data.get("size")
        if isinstance(size, dict):
            w = int(size.get("width", 224))
            h = int(size.get("height", 224))
            cfg["target_size"] = (w, h)
        elif isinstance(size, int):
            cfg["target_size"] = (size, size)
        if isinstance(data.get("image_mean"), list) and len(data["image_mean"]) == 3:
            cfg["mean"] = [float(x) for x in data["image_mean"]]
        if isinstance(data.get("image_std"), list) and len(data["image_std"]) == 3:
            cfg["std"] = [float(x) for x in data["image_std"]]
    except Exception as e:
        print(f"[ONNX] Failed to read {pre_path}: {e}")
    return cfg


def load_id2label(model_path=""):
    """Loads index -> normalized pokemon label mapping from sibling config.json."""
    cfg_path = _find_model_sidecar(model_path, "config.json")
    if not cfg_path:
        return {}
    try:
        with open(cfg_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        raw_map = data.get("id2label", {})
        if isinstance(raw_map, dict):
            return {str(k): normalize_pokemon_label(v) for k, v in raw_map.items()}
    except Exception as e:
        print(f"[ONNX] Failed to read {cfg_path}: {e}")
    return {}


def can_load_onnx_safely(model_path):
    """Enforces <=400MB Render memory ceiling by allowing INT8 (~84MB) while skipping >110MB FP32 ONNX graphs."""
    try:
        size_mb = os.path.getsize(model_path) / (1024 * 1024)
    except Exception:
        return True, 0.0, None

    if os.environ.get("RENDER_ALLOW_LARGE_ONNX", "").strip().lower() in ("1", "true", "yes"):
        return True, size_mb, None

    mem_mb = get_container_memory_mb()
    if mem_mb is not None and mem_mb <= 768:
        if size_mb > 110.0:
            return False, size_mb, mem_mb
        # Measured Python+discum+aiohttp+ORT base (~80-120MB) + ~1.45x INT8 weights/activations
        estimated_peak_mb = 120.0 + size_mb * 1.45
        if estimated_peak_mb > min(400.0, mem_mb * 0.85):
            return False, size_mb, mem_mb
    elif is_render_env() and size_mb > 110.0:
        return False, size_mb, mem_mb
    return True, size_mb, mem_mb


def _scan_onnx_paths():
    paths = set(
        glob.glob(os.path.join(BASE_DIR, "*.onnx"))
        + glob.glob(os.path.join(MODELS_DIR, "*.onnx"))
    )
    return sorted(
        paths,
        key=lambda p: (
            0 if "int8" in os.path.basename(p).lower() else 1,
            os.path.getsize(p) if os.path.exists(p) else 0,
            p,
        ),
    )


def init_onnx_models():
    """Initializes local ONNX inference sessions safely for both desktop and Render constrained containers."""
    global ONNX_SESSIONS, ONNX_LABELS, ONNX_PREPROCESS
    ONNX_SESSIONS = []
    ONNX_LABELS = {}
    ONNX_PREPROCESS = {}

    try:
        import onnxruntime as ort
    except ImportError:
        return False

    model_paths = _scan_onnx_paths()
    has_safe_model = any(can_load_onnx_safely(p)[0] for p in model_paths)
    if (not model_paths or not has_safe_model) and (_is_deployment_runtime() or is_render_env()):
        if ensure_onnx_model():
            model_paths = _scan_onnx_paths()
    if not model_paths:
        return False

    for path in model_paths:
        safe, size_mb, mem_mb = can_load_onnx_safely(path)
        if not safe:
            print(
                f"[DARK ZEUS] [RENDER GUARD] Skipping {size_mb:.1f}MB ONNX model in {mem_mb or 512}MB container to stay <400MB."
            )
            continue
        try:
            sess_opts = ort.SessionOptions()
            if is_render_env() or _is_deployment_runtime():
                sess_opts.intra_op_num_threads = 1
                sess_opts.inter_op_num_threads = 1
                sess_opts.enable_mem_pattern = False
                sess_opts.enable_cpu_mem_arena = False
                sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
            session = ort.InferenceSession(path, sess_options=sess_opts, providers=["CPUExecutionProvider"])
            ONNX_SESSIONS.append((path, session))
            ONNX_LABELS[path] = load_id2label(path)
            ONNX_PREPROCESS[path] = load_preprocessor_config(path)
            print(f"[DARK ZEUS] [ONNX] Loaded local ONNX model: {path}")
        except Exception as e:
            print(f"[DARK ZEUS] [ONNX] Failed to load {path}: {e}")

    return len(ONNX_SESSIONS) > 0


def preprocess_image(image_bytes, target_size=(224, 224), mean=None, std=None):
    """Preprocesses raw image bytes into normalized (1, 3, H, W) float32 numpy array."""
    try:
        import numpy as np
    except ImportError:
        return None

    mean_vals = mean or DEFAULT_PREPROCESS["mean"]
    std_vals = std or DEFAULT_PREPROCESS["std"]
    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        img = img.resize(target_size, Image.BILINEAR)
        arr = np.array(img, dtype=np.float32) / 255.0
        mean_arr = np.array(mean_vals, dtype=np.float32)
        std_arr = np.array(std_vals, dtype=np.float32)
        arr = (arr - mean_arr) / std_arr
        arr = np.transpose(arr, (2, 0, 1))
        arr = np.expand_dims(arr, axis=0)
        return arr
    except Exception as e:
        print(f"[ONNX] Preprocessing error: {e}")
        return None


def classify_image(image_bytes):
    """
    Attempts local ONNX classification on image bytes.
    Returns: predicted pokemon_name (str) or None.
    """
    try:
        import numpy as np
    except ImportError:
        return None

    if not ONNX_SESSIONS:
        if not init_onnx_models():
            return None

    fallback_pokemon = None
    pokemon_path = os.path.join(BASE_DIR, "pokemon.txt")

    for model_path, session in ONNX_SESSIONS:
        pre_cfg = ONNX_PREPROCESS.get(model_path) or load_preprocessor_config(model_path)
        tensor = preprocess_image(
            image_bytes,
            target_size=pre_cfg["target_size"],
            mean=pre_cfg["mean"],
            std=pre_cfg["std"],
        )
        if tensor is None:
            continue

        try:
            input_name = session.get_inputs()[0].name
            outputs = session.run(None, {input_name: tensor})
            logits = outputs[0][0]
            exp = np.exp(logits - np.max(logits))
            probs = exp / np.sum(exp)
            top_idx = int(np.argmax(probs))
            conf = float(probs[top_idx])

            if conf < ONNX_MIN_CONFIDENCE:
                print(
                    f"[DARK ZEUS] [ONNX LOCAL] Low confidence ({conf:.2f} < {ONNX_MIN_CONFIDENCE:.2f}) on {os.path.basename(model_path)}; falling back cleanly."
                )
                continue

            label_map = ONNX_LABELS.get(model_path)
            if label_map is None:
                label_map = load_id2label(model_path)
                ONNX_LABELS[model_path] = label_map

            if label_map and str(top_idx) in label_map:
                predicted = label_map[str(top_idx)]
                if predicted:
                    print(
                        f"\033[92m[DARK ZEUS] [ONNX LOCAL] Model {os.path.basename(model_path)} predicted: {predicted} ({conf:.2f})\033[0m"
                    )
                    return predicted

            if fallback_pokemon is None and os.path.exists(pokemon_path):
                with open(pokemon_path, "r", encoding="utf-8") as f:
                    fallback_pokemon = [p.strip().lower() for p in f.read().splitlines() if p.strip()]
            if fallback_pokemon and top_idx < len(fallback_pokemon):
                predicted = fallback_pokemon[top_idx]
                print(
                    f"\033[92m[DARK ZEUS] [ONNX LOCAL] Model {os.path.basename(model_path)} predicted: {predicted} ({conf:.2f})\033[0m"
                )
                return predicted
        except Exception as e:
            print(f"[ONNX] Inference exception on {model_path}: {e}")
        finally:
            if is_render_env():
                gc.collect()

    return None
