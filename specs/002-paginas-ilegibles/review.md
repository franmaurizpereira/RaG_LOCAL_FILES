# REVIEW — Corrección de página ilegible (BUG-4)

- **Spec**: `specs/002-paginas-ilegibles/spec.md`
- **Plan**: `specs/002-paginas-ilegibles/plan.md`
- **Tareas**: `specs/002-paginas-ilegibles/tasks.md`

## SPEC_QA

| Ronda | Veredicto | Hallazgos | Resolución |
|---|---|---|---|
| 1 | FAIL | 2 MAJOR (RF-35 sin test de resumen; RNF-18 con comando de cobertura incompleto) + 6 MINOR + 1 NIT | Devuelto a planner; decisiones del coordinator: gate RNF-12 completo, `error` enumera páginas, tests imagen/TIFF en módulo `unit` |
| 2 | PASS | 2 MINOR no bloqueantes (caso documento único ilegible en T-53; aserciones `fake.pages`/`caplog` en T-52 y propagación en ramas no-ok) | Se incorporan durante T-52/T-53 |

## IMPL_REVIEW

| Tarea | Veredicto | Evidencia | Hallazgos |
|---|---|---|---|
| T-50 | PASS | `tests/test_packaging.py` 19 passed; `rag/__init__.py` +2 líneas (campos aditivos al final); `DocumentReport` sigue frozen; suite 250 passed | 2 NIT (orden de campos no afirmado; cambios de flujo en árbol de trabajo) |
| T-51 | PASS | `tests/test_extract_pdf.py` 13 passed; suite canónica 260 passed; captura solo `pagina_ilegible` por página, log sin texto, `pages_failed`, fallo total con páginas enumeradas, resumen solo páginas válidas | 1 MINOR (aserción de mensaje total por subcadenas en vez de cadena exacta) |
| T-52 | PASS | `tests/test_extract_illegible.py` 3 passed (módulo `unit`); suite canónica 257 passed (perfil por defecto); contención por frame, log, `pages_failed`, fallo total con páginas enumeradas | 1 NIT (helpers duplicados de `test_extract_pdf.py`) |
| T-53 | PASS | `tests/test_ingest_cli.py` 16 passed; suite canónica 267 passed; `failed_pages` por constructor en las 5 ramas de informe; fallo de extracción `[]`; código 5 con `failures > 0` (lote y documento único) | Ninguno |

### T-54 — verificación integral (en curso)

- Perfil por defecto: `261 passed, 29 deselected`.
- Red bloqueada (`--network none`): `261 passed, 29 deselected`.
- Perfil `ocr`: `6 passed, 284 deselected`.
- Comando canónico de cobertura RNF-12:
  - 1.er tramo (agregado ≥80 %): `267 passed, 23 deselected`; cobertura agregada **89.93 %** → OK.
  - 2.º tramo (4 módulos ≥90 %): **FALLA** → `TOTAL 492 stmts, 53 miss = 89 %` (`rag/config.py` 85 %, 50 líneas sin cubrir; `chunking.py` 96 %; `citations.py` 100 %; `confidence.py` 100 %).
- **No es regresión de la spec 002**: el mismo comando sobre el commit base `5407737` (worktree) da idéntico 89 %. Es la deuda C-20 de la spec 001 (el review 001 declaraba 90 %; la ejecución real da 89 %).
- Acción: tarea T-55 (planner) para cubrir `rag/config.py` con tests en `tests/test_config.py` sin tocar `rag/config.py`.
