# MEMORY — Memoria operativa

> Máximo ~50 líneas. Sin secretos. Si algo se vuelve regla permanente, moverlo a AGENTS.md.

## Estado actual

- MVP `001-rag-app` **cerrado en código**: 49/49 tareas, revisión final RF por RF PASS.
- Suite canónica `rag-app:test`: 254 passed, 23 deselected; cobertura 89.78 % (gate RNF-12 90 %).
- Evidencias de entorno real cerradas: E-01 (compose+smoke), E-04 (retención ≥90 % live),
  E-05 (persistencia), E-07 (RSS ~61 MB + privilege drop), E-11 (Fedora 45). E-08 (teclado) pendiente manual.
- Bugs E2E corregidos: BUG-1 (entrypoint `-m`), BUG-2 (`PULL_TIMEOUT`), BUG-3 (`ensure_schema readonly`).
- **BUG-4 CERRADO** (spec `002-paginas-ilegibles`): fallo de página tolerante según RF-12/RNF-10; implementado T-50..T-53 y T-55 (cobertura test_config.py).
- Git: commits `aa0d53c`, `e6f7b89`, `5407737` pusheados a `origin/main`
  (`github.com/franmaurizpereira/RaG_LOCAL_FILES`), rama `main`, clave SSH `~/.ssh/id_ed25519`.

## Entorno

- Stack corriendo: ollama contenedor (127.0.0.1:11434) + rag-app (8501); modelos `llama3.1:8b`
  y `nomic-embed-text:v1.5` en volumen `ollama_models`. **Ollama nativo (`ollama.service`) detenido**.
- Runner canónico: `rag-app:test` (Python 3.12 + Tesseract spa/eng + deps). Host Python 3.15.
- `podman-compose 1.6.0` vía pipx.

## Decisiones

- Chat `llama3.1:8b`; embeddings `nomic-embed-text`; OCR v1 (Tesseract `spa+eng` + PyMuPDF).
- Se indexa solo el resumen consolidado; citas por archivo (`page=null`); resúmenes en `sources/.summaries/`.
- Entrypoint root → chown → `gosu appuser`; Dockerfile multi-stage con stage `test`.
- AA básica en MVP (foco/44px/contraste); axe/zoom en fase 2.

## Hallazgos / deuda

- CPU-only `llama3.1:8b` a ~2.4 tok/s → `CHAT_TIMEOUT=120` insuficiente para resumir (>15 min). Documentado en README (subir a 600–3600 vía `.env`).
- **T-55 CERRADO**: deuda C-20 cubierta con tests en `tests/test_config.py`; cobertura canónica RNF-12/18 **91 %** (≥90 % gate), 4 módulos cubiertos (config 88 %, citations 100 %, confidence 100 %, chunking 96 %).
- `rag/config.py` 88 % individual (gate agregado RNF-12/18 pasa al 91 % sobre 4 módulos), bloat de imagen por transitivas, `last_query_id`/`config_snapshot` de §7.8 sin materializar (el cache key `Config` frozen ya invalida).

- Verificación manual E-08 (teclado) en `http://localhost:8501` (única evidencia pendiente, requiere navegador; tests `test_ui_theme.py` ya cubren foco visible, 44×44, contraste).
## Próxima acción sugerida

- Cerrar BUG-4 (`specs/002-paginas-ilegibles/`): fallo de página tolerante en `rag/extract.py`.
- Reingestar `sources/MF1UF2 Manual Completo.pdf` con `--no-summary` y probar en 8501.
- Verificación manual E-08 (teclado) en `http://localhost:8501` (requiere navegador).
