# TASKS — Aplicación RAG local contenerizada (MVP RF-01…RF-23)

- **Spec**: `specs/001-rag-app/spec.md` (ronda 8, PASS)
- **Plan**: `specs/001-rag-app/plan.md`
- **Alcance**: solo MVP (`Must`, RF-01…RF-23). Fase 2/3 fuera de la tabla (§5).
- **Estados**: `pending` · `in_progress` · `done` · `blocked`. Solo el coordinator
  actualiza el estado.

## 1. Reglas de ejecución

1. Una tarea = una sesión, ≤3 archivos, un objetivo verificable.
2. Test primero: el test de aceptación debe fallar antes del código y pasar
   después (Constitución art. 8).
3. `Depende de` lista solo IDs anteriores; no se empieza con un predecesor en
   rojo o `blocked`.
4. Los tests `unit`/`integration` no tocan red, Tesseract, `tiktoken` real ni
   `podman`; los fakes viven en `tests/conftest.py` (T-04, T-21).
5. `corpus_min/**` y `perf/**` son **artefactos generados** por
   `tests/fixtures/build_fixtures.py` (N binarios, 1 script): cuentan como una
   entrada de archivos.
6. `css/style.css` es de `graphic-designer`: T-39 se enruta por el coordinator y
   el implementer no lo edita.
7. Tests adicionales a §11.4 (`test_wait.py`, `test_fixtures.py`,
   `test_answer.py`) son granularidad, no sustitución de la matriz.

## 2. Tareas ejecutables (MVP)

