# MEMORY — Memoria operativa

> Máximo ~50 líneas. Sin secretos. Si algo se vuelve regla permanente, moverlo a AGENTS.md.

## Estado actual

- Fase: implementación del MVP de `001-rag-app`.
- Spec: `specs/001-rag-app/spec.md` — SPEC_QA ronda 8 PASS.
- Plan/tareas: `plan.md` (520 líneas) y `tasks.md` (49 tareas, T-01…T-49).
- MVP **cerrado en código**: 49/49 tareas, revisión final RF por RF PASS.
- Runner canónico `rag-app:test`; suite 252 passed; cobertura 89.78 % (gate RNF-12 90 %).
- Ollama nativo (127.0.0.1:11434) con `llama3.1:8b` + `nomic-embed-text:v1.5`.
- E-07 CERRADO: RSS reposo ~61 MB (≤800 MiB), privilege drop a appuser (uid 1000).
- E-04, E-07, E-01, E-05, E-11 CERRADAS (retención, RSS/privilege, compose+smoke, persistencia, Fedora 45).
- E-08 (teclado manual) pendiente de verificación humana; tests UI ya cubren foco/44px/contraste.
- Hallazgo: CPU-only `llama3.1:8b` a 2.4 tok/s → `CHAT_TIMEOUT=120` insuficiente.
- Bugs E2E corregidos: BUG-1 (entrypoint -m), BUG-2 (PULL_TIMEOUT), BUG-3 (ensure_schema readonly).
- Stack corriendo: ollama contenedor (11434) + rag-app (8501), modelos en volumen. Ollama nativo detenido.
- Repo sin commits; deuda MINOR/NIT en review.md.
- Deuda MINOR/NIT documentada en review.md. Repo sin commits.

## Decisiones

- 2026-11-07: chat `llama3.1:8b`; embeddings `nomic-embed-text`; visión `llava:7b` opcional.
- 2026-11-07: OCR en v1 (Tesseract `spa+eng`, PyMuPDF); resúmenes en `sources/.summaries/`.
- 2026-11-07: se indexa solo el resumen consolidado; citas por archivo (`page=null`).
- 2026-11-07: entrypoint root → chown → `gosu appuser`; stage `test` en Dockerfile.
- 2026-11-07: AA básica en MVP; axe/zoom en fase 2.
- 2026-11-07: `pytest`, `pytest-cov`, `pytest-timeout`, `pytest-socket` instalados en usuario.

## Preguntas abiertas

- Ninguna bloqueante para el MVP.
- Corpus real para p95 de fase 2: pendiente de validar con el usuario.

## Problemas conocidos

- Host con Python 3.15; el runner canónico es el stage `test` (Python 3.12).
- Runner actual ad-hoc (`rag-mvp-test`); el canónico `rag-app:test` se crea en T-36.
- `podman-compose` 1.6.0 instalado vía pipx; Tesseract solo dentro de la imagen.
- Cobertura 84.73 %; `rag/config.py` en 84 % frente al gate de 90 % por archivo (RNF-12).
- Deuda C-35: adaptador `OllamaEmbedder` (embed real) obligatorio antes de cerrar W5.
- Repo sin commits: los diffs se auditan por inventario de archivos.

## Último handoff

- Emisor: reviewer (W2 ciclo 2) → coordinator.
- Estado: PASS (115 tests).
- Bloqueo previo: saldo del proveedor agotado en W3 (repuesto 2026-11-24).
