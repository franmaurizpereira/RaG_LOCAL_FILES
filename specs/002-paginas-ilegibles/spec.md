# SPEC — Página ilegible no aborta el documento salvo que todas fallen (corrección de RF-11/RF-12/RNF-10)

- **Origen**: BUG-4 de `specs/001-rag-app/review.md` (ABIERTO, 2026-12-24).
- **Spec previa**: `specs/001-rag-app/spec.md` (cerrada, PASS). Esta spec **no**
  modifica la 001: concreta su RF-11, RF-12, RNF-10 y §5.1.2, que ya exigían
  «fallo de página» y no «fallo de documento».
- **Identificadores**: continúan la numeración de 001 (que usó RF-01…RF-30,
  RNF-01…RNF-15 y T-01…T-49): **RF-31…RF-35**, **RNF-16…RNF-19**, tareas
  **T-50…T-54**.

## 1. Contexto y problema

Al ingerir `sources/MF1UF2 Manual Completo.pdf` (192 páginas con texto embebido):

- La página 1 es una portada con 26 caracteres (`"5G TECNOLOGÍA Y SERVICIOS"`),
  por debajo de `PDF_TEXT_THRESHOLD=50`; `_extract_pdf` intenta OCR.
- El OCR de la página 1 produce < 50 caracteres útiles y `_run_ocr` lanza
  `ExtractError("pagina_ilegible")`.
- `_extract_pdf` no contiene el fallo por página: la excepción sube a
  `scripts/ingest.py`, que marca el **documento** como `failed` (0 chunks) y
  sale con código 5, perdiendo las 191 páginas legibles.
- El test `tests/test_extract_pdf.py::test_unreadable_page`, llamado «fallo de
  página», exige hoy `pytest.raises(ExtractError)`: fija el comportamiento
  desviado (fallo de documento) en lugar del requerido (fallo de página).

Implementación afectada: `rag/extract.py` (`_run_ocr`, `_extract_pdf`,
`_extract_image`, `_join_pages`, `_decision_method`), `rag/__init__.py`
(`ExtractResult`, `DocumentReport`) y `scripts/ingest.py` (informe por documento).

## 2. Objetivo y no-objetivos

**Objetivo.** Alinear la extracción con RF-11/RF-12/RNF-10 y §5.1.2/§8 de 001:
una página cuyo texto útil y cuyo OCR quedan por debajo de
`PDF_TEXT_THRESHOLD` se registra como **fallo de página**; el documento sigue
con las páginas válidas. Solo si **ninguna** página es válida el documento falla
(con causa `pagina_ilegible`) y el lote continúa. Aplica igual a PDF, imágenes y
frames de TIFF multipágina. El fallo de página queda trazable (log, resultado de
extracción e informe de ingesta).

**No-objetivos.**

- Reintentar OCR, cambiar de motor OCR ni alterar `OCR_DPI`/`OCR_TIMEOUT`.
- Convertir en fallo de página otras causas (`cifrado`, `corrupto`, `idioma`,
  `dependencia_ausente`, `ocr`, `pixeles`, `paginas`): siguen siendo fallo de
  documento como hasta ahora.
- Cambiar defaults de configuración (`PDF_TEXT_THRESHOLD=50`, etc.) o añadir
  variables.
- Cambiar códigos de salida de §7.6, flags de `scripts/ingest.py`, chunking,
  embeddings, índice, UI, prompt de resumen o `SummaryFrontmatter`/§7.4.1.
- Persistir el mapa página→texto o la lista de páginas fallidas en el índice o
  en el resumen (D-06 de 001); las citas por página siguen en fase 2 (RF-29).
- Tocar `specs/001-rag-app/**`, CSS, `requirements*.txt` o `MEMORY.md`.

## 3. Usuarios y escenarios

- **Operador de ingesta (corpus real)**: PDF de 192 páginas con una portada
  ilegible; espera índice con las 191 páginas legibles y resumen consolidado,
  no un documento `failed` con 0 chunks.
