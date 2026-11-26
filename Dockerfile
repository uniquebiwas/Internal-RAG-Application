# Multi-stage production Dockerfile for Enterprise RAG Platform
FROM python:3.12-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

# Install system dependencies for build, libmagic, fitz, and curl for healthcheck
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Install python dependencies
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r /app/backend/requirements.txt

# Copy source code and frontend
COPY backend/ /app/backend/
COPY frontend/ /app/frontend/
COPY alembic.ini /app/alembic.ini

# Create persistent storage folder
RUN mkdir -p /app/storage/documents

EXPOSE 8000

# Docker healthcheck
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Start server with production uvicorn
CMD ["sh", "-c", "python -m backend.app.database.init_db && DATABASE_PREINITIALIZED=true uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --workers 2"]
