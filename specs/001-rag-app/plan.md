# PLAN — Aplicación RAG local contenerizada (MVP RF-01…RF-23)

- **Spec**: `specs/001-rag-app/spec.md` (ronda 8, PASS)
- **Fase**: PLAN + TASKS
- **Fecha**: 2026-11-07
- **Autor**: planner
- **Alcance**: **solo MVP** (`Must`, RF-01…RF-23, 23 requisitos). RF-24…RF-30 quedan
  fuera de este plan (§10) y no contaminan el corte vertical.
- **Decisiones aplicadas**: D-01…D-09 y C-01…C-28 de la spec. No se reabre ninguna.

## 1. Estrategia

1. **Contrato primero.** Antes de cualquier I/O se fijan `rag/config.py`, los
   dataclasses compartidos de `rag/__init__.py` y los *fakes* de
   `tests/conftest.py`. Todo lo demás consume esos contratos; ningún módulo lee
   `os.environ` por su cuenta ni abre red sin inyección.
2. **TDD por tarea.** Cada `T-xx` escribe primero su test (rojo) y luego el
   código; la evidencia va en el handoff del implementer. Un test rojo bloquea el
   cierre (Constitución art. 8, C-10).
3. **Corte vertical respetado.** Ingesta → índice → consulta → UI se implementa en
   ese orden, pero las **olas de dependencia** (§4) mandan: no se empieza una capa
   sin sus contratos y sus fakes.
4. **Suite por defecto ciega a la red, a Tesseract y a tiktoken real** desde la
   primera tarea: `tests/conftest.py` inyecta `lang_checker`, `mount_probe`,
   `container_probe`, tokenizer fake, reloj/`sleep` fake y clientes fake (C-24,
   C-27, C-28).
5. **Despliegue al final, pero antes de la verificación E2E.** `Dockerfile`,
   `docker-compose.yml`, `entrypoint.sh` y `smoke_test.py` se construyen cuando ya
   existen `rag/**, scripts/**, app.py`; los tests `host` y el stage `test`
   cierran el MVP.
6. **Sin dependencias nuevas.** Solo las de §9.1 de la spec, todas con `==` y
   justificadas (licencia y peso ya aprobados en D-05/D-08/C-05).
7. **Diff mínimo.** Cada tarea toca ≤3 archivos y no reformatea código ajeno. El
   CSS es propiedad de `graphic-designer`: el implementer **no** lo edita (§3,
   T-39).

## 2. Arquitectura y componentes

### 2.1 Capas

```text
            ┌─────────────────────────────── app.py (Streamlit) ──────────────────────────────┐
            │ chat (izq.) · panel metadatos (der.) · sidebar · errores/estados · cache_resource │
            └───────────────────────────────────┬─────────────────────────────────────────────┘
                                                │
                    ┌───────────────────────────▼────────────────────────────┐
                    │ rag/answer.py  orquestación + prompt maestro + escape   │
                    │ rag/citations.py · rag/confidence.py                   │
                    └───────┬───────────────────────────┬────────────────────┘
                            │                           │
            ┌───────────────▼──────────┐   ┌────────────▼─────────────┐
            │ rag/retrieve.py          │   │ rag/index.py (Chroma)    │
            │ umbral · top_k · orden   │   │ esquema · delete/upsert  │
            └───────────────┬──────────┘   └────────────▲─────────────┘
                            │                           │
                    ┌───────▼──────────┐        ┌───────┴──────────┐
                    │ rag/embedding.py │        │ rag/chunking.py  │
                    └───────┬──────────┘        └───────▲──────────┘
                            │                           │
   scripts/ingest.py ───────┴──────► rag/summarize.py ───┘
        │                                ▲
        │                      rag/extract.py (PDF/OCR/DOCX/TXT/MD)
        │                                ▲
        └────────────► rag/discovery.py ─┘

   Transversal: rag/config.py · rag/report.py (logs+informe) · rag/wait.py
```

### 2.2 Módulos