- **Operador de lote**: un PDF/imagen/TIFF totalmente ilegible convive con el
  resto de documentos; el lote termina con código 5 y el resto indexado.
- **Reviewer/operador de diagnóstico**: localiza el fallo de página en logs
  (`etapa=extraccion`, `page`, `status=failed`, `error=pagina_ilegible`) y en el
  informe (`failed_pages` por documento), sin contenido del documento en logs.

## 4. Requisitos funcionales

| ID | Requisito | Prioridad | Criterio de aceptación |
|---|---|---|---|
| RF-31 | En un PDF, una página cuyo texto útil es < `PDF_TEXT_THRESHOLD` y cuyo OCR produce < `PDF_TEXT_THRESHOLD` caracteres útiles se marca como **página fallida** y **no aborta el documento**; el documento continúa con las páginas válidas. | Must | `mixto.pdf` (pág. 1 texto, pág. 2 imagen) con OCR fake que devuelve texto corto (< umbral) en pág. 2: `extract` no lanza, `pages == 2`, `pages_text == [1]`, `pages_ocr == []`, `list(pages_map) == [1]`, `pages_failed == [2]`; el OCR fake solo se invocó en `[2]`; `result.text` incluye la pág. 1 y no el texto del OCR fallido. `escaneado.pdf` con pág. 1 OCR válido y pág. 2 OCR corto: `method == "ocr"`, `pages == 2`, `pages_ocr == [1]`, `pages_failed == [2]`, `result.text` solo con la pág. 1. |
| RF-32 | Si **todas** las páginas de un PDF (o todos los frames de una imagen/TIFF) fallan, el documento falla con causa `pagina_ilegible` y el lote continúa. | Must | `escaneado.pdf` con OCR fake corto en ambas páginas: `extract` lanza `ExtractError` con `cause == "pagina_ilegible"` y mensaje `"<source>: todas las páginas ilegibles (páginas 1, 2)"`; `imagen.png` con OCR corto lanza igual con `(páginas 1)`. En ingesta con ese PDF y otro documento válido: código `5` (`failures > 0`), el PDF queda `status="failed"` con `error` conteniendo el mensaje anterior y `failed_pages == []`, el otro documento queda `status="ok"` e indexado. Un único documento totalmente ilegible también sale `5`. |
| RF-33 | El mismo tratamiento se aplica a imágenes y TIFF multipágina: un frame ilegible es fallo de página y no tumba los demás; si todos los frames fallan, el documento falla con causa `pagina_ilegible`. | Must | `multi.tiff` (2 frames) con OCR corto en frame 1 y válido en frame 2: `method == "ocr"`, `pages == 2`, `pages_ocr == [2]`, `pages_failed == [1]`, `list(pages_map) == [2]`, `result.text` solo del frame 2 y sin el texto del frame fallido. Mismo TIFF con OCR corto en ambos frames: `ExtractError` causa `pagina_ilegible` con mensaje `"<source>: todas las páginas ilegibles (páginas 1, 2)"`. Imagen de 1 frame con OCR corto: `ExtractError` causa `pagina_ilegible` con `(páginas 1)`. |
| RF-34 | El fallo de página queda registrado de forma trazable: `ExtractResult.pages_failed`, `DocumentReport.failed_pages` en el informe y una línea de log por página fallida. | Must | `rag.ExtractResult` expone `pages_failed: list[int]` (1-based, default `[]`); `rag.DocumentReport` expone `failed_pages: list[int]` (default `[]`, `test_packaging` verifica ambos defaults) y el JSON de §7.6 incluye `"failed_pages"` en cada documento sin alterar claves/tipos existentes ni `schema_version == 1`; en ingesta de documento con fallo parcial el informe trae `failed_pages` con las páginas fallidas; en documento `failed` por extracción total el informe trae `"failed_pages": []`. Por cada página fallida se emite un log con `etapa=extraccion`, `source`, `page=<n>`, `method=ocr`, `status=failed`, `error=pagina_ilegible`, sin texto del documento ni el texto OCR fallido. |
| RF-35 | `method`, `pages_text`/`pages_ocr`, `_join_pages` y el texto que alimenta el resumen consolidado se calculan **solo con páginas válidas**; `pages` sigue siendo el total de páginas del documento y el frontmatter de §7.4.1 no cambia. | Must | `mixto.pdf` con pág. 2 fallida produce `method == "text"` (no `mixed`), `pages == 2`; `result.text` excluye páginas fallidas; `pages_text`/`pages_ocr` son disjuntas de `pages_failed`. `summarize(extracted, cfg, FakeLLM)` sobre ese resultado: el prompt recibido contiene el texto de la pág. 1 y no el texto distintivo del OCR fallido; `SummaryResult`/frontmatter conserva el juego exacto de campos de §7.4.1 (sin `failed_pages`/`pages_failed`), `pages_text == [1]`, `pages_ocr == []`, `pages == 2`. |

