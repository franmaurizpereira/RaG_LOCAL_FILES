# PLAN — Corrección de página ilegible en extracción (BUG-4)

- **Spec**: `specs/002-paginas-ilegibles/spec.md` (RF-31…RF-35, RNF-16…RNF-19).
- **Autor**: planner.
- **Alcance**: corrección acotada de `rag/extract.py`, campos aditivos en
  `rag/__init__.py` y propagación en `scripts/ingest.py`, con sus tests.
- **No se toca**: `specs/001-rag-app/**`, CSS, `rag/config.py`,
  `requirements*.txt`, `Dockerfile`, `docker-compose.yml`, `app.py`,
  `MEMORY.md`.

## 1. Estrategia

1. **TDD por tarea.** Cada tarea escribe/actualiza primero su test (rojo) y
   después el código mínimo; evidencia en el handoff del implementer
   (Constitución art. 8).
2. **Cambio mínimo en el bucle de página.** `_run_ocr` mantiene su firma y
   sigue lanzando `ExtractError("pagina_ilegible")` si el OCR queda por debajo
   del umbral. El cambio está en los llamadores por página (`_extract_pdf` y
   `_extract_image`): capturar **solo** `ExtractError` con
   `cause == "pagina_ilegible"`, registrar el fallo de página, anotar
   `pages_failed` y continuar con la siguiente página/frame. Cualquier otra
   causa se propaga sin cambios.
3. **Fallo de documento solo si no queda ninguna página válida.** Al terminar
   el recorrido, si `pages_map` está vacío se lanza
   `ExtractError("pagina_ilegible", f"{source}: todas las páginas ilegibles (páginas {', '.join(str(p) for p in pages_failed)})")`.
4. **Páginas válidas como única fuente.** `pages_text`, `pages_ocr`,
   `pages_map`, `_decision_method`, `_join_pages` y `text` ya trabajan sobre
   páginas válidas; basta con no insertar la página fallida y calcular
   `method` con las listas resultantes. `pages` sigue siendo el total.
5. **Trazabilidad aditiva.** `ExtractResult.pages_failed`,
   `DocumentReport.failed_pages` (por defecto `[]`) y una línea
   `etapa=extraccion ... status=failed error=pagina_ilegible page=<n>` por
   página fallida usando `log_stage` (campos de `SAFE_LOG_FIELDS`, sin texto).
   `DocumentReport` es `frozen`: se pasa `failed_pages=list(extracted.pages_failed)`
   por constructor en las ramas de informe con extracción correcta.
6. **Sin dependencias nuevas ni cambios de configuración/códigos.**
7. **Diff mínimo**: solo los archivos listados en §3; no reformatear código
   ajeno ni tocar tests no relacionados.

## 2. Arquitectura y componentes

| Componente | Cambio | RF / RNF |
|---|---|---|
| `rag/__init__.py` | `ExtractResult.pages_failed: list[int] = field(default_factory=list)`; `DocumentReport.failed_pages: list[int] = field(default_factory=list)`. Contratos sin I/O. | RF-34, RNF-16 |
| `rag/extract.py::_extract_pdf` | Capturar `ExtractError("pagina_ilegible")` de `_run_ocr`, registrar log de página fallida y `pages_failed`; si `pages_map` queda vacío lanzar `ExtractError("pagina_ilegible", f"{source}: todas las páginas ilegibles (páginas …)")`; devolver `pages_failed` en `ExtractResult`. | RF-31, RF-32, RF-34, RF-35, RNF-17, RNF-19 |
| `rag/extract.py::_extract_image` | Igual por frame de imagen/TIFF; `pages` = total de frames; si todos fallan lanzar `pagina_ilegible` con la lista de páginas; devolver `pages_failed`. | RF-32, RF-33, RF-34, RF-35, RNF-19 |
| `rag/extract.py::_run_ocr`, `_join_pages`, `_decision_method` | Sin cambios de firma ni de lógica (ya operan con páginas válidas). | RF-35 |
| `scripts/ingest.py` | Construir `DocumentReport(..., failed_pages=list(extracted.pages_failed))` (frozen → constructor) en las ramas que emiten informe tras extracción correcta (`ok`, `skipped`, `--dry-run`, fallo de embeddings/upsert). En fallo de extracción queda el default `[]`. | RF-34, RNF-16 |
| `tests/**` | Actualizar `test_unreadable_page` y `test_packaging`; nuevos tests de PDF (parcial/total, log, resumen), módulo unitario nuevo `tests/test_extract_illegible.py` para imagen/TIFF, e informe/lote en `tests/test_ingest_cli.py`. | RNF-18 |

