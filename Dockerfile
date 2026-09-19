FROM python:3.11-slim

# Set working directory
WORKDIR /app

ENV DOCKER=1
ENV DARK_WORKER=1

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    libffi-dev \
    libjpeg-dev \
    zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy project files
COPY . .

# Expose single unified dashboard port
EXPOSE 8080

# Run the worker directly — supervisor hot-reload is pointless in Docker
CMD ["python", "main.py"]
