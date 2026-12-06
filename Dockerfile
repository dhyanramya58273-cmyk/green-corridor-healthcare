FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Native libraries required by OpenCV and LightGBM (libgomp1)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY . .

# Create non-root user and ensure writable runtime directories
RUN useradd --create-home --shell /bin/bash appuser \
    && mkdir -p /app/data /app/videos \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

# Single-worker Uvicorn required for InMemoryRateLimiter, camera workers, and WS rooms
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-proxy-headers"]