| ID | Tarea | RF | Depende de | Archivos | Test de aceptación | Estado |
|---|---|---|---|---|---|---|
| T-01 | Estructura del paquete, `SCHEMA_VERSION` y dataclasses de contrato | RF-01 | — | `rag/__init__.py`, `scripts/__init__.py`, `tests/test_packaging.py` | `tests/test_packaging.py::test_schema_version` | done |
| T-02 | Pins exactos de runtime y dev; sin `torch`/`transformers` | RF-01 | T-01 | `requirements.txt`, `requirements-dev.txt`, `tests/test_packaging.py` | `tests/test_packaging.py::test_pins`, `::test_forbidden_deps` | done |
| T-03 | `pyproject.toml` canónico: marcadores, `timeout=60`, `addopts`, cobertura con `omit=scripts/dev/*` | RNF-09, RF-01 | T-02 | `pyproject.toml`, `tests/test_packaging.py` | `tests/test_packaging.py::test_pyproject_config` | done |
| T-04 | `load_config` con validación agregada, `ConfigError`, `lang_checker`/`mount_probe`/`container_probe` inyectables y `python -m rag.config` (2) | RF-04 | T-01 | `rag/config.py`, `tests/conftest.py`, `tests/test_config.py` | `tests/test_config.py::test_invalid_values`, `::test_ocr_lang_injected` | done |
| T-05 | `.env.example` completo con valores ficticios + `.gitignore` | RF-04, RNF-05 | T-04 | `.env.example`, `.gitignore`, `tests/test_config.py` | `tests/test_config.py::test_env_example_keys`, `::test_no_secrets` | done |
| T-06 | `.dockerignore` sin negaciones y sin excluir `tests/`, `requirements-dev.txt`, `pyproject.toml`, `.env.example` | RF-04, RNF-05 | T-01 | `.dockerignore`, `tests/test_ignore_files.py` | `tests/test_ignore_files.py::test_dockerignore_patterns`, `::test_gitignore` | done |
| T-07 | Logging por etapa (ISO 8601 UTC, `source` relativa, duración, sin contenido) + escritor del informe JSON | RNF-08, RF-09 | T-04 | `rag/report.py`, `tests/test_logging.py` | `tests/test_logging.py::test_log_fields`, `::test_no_document_content` | done |
| T-08 | `rag/wait.py`: espera `/api/tags` con `urllib`, intervalo 2 s y `OLLAMA_WAIT_TIMEOUT` | RF-05 | T-04 | `rag/wait.py`, `tests/test_wait.py` | `tests/test_wait.py::test_ok`, `::test_timeout` | done |
| T-09 | Generador determinista y corpus mínimo (PDF texto/mixto/escaneado/cifrado/corrupto/40 págs, PNG, TIFF, DOCX, MD, latin1, vacío, zipbomb, inyección) | RNF-10 | T-01 | `tests/fixtures/build_fixtures.py`, `tests/fixtures/corpus_min/**`, `tests/test_fixtures.py` | `tests/test_fixtures.py::test_corpus_deterministic` | done |
| T-10 | Fixture map-reduce ≥30 000 caracteres + manifiesto `sha256` del caché tiktoken | RF-14, RF-02 | T-09 | `tests/fixtures/map_reduce/largo_30000.md`, `tests/fixtures/tiktoken_cache.sha256`, `tests/test_fixtures.py` | `tests/test_fixtures.py::test_map_reduce_size`, `::test_tiktoken_manifest` | done |
| T-11 | Fixture `summary_eval/informe_operaciones.md` + 10 hechos en `facts.json` | RF-14 | T-09 | `tests/fixtures/summary_eval/informe_operaciones.md`, `tests/fixtures/facts.json`, `tests/test_summary_fixture.py` | `tests/test_summary_fixture.py::test_facts_literal[informe_operaciones]` | done |
| T-12 | Fixture `summary_eval/acta_reunion.md` + 10 hechos (total 20) | RF-14 | T-11 | `tests/fixtures/summary_eval/acta_reunion.md`, `tests/fixtures/facts.json`, `tests/test_summary_fixture.py` | `tests/test_summary_fixture.py::test_facts_literal[acta_reunion]` | done |
| T-13 | Fixture `summary_eval/ficha_tecnica.md` + 10 hechos (total 30) | RF-14 | T-12 | `tests/fixtures/summary_eval/ficha_tecnica.md`, `tests/fixtures/facts.json`, `tests/test_summary_fixture.py` | `tests/test_summary_fixture.py::test_facts_literal[ficha_tecnica]`, `::test_30_facts` | done |
| T-14 | Stopwords en español (51) + detector de idioma con calibración | RF-14, RNF-11 | T-09 | `tests/fixtures/summary_eval/stopwords_es.txt`, `tests/test_summary_language.py` | `tests/test_summary_language.py::test_spanish_detector_calibration` | done |
| T-15 | `rag/discovery.py`: recorrido, extensiones, ocultos, symlinks, `S_ISREG`, límites, saneado, sondas de montaje/contenedor | RF-10 | T-04, T-09 | `rag/discovery.py`, `tests/test_discovery.py` | `tests/test_discovery.py::test_tree`, `::test_limits`, `::test_symlinks`, `::test_special_files`, `::test_mount_detection` | done |
| T-16 | `rag/extract.py`: PDF página a página, clasificación `text`/`ocr`, cifrado/corrupto, 40 páginas | RF-11 | T-04, T-09 | `rag/extract.py`, `tests/test_extract_pdf.py` | `tests/test_extract_pdf.py::test_page_map`, `::test_threshold`, `::test_encrypted`, `::test_corrupt_pdf`, `::test_mixed_pdf`, `::test_large_pdf_40_pages` | done |
| T-17 | `rag/extract.py`: DOCX (párrafos + tablas), TXT/MD con fallback cp1252→latin-1, vacío, zipbomb | RF-13 | T-16 | `rag/extract.py`, `tests/test_extract_text.py` | `tests/test_extract_text.py::test_docx`, `::test_latin1`, `::test_empty`, `::test_pages_empty`, `::test_corrupt_docx`, `::test_docx_zipbomb` | done |
| T-18 | `rag/extract.py`: OCR por página (PyMuPDF→PNG, imágenes, TIFF multipágina), `OCR_LANG` lazy con `ocr` | RF-12 | T-16, T-17 | `rag/extract.py`, `tests/test_ocr.py` | `tests/test_ocr.py::test_image_text`, `::test_tiff_multipage`, `::test_invalid_lang`, `::test_low_confidence` | done |
| T-19 | `rag/summarize.py`: prompt v1 congelado, `count_words`, constantes de ratio, frontmatter y escritura atómica | RF-14 | T-04, T-07, T-16 | `rag/summarize.py`, `tests/test_summary.py` | `tests/test_summary.py::test_prompt_snapshot`, `::test_params_frozen`, `::test_word_count`, `::test_atomic`, `::test_permissions` | done |
| T-20 | `rag/summarize.py`: map-reduce, fallback `summary=false`, idempotencia por `source_sha256`+versión+idioma | RF-14 | T-19, T-10 | `rag/summarize.py`, `tests/test_summary.py` | `tests/test_summary.py::test_map_reduce`, `::test_fallback`, `::test_idempotent` | done |
| T-21 | `rag/chunking.py`: resumen consolidado, tokenizer inyectable, esquema §7.5.1, IDs `c1-<sha256>`, omisión de `null`; tokenizer fake en conftest | RF-15 | T-04, T-19 | `rag/chunking.py`, `tests/conftest.py`, `tests/test_chunking.py` | `tests/test_chunking.py::test_consolidated`, `::test_metadata`, `::test_null_fields_omitted`, `::test_ids`, `::test_sizes`, `::test_tokenizer_injected` | done |
| T-22 | `rag/embedding.py`: lotes, timeout, reintentos y dimensión constante | RF-16, RNF-13 | T-04, T-07 | `rag/embedding.py`, `tests/test_embeddings.py` | `tests/test_embeddings.py::test_batches`, `::test_retries`, `::test_dim_mismatch`, `::test_model_missing` | done |
| T-23 | `rag/index.py`: `PersistentClient` sin telemetría, colección coseno, metadatos, compatibilidad de esquema y `--rebuild` | RF-17, RNF-02 | T-21, T-22 | `rag/index.py`, `tests/test_index.py` | `tests/test_index.py::test_persistence`, `::test_model_change_requires_rebuild`, `::test_rebuild`, `::test_no_telemetry` | done |
| T-24 | `rag/index.py`: borrado por `source`, upsert por lotes y `cleanup_failed` en fallo intermedio | RF-17 | T-23 | `rag/index.py`, `tests/test_index.py` | `tests/test_index.py::test_reindex_modified_source`, `::test_interrupted_upsert_cleanup`, `::test_cleanup_failure_reported` | done |
| T-25 | `rag/citations.py`: regex, NFC, basename único, nombres con `]`, `#pN` no verificado | RF-20 | T-04 | `rag/citations.py`, `tests/test_citations.py` | `tests/test_citations.py::test_variants`, `::test_ambiguous_basename`, `::test_bracket_names`, `::test_page_suffix_unverified` | done |
| T-26 | `rag/confidence.py`: último marcador, eliminación del texto, motivos y tope por similitud | RF-21 | T-04 | `rag/confidence.py`, `tests/test_confidence.py` | `tests/test_confidence.py::test_parse`, `::test_cap_by_similarity`, `::test_injection` | done |
| T-27 | `rag/retrieve.py`: embedding de la pregunta, `TOP_K`, `1-distancia`, umbral, orden estable | RF-18 | T-23 | `rag/retrieve.py`, `tests/test_retrieval.py` | `tests/test_retrieval.py::test_threshold`, `::test_top_k`, `::test_no_evidence_no_llm` | done |
| T-28 | `rag/answer.py`: prompt maestro (8 reglas), escape HTML, delimitación `<documento>`, `MAX_CONTEXT_CHARS` | RF-19 | T-27, T-25, T-26 | `rag/answer.py`, `tests/test_prompt.py`, `tests/test_injection.py` | `tests/test_prompt.py::test_snapshot`, `::test_sanitized_context`, `tests/test_injection.py::test_escape_delimiter` | done |
| T-29 | `rag/answer.py`: orquestación recuperación→prompt→citas→confianza, no-evidencia sin LLM, chat stateless | RF-18, RF-21 | T-28 | `rag/answer.py`, `tests/test_answer.py` | `tests/test_answer.py::test_result_contract`, `::test_no_evidence_skips_llm`, `::test_stateless_payload` | done |
| T-30 | Presupuestos y backoff inyectables (reloj fake) en `embedding`/`answer`: `QUERY_BUDGET_SECONDS`, `DOC_BUDGET_SECONDS` | RNF-13, RF-16 | T-22, T-29 | `rag/embedding.py`, `rag/answer.py`, `tests/test_timeouts.py` | `tests/test_timeouts.py::test_retry_backoff`, `::test_query_budget`, `::test_doc_budget` | done |
| T-31 | `scripts/bootstrap_models.py`: modelos ausentes con tag exacto, digests, `--check`, `--json`, códigos 0/2/3 | RF-05 | T-04, T-07 | `scripts/bootstrap_models.py`, `tests/test_bootstrap.py` | `tests/test_bootstrap.py::test_idempotent`, `::test_model_missing` | done |
| T-32 | `scripts/ingest.py`: pipeline, flags (`--force`, `--only`, `--dry-run`, `--no-summary`, `--json`, `--report`), lock y códigos §7.6 | RF-09 | T-15, T-18, T-20, T-24, T-07 | `scripts/ingest.py`, `tests/test_ingest_cli.py` | `tests/test_ingest_cli.py::test_end_to_end`, `::test_second_run_no_llm`, `::test_json_contract`, `::test_lock`, `::test_only` | done |
| T-33 | `scripts/ingest.py`: guardas de `--prune` y `--rebuild` (6), `--dry-run`, borrado de huérfanos | RF-23 | T-32 | `scripts/ingest.py`, `tests/test_prune.py` | `tests/test_prune.py::test_requires_yes`, `::test_zero_docs`, `::test_only_conflict`, `::test_not_mounted`, `::test_dry_run`, `::test_deletes_orphans` | done |
| T-34 | `scripts/smoke_test.py`: checks, `--json`, códigos 0/2/3/4, sin contenido ni rutas de host | RF-08 | T-31, T-32 | `scripts/smoke_test.py`, `tests/test_smoke.py` | `tests/test_smoke.py::test_checks`, `::test_exit_codes`, `::test_summaries_writable` | done |
| T-35 | `entrypoint.sh`: root→mkdir/chown acotado→wait→bootstrap→`gosu appuser`; rama no-root con verificación de escritura | RF-05, RNF-05 | T-08, T-31 | `entrypoint.sh`, `tests/test_entrypoint.py` | `tests/test_entrypoint.py::test_timeout`, `::test_exec`, `::test_privilege_drop`, `::test_nonroot_path`, `::test_chown_summaries`, `::test_chown_chroma` | done |
| T-36 | `Dockerfile` multi-stage (`base`/`source`/`test`/`runtime`), digest de base, `gosu`+Tesseract, caché tiktoken verificado, `.env.example` solo en `test`, `ENTRYPOINT`/`CMD` solo en `runtime` | RF-02, RNF-07 | T-02, T-34, T-35 | `Dockerfile`, `tests/test_dockerfile.py` | `tests/test_dockerfile.py::test_stages`, `::test_source_stage`, `::test_runtime_no_tests`, `::test_env_example_stage`, `::test_entrypoint_only_runtime`, `::test_base_digest`, `::test_gosu_tesseract`, `::test_privilege_drop`, `::test_dirs_writable`, `::test_tiktoken_cache`, `::test_test_stage_imports` | done |
| T-37 | `docker-compose.yml` compatible con `podman-compose`/`podman compose`/`docker compose`: volúmenes, loopback, healthchecks y `start_period` | RF-03 | T-36 | `docker-compose.yml`, `tests/test_compose.py` | `tests/test_compose.py::test_config_valid`, `::test_volumes`, `::test_loopback`, `::test_start_period` | done |
| T-38 | `.streamlit/config.toml` (headless, 8501, sin telemetría, temas) + tokens de tema y tests de contraste/foco/movimiento reducido | RF-07, RNF-06 | T-01 | `.streamlit/config.toml`, `tests/test_ui_theme.py` | `tests/test_ui_theme.py::test_config_values`, `::test_contrast_tokens`, `::test_focus_visible`, `::test_reduced_motion`, `::test_lang` | done |
| T-39 | CSS: `min-width: 44px` en controles interactivos (propietario `graphic-designer`, enrutado por coordinator) | RF-07, RNF-06 | T-38 | `css/style.css` | `tests/test_ui_theme.py::test_touch_targets` | done |
| T-40 | `app.py`: shell chat/panel, `load_css` con `st.html` y fallback, sidebar (estado, comando de ingesta, diagnóstico), sin `use_container_width`/`st.experimental_*` | RF-07 | T-38, T-39 | `app.py`, `tests/test_app_shell.py` | `tests/test_app_shell.py::test_shell`, `::test_css_fallback` | done |
| T-41 | `app.py`: chat con historial limitado, rechazo de pregunta larga, spinner antes del motor, chat stateless | RF-22 | T-40, T-29 | `app.py`, `tests/test_app_chat.py` | `tests/test_app_chat.py::test_history`, `::test_spinner_order`, `::test_stateless` | done |
| T-42 | `app.py`: panel derecho con confianza (texto+icono), tabla de fuentes por archivo, modelos activos, stats del índice y warnings | RF-22, RF-20, RF-21 | T-41 | `app.py`, `tests/test_app_chat.py` | `tests/test_app_chat.py::test_sources_table`, `::test_confidence_display` | done |
| T-43 | `app.py`: estados de error accionables (Ollama, modelo, índice vacío, `sources` vacío/no montado, `.summaries` no escribible, fallos por archivo) y `@st.cache_resource` sin trabajo por rerun | RF-22, RF-08 | T-42 | `app.py`, `tests/test_app_chat.py` | `tests/test_app_chat.py::test_errors`, `::test_cache` | done |
| T-44 | `README.md` (requisitos, providers, quickstart, SELinux, rootless/rootful, variables, diagnósticos, stage/host, digest, Tesseract, matriz, deuda zoom) + `THIRD_PARTY_NOTICES` | RF-06, RNF-07, RNF-11 | T-02, T-36, T-37 | `README.md`, `THIRD_PARTY_NOTICES`, `tests/test_docs.py` | `tests/test_docs.py::test_readme_sections`, `::test_notices_cover_deps`, `::test_commands`, `::test_test_commands`, `::test_local_dev`, `::test_zoom_deviation`, `::test_language` | done |
| T-45 | Escaneo de rutas de host y medición del contexto de build | RF-03, RF-04, RNF-01 | T-36, T-37, T-44 | `tests/test_no_host_paths.py`, `tests/test_build_context.py` | `tests/test_no_host_paths.py::test_runtime_artifacts_only`, `tests/test_build_context.py::test_context_size` | done |
| T-46 | `requirements.lock.txt` desde el stage `runtime` + tests `host` de lockfile, imports y deps del stage `test` | RF-01, RNF-07 | T-36 | `requirements.lock.txt`, `tests/test_packaging.py` | `tests/test_packaging.py::test_lockfile`, `::test_imports`, `::test_test_stage_deps` | done |
| T-47 | Fixtures `perf` (100 docs / 5 000 chunks) y medidas `slow` de primer render, recuperación, rerun y memoria | RNF-03, RNF-04 | T-23, T-43 | `tests/test_perf.py`, `tests/fixtures/build_fixtures.py`, `tests/fixtures/perf/**` | `tests/test_perf.py::test_first_render`, `::test_retrieval_latency`, `::test_rerun_cache`, `::test_memory_budget` | done |
| T-48 | Suite `live`: retención ≥27/30, ratio de stopwords por documento e inyección documental | RF-14, RF-19 | T-20, T-29, T-14 | `tests/test_summary_retention.py`, `tests/test_summary_language.py`, `tests/test_injection.py` | `tests/test_summary_retention.py::test_min_90`, `tests/test_summary_language.py::test_spanish_ratio_live`, `tests/test_injection.py::test_injection_live` | done |
| T-49 | Suite sin red: `socket.connect` parcheado y chunking/consulta offline (tokenizer fake) | RNF-05, RNF-09, RF-15 | T-21, T-23 | `tests/test_no_network.py` | `tests/test_no_network.py::test_chunking_offline`, `::test_socket_blocked` | done |

