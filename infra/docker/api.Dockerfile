# Imagem da API e do worker (mesma imagem, comandos diferentes). Contexto: raiz do repositório.
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv

# Bibliotecas do WeasyPrint (PDF) e fontes.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 \
       libharfbuzz-subset0 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv

WORKDIR /app

# Dependências primeiro (camada reaproveitada enquanto o uv.lock não muda).
COPY pyproject.toml uv.lock ./
COPY packages/tax-engine/pyproject.toml packages/tax-engine/README.md packages/tax-engine/
COPY apps/api/pyproject.toml apps/api/
COPY tools/synthetic-data/pyproject.toml tools/synthetic-data/
RUN uv sync --frozen --no-dev --all-packages --all-extras --no-install-workspace

COPY packages packages
COPY apps/api apps/api
COPY tools tools
COPY scripts scripts
RUN uv sync --frozen --no-dev --all-packages --all-extras

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/app/apps/api/src \
    STORAGE_LOCAL_PATH=/data/storage

RUN useradd --create-home --uid 10001 app \
    && mkdir -p /data/storage \
    && chown -R app /data/storage
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4).status == 200 else 1)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--proxy-headers", "--forwarded-allow-ips", "*"]
