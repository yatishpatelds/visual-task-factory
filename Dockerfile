# Visual Task Factory API (FastAPI around the vtf pipeline)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 MPLCONFIGDIR=/tmp/matplotlib
WORKDIR /srv/vtf

COPY pyproject.toml README.md ./
COPY vtf ./vtf
RUN pip install ".[api]"

COPY alembic.ini ./
COPY api ./api
COPY sets/v1 ./sets/v1
COPY results/v1 ./results/v1

RUN useradd --create-home --uid 10001 vtf
USER vtf

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"
# Migrations first, then the API. Only Caddy reaches this port, so the client
# address it forwards can be trusted. The worker runs this image with
# `python -m api.worker` instead.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 2 --proxy-headers --forwarded-allow-ips '*'"]
