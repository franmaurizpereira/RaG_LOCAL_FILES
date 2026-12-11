#!/bin/sh
# entrypoint.sh — secuencia única de arranque (RF-05, RNF-05).
#
# Como root (UID 0): crea y cede únicamente `sources/.summaries` y `CHROMA_DIR`,
# espera a Ollama (`python -m rag.wait`), descarga los modelos ausentes y baja a
# `appuser` con `gosu` antes de ejecutar el comando.
# Como no-root: verifica que ambos directorios sean escribibles (si no, sale 2
# con acción recomendada) y ejecuta el comando sin chown, sin espera y sin
# bootstrap (la UI tolera Ollama no disponible, RF-22).

set -eu

SOURCES_DIR="${SOURCES_DIR:-/app/sources}"
SUMMARIES_DIRNAME="${SUMMARIES_DIRNAME:-.summaries}"
CHROMA_DIR="${CHROMA_DIR:-/data/chroma}"
SKIP_MODEL_BOOTSTRAP="${SKIP_MODEL_BOOTSTRAP:-false}"

summaries_dir="${SOURCES_DIR}/${SUMMARIES_DIRNAME}"

if [ "$(id -u)" -eq 0 ]; then
    # 1. Crea y cede únicamente los dos directorios de trabajo (nunca los
    #    documentos de `sources/`).
    mkdir -p "$summaries_dir" "$CHROMA_DIR"
    chown -R appuser:appgroup "$summaries_dir"
    chown -R appuser:appgroup "$CHROMA_DIR"

    # 2. Espera a que Ollama responda /api/tags (intervalo 2 s, OLLAMA_WAIT_TIMEOUT).
    python -m rag.wait

    # 3. Descarga solo los modelos ausentes (idempotente, tags exactos).
    if [ "$SKIP_MODEL_BOOTSTRAP" != "true" ]; then
        python -m scripts.bootstrap_models
    fi

    # 4. Baja de privilegios y ejecuta el comando como appuser.
    exec gosu appuser "$@"
fi

# Rama no-root: sin chown, sin espera de Ollama y sin bootstrap.
if [ ! -d "$summaries_dir" ] || [ ! -w "$summaries_dir" ]; then
    echo "Error: $summaries_dir no existe o no es escribible por $(id -un)." >&2
    echo "Ejecuta como root (o ajusta permisos) para que el entrypoint lo cree y ceda a appuser." >&2
    exit 2
fi
if [ ! -d "$CHROMA_DIR" ] || [ ! -w "$CHROMA_DIR" ]; then
    echo "Error: $CHROMA_DIR no existe o no es escribible por $(id -un)." >&2
    echo "Ejecuta como root (o ajusta permisos) para que el entrypoint lo cree y ceda a appuser." >&2
    exit 2
fi

exec "$@"
