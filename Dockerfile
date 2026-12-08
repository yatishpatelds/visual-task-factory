# Visual Task Factory API (FastAPI around the vtf pipeline)
FROM python:3.15-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 MPLCONFIGDIR=/tmp/matplotlib
WORKDIR /srv/vtf

COPY pyproject.toml README.md ./
COPY vtf ./vtf
RUN pip install ".[api]"

COPY alembic.ini ./
COPY api ./api
COPY sets ./sets
COPY results ./results

RUN useradd --create-home --uid 10001 vtf
USER vtf

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"
# Migrations first, then the API. Only Caddy reaches this port, so the client
# address it forwards can be trusted. The worker runs this image with
# `python -m api.worker` instead.
# One process by default: the per-minute API limit and the request metrics
# are kept in process memory, so they are exact with one. Routes run on a
# thread pool; set API_PROCESSES for more (each then counts on its own).
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers ${API_PROCESSES:-1} --proxy-headers --forwarded-allow-ips '*'"]