| Módulo | Responsabilidad | RF / RNF |
|---|---|---|
| `rag/__init__.py` | `SCHEMA_VERSION = 1` y dataclasses compartidos (contratos sin I/O). | RF-15, RF-17 |
| `rag/config.py` | `load_config(env, *, lang_checker, mount_probe, container_probe)`, `ConfigError`, validación agregada, `python -m rag.config` → 2. | RF-04, RNF-05 |
| `rag/report.py` | Logger por etapa (ISO 8601 UTC, `source` relativa, duración, sin contenido) e informe JSON de ingesta. | RNF-08, RF-09 |
| `rag/wait.py` | Espera `GET {OLLAMA_BASE_URL}/api/tags` con `urllib`, intervalo 2 s, `OLLAMA_WAIT_TIMEOUT`. | RF-05 |
| `rag/discovery.py` | Recorrido recursivo, extensiones, ocultos, symlinks, `S_ISREG`, límites hostiles, saneado de nombres, sondas de montaje/contenedor. | RF-10, RNF-10 |
| `rag/extract.py` | PDF página a página (mapa en memoria), clasificación `text`/`ocr`, rasterizado, OCR por página y frame TIFF, DOCX/TXT/MD, errores por archivo. | RF-11, RF-12, RF-13 |
| `rag/summarize.py` | Prompt v1 congelado, `count_words`, constantes `SUMMARY_MIN_RATIO/MAX_RATIO/MIN_WORDS`, map-reduce, frontmatter, escritura atómica, idempotencia, fallback. | RF-14 |
| `rag/chunking.py` | `SentenceSplitter` sobre el resumen consolidado, tokenizer inyectable, esquema §7.5.1, IDs `c1-<sha256>`, omisión de `null`. | RF-15 |
| `rag/embedding.py` | Lotes, timeout, reintentos con backoff, dimensión constante. | RF-16, RNF-13 |
| `rag/index.py` | `PersistentClient`, colección coseno y metadatos, borrado por `source`, upsert por lotes, rebuild/lock de esquema, `cleanup_failed`. | RF-17, RNF-02 |
| `rag/retrieve.py` | Embedding de la pregunta, `TOP_K`, `1 - distancia`, umbral, orden estable. | RF-18 |
| `rag/answer.py` | Prompt maestro (8 reglas), saneado/escape HTML, `MAX_CONTEXT_CHARS`, orquestación, presupuesto, chat stateless. | RF-19, RF-22, RNF-13 |
| `rag/citations.py` | Regex `[Fuente: …]`, normalización NFC, basename único, nombres con `]`, `#pN` no verificado. | RF-20 |
| `rag/confidence.py` | Último marcador `[[CONFIANZA: …]]`, eliminación del texto, tope por similitud, motivos. | RF-21 |
| `scripts/bootstrap_models.py` | Descarga idempotente de modelos ausentes, digests, `--check`, códigos 0/2/3. | RF-05 |
| `scripts/ingest.py` | Pipeline headless, flags, lock, `--prune`/`--rebuild` con guardas, informe. | RF-09, RF-23 |
| `scripts/smoke_test.py` | Checks de entorno/index/caché/idiomas, `--json`, códigos 0/2/3/4. | RF-08 |
| `app.py` | Shell, chat, panel, sidebar, estados de error, caché. | RF-07, RF-22 |

### 2.3 Contratos (firmas de referencia)

```python
# rag/__init__.py
SCHEMA_VERSION = 1

@dataclass(frozen=True)
class PageText:      page: int; text: str; method: str          # method: "text" | "ocr"
@dataclass
class ExtractResult: source: str; method: str; pages: int | None
                     pages_text: list[int]; pages_ocr: list[int]
                     text: str; pages_map: dict[int, PageText]  # solo memoria
@dataclass
class ChunkRecord:   id: str; text: str; metadata: dict[str, Any]
@dataclass
class RetrievedChunk: source: str; page: int | None; section: str | None
                      score: float; text: str; metadata: dict[str, Any]
@dataclass
class AnswerResult:  text: str; citations: CitationReport
                     confidence_model: str; confidence_final: str
                     confidence_reason: str; warnings: list[str]
                     sources: list[SourceStat]; no_evidence: bool

# rag/config.py
def load_config(env: Mapping[str, str], *, lang_checker=None,
                mount_probe=None, container_probe=None) -> Config: ...
class ConfigError(Exception): ...

# rag/discovery.py
def discover(cfg, *, mount_probe=None, container_probe=None) -> DiscoveryResult: ...

# rag/extract.py
def extract(path: Path, cfg, *, ocr=None, lang_checker=None) -> ExtractResult: ...

# rag/summarize.py
def summarize(extracted: ExtractResult, cfg, llm, *, force=False) -> SummaryResult: ...
def count_words(text: str) -> int: ...

# rag/chunking.py
def chunk_summary(summary: SummaryResult, cfg, tokenizer=None) -> list[ChunkRecord]: ...

# rag/embedding.py
def embed_texts(texts: list[str], cfg, client=None, *, clock=None) -> list[list[float]]: ...

# rag/index.py
class IndexStore:
    def __init__(self, cfg): ...
    def ensure_schema(self, *, rebuild: bool = False) -> None: ...
    def delete_source(self, source: str) -> int: ...
    def upsert(self, chunks: list[ChunkRecord]) -> None: ...
    def count(self) -> int: ...
    def query(self, vector: list[float], top_k: int) -> list[RetrievedChunk]: ...
    def collection_meta(self) -> dict[str, Any]: ...

# rag/retrieve.py / rag/answer.py / rag/citations.py / rag/confidence.py
def retrieve(question: str, cfg, store, embedder) -> list[RetrievedChunk]: ...
def answer(question: str, cfg, store, llm, embedder, *, clock=None) -> AnswerResult: ...
def parse_citations(text: str, known_sources: set[str]) -> CitationReport: ...
def parse_confidence(text: str, max_score: float, cfg) -> tuple[str, Confidence]: ...
```

### 2.4 Invariantes que el implementer no puede romper

- `page` es **siempre `null`** en los chunks del MVP; el mapa página→texto vive
  solo en memoria durante extracción y resumen (D-06).
- En Chroma se **omiten** las claves con valor `None`; la capa de lectura las
  devuelve como `null` (RF-15).
- La única conexión de red permitida es Ollama (`/api/tags`, `/api/chat`,
  `/api/embed`) y el `pull` del bootstrap. Chroma con
  `anonymized_telemetry=False`, `allow_reset=False`.
