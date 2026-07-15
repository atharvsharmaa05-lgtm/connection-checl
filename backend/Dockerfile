# Connection Check API — MVP container (ARCHITECTURE.md §16, stage 1).
# Serving plane only. Training/eval deps are never installed here.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# Non-root runtime.
RUN useradd -m appuser
USER appuser

EXPOSE 8000
# Multiple workers in production; keep it 1 here so the in-memory dev state is coherent.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
