# Chapter 12.5: Production Container Image for NexusStore (Django 6.1 + Python 3.13)
FROM python:3.13-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_SETTINGS_MODULE=config.settings_prod

WORKDIR /app

# Install runtime dependencies
COPY pyproject.toml README.md ./
COPY config ./config
COPY nexus_store ./nexus_store
COPY catalog ./catalog
COPY checkout ./checkout
COPY templates ./templates
COPY manage.py ./

RUN pip install --no-cache-dir . gunicorn uvicorn-worker && \
    python manage.py collectstatic --noinput && \
    adduser --disabled-password --gecos "" nexus && \
    chown -R nexus:nexus /app

USER nexus

EXPOSE 8000

# Run multi-worker Gunicorn process manager supervising async Uvicorn ASGI workers
CMD ["gunicorn", "config.asgi:application", "-k", "uvicorn_worker.UvicornWorker", "--bind", "0.0.0.0:8000", "--workers", "4"]