- Escritura de resúmenes atómica (temporal + `os.replace`); sin `.md` parcial.
- El chat es stateless: `answer()` recibe **solo** la pregunta actual.
- `MAX_CONTEXT_CHARS`, `MAX_QUESTION_CHARS`, `MAX_HISTORY_MESSAGES` y los
  presupuestos se aplican en código, no en la UI.
- Los parámetros `SUMMARY_MIN_RATIO/MAX_RATIO/MIN_WORDS` son constantes de
  `rag/summarize.py` y no se leen del entorno (C-03).

## 3. Archivos a crear o modificar

| Ruta | Acción | Propietario | Nota |
|---|---|---|---|
| `rag/__init__.py` | crear | implementer | contratos + `SCHEMA_VERSION` |
| `rag/config.py` | crear | implementer | T-04 |
| `rag/report.py` | crear | implementer | T-07 (logs + informe) |
| `rag/wait.py` | crear | implementer | T-08 |
| `rag/discovery.py` | crear | implementer | T-15 |
| `rag/extract.py` | crear | implementer | T-16…T-18 |
| `rag/summarize.py` | crear | implementer | T-19…T-20 |
| `rag/chunking.py` | crear | implementer | T-21 |
| `rag/embedding.py` | crear | implementer | T-22 |
| `rag/index.py` | crear | implementer | T-23…T-24 |
| `rag/retrieve.py` | crear | implementer | T-27 |
| `rag/answer.py` | crear | implementer | T-28…T-30 |
| `rag/citations.py` | crear | implementer | T-25 |
| `rag/confidence.py` | crear | implementer | T-26 |
| `scripts/__init__.py` | crear | implementer | importabilidad del stage `test` |
| `scripts/bootstrap_models.py` | crear | implementer | T-31 |
| `scripts/ingest.py` | crear | implementer | T-32…T-33 |
| `scripts/smoke_test.py` | crear | implementer | T-34 |
| `scripts/dev/benchmark.py` | **no** en MVP | — | fase 2 (RF-26) |
| `entrypoint.sh` | crear | implementer | T-35 |
| `requirements.txt` | crear | implementer | T-02 |
| `requirements-dev.txt` | crear | implementer | T-02 |
| `requirements.lock.txt` | crear | implementer | T-46 (generado del stage `runtime`) |
| `pyproject.toml` | crear | implementer | T-03; sin `pytest.ini` |
| `Dockerfile` | crear | implementer | T-36 |
| `docker-compose.yml` | crear | implementer | T-37 |
| `.env.example` | crear | implementer | T-05 |
| `.dockerignore` | crear | implementer | T-06 |
| `.gitignore` | crear | implementer | T-05 |
| `.streamlit/config.toml` | crear | implementer | T-38 |
| `app.py` | modificar | implementer | stub → shell/chat/panel (T-40…T-43) |
| `css/style.css` | modificar | **graphic-designer** | T-39: `min-width: 44px` en controles; el implementer **no** lo edita |
| `README.md` | crear | implementer | T-44 |
| `THIRD_PARTY_NOTICES` | crear | implementer | T-44 |
| `tests/conftest.py` | crear | implementer | fakes de lang/mount/container/tokenizer/reloj |
| `tests/fixtures/build_fixtures.py` | crear | implementer | generador determinista |
| `tests/fixtures/corpus_min/**` | generar | implementer | artefacto generado (N binarios, 1 script) |
| `tests/fixtures/summary_eval/{informe_operaciones,acta_reunion,ficha_tecnica}.md` | crear | implementer | 30 hechos literales |
| `tests/fixtures/summary_eval/stopwords_es.txt` | crear | implementer | 51 palabras |
| `tests/fixtures/facts.json` | crear | implementer | 30 hechos |
| `tests/fixtures/map_reduce/largo_30000.md` | crear | implementer | ≥30 000 caracteres |
| `tests/fixtures/tiktoken_cache.sha256` | crear | implementer | manifiesto, no se copia a la imagen |
| `tests/fixtures/perf/**` | generar | implementer | 100 docs / 5 000 chunks (slow) |
| `tests/test_*.py` | crear | implementer | matriz §11.4 + granularidad §5.4 |
| `sources/**` | **no tocar** | usuario | la app solo escribe en `sources/.summaries/` |

No se crean módulos fuera de §7.3 de la spec. `rag/logging.py` se evita
deliberadamente: la observabilidad vive en `rag/report.py` para no ampliar la
estructura canónica.

## 4. Orden de implementación por dependencias

| Ola | Tareas | Gate de salida |
|---|---|---|
| **W0 — Base** | T-01…T-08 | `pytest -q` en verde con un test trivial; `load_config` valida todo §7.1; conftest inyecta fakes. |
| **W1 — Fixtures** | T-09…T-14 | `python tests/fixtures/build_fixtures.py --check` determinista; `facts.json` con 30 hechos literales. |
| **W2 — Ingesta** | T-15…T-18 | Descubrimiento, PDF, DOCX/TXT/MD y OCR con tests `unit` y `ocr` en verde. |
| **W3 — Resumen e índice** | T-19…T-24 | Prompt congelado, map-reduce, chunking, embeddings y Chroma con persistencia e idempotencia. |
| **W4 — Consulta** | T-25…T-30 | Citas, confianza, recuperación, prompt saneado, sin evidencia ⇒ sin LLM. |
| **W5 — CLI** | T-31…T-34 | `ingest.py` extremo a extremo con fakes, `--prune` con guardas, `smoke_test.py`. |
| **W6 — Despliegue y UI** | T-35…T-43 | Imagen multi-stage, compose, entrypoint, tema y UI con `AppTest`. |
| **W7 — Cierre** | T-44…T-49 | README/notices, tests `host`, `slow`, `live`, red bloqueada y cobertura ≥80 %. |

