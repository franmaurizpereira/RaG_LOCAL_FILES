# Aplicación RAG local (Streamlit + Ollama + ChromaDB)

Aplicación RAG **local-first** en Python/Streamlit: ingiere tus documentos
(PDF, DOCX, TXT, MD e imágenes), los resume con un LLM local, indexa los
resúmenes en ChromaDB y responde preguntas en una UI de chat con citas a nivel
de archivo (`[Fuente: archivo]`) y confianza declarada por el modelo.

Todo el procesamiento (LLM, embeddings, OCR, indexación) ocurre en tu host: nada
se envía a servicios externos.

## Requisitos del host

- Linux x86_64 (Debian 12, Ubuntu 24.04, Fedora ≥40 —incluida Fedora 45— o Arch).
- Un runtime de contenedores: **Podman ≥4.9 rootless** o **Docker ≥24 + Compose v2**.
- Un **proveedor Compose** (ver la sección siguiente). `podman-compose` instalado
  con `pipx` puede requerir Python en el host **solo para la herramienta**; el
  runtime de la aplicación y los tests dentro del contenedor **no** dependen de
  Python, Tesseract, curl ni paquetes del sistema del host.
- 8 vCPU, ≥12 GB de RAM y ≥15 GB de disco libre (recomendado).
- El primer arranque necesita red (imágenes y modelos); después funciona sin red.

## Proveedor Compose

El proveedor canónico es `podman-compose==1.6.0`, instalado con `pipx`:

```bash
pipx install podman-compose==1.6.0
```

Alternativas documentadas y soportadas:

- `podman compose` (plugin de Podman).
- `docker compose` (Compose v2 de Docker).

El stack no depende de `depends_on: condition`, por lo que las tres variantes
funcionan igual.

## Despliegue e inicio rápido (quickstart)

```bash
cp .env.example .env            # valores ficticios; ajusta si quieres
podman-compose build
podman-compose up -d            # levanta ollama + rag-app
podman-compose ps               # ambos servicios "healthy"
```

Acceso: <http://localhost:8501>. En el primer arranque se descargan los modelos
(`llama3.1:8b` y `nomic-embed-text:v1.5`); los arranques posteriores son rápidos.

Copia tus documentos a `sources/` e ingiérelos:

```bash
podman-compose exec rag-app python scripts/ingest.py --json
```

## SELinux (`:Z`)

En Fedora/RHEL con SELinux activo, el bind mount de `sources/` necesita el
sufijo `:Z` para que el contenedor pueda escribir. El compose ya lo declara:

```yaml
- ./sources:/app/sources:Z
```

Si cambias la ruta o el volumen, conserva el `:Z` (o usa `:z` si compartes el
directorio entre varios contenedores).

## Permisos rootless y rootful

- **Podman rootless**: el root del contenedor se mapea al usuario del host; no se
  fija `user:` en el compose base. Si necesitas conservar el UID/GID del host,
  usa un override con `userns=keep-id` o el sufijo `:U`.
- **Docker rootful**: fija `APP_UID`/`APP_GID` (por defecto `1000:1000`) a los de
  tu usuario del host vía build args:

  ```bash
  podman-compose build --build-arg APP_UID=$(id -u) --build-arg APP_GID=$(id -g)
  ```

## Modelo de ejecución: root → `gosu` → `appuser`

El `ENTRYPOINT` arranca como **root** dentro del contenedor, crea y hace
`chown` únicamente de `sources/.summaries` y `CHROMA_DIR`, espera a Ollama,
ejecuta el bootstrap de modelos y baja a `appuser` con `gosu` antes de lanzar
Streamlit. Nunca se hace `chown` sobre los documentos de `sources/`.

## Variables de entorno

Toda la configuración vive en `.env.example` (valores ficticios, sin secretos).
Cópialo a `.env` y ajústalo. Resumen de las más relevantes:

| Variable | Default | Uso |
|---|---|---|
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Conexión a Ollama; Compose fija `http://ollama:11434`. |
| `CHAT_MODEL` | `llama3.1:8b` | Modelo de chat. |
| `EMBED_MODEL` | `nomic-embed-text:v1.5` | Modelo de embeddings. |
| `SOURCES_DIR` | `sources` | Directorio de documentos. |
| `CHROMA_DIR` | `data/chroma` | Directorio del índice Chroma. |
| `TIKTOKEN_CACHE_DIR` | (vacío) | Caché tiktoken; en la imagen es `/opt/tiktoken`. |
| `OCR_LANG` | `spa+eng` | Idiomas de OCR (Tesseract). |
| `SUMMARY_LANGUAGE` | `es` | Idioma de salida del resumen. |
| `OLLAMA_BIND` / `RAG_BIND` | `127.0.0.1` | Interfaz de publicación de los puertos. |
| `APP_UID` / `APP_GID` | `1000` | Usuario del contenedor (build args). |

El resto de variables se documenta en `.env.example`.

## Ingesta de documentos

```bash
podman-compose exec rag-app python scripts/ingest.py --json
```

Opciones principales: `--force`, `--only <ruta>`, `--prune` (con `--yes`),
`--dry-run`, `--rebuild` (con `--yes`), `--no-summary`, `--report <ruta>`.

La ingesta genera un resumen de densidad por documento en `sources/.summaries/`
y lo indexa en ChromaDB. Para reindexar desde cero:
`python scripts/ingest.py --rebuild --yes`.

## Diagnóstico

1. **Ollama caído**: comprueba `podman-compose ps` y los logs de `ollama`
   (`podman-compose logs ollama`). La app muestra un error accionable y no se cae.