## 5. Requisitos no funcionales

| ID | Requisito | Métrica verificable |
|---|---|---|
| RNF-16 | Compatibilidad de contrato y configuración: extensión aditiva del informe §7.6, sin cambios de defaults, códigos, esquema ni dependencias. | `rag/config.py` y `.env.example` sin cambios (`PDF_TEXT_THRESHOLD=50` por defecto); `requirements*.txt` sin cambios; códigos de salida de §7.6 sin cambios (0/5); `SCHEMA_VERSION == 1`; `SummaryFrontmatter`/`ChunkMetadata` con su juego exacto de campos; `test_packaging.py`, `test_config.py`, `test_ingest_cli.py::test_json_contract` y `test_summary.py::test_prompt_snapshot` en verde. |
| RNF-17 | Observabilidad y privacidad: el fallo de página es diagnosticable sin filtrar contenido. | Cada página fallida produce una línea `etapa=extraccion` con `source`, `page`, `status=failed`, `error=pagina_ilegible`; los campos pasan por `log_stage`/`SAFE_LOG_FIELDS`; `caplog` no contiene el texto del documento ni un texto OCR fallido distintivo; `tests/test_logging.py::test_no_document_content` sigue en verde. |
| RNF-18 | Calidad: la suite canónica sigue en verde y la cobertura cumple el gate de RNF-12 de 001 (80 % agregado + 90 % en `rag/config.py`, `rag/citations.py`, `rag/confidence.py`, `rag/chunking.py`, con `omit = ["scripts/dev/*"]`). La deuda histórica C-20 de 001 (cifra real en el commit base `5407737`: `rag/config.py` 85 %, total de los 4 módulos 89 % < 90 %) se cierra en T-55 **solo con tests** (`tests/test_config.py`), sin tocar `rag/config.py` (RNF-16); el gate no cambia. | `pytest -q` (perfil por defecto) ≥254 passed y 0 failed, incluyendo el nuevo módulo `unit` `tests/test_extract_illegible.py`; `unshare -n pytest -q` en verde; suite del stage `test` (incluye `ocr`) en verde; comando canónico completo de cobertura (plan §8.2) en verde: `--cov-fail-under=80` agregado y `coverage report --include="rag/config.py,rag/citations.py,rag/confidence.py,rag/chunking.py" --fail-under=90`; se registra la cifra medida (línea base agregada 89,78–89,93 % y 4 módulos 89 % antes de T-55) sin fijarla como umbral duro; `tests/test_config.py` en verde con los nuevos tests de `config.main()` en proceso y ramas de parseo; tests nuevos sin Tesseract ni red y sin warnings nuevos. |
| RNF-19 | Rendimiento y persistencia: coste acotado por página fallida y sin nuevas escrituras/parciales. | Cada página fallida consume exactamente 1 intento de OCR (el fake registra la página una sola vez); el resto de páginas no se reprocesa; sin escrituras nuevas: resumen e informe mantienen escritura atómica (`test_atomic`, `test_report_writer` en verde) y `--json` mantiene el contrato. |