Regla de bloqueo: una tarea solo empieza cuando **todos** sus predecesores de
`tasks.md` están `done` y su test declarado está en verde.

## 5. Estrategia de test

### 5.1 Perfiles y marcadores

| Perfil | Marcadores | Comando | Presupuesto |
|---|---|---|---|
| Rápido (por defecto) | `unit` + `integration` | `pytest -q` | ≤60 s (`timeout=60`) |
| Red bloqueada | igual + `unshare -n` | `unshare -n pytest -q` | ≤60 s |
| OCR | `ocr` | `pytest -q -m ocr -o addopts="" -o timeout=300` | 300 s |
| Host | `host` | `pytest -q -m "host and not bench" -o addopts="" -o timeout=300` | 300 s |
| Live | `live` sin fase 2 | `pytest -q -m "live and not phase2" -o addopts="" -o timeout=600` | 600 s |
| Slow | `slow` sin `bench` | `pytest -q -m "slow and not bench" -o addopts="" -o timeout=1800` | 1800 s |
| Stage `test` | unit+integration+ocr | ver §5.5 | 300 s |

`pyproject.toml` (T-03) declara `addopts = -m "not host and not live and not slow
and not ocr and not bench and not phase2 and not phase3"` y `timeout = 60`. No
existe `pytest.ini`.

### 5.2 Fakes e inyección (`tests/conftest.py`)

| Fake | Contrato | Usado por |
|---|---|---|
| `fake_lang_checker` | conoce solo `{"spa","eng"}`; no ejecuta binarios | `load_config`, extract |
| `fake_mount_probe` / `fake_container_probe` | devuelven lo que fija el test | discovery, prune, config |
| `FakeTokenizer` | trocea por palabras; **no importa `tiktoken`** | chunking (todo el perfil por defecto) |
| `FakeChat` | registra llamadas, devuelve respuesta canned con citas + marcador; modos `raise`, `timeout`, `empty` | summarize, answer, AppTest |
| `FakeEmbedder` | vectores deterministas L2-normalizados, registra tamaños de lote | embedding, retrieve, answer |
| `FakeStore` | índice en memoria con `delete_source/upsert/query/count` | retrieve, answer, AppTest |
| `FakeClock` / `fake_sleep` | segundos virtuales | reintentos, presupuestos |
| `FakeOllamaServer` | `ThreadingHTTPServer` con `/api/tags`, `/api/chat`, `/api/embed` | wait, bootstrap, smoke |
| `AppTest` | `streamlit.testing.v1` con motor fake | UI |

Reglas: ningún test por defecto importa `pytesseract`, `tiktoken` real,
`podman`/`podman-compose` ni abre sockets. `tests/test_no_network.py` parchea
`socket.connect` y falla si algo sale a la red (RNF-05, RNF-09).

### 5.3 Fixtures

- `tests/fixtures/corpus_min/**` generado por `build_fixtures.py` (determinista,
  `sha256` fijo): `texto.pdf`, `mixto.pdf`, `escaneado.pdf`, `imagen.png`,
  `multi.tiff`, `doc.docx`, `notas.md`, `latin1.txt`, `vacio.txt`, `cifrado.pdf`,
  `corrupto.pdf`, `largo40.pdf`, `zipbomb.docx`, `inyeccion.md`.
- `tests/fixtures/summary_eval/**` + `facts.json` + `stopwords_es.txt` (30 hechos,
  3 documentos, calibración de idioma independiente).
- `tests/fixtures/map_reduce/largo_30000.md` (> `SUMMARY_MAX_INPUT_CHARS`).
- `tests/fixtures/tiktoken_cache.sha256` (solo manifiesto, nunca el binario).
- `tests/fixtures/perf/**` (100 documentos / 5 000 chunks) solo para `slow`.
- Efímeros en `tmp_path`: FIFO, socket, symlinks, 0 bytes, árbol de descubrimiento
  y Chroma temporal.

### 5.4 Capas cubiertas

| Capa | Tipo | Ejemplos |
|---|---|---|
| Contratos y config | `unit` | `test_config.py`, `test_packaging.py` |
| Extracción | `unit` + `ocr` + `slow` | `test_extract_pdf.py`, `test_extract_text.py`, `test_ocr.py` |
| Resumen | `unit` + `slow` + `live` | `test_summary.py`, `test_summary_fixture.py`, `test_summary_retention.py`, `test_summary_language.py` |
| Índice/recuperación | `integration` (Chroma en `tmp_path`) | `test_index.py`, `test_embeddings.py`, `test_retrieval.py` |
| Consulta y seguridad | `unit` + `live` | `test_prompt.py`, `test_injection.py`, `test_citations.py`, `test_confidence.py` |
| CLI | `integration` | `test_ingest_cli.py`, `test_prune.py`, `test_smoke.py` |
| UI | `integration` (`AppTest`) | `test_app_shell.py`, `test_app_chat.py`, `test_ui_theme.py` |
| Artefactos/despliegue | `host` | `test_dockerfile.py`, `test_compose.py`, `test_docs.py`, `test_no_host_paths.py`, `test_build_context.py` |
| Rendimiento/memoria | `slow` | `test_perf.py` |

