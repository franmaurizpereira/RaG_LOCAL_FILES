# Dockerfile — imagen multi-stage para rag-app (RF-02, RNF-07).
#
# Base: python:3.12-slim-bookworm, fijada por digest (multi-arch index).
#   Digest resuelto 2026-11-24:
#   sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df
# Stages: base -> source -> (test | runtime). ENTRYPOINT y CMD solo en runtime.

FROM python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df AS base

ARG APP_UID=1000
ARG APP_GID=1000

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TIKTOKEN_CACHE_DIR=/opt/tiktoken

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        gosu \
        tesseract-ocr \
        tesseract-ocr-spa \
        tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && rm -f /tmp/requirements.txt

# Usuario no-root (APP_UID:APP_GID, 1000:1000 por defecto) y directorios de datos.
RUN groupadd --gid "${APP_GID}" appgroup \
    && useradd --uid "${APP_UID}" --gid "${APP_GID}" --create-home --shell /bin/bash appuser \
    && mkdir -p /data/chroma /app/sources \
    && chown -R appuser:appgroup /data/chroma

# Caché tiktoken precargado y verificado con sha256sum -c (C-25); sin descarga en runtime.
RUN mkdir -p /opt/tiktoken \
    && python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')" \
    && printf '223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7  /opt/tiktoken/9b5ad71b2ce5302211f9c61530b329a4922fc6a4\n' > /tmp/tiktoken.sha256 \
    && sha256sum -c /tmp/tiktoken.sha256 \
    && rm -f /tmp/tiktoken.sha256 \
    && chown -R appuser:appgroup /opt/tiktoken

# ------------------------------ source (común) ------------------------------
FROM base AS source

WORKDIR /app

COPY app.py ./
COPY rag ./rag/
COPY css ./css/
COPY .streamlit ./.streamlit/
COPY scripts/ scripts/
COPY entrypoint.sh requirements.txt ./

# Excluye scripts/dev/ (fase 2) en la misma capa; entrypoint ejecutable.
RUN rm -rf scripts/dev \
    && chmod +x entrypoint.sh

# -------------------------------- test --------------------------------------
FROM source AS test

ENV SOURCES_MOUNT_REQUIRED=false

COPY requirements-dev.txt pyproject.toml .env.example ./
# Artefactos de la raíz que varios unitarios leen (test_dockerfile, test_compose,
# test_ignore_files): solo en `test`, nunca en `runtime`. Sin ellos el comando
# canónico del stage (sin mount del host) falla al buscar estos archivos en /app.
COPY Dockerfile docker-compose.yml .gitignore .dockerignore ./
COPY tests/ tests/

RUN pip install --no-cache-dir -r requirements-dev.txt \
    && python -c "import app, rag, rag.config, scripts.ingest"

# ------------------------------- runtime ------------------------------------
FROM source AS runtime

EXPOSE 8501
ENTRYPOINT ["./entrypoint.sh"]
CMD ["streamlit", "run", "app.py", "--server.address", "0.0.0.0", "--server.port", "8501"]