Detalle de log de página fallida (dentro del `except` de `pagina_ilegible`):

```python
log_stage(
    _LOGGER,
    "extraccion",
    source,
    status="failed",
    error="pagina_ilegible",
    page=number,
    method="ocr",
)
```

Mensaje de fallo total (document-level): incluye `source` y enumera las páginas
fallidas, p. ej.
`f"{source}: todas las páginas ilegibles (páginas {', '.join(str(p) for p in pages_failed)})"`
→ `"<source>: todas las páginas ilegibles (páginas 1, 2)"` o `"(páginas 1)"`.

## 3. Archivos a crear o modificar

| Ruta | Acción | Propietario | Nota |
|---|---|---|---|
| `rag/__init__.py` | modificar | implementer | campos aditivos `pages_failed` y `failed_pages` |
| `rag/extract.py` | modificar | implementer | contención de `pagina_ilegible` en PDF e imágenes/TIFF y mensaje de fallo total |
| `scripts/ingest.py` | modificar | implementer | pasar `failed_pages=list(extracted.pages_failed)` al `DocumentReport` |
| `tests/test_packaging.py` | modificar | implementer | campo `failed_pages` en `DocumentReport`; tests de default de `ExtractResult.pages_failed` y `DocumentReport.failed_pages` |
| `tests/test_extract_pdf.py` | modificar | implementer | actualizar `test_unreadable_page`; nuevos tests de log, fallo parcial/total y resumen con solo páginas válidas |
| `tests/test_extract_illegible.py` | crear | implementer | módulo `unit` (sin `pytestmark = ocr`) con OCR fake para imagen/TIFF ilegibles |
| `tests/test_ingest_cli.py` | modificar | implementer | informe con `failed_pages` (parcial y `[]` en failed total) y lote continúa con código 5 |
| `tests/test_config.py` | modificar | implementer | T-55: solo tests para cerrar la deuda C-20 (`config.main()` en proceso y ramas de parseo); `rag/config.py` **no** se toca |

No se crean archivos nuevos de producción ni fixturas: se reutilizan
`mixto.pdf`, `escaneado.pdf`, `imagen.png` y `multi.tiff` de `corpus_min`. Sí se
crea un módulo de test unitario nuevo (`tests/test_extract_illegible.py`).

## 4. Orden de implementación

| Orden | Tarea | Depende de | Gate |
|---|---|---|---|
| 1 | T-50 Contratos aditivos | — | `tests/test_packaging.py` en verde con los nuevos campos y defaults |
| 2 | T-51 Contención de página ilegible en PDF | T-50 | `tests/test_extract_pdf.py` en verde (incluye `test_unreadable_page` actualizado y test de resumen) |
| 3 | T-52 Imágenes y TIFF multipágina (`unit`) | T-51 | `tests/test_extract_illegible.py` en verde con OCR fake |
| 4 | T-53 Informe `failed_pages` y lote | T-51, T-52 | `tests/test_ingest_cli.py` en verde |
| 5 | T-55 Cerrar deuda C-20 de cobertura (solo tests) | T-53 | `tests/test_config.py` en verde y 4 módulos del gate ≥90 % con margen |
| 6 | T-54 Verificación integral (suite canónica, red bloqueada, cobertura) | T-50…T-53, T-55 | Suites y gate de cobertura sin regresión (RNF-18); se re-ejecuta tras T-55 |

## 5. Estrategia de test