Tests de granularidad **adicionales** a la matriz §11.4 (no la sustituyen):
`tests/test_wait.py` (RF-05), `tests/test_fixtures.py` (integridad de fixtures),
`tests/test_answer.py` (orquestación de `rag/answer.py`). Se justifican porque
permiten probar sin contenedor lo que la matriz solo cubre vía `host`.

### 5.5 Stage `test` (cierre del MVP)

```bash
podman build --target test -t rag-app:test .
podman run --rm -e SOURCES_MOUNT_REQUIRED=false --entrypoint pytest rag-app:test -q \
  -o addopts="" -o timeout=300 \
  -m "not host and not live and not slow and not bench and not phase2 and not phase3"
```

Cobertura, mismo stage y mismo perfil (incluye `ocr`), RNF-12:

```bash
podman run --rm -e SOURCES_MOUNT_REQUIRED=false --entrypoint sh rag-app:test -lc \
 'pytest -q -o addopts="" -o timeout=300 -m "not host and not live and not slow and not bench and not phase2 and not phase3" \
    --cov=rag --cov=scripts --cov-fail-under=80 --cov-config=pyproject.toml \
  && coverage report --include="rag/config.py,rag/citations.py,rag/confidence.py,rag/chunking.py" --fail-under=90'
```

`omit = ["scripts/dev/*"]` en `pyproject.toml`. El 80 % es mínimo; cualquier ajuste
exige la salida por archivo y justificación en `review.md` (C-20).

### 5.6 Protocolo live (§11.6)

`up -d` → esperar healthchecks → `bootstrap_models.py --check` →
`pytest -q -m "live and not phase2" -o addopts="" -o timeout=600` con
`OLLAMA_BASE_URL=http://127.0.0.1:11434` → registrar en `review.md` modelos,
digests, `pytest -q`, retención (hechos/30), ratios de stopwords y compresión.
Retención o idioma en rojo ⇒ cierre bloqueado (C-10).

### 5.7 Política de evidencia

Cada tarea entrega: comando exacto, salida (PASS/FAIL) y archivo del test. Sin
comando reproducible no hay `done`. Un test que dependa del reloj real o del orden
de `dict` se considera defectuoso.

## 6. Riesgos y mitigaciones

| Riesgo | Prob./Impacto | Mitigación | Verificación |
|---|---|---|---|
| `podman-compose` ausente en el host (MEMORY) | Alta / Media | `pipx install podman-compose==1.6.0` documentado; stage `test` y smoke no dependen de Compose (D-04, C-02) | `tests/test_docs.py::test_commands`; stage en verde sin Compose |
| Podman rootless no puede escribir `sources/.summaries` ni `CHROMA_DIR` | Alta / Alta | entrypoint root → `chown` solo de esos dos directorios → `gosu appuser`; `:Z` y `userns=keep-id` documentados | `test_entrypoint.py::test_chown_*`, `::test_nonroot_path`, `test_smoke.py::test_summaries_writable` |
| `gosu` no disponible o `chown` masivo sobre documentos | Baja / Alta | `gosu` en stage `base`; `chown -R` limitado a los dos directorios; nunca sobre `sources/` | `test_dockerfile.py::test_gosu_tesseract`; `test_entrypoint.py` |
| SELinux bloquea el bind de `sources/` | Media / Media | `:Z` en compose; diagnóstico en README | `test_compose.py::test_volumes`; verificación manual S-10 |
| Healthcheck marca `unhealthy` en el primer arranque (descarga de modelos) | Alta / Media | `start_period: 900s`; healthcheck con `python -c` + `urllib` a `/_stcore/health` | `test_compose.py::test_start_period` y `test_config` |
| Ollama frío o colgado bloquea arranque/consulta | Media / Alta | `rag.wait` con `OLLAMA_WAIT_TIMEOUT`; timeouts por etapa; presupuesto `QUERY_BUDGET_SECONDS`/`DOC_BUDGET_SECONDS` | `test_wait.py`, `test_timeouts.py` |
| Tesseract cambia de versión entre builds | Alta / Baja | base por digest + versión registrada con `dpkg-query`; limitación en README (C-05) | `test_docs.py::test_readme_sections`; log de build |
| Caché tiktoken ausente o con `sha256` distinto | Media / Alta | precarga en `/opt/tiktoken`, `sha256sum -c` en build, manifiesto versionado; tokenizer fake por defecto | `test_dockerfile.py::test_tiktoken_cache`; `test_no_network.py` |
| Suite por defecto toca Tesseract/red/tiktoken real | Media / Alta | conftest inyecta fakes; `ocr`/`live` excluidos por `addopts`; `unshare -n pytest -q` | `pytest -q` ≤60 s; `test_no_network.py` |
| Contexto de build >5 MiB | Media / Media | `.dockerignore` sin negaciones, excluye `sources`, `specs`, `data`, `.venv`; evidencia primaria `podman build` | `test_build_context.py::test_context_size` |
| Chroma no admite `None` en metadatos | Alta / Media | capa de escritura omite claves `null`; capa de lectura las repone | `test_chunking.py::test_null_fields_omitted` |
| Solape de chunks impreciso con `SentenceSplitter` | Media / Baja | tolerancia ±25 % sobre `CHUNK_OVERLAP`; validación por rango, no igualdad (C-15) | `test_chunking.py::test_sizes` |
| Streamlit/llama-index cambian API en parche | Baja / Alta | pins exactos (`streamlit==1.67.0`), sin `st.experimental_*`, sin `use_container_width` | `test_packaging.py::test_pins`; `test_ui_theme.py` |
| `AppTest` no reproduce spinner real | Media / Media | grabador que registra el orden `spinner → answer()`; se prueba el contrato, no el render | `test_app_chat.py::test_spinner_order` |
| Rerun crea clientes/embeddings nuevos | Media / Alta | `@st.cache_resource` en clientes, colección, tokenizer y modelo | `test_app_chat.py::test_cache` |
| Cobertura <80 % al cierre | Media / Alta | tests por módulo desde W0; cobertura medida en el stage con el perfil completo | comando RNF-12 |
| Presupuesto de 60 s se rompe por fixtures grandes | Media / Media | perf y 40 páginas marcados `slow`; fixtures pequeños por defecto | `pytest -q` cronometrado |
| Digest de base sin resolver | Media / Alta | resolver en T-36 y registrar en Dockerfile + README; placeholder no es build válido | `test_dockerfile.py::test_base_digest` |
| Fuga de rutas de host en artefactos | Media / Media | escaneo limitado a B-02; sin rutas absolutas en código | `test_no_host_paths.py::test_runtime_artifacts_only` |