**Total: 49 tareas ejecutables** (T-01…T-49).

## 3. Cobertura de requisitos

- **RF-01**: T-01, T-02, T-03, T-46
- **RF-02**: T-10, T-36
- **RF-03**: T-37, T-45
- **RF-04**: T-04, T-05, T-06, T-45
- **RF-05**: T-08, T-31, T-35
- **RF-06**: T-44
- **RF-07**: T-38, T-39, T-40
- **RF-08**: T-34, T-43
- **RF-09**: T-07, T-32
- **RF-10**: T-15
- **RF-11**: T-16
- **RF-12**: T-18
- **RF-13**: T-17
- **RF-14**: T-11, T-12, T-13, T-14, T-19, T-20, T-48
- **RF-15**: T-21, T-49
- **RF-16**: T-22, T-30
- **RF-17**: T-23, T-24
- **RF-18**: T-27, T-29
- **RF-19**: T-28, T-48
- **RF-20**: T-25, T-42
- **RF-21**: T-26, T-29, T-42
- **RF-22**: T-40, T-41, T-42, T-43
- **RF-23**: T-33

RNF cubiertos: RNF-01 (T-45), RNF-02 (T-23), RNF-03/RNF-04 (T-47), RNF-05 (T-05,
T-06, T-35, T-49), RNF-06 (T-38, T-39, T-40), RNF-07 (T-36, T-44, T-46), RNF-08
(T-07), RNF-09 (T-03, T-21, T-49), RNF-10 (T-09, T-15, T-16, T-18), RNF-11 (T-14,
T-44, T-48), RNF-12 (todas; perfil del stage en el plan §5.5), RNF-13 (T-22, T-30).

