FROM python:3.11-slim

WORKDIR /app

ENV DOCKER=1 \
    DARK_WORKER=1 \
    PROJECT_NAME="DARK ZEUS" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MALLOC_ARENA_MAX=2 \
    PORT=8080

# System libraries needed for Pillow image decoding, onnxruntime CPU threads, and TLS
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    gcc \
    libffi-dev \
    libgomp1 \
    libjpeg-dev \
    zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies using binary wheels where available
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir --prefer-binary -r requirements.txt

# Copy application code (and any local models/ files if present)
COPY . .

# Pre-cache ONNX Pokemon model for Render/Docker when not already bundled
RUN python -c "import onnx_classifier; ok = onnx_classifier.ensure_onnx_model(); print('ONNX_MODEL_READY:', ok)" || true

EXPOSE 8080 10000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; p = os.environ.get('PORT', '8080'); urllib.request.urlopen(f'http://127.0.0.1:{p}/api/health', timeout=4)" || exit 1

# Run worker directly with unbuffered stdout for live cloud log streaming
CMD ["python", "-u", "main.py"]