## 7. Impacto en portabilidad, seguridad, accesibilidad, persistencia y reproducibilidad

- **Portabilidad (RNF-01).** Una sola imagen base para `rag-app` (`python:3.12-slim-bookworm@sha256:<digest>`),
  `ollama` con imagen oficial. Nada depende de Python, Tesseract ni curl del host.
  `podman-compose==1.6.0`, `podman compose` y `docker compose` documentados. Gate
  en Fedora 45; Debian 12 / Ubuntu 24.04 / Arch «soportadas, no validadas».
- **Seguridad y privacidad (RNF-05).** Proceso como `appuser` (UID ≠ 0), root solo
  en el entrypoint antes del `exec`; `chown` acotado; puertos en loopback;
  telemetría Chroma off; `gatherUsageStats=false`; `.env` ignorado; logs sin
  contenido; escape HTML del contexto; sin `privileged` ni `network_mode: host`.
- **Accesibilidad (RNF-06).** Tokens `--rag-*` con contraste ≥4.5:1 (≥3:1 en texto
  grande), `:focus-visible`, `prefers-reduced-motion`, objetivos ≥44×44 (alto y
  ancho), confianza con texto + icono/`aria-label`, `lang="es"` en regiones
  propias. Zoom 200 % y axe quedan como deuda declarada de fase 2 (D-09/C-04).
- **Persistencia (RNF-02).** `chroma_data` y `ollama_models` como volúmenes
  nombrados; resúmenes en `sources/.summaries` con propietario correcto; `down` +
  `up` no reindexa ni re-descarga.
- **Reproducibilidad (RNF-07).** Pins `==`, `requirements.lock.txt`, base por
  digest, caché tiktoken con hash, `pip check` = 0, sin `torch`/`transformers`.
  Tesseract no se pinnea por apt: se registra su versión y se documenta la
  limitación.
- **Rendimiento (RNF-03/04).** Sin trabajo costoso en rerun; primer render ≤5 s,
  recuperación ≤2 s (mediana), `rag-app` ≤1.5 GiB en ingesta y ≤800 MiB en reposo.
- **Idioma (RNF-11).** UI, errores y README en español; respuestas en el idioma
  de la pregunta; resúmenes en `SUMMARY_LANGUAGE`; fechas ISO 8601 UTC.
- **Testabilidad (RNF-09).** Fakes inyectables y suite rápida sin red ni
  Tesseract; perfiles separados y timeouts por marcador.

## 8. Plan de verificación manual y comandos reproducibles

### 8.1 Arranque (S-01)

```bash
pipx install podman-compose==1.6.0
cp .env.example .env
podman-compose build
podman-compose up -d
podman-compose ps                      # ollama y rag-app "healthy"
curl -fsS http://127.0.0.1:8501/_stcore/health
podman-compose exec rag-app python scripts/bootstrap_models.py --check
```

Esperado: `ps` sano; health 200; `--check` sale 0 con digests.

### 8.2 Ingesta y consulta (S-02/S-03)

```bash
podman-compose exec rag-app python scripts/ingest.py --json
podman-compose exec rag-app python scripts/ingest.py --json   # 2.ª vez: sin LLM, mismo count()
podman-compose exec rag-app python scripts/smoke_test.py --json
```

Esperado: informe válido con `counters`; 0 invocaciones al LLM en la 2.ª pasada;
`count()` idéntico; smoke PASS en ≤30 s.

### 8.3 Persistencia y permisos (S-05/S-10)