Tests nuevos/actualizados (todos sin Tesseract ni red; usan OCR fake; los
módulos `unit`/`integration` corren en el perfil por defecto):

| Archivo / test | Marcador | Cubre |
|---|---|---|
| `tests/test_packaging.py::test_ingest_report_fields` (actualizado) | `unit` | `DocumentReport` incluye `failed_pages` |
| `tests/test_packaging.py::test_extract_result_pages_failed_default` | `unit` | `ExtractResult().pages_failed == []` |
| `tests/test_packaging.py::test_document_report_failed_pages_default` | `unit` | `DocumentReport(...).failed_pages == []` |
| `tests/test_extract_pdf.py::test_unreadable_page` (actualizado) | `unit` | `mixto.pdf` con OCR corto en pág. 2: documento ok, `pages == 2`, `pages_failed == [2]`, `method == "text"`, `pages_text == [1]`, `pages_ocr == []`, `list(pages_map) == [1]`, texto del OCR fallido ausente de `result.text`, fake solo en `[2]` |
| `tests/test_extract_pdf.py::test_illegible_page_log` | `unit` | `caplog`: `etapa=extraccion`, `source`, `page=2`, `method=ocr`, `status=failed`, `error=pagina_ilegible`; el texto distintivo del OCR fallido no aparece en `caplog` (RNF-17) |
| `tests/test_extract_pdf.py::test_partial_illegible_ocr_pdf` | `unit` | `escaneado.pdf`: pág. 1 OCR válido, pág. 2 corto → ok, `method == "ocr"`, `pages == 2`, `pages_ocr == [1]`, `pages_failed == [2]`, `result.text` solo pág. 1 |
| `tests/test_extract_pdf.py::test_all_pages_illegible_pdf` | `unit` | `escaneado.pdf` con OCR corto en ambas → `ExtractError` causa `pagina_ilegible` y mensaje `"<source>: todas las páginas ilegibles (páginas 1, 2)"` |
| `tests/test_extract_pdf.py::test_illegible_page_summary_valid_only` | `unit` | `extract` de `mixto.pdf` parcial + `summarize(extracted, cfg, fake_llm)`: prompt con texto de pág. 1 y sin el texto distintivo del OCR fallido; `SummaryFrontmatter` con su juego exacto de §7.4.1 (sin `failed_pages`/`pages_failed`), `pages_text == [1]`, `pages_ocr == []`, `pages == 2` |
| `tests/test_extract_illegible.py::test_tiff_partial_illegible` | `unit` | `multi.tiff`: frame 1 corto, frame 2 válido → ok, `method == "ocr"`, `pages == 2`, `pages_ocr == [2]`, `pages_failed == [1]`, `list(pages_map) == [2]`, `result.text` solo del frame 2 |
| `tests/test_extract_illegible.py::test_tiff_all_illegible` | `unit` | `multi.tiff` con OCR corto en ambos frames → `ExtractError` causa `pagina_ilegible` con `"(páginas 1, 2)"` |
| `tests/test_extract_illegible.py::test_image_illegible` | `unit` | `imagen.png` con OCR corto → `ExtractError` causa `pagina_ilegible` con `"(páginas 1)"` |
| `tests/test_ingest_cli.py::test_failed_pages_report` | `integration` | PDF con fallo parcial vía `ingest.main(..., ocr=fake)`: código 0, documento `ok` con `failed_pages == [2]` en JSON, chunks indexados |
| `tests/test_ingest_cli.py::test_all_pages_illegible_continues_lote` | `integration` | PDF totalmente ilegible + documento válido: código 5, PDF `failed` con `error` conteniendo `"todas las páginas ilegibles"` y `failed_pages == []`, válido `ok` e indexado |
| `tests/test_config.py::test_main_in_process_invalid` (T-55) | `unit` | `config.main([])` en proceso con `monkeypatch.setenv`: retorno 2, stderr con las variables inválidas y `"Configuración inválida"`, stdout vacío; cubre `main()` líneas 730-740 |
| `tests/test_config.py::test_main_in_process_valid` (T-55) | `unit` | `config.main([])` en proceso con entorno válido (`SOURCES_DIR`/`CHROMA_DIR` en `tmp_path`, `SOURCES_MOUNT_REQUIRED=false`): retorno 0 y stdout con `"Configuración válida"`; cubre líneas 741-745 |
| `tests/test_config.py::test_parser_edges` (T-55) | `unit` | Ramas de validación no cubiertas: `_parse_int` vacío/no numérico, `_parse_float` vacío/no numérico/no finito (`nan`/`inf`), `_parse_bool` `true`, URL con query/fragmento, bind inválido, directorio vacío/no directorio/`mkdir` con `OSError`, `TIKTOKEN_CACHE_DIR` inexistente/sin encoding, `OLLAMA_CONNECT_TIMEOUT=0`, `TAGS_TIMEOUT=0`, `RETRY_BACKOFF_BASE=0`, `ConfigError("x")` con cadena; cada caso lanza `ConfigError` nombrando la variable |