## 6. Interfaces y modelo de datos

- `rag.ExtractResult` (en `rag/__init__.py`):
  - Campos existentes sin cambios de nombre/tipo.
  - Nuevo `pages_failed: list[int] = field(default_factory=list)`.
  - Invariantes: páginas 1-based ordenadas ascendente; disjunta de `pages_text`,
    `pages_ocr` y `pages_map`; para PDF/imagen/TIFF,
    `sorted(pages_text + pages_ocr + pages_failed) == list(range(1, pages + 1))`;
    vacía para DOCX/TXT/MD. Si `pages_failed` cubre todas las páginas no se
    devuelve `ExtractResult`: se lanza `ExtractError("pagina_ilegible", ...)`.
- `rag.DocumentReport` (en `rag/__init__.py`, `@dataclass(frozen=True)`):
  - Nuevo `failed_pages: list[int] = field(default_factory=list)` al final.
  - Al ser `frozen`, `scripts/ingest.py` lo pasa **por constructor**:
    `failed_pages=list(extracted.pages_failed)` en todas las ramas que emiten
    informe tras extracción correcta (`ok`, `skipped`, `--dry-run`, fallo de
    embeddings/upsert). En fallo de extracción no se construye con lista: queda
    el default `[]`.
  - En el JSON de §7.6 cada objeto de `documents` incluye `"failed_pages": []`
    o la lista de páginas fallidas; claves y tipos existentes no cambian y
    `schema_version` sigue `1` (extensión aditiva compatible).
- `rag.extract.ExtractError`: sin cambios de firma. `cause == "pagina_ilegible"`
  se usa (a) internamente por página, capturada por el extractor para marcar el
  fallo; y (b) como fallo de documento cuando no queda ninguna página válida,
  con mensaje exacto
  `f"{source}: todas las páginas ilegibles (páginas {', '.join(str(p) for p in pages_failed)})"`
  (p. ej. `"<source>: todas las páginas ilegibles (páginas 1, 2)"` o
  `"(páginas 1)"`).
- Log por página fallida:
  `log_stage(_LOGGER, "extraccion", source, status="failed", error="pagina_ilegible", page=<n>, method="ocr")`.
  Se mantiene la línea `etapa=ocr` existente del intento de OCR. Ningún log
  incluye texto del documento ni texto OCR.
- Contrato de resumen (§7.4.1) intacto: no se añade `pages_failed`/`failed_pages`
  al frontmatter; `pages_text`/`pages_ocr` del frontmatter y `SummaryResult`
  contienen solo páginas válidas.

## 7. Casos límite y errores

| Caso | Comportamiento esperado |
|---|---|
| Página PDF con texto < umbral y OCR < umbral | Fallo de página (`pages_failed`), log `etapa=extraccion ... error=pagina_ilegible`; el documento continúa con las válidas. |
| PDF con todas las páginas fallidas | `ExtractError` causa `pagina_ilegible`, mensaje `"<source>: todas las páginas ilegibles (páginas 1, 2, …)"`; documento `failed` en informe con `failed_pages: []`; el lote continúa y el código es `5` siempre que exista al menos un fallo (`failures > 0`), aunque sea el único documento. |
| Portada de 26 caracteres con `PDF_TEXT_THRESHOLD=50` y OCR fallido | Igual que el caso anterior de página: fallo de página 1; páginas 2..N válidas se indexan y resumen. |
| Página con texto embebido ≥ umbral | Se clasifica `text`; no se invoca OCR; no es fallo. |
| Imagen de 1 frame con OCR < umbral | Fallo de documento `pagina_ilegible` con `"(páginas 1)"` (todos los frames fallan). |
| TIFF N frames, k < N fallan | Documento válido; `method == "ocr"`, `pages == N`, `pages_ocr` con los N−k válidos, `pages_failed` con los k fallidos, `pages_map` solo frames válidos y `text` solo de esos frames. |
| TIFF con todos los frames fallidos | Fallo de documento `pagina_ilegible` con la lista de páginas fallidas (p. ej. `"(páginas 1, 2)"`). |
| `get_text` o rasterizado de página lanza excepción | Se mantiene `ExtractError("corrupto", ...)` a nivel de documento (fuera de alcance cambiarlo). |
| Motor OCR roto, `OCR_LANG` no disponible, falta `pytesseract`/Pillow, píxeles excesivos | Se mantienen las causas de documento actuales (`ocr`, `idioma`, `dependencia_ausente`, `pixeles`); solo `pagina_ilegible` se contiene por página. |
| Página fallida con confianza baja | El warning de confianza de `_warn_confidence` se emite si aplica antes de decidir el fallo; no cambia la contención. |
| Documento válido con `--no-summary` o `--dry-run` | Extracción y resumen usan solo páginas válidas; el informe incluye `failed_pages`. |
| Idempotencia del resumen | Cambiar el conjunto de páginas fallidas cambia el texto extraído y por tanto `source_sha256`; el resumen se recalcula como hoy. |
| Log del fallo | No contiene texto del documento ni del OCR; campos limitados a `SAFE_LOG_FIELDS`. |

