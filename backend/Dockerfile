# Closer API — MVP container (ARCHITECTURE.md §16, stage 1).
# Serving plane only. Training/eval deps are never installed here.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# Non-root runtime + a WRITABLE data dir for the default SQLite DB. Without this, the non-root
# user can't create the DB inside the root-owned WORKDIR and startup crashes with
# "unable to open database file". (Render's disk is ephemeral, so this SQLite resets on
# restart — set CC_DATABASE_URL to a Postgres DSN for persistence.)
RUN useradd -m appuser && mkdir -p /data && chown -R appuser:appuser /data
ENV CC_DATABASE_URL=sqlite:////data/closer.db
USER appuser

EXPOSE 8000
# Bind the platform-provided $PORT (Render/Railway/Fly set this), default 8000 locally.
# One worker keeps the in-memory session registries (sync sessions) coherent.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
