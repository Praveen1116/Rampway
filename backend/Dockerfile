# Build context MUST be repo root: docker build -f backend/Dockerfile .
# Reusable for Azure Container Apps (honors PORT, SQLITE_PATH, and CORS_ORIGINS).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000 \
    SQLITE_PATH=/app/data/rampway.db \
    FASTEMBED_CACHE_PATH=/app/.cache/fastembed \
    CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000

WORKDIR /app

# Install Python dependencies first for layer caching
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --upgrade pip && pip install -r backend/requirements.txt

# Copy backend code and sample policy PDFs (no .env or local *.db copied via .dockerignore)
COPY backend/ ./backend/
COPY docs/ ./docs/

RUN chmod +x /app/backend/entrypoint.sh && mkdir -p /app/data /app/.cache/fastembed

EXPOSE 8000

ENTRYPOINT ["/app/backend/entrypoint.sh"]