```bash
podman-compose exec rag-app python -c "from rag.config import load_config; from rag.index import IndexStore; print(IndexStore(load_config(dict(__import__('os').environ))).count())"
podman-compose down && podman-compose up -d
podman-compose exec rag-app python -c "... count() ..."      # mismo valor
podman-compose exec rag-app ollama list                      # mismos digests
podman-compose exec rag-app stat -c '%U %a %n' /app/sources/.summaries /data/chroma
```

Esperado: mismo `count()`, mismos digests, propietario `appuser`, sin reindexado.

### 8.4 Suite y stage

```bash
pytest -q                              # ≤60 s
unshare -n pytest -q                   # red bloqueada
pytest -q -m ocr -o addopts="" -o timeout=300
pytest -q -m "host and not bench" -o addopts="" -o timeout=300
podman build --target test -t rag-app:test . && podman run --rm -e SOURCES_MOUNT_REQUIRED=false \
  --entrypoint pytest rag-app:test -q -o addopts="" -o timeout=300 \
  -m "not host and not live and not slow and not bench and not phase2 and not phase3"
```

### 8.5 Live y accesibilidad

```bash
pytest -q -m "live and not phase2" -o addopts="" -o timeout=600
```

Checklist manual (reviewer, registrado por el coordinator): Tab/Shift+Tab/Enter/
Espacio, foco visible, contraste en claro y oscuro, 44×44, confianza con icono +
texto, error simulado sin stack trace, `prefers-reduced-motion`.

### 8.6 Escenarios de fallo (S-06/S-07/S-09)

| Escenario | Comando | Esperado |
|---|---|---|
| Ollama caído | `podman stop ollama` + pregunta | error accionable, app usable, sin traceback |
| Modelo ausente | `podman-compose exec rag-app python scripts/bootstrap_models.py --check` | 3 con instrucción |
| Índice vacío | `smoke_test.py` sin ingesta | 4 |
| `sources/` vacío | `ingest.py` | 4, sin índice |
| Cambio de `EMBED_MODEL` | `ingest.py` | 7 + `--rebuild --yes` |
| `--prune` sin `--yes` | `ingest.py --prune` | 6, índice intacto |
| PDF cifrado/corrupto | ingesta fixture | 5, lote continúa, causa en informe |

## 9. Trazabilidad RF-01…RF-23 → módulos → tests