## 4. Validación de dependencias

- Los 49 IDs existen y no hay referencias a IDs posteriores ni a IDs inexistentes.
- Raíces sin dependencia: T-01. Cierre: T-49.
- Grafos acíclicos por ola: W0 T-01…T-08; W1 T-09…T-14; W2 T-15…T-18;
  W3 T-19…T-24; W4 T-25…T-30; W5 T-31…T-34; W6 T-35…T-43; W7 T-44…T-49.
- Restricción de 3 archivos respetada en todas las filas; T-39 tiene 1 archivo y
  propietario distinto (`graphic-designer`).
- Toda tarea referencia al menos un `RF-xx` o `RNF-xx`.

## 5. Fase 2 / Fase 3 — no ejecutables en este ciclo

No forman parte de la tabla anterior ni del corte vertical del MVP (C-11). Se
listan solo como referencia; su creación exige cerrar el MVP y marcar
`phase2`/`phase3`.

| ID propuesto | Contenido | RF | Marcador |
|---|---|---|---|
| P2-01 | Reindexado desde UI con subproceso, lock y estado | RF-24 | `phase2` |
| P2-02 | `smoke_test.py --full` + `test_live_qa.py` | RF-25 | `phase2`, `live` |
| P2-03 | `scripts/dev/benchmark.py` y baseline JSON | RF-26 | `phase2`, `bench`, `slow`, `host` |
| P2-04 | Paridad claro/oscuro, axe, zoom 200 % | RF-27 | `phase2` |
| P2-05 | Métricas de latencia en el panel | RF-28 | `phase2` |
| P2-06 | Citas por página y esquema de página | RF-29 | `phase2` |
| P3-01 | Streaming token a token y cancelación | RF-30 | `phase3` |