2. **Puerto ocupado**: cambia `RAG_BIND`/`OLLAMA_BIND` en `.env` (p. ej.
   `0.0.0.0`) o libera los puertos `8501`/`11434`.
3. **Modelo ausente**: ejecuta
   `podman-compose exec rag-app python scripts/bootstrap_models.py --check`.
4. **`sources` no montado**: verifica el bind `./sources:/app/sources:Z` y que el
   directorio existe en el host. El estado «no montado» es distinto de «vacío».
5. **Permisos de volumen**: si `sources/.summaries` o `CHROMA_DIR` no son
   escribibles, revisa rootless/rootful (sección anterior) y que el `ENTRYPOINT`
   complete el `chown`.

## Desarrollo local

Prerrequisitos (solo para desarrollo sin contenedor):

- Python 3.12.
- Tesseract 5.x con los idiomas `spa` y `eng`.
- Ollama en `http://localhost:11434`.

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest -q                       # suite rápida (unit + integration), sin red ni Tesseract
streamlit run app.py            # ejecución local sin contenedor
```

Overrides útiles para desarrollo local:

```bash
export SOURCES_DIR=./sources
export CHROMA_DIR=./data/chroma
export TIKTOKEN_CACHE_DIR=./.tiktoken
```

En la imagen el caché tiktoken vive en `/opt/tiktoken` (precargado, sin descarga
en runtime); localmente puedes apuntarlo a `./.tiktoken`.

## Comandos de test (stage `test` y host)

La suite canónica corre dentro del stage `test` (Python 3.12), sin montar el
host y sin depender de `podman-compose`:

```bash
podman build --target test -t rag-app:test .
podman run --rm -e SOURCES_MOUNT_REQUIRED=false --entrypoint pytest rag-app:test -q \
  -o addopts="" -o timeout=300 \
  -m "not host and not live and not slow and not bench and not phase2 and not phase3"
```

Cobertura (mismo stage y perfil):

```bash
podman run --rm -e SOURCES_MOUNT_REQUIRED=false --entrypoint sh rag-app:test -lc \
  'pytest -q -o addopts="" -o timeout=300 -m "not host and not live and not slow and not bench and not phase2 and not phase3" \
     --cov=rag --cov=scripts --cov-fail-under=80 --cov-config=pyproject.toml'
```

Los tests `host` se ejecutan aparte (requieren el repo montado):

```bash
pytest -q -m "host and not bench" -o addopts="" -o timeout=300
# o, containerizado con el mismo runner:
podman run --rm -v "$PWD:/app:Z" -w /app rag-app:test python -m pytest -q -m host -o addopts="" -o timeout=600
```

## Reproducibilidad

- Imagen base fijada por digest:
  `python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df`.
- Imagen de Ollama fijada por tag y digest:
  `ollama/ollama:0.40.18@sha256:1cabd20e1762a7a8444bf4a7110b346d923cd77ab6c97c984434140638c913ec`.
- Caché tiktoken precargado y verificado con
  `sha256=223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7`
  (encoding `cl100k_base`, 1 681 126 bytes).
- Dependencias pinneadas con `==` en `requirements.txt` y
  `requirements-dev.txt`; `requirements.lock.txt` guarda el `pip freeze` del
  stage `runtime`:

  ```bash
  podman build --target runtime -t rag-app:runtime .
  podman run --rm --entrypoint python rag-app:runtime -m pip freeze > requirements.lock.txt
  ```

- Tesseract **no se pinnea por apt**; se registra la versión instalada:

  ```bash
  podman run --rm --entrypoint sh rag-app:test -c \
    "dpkg-query -W -f='\${Package} \${Version}\n' tesseract-ocr"
  ```

  Versión registrada: `tesseract-ocr 5.3.0-2`. Limitación: dos builds de la
  misma base pueden diferir si el repositorio de la distro actualiza el paquete.

## Matriz de distribuciones

| Distro | Estado |
|---|---|
| Fedora ≥40 (incluida **Fedora 45**) | **validada** en el MVP (build + `up` + smoke en host real). |
| Debian 12 | soportada, no validada |
| Ubuntu 24.04 | soportada, no validada |
| Arch | soportada, no validada |

La segunda distro validada pasa a fase 2. Ubuntu 22.04 **no** se soporta
(Podman 3.4 < 4); actualiza a 24.04.

## Limitaciones conocidas

- Streamlit es mono-hilo; el chat es **stateless** (solo se envía la pregunta
  actual, nunca el historial).
- El atributo `lang` global de la UI puede quedar en `en` por limitación de
  Streamlit; las regiones propias usan `lang="es"`.
- PyMuPDF se distribuye bajo **AGPL-3.0** (uso local); ver `THIRD_PARTY_NOTICES`.
- **Zoom 200 % diferido a fase 2**: desviación temporal de WCAG 2.1 AA 1.4.4,
  declarada y con cierre previsto en fase 2 (junto con la auditoría axe y la
  paridad claro/oscuro).
- No incluye visión (`llava:7b`), citas por página, streaming ni reindexado
  desde la UI en el MVP.
- **CPU-only**: `llama3.1:8b` genera ~2.4 tok/s, por lo que un resumen puede
  superar `CHAT_TIMEOUT` (default 120 s). Para CPU se recomienda subir
  `CHAT_TIMEOUT` en `.env` (p. ej. `600`–`3600`).

## Aviso de `down -v`

`podman-compose down` detiene el stack conservando volúmenes, modelos, resúmenes
e índice. `podman-compose down -v` **borra los volúmenes** (`ollama_models` y
`chroma_data`): los modelos se re-descargarán y el índice se reindexará.
No lo uses salvo que quieras reiniciar por completo.