Regresión obligatoria (debe seguir en verde sin cambios): `test_encrypted`,
`test_corrupt_pdf`, `test_invalid_lang`, `test_pdf_missing_dependency`,
`test_max_image_pixels`, `test_page_map`, `test_threshold`, `test_mixed_pdf`,
`test_large_pdf_40_pages` (`slow`), `test_summary.py`, `test_chunking.py`,
`test_logging.py`, `test_config.py`, `test_json_contract`.

Perfiles: el perfil por defecto (`pytest -q`) incluye el nuevo módulo `unit`
`tests/test_extract_illegible.py` y debe quedar ≥254 passed; el perfil del stage
`test` añade los tests `ocr` existentes de `tests/test_ocr.py`. Ningún test
nuevo introduce Tesseract, red ni warnings.

## 6. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación | Verificación |
|---|---|---|---|
| Devolver documento con 0 páginas válidas y texto vacío | Alto | Guarda `if not pages_map: raise ExtractError("pagina_ilegible", ...)` en PDF e imágenes | `test_all_pages_illegible_pdf`, `test_tiff_all_illegible`, `test_image_illegible` |
| Capturar demasiado y enmascarar `cifrado`/`corrupto`/`idioma`/`pixeles` | Alto | Capturar solo `ExtractError` con `cause == "pagina_ilegible"`; el resto se propaga | Tests de regresión existentes de causas |
| Regresión en `method` (`mixed` cuando solo quedan páginas de texto) | Medio | `_decision_method` recibe solo listas válidas; caso cubierto en `test_unreadable_page` | aserción `method == "text"` |
| Resumen alimentado con página fallida o contrato de frontmatter roto | Medio | `summarize` consume `extracted.text` de páginas válidas; no se añaden campos al frontmatter | `test_illegible_page_summary_valid_only`, `test_summary.py::test_prompt_snapshot` |
| Ruptura de contrato JSON o de dataclasses | Medio | Campos aditivos con default `[]` al final; `DocumentReport` frozen se construye con la lista; `SCHEMA_VERSION=1`; actualizar `test_packaging` | `test_packaging::test_ingest_report_fields`, `test_ingest_cli::test_json_contract` |
| Fuga de contenido en logs | Medio | Usar `log_stage` con campos seguros; nunca pasar texto OCR | `test_illegible_page_log`, `test_logging::test_no_document_content` |
| Deuda C-20 de 001: 4 módulos del gate al 89 % (< 90 %) por `rag/config.py` 85 % (deuda histórica, no regresión de 002) | Alto | T-55 añade solo tests en `tests/test_config.py`: `config.main()` en proceso (cubre 730-745) y ramas de parseo/validación; `rag/config.py` sin cambios (RNF-16); objetivo ≥90 % con margen (~95 % esperado) | Comando canónico completo de plan §8.2 en T-54 tras T-55 |
| PDF real de 192 páginas no disponible en CI | Bajo | Tests con fixtures equivalentes (`mixto.pdf`, `escaneado.pdf`) + verificación manual si el archivo está en el host | §8.3 |