| RF | Módulos / artefactos | Tests (marcador) | Tareas |
|---|---|---|---|
| RF-01 | `requirements*.txt`, `pyproject.toml`, `rag/__init__.py` | `test_packaging.py::{test_pins,test_forbidden_deps,test_lockfile,test_imports,test_test_stage_deps,test_pyproject_config}` (`unit`/`host`/`slow`) | T-01, T-02, T-03, T-46 |
| RF-02 | `Dockerfile`, `tests/fixtures/tiktoken_cache.sha256` | `test_dockerfile.py::{test_stages,test_source_stage,test_runtime_no_tests,test_env_example_stage,test_entrypoint_only_runtime,test_base_digest,test_gosu_tesseract,test_privilege_drop,test_dirs_writable,test_test_stage_imports,test_tiktoken_cache}` (`host`/`slow`) | T-10, T-36 |
| RF-03 | `docker-compose.yml` | `test_compose.py::{test_config_valid,test_volumes,test_loopback,test_start_period}`; `test_no_host_paths.py::test_runtime_artifacts_only` (`host`) | T-37, T-45 |
| RF-04 | `rag/config.py`, `.env.example`, `.gitignore`, `.dockerignore` | `test_config.py::{test_invalid_values,test_env_example_keys,test_ocr_lang_injected,test_ocr_lang_real,test_no_secrets}`; `test_ignore_files.py`; `test_build_context.py::test_context_size` (`unit`/`ocr`/`host`) | T-04, T-05, T-06, T-45 |
| RF-05 | `rag/wait.py`, `scripts/bootstrap_models.py`, `entrypoint.sh` | `test_wait.py::{test_ok,test_timeout}`; `test_entrypoint.py::{test_timeout,test_exec,test_privilege_drop,test_nonroot_path,test_chown_summaries,test_chown_chroma}`; `test_bootstrap.py::{test_idempotent,test_model_missing}` (`integration`/`host`) | T-08, T-31, T-35 |
| RF-06 | `README.md`, `THIRD_PARTY_NOTICES` | `test_docs.py::{test_readme_sections,test_notices_cover_deps,test_commands,test_test_commands,test_local_dev,test_zoom_deviation,test_language}` (`host`) | T-44 |
| RF-07 | `.streamlit/config.toml`, `css/style.css`, `app.py` | `test_ui_theme.py::{test_config_values,test_contrast_tokens,test_touch_targets,test_focus_visible,test_reduced_motion,test_lang}`; `test_app_shell.py` (`unit`/`integration`) | T-38, T-39, T-40 |
| RF-08 | `scripts/smoke_test.py`, `app.py` | `test_smoke.py::{test_checks,test_exit_codes,test_summaries_writable}` (`integration`) | T-34, T-43 |
| RF-09 | `scripts/ingest.py`, `rag/report.py` | `test_ingest_cli.py::{test_end_to_end,test_second_run_no_llm,test_json_contract,test_lock,test_only}` (`integration`) | T-07, T-32 |
| RF-10 | `rag/discovery.py` | `test_discovery.py::{test_tree,test_limits,test_symlinks,test_special_files,test_mount_detection}` (`unit`); `::test_mount_auto_container` (`host`) | T-15 |
| RF-11 | `rag/extract.py` (PDF) | `test_extract_pdf.py::{test_page_map,test_mixed_pdf,test_encrypted,test_corrupt_pdf,test_large_pdf_40_pages,test_threshold}` (`unit`/`ocr`/`slow`) | T-16 |
| RF-12 | `rag/extract.py` (OCR) | `test_ocr.py::{test_image_text,test_tiff_multipage,test_invalid_lang,test_low_confidence}` (`ocr`) | T-18 |
| RF-13 | `rag/extract.py` (DOCX/TXT/MD) | `test_extract_text.py::{test_docx,test_latin1,test_empty,test_pages_empty,test_corrupt_docx,test_docx_zipbomb}` (`unit`) | T-17 |
| RF-14 | `rag/summarize.py`, fixtures `summary_eval`/`facts.json`/`map_reduce` | `test_summary.py::{test_prompt_snapshot,test_params_frozen,test_word_count,test_idempotent,test_atomic,test_permissions,test_fallback,test_map_reduce}`; `test_summary_fixture.py::test_facts_literal`; `test_summary_retention.py::test_min_90`; `test_summary_language.py::{test_spanish_detector_calibration,test_spanish_ratio_live}` (`unit`/`slow`/`live`) | T-11…T-14, T-19, T-20, T-48 |
| RF-15 | `rag/chunking.py`, `rag/__init__.py` | `test_chunking.py::{test_consolidated,test_metadata,test_null_fields_omitted,test_ids,test_sizes,test_tokenizer_injected}`; `test_no_network.py::{test_chunking_offline,test_socket_blocked}` (`unit`) | T-21, T-49 |
| RF-16 | `rag/embedding.py` | `test_embeddings.py::{test_batches,test_retries,test_dim_mismatch,test_model_missing}` (`integration`) | T-22, T-30 |
| RF-17 | `rag/index.py` | `test_index.py::{test_persistence,test_reindex_modified_source,test_model_change_requires_rebuild,test_rebuild,test_interrupted_upsert_cleanup,test_cleanup_failure_reported,test_no_telemetry}` (`integration`) | T-23, T-24 |
| RF-18 | `rag/retrieve.py`, `rag/answer.py` | `test_retrieval.py::{test_threshold,test_top_k,test_no_evidence_no_llm}`; `test_answer.py::test_no_evidence_skips_llm` (`integration`) | T-27, T-29 |
| RF-19 | `rag/answer.py` | `test_prompt.py::{test_snapshot,test_sanitized_context}`; `test_injection.py::{test_escape_delimiter,test_injection_live}` (`unit`/`live`) | T-28, T-48 |
| RF-20 | `rag/citations.py`, `app.py` | `test_citations.py::{test_variants,test_ambiguous_basename,test_bracket_names,test_page_suffix_unverified}`; `test_app_chat.py::test_sources_table` (`unit`/`integration`) | T-25, T-42 |
| RF-21 | `rag/confidence.py`, `rag/answer.py`, `app.py` | `test_confidence.py::{test_parse,test_cap_by_similarity,test_injection}`; `test_app_chat.py::test_confidence_display` (`unit`/`integration`) | T-26, T-29, T-42 |
| RF-22 | `app.py`, `rag/answer.py` | `test_app_chat.py::{test_history,test_spinner_order,test_errors,test_cache,test_stateless}` (`integration`) | T-40…T-43 |
| RF-23 | `scripts/ingest.py` | `test_prune.py::{test_requires_yes,test_zero_docs,test_only_conflict,test_not_mounted,test_dry_run,test_deletes_orphans}` (`integration`) | T-33 |

RNF transversales: RNF-01 (T-45), RNF-02 (T-23), RNF-03/04 (T-47), RNF-05
(T-06, T-35, T-49), RNF-06 (T-38, T-39, T-40), RNF-07 (T-36, T-44), RNF-08 (T-07),
RNF-09 (T-03, T-21, T-49), RNF-10 (T-09, T-15, T-16, T-18), RNF-11 (T-44, T-48),
RNF-12 (todas; perfil §5.5), RNF-13 (T-30).

## 10. Fases 2 y 3 — fuera de este plan

No se planifican tareas ejecutables. Si el coordinator las abre, se crearán con
estado `phase2`/`phase3`, marcador homónimo y `addopts` que las excluye (C-11):

| RF | Contenido | Depende de |
|---|---|---|
| RF-24 | Reindexado desde UI con subproceso y lock | cierre del MVP |
| RF-25 | `smoke_test.py --full` y suite `live` de QA | RF-08, RF-19 |
| RF-26 | `scripts/dev/benchmark.py` + baseline JSON | RF-17, RNF-03 |
| RF-27 | Paridad claro/oscuro, axe, zoom 200 % | RF-07 |
| RF-28 | Métricas de latencia en el panel | RF-22 |
| RF-29 | Citas por página (`#pN`) y esquema de página | RF-11, RF-20 |
| RF-30 | Streaming y cancelación | RF-22 |

## 11. Preguntas abiertas

Ninguna bloqueante. Se asumen: digest de base resuelto en T-36 (placeholder no es
build válido), `SUMMARY_LANGUAGE=en` aceptado pero no validado (Q-03), `lang` del
documento según Q-02 y override rootless como archivo adicional (Q-04).