## 8. Dependencias y supuestos

- Sin dependencias nuevas: se usan PyMuPDF, Pillow y (solo vía fake en tests)
  el callback `ocr` inyectable ya existente.
- La ejecución de la suite no requiere Tesseract ni red: los tests nuevos usan
  un OCR fake con salida por página, en módulos `unit`/`integration` del perfil
  por defecto.
- Se asume el contrato de 001 vigente (dataclasses, códigos §7.6, frontmatter
  §7.4.1) y su suite como línea base (≥254 passed en perfil por defecto; gate
  RNF-12 80 % agregado + 90 % en los 4 módulos). En el commit base `5407737`
  la cifra medida fue 89,78–89,93 % agregado y 4 módulos 89 %
  (`rag/config.py` 85 %, `rag/chunking.py` 96 %, `rag/citations.py` y
  `rag/confidence.py` 100 %): es la deuda C-20 de 001, no una regresión de esta
  spec; T-55 la cierra solo con tests de `tests/test_config.py` sin tocar
  `rag/config.py`.
- El PDF real `sources/MF1UF2 Manual Completo.pdf` no está en el repositorio; la
  verificación automática usa `mixto.pdf`, `escaneado.pdf`, `imagen.png` y
  `multi.tiff`, y la verificación manual del PDF real es opcional si está
  disponible en el host.

## 9. Fuera de alcance

- Reintentos o motores OCR alternativos; cambios de `OCR_DPI`, `OCR_TIMEOUT`,
  `OCR_LANG`, `OCR_MIN_CONFIDENCE` o `PDF_TEXT_THRESHOLD`.
- Contener por página causas distintas de `pagina_ilegible`.
- Añadir `pages_failed`/`failed_pages` al frontmatter del resumen (§7.4.1), al
  índice/Chroma o a la UI.
- Mostrar páginas fallidas en el panel de la app o citar por página (RF-29).
- Reindexar automáticamente documentos ya ingeridos: el usuario repite la
  ingesta con `--force`/`--rebuild` según §7.6.
- Cambiar el esquema (`SCHEMA_VERSION`), los códigos de salida o los flags CLI.

## 10. Preguntas abiertas

Ninguna bloqueante. Decisiones cerradas: `pages_failed`/`failed_pages` son
extensiones aditivas del contrato (§6) y `DocumentReport` se construye con
`failed_pages=...` por ser `frozen`; no se persisten en el frontmatter del
resumen para no romper §7.4.1 ni D-06; los tests nuevos de imagen/TIFF con OCR
fake viven en un módulo `unit` propio (`tests/test_extract_illegible.py`) para
correr en el perfil por defecto; la deuda C-20 de 001 se cierra en T-55
añadiendo solo tests en `tests/test_config.py` (`rag/config.py` sin cambios por
RNF-16).
