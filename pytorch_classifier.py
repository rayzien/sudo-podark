"""
pytorch_classifier.py — Local PyTorch + Hugging Face Transformers classifier for desktop PCs.
Falls back cleanly when torch/transformers is unavailable (e.g., deployment containers or Termux).
"""
import importlib.util
import io
import os
import threading
from PIL import Image

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

from onnx_classifier import normalize_pokemon_label

DEFAULT_LOCAL_MODEL = "skshmjn/Pokemon-classifier-gen9-1025"
_MODEL_CACHE = {}
_CACHE_LOCK = threading.Lock()


def is_pytorch_available():
    """Returns True when torch and transformers are importable in the current interpreter."""
    return (
        importlib.util.find_spec("torch") is not None
        and importlib.util.find_spec("transformers") is not None
    )


def _load_model_bundle(model_id):
    """Loads and caches (processor, model) for a Hugging Face vision classifier."""
    with _CACHE_LOCK:
        if model_id in _MODEL_CACHE:
            return _MODEL_CACHE[model_id]

        from transformers import AutoImageProcessor, AutoModelForImageClassification

        print(f"[DARK ZEUS] [PYTORCH] Loading local model: {model_id}...")
        processor = AutoImageProcessor.from_pretrained(model_id)
        model = AutoModelForImageClassification.from_pretrained(model_id)
        model.eval()
        _MODEL_CACHE[model_id] = (processor, model)
        print(f"[DARK ZEUS] [PYTORCH] Model ready: {model_id} ({len(model.config.id2label)} classes)")
        return processor, model


def classify_image(image_bytes, model_id=None):
    """
    Classifies a Pokemon image locally with PyTorch + Transformers.
    Returns normalized Pokemon species name or None if PyTorch is unavailable or fails.
    """
    if not is_pytorch_available():
        return None

    import torch

    candidates = []
    chosen = (model_id or "").strip()
    if chosen and chosen not in ("google/vit-base-patch16-224", "imjeffhi/pokemon_classifier"):
        candidates.append(chosen)
    if DEFAULT_LOCAL_MODEL not in candidates:
        candidates.append(DEFAULT_LOCAL_MODEL)
    if chosen and chosen not in candidates:
        candidates.append(chosen)

    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    except Exception as e:
        print(f"[DARK ZEUS] [PYTORCH] Invalid image bytes: {e}")
        return None

    for candidate_id in candidates:
        try:
            processor, model = _load_model_bundle(candidate_id)
            inputs = processor(images=img, return_tensors="pt")
            with torch.no_grad():
                logits = model(**inputs).logits
            top_idx = int(logits.argmax(-1).item())
            id2label = getattr(model.config, "id2label", {}) or {}
            raw_label = id2label.get(top_idx)
            if raw_label is None:
                raw_label = id2label.get(str(top_idx))
            predicted = normalize_pokemon_label(raw_label)
            if predicted:
                print(
                    f"\033[92m[DARK ZEUS] [PYTORCH LOCAL] {candidate_id.split('/')[-1]} predicted: {predicted}\033[0m"
                )
                return predicted
        except Exception as e:
            print(f"[DARK ZEUS] [PYTORCH] Inference failed for {candidate_id}: {e}")

    return None