## 7. Impacto en portabilidad, seguridad, accesibilidad, persistencia y reproducibilidad

- **Portabilidad**: nulo; sin dependencias ni configuración nuevas, mismo
  contenedor y mismas versiones.
- **Seguridad y privacidad**: sin cambios de superficie; logs por `log_stage`
  filtrados por `SAFE_LOG_FIELDS`, sin texto de documentos ni secretos.
- **Accesibilidad**: nulo; no se toca UI, CSS ni tema.
- **Persistencia**: sin nuevas escrituras; resumen (`sources/.summaries`) e
  informe (`data/ingest_report.json`) mantienen escritura atómica; el índice y
  `SCHEMA_VERSION` no cambian; `failed_pages` en informe es campo aditivo.
- **Reproducibilidad y rendimiento**: sin dependencias nuevas; cada página
  fallida cuesta un único intento de OCR (sin reintentos añadidos); el resto
  del pipeline no cambia.

## 8. Plan de verificación manual

1. **Suite y red bloqueada** (si el entorno lo permite):

   ```bash
   pytest -q
   unshare -n pytest -q
   pytest -q -m ocr -o addopts="" -o timeout=300
   ```

   Esperado: perfil por defecto ≥254 passed (incluye
   `tests/test_extract_illegible.py`), 0 failed; suites en verde; sin warnings
   nuevos.

2. **Cobertura — comando canónico completo de RNF-12 (gate 80 % agregado +
   90 % en `config.py`, `citations.py`, `confidence.py`, `chunking.py`; `omit =
   ["scripts/dev/*"]`)**:

   ```bash
   podman run --rm -e SOURCES_MOUNT_REQUIRED=false --entrypoint sh rag-app:test -lc \
     'pytest -q -o addopts="" -o timeout=300 -m "not host and not live and not slow and not bench and not phase2 and not phase3" \
       --cov=rag --cov=scripts --cov-fail-under=80 --cov-config=pyproject.toml \
     && coverage report --include="rag/config.py,rag/citations.py,rag/confidence.py,rag/chunking.py" --fail-under=90'
   ```

   Esperado: verde en ambos tramos tras T-55 (`--fail-under=80` agregado y
   `--fail-under=90` en los 4 módulos). Línea base medida en el commit base
   `5407737` (idéntica en worktree): primer tramo 267 passed, cobertura
   agregada 89,93 %; segundo tramo fallaba con 89 % (492 stmts, 53 miss):
   `rag/config.py` 85 % (344 stmts, 50 miss), `rag/chunking.py` 96 % (3 miss),
   `rag/citations.py` y `rag/confidence.py` 100 %. Es la deuda C-20 de 001; T-55
   la cierra solo con tests de `tests/test_config.py` sin tocar `rag/config.py`.
   La cifra medida tras T-55 se registra en el handoff/`review.md` (el gate no
   cambia y la cifra no se fija como umbral duro).

3. **PDF real de 192 páginas** (solo si `sources/MF1UF2 Manual Completo.pdf`
   está disponible en el host; no modifica el repositorio):

   ```bash
   podman-compose exec rag-app python scripts/ingest.py \
     --only "MF1UF2 Manual Completo.pdf" --force --json --report data/ingest_report.json
   ```

   Esperado: código 0; en el informe el documento queda `status="ok"`,
   `pages=192`, `failed_pages=[1]` (o lista con la portada y páginas realmente
   ilegibles), `chunks > 0`, `error=null`; en logs la línea
   `etapa=extraccion source=MF1UF2 Manual Completo.pdf ... status=failed
   error=pagina_ilegible ... page=1`; el resumen consolidado existe en
   `sources/.summaries/` y no está vacío; `pages_text`/`pages_ocr` del
   frontmatter suman 191.

4. **Escenario de fallo total**: con un PDF/imagen ilegible junto a un
   documento válido, `ingest.py --json` sale 5, el ilegible figura `failed` con
   `error` conteniendo `"todas las páginas ilegibles"` y `failed_pages: []`, y
   el válido queda indexado.
