# REVIEW — 001-rag-app

## Ronda 1 — SPEC_QA (2026-11-07)

- **Veredicto**: FAIL
- **Revisor**: reviewer
- **Objeto**: `specs/001-rag-app/spec.md` (31 RF, 11 RNF, 15 preguntas abiertas)
- **Evidencia**: revisión documental; sin implementación, sin tests ejecutables.
- **Sin modificaciones**: el reviewer no editó archivos.

### Decisiones del usuario (cierran preguntas abiertas)

| ID | Pregunta | Decisión |
|---|---|---|
| D-01 | Q-02 alcance | **V1 funcional por fases**: MVP real (ingesta, OCR, resumen, índice, chat con citas y confianza) y extras a fases posteriores. Priorizar `Must` (MVP), `Should` (fase 2) y `Could`. |
| D-02 | Q-01 retención ≥90 % | **Fixture de 3 documentos + checklist de hechos clave definido por el reviewer**; el test exige ≥90 % de los ítems presentes. |
| D-03 | Q-08/Q-09 desviaciones | **Aceptadas**: loopback `127.0.0.1` por defecto (configurable) y citas con ruta relativa; el validador acepta también el basename. |
| D-04 | Q-07 Compose | **Instalar `podman-compose` con `pipx`** para ejecutar y validar el compose. |
| D-05 | Q-06 PyMuPDF | **Aceptado AGPL-3.0 para uso local**; añadir `THIRD_PARTY_NOTICES` y documentar obligaciones si se redistribuye. |

### Bloqueantes

| ID | Hallazgo | Corrección exigida |
|---|---|---|
| F-01 | Alcance sin resolver: el brief pedía esqueleto/pseudocódigo y la spec asumía 31 RF `Must`; no había fases reales. | Aplicar D-01: definir MVP y fases; reclasificar RF a `Must`/`Should`/`Could`; el MVP debe ser verificable de extremo a extremo. |
| F-02 | Criterio imposible en RF-03/RNF-01: exige `ollama_models:/root/.ollama` y a la vez que un grep de `/(home|Users|root)/` no devuelva nada. Además el host no tiene proveedor Compose. | Separar rutas de contenedor de rutas de host en los criterios; fijar el target del volumen (p. ej. `OLLAMA_MODELS=/models`) o ajustar el regex; definir validación con el proveedor instalado (D-04). |
| F-03 | Local-first incompleto: telemetría de Chroma activa; tokenizer de `SentenceSplitter` puede depender de `tiktoken`/HuggingFace con descarga de red y romper `CHUNK_SIZE` en tokens. | `anonymized_telemetry=False`; tokenizer local pinneado y pre-cargado en la imagen (`TIKTOKEN_CACHE_DIR` o equivalente); test que falle ante salidas de red inesperadas. |
| F-04 | `--prune` destructivo sin guardas: con `sources/` vacío o `--only` puede borrar todo el índice. Viola la Constitución art. 11. | Rechazar `--prune` con 0 documentos, con `--only` o sin montaje confirmado; exigir `--prune --yes`; registrar el número de chunks a borrar; test explícito. |
| F-05 | RF-17 no verificable: la rúbrica del ≥90 % quedaba «al reviewer», sin corpus, checklist, prompt de resumen, idioma, longitud ni normalización de cifras. | Aplicar D-02: fixture de 3 documentos, checklist de hechos, snapshot del prompt de resumen, idioma, ratio de compresión y tolerancias; test de aceptación. |

### Mayores

| ID | Hallazgo | Corrección exigida |
|---|---|---|
| F-06 | Reproducibilidad: tags mutables (`nomic-embed-text` sin tag), imagen de Ollama sin tag, base sin digest, apt/Tesseract sin pinear, sin smoke de imports. | Fijar tags/digests, documentar política de modelos, lockfile o hashes, smoke de imports; ajustar RNF-07 a lo que el mecanismo garantiza. |
| F-07 | Índice incorrecto al cambiar un fuente o el modelo de embeddings: los IDs nuevos no borran los viejos; no se guarda modelo/dimensión. | Borrar por `source` antes de reindexar, persistir `embed_model`/dimensión/versión de esquema, añadir `--rebuild`; tests de fuente modificada y modelo cambiado. |
| F-08 | Inconsistencias internas: `--json` en 6.5 pero no en RF-09; «página/sección» sin campo; `method` con valores distintos entre 6.3 y 6.4; ID de chunk con dos formatos; falta `page`/`method` para resúmenes y DOCX/plain. | Un único esquema canónico alineado entre RF, 6.3, 6.4 y 6.5. |
| F-09 | Configuración incompleta: umbral de PDF, lote de embeddings, reintentos de resumen y máximo de pregunta sin variable; no se validan `CHUNK_OVERLAP < CHUNK_SIZE`, `OCR_DPI`, `MAX_FILE_MB` ni timeouts. | Enumerar todas las variables en 6.1, validación centralizada al inicio y tests de valores inválidos. |
| F-10 | Tema y accesibilidad: `primaryColor` estático no puede coincidir con `--rag-accent` en claro y oscuro; Streamlit no sigue `prefers-color-scheme` solo; `lang` queda en `en`; 44×44 solo cubre altura. | Estrategia única de tema (config + tokens), prueba con emulación de color-scheme, `lang="es"`, auditoría axe/manual y objetivos táctiles completos. |
| F-11 | Permisos y arranque: no se crea/chown `/data/chroma`; volumen root puede impedir escribir al usuario no-root; Podman rootless y `.summaries` sin plan; healthchecks sin comando; slim sin `curl`; polling sin cliente HTTP definido. | Crear/chown `/data/chroma`; documentar/implementar `userns=keep-id` o `:U`; healthchecks con stdlib; `entrypoint` con `urllib`. |
| F-12 | Portabilidad contradictoria: Ubuntu 22.04 con Podman ≥4 no es el paquete por defecto; «sin instalar paquetes del host» choca con el proveedor Compose; «una única imagen base» choca con Ollama. | Eliminar 22.04 o documentar upgrade; definir matriz de validación; aclarar el alcance de «imagen base». |
| F-13 | Ingesta desde UI sin modelo de ejecución: síncrona bloquearía Streamlit; en background requiere subprocess/thread, lock, cancelación e invalidación de caché; el informe por archivo no se persiste. | CLI-only en MVP o subprocess con estado/progreso, lock, invalidación de `@st.cache_resource` y reporte JSON persistido. |
| F-14 | Rendimiento sin evidencia: objetivos p95 y throughput sin benchmark ni corpus real; excluye el coste dominante del resumen. | Script de benchmark y fixture; medir y fijar objetivos desde evidencia; declarar expectativa con resumen. |
| F-15 | Trazabilidad y niveles de test: sin matriz RF→test, fixtures ni marcadores (unit/integration/live/ocr/slow); RNF-09 exige sin red pero RF-24 pide live; cobertura ≥80 % con `pytest-cov` opcional. | Plan de test por RF en PLAN/TASKS, marcadores, fixtures y comando de cobertura obligatorio. |
| F-16 | RF-27 «la UI no se bloquea» es imposible en Streamlit de un solo hilo; spinner no evita bloqueo; sin cancelación ni tope de historial. | Reformular a «sin trabajo costoso por rerun», spinner antes de la llamada, historial limitado y tests con fakes. |
| F-17 | «sources/ vacío» vs «no montado» no se distinguen: ambos dan cero archivos. | Definir mecanismo (mountinfo/sentinel) o eliminar la distinción; testear ambos estados. |
| F-18 | PDF mixto y TIFF multipágina sin definir: OCR por página o documento; `method` único por chunk que puede cruzar páginas; Pillow lee solo el primer frame. | OCR por página, `methods` por chunk o chunks por página, `ImageSequence` para TIFF y fixtures mixtos. |
| F-19 | Confianza inyectable y no calibrada: documento puede contener `[[CONFIANZA: Alta]]`; el post-proceso usa la última coincidencia; rúbrica subjetiva sin contraste con score. | Etiquetar «declarada por el modelo», eliminar marcadores del contexto, impedir `Alta` con similitud máxima baja y testear inyección. |
| F-20 | Timeouts y reintentos insuficientes: 300 s por llamada, map-reduce multiplica llamadas, Ollama colgado bloquea UI/ingesta, sin presupuesto total. | Timeouts por etapa, reintentos/backoff y presupuesto total; tests con fakes que agotan tiempo. |

### Menores

- m-01: `pip install --dry-run` requiere red; `grep -Eic` devuelve exit 1 con 0; falta smoke de imports.
- m-02: «contexto <5 MB» no se lee de la salida de `podman build`; definir medición.
- m-03: `grep -c` con 0 coincidencias devuelve exit 1; usar `grep -q` o asserts de pytest.
- m-04: normalización de citas (basename ambiguo, mayúsculas, `./`, comas, `]` en nombres) sin definir.
- m-05: `SOURCES_DIR`/`CHROMA_DIR` por defecto rompen `streamlit run app.py` local; documentar overrides.
- m-06: faltan límites hostiles (zip bomb DOCX, `PIL.Image.MAX_IMAGE_PIXELS`, FIFO/socket, archivos de 0 bytes, saltos de línea en nombres).
- m-07: `--only` debe validarse dentro de `SOURCES_DIR` (sin `..` ni absolutos); `--prune` + `--only` indefinido.
- m-08: PyMuPDF AGPL aceptado (D-05); `pytesseract` debe pinearse antes de implementar.
- m-09: chat stateless rompe seguimientos («¿y eso?»); documentarlo y testear que el historial no se envía.
- m-10: corpus de referencia 200 docs/20k chunks es un supuesto; validar con el usuario.
- n-01: ID con `::` puede colisionar; usar JSON canónico o longitud-prefijo.
- n-02: `ENABLE_VISION`/`llava` sin flujo definido; aclarar o sacar de v1.
- n-03: `pytest-cov` opcional y cobertura ≥80 % incompatibles; hacerlo obligatorio en dev.

### Requisitos para la ronda 2

1. Aplicar D-01 a D-05 y corregir F-01 a F-20.
2. Reclasificar RF por fases y dejar un MVP ejecutable de extremo a extremo.
3. Unificar el esquema de datos, variables de entorno y contratos CLI/UI.
4. Añadir criterios de aceptación reproducibles y la estrategia de fixtures/test por RF.
5. Actualizar solo `spec.md`; no crear `plan.md` ni `tasks.md` todavía.

---

## Ronda 2 — SPEC_QA (2026-11-07)

- **Veredicto**: FAIL
- **Revisor**: reviewer
- **Resultado**: D-01, D-03 y D-05 aplicadas; D-02 y D-04 parciales; 3 BLOCKER y 4 MAJOR.

### Nuevas decisiones del usuario

| ID | Pregunta | Decisión |
|---|---|---|
| D-06 | B-01 unidad de índice | **Indexar el resumen consolidado sin `page`**; citas a nivel de archivo `[Fuente: ruta]`; citas por página pasan a fase 2. |
| D-07 | B-03 permisos rootless | **Entrypoint como root**: chown de `sources/.summaries` y `/data/chroma`, y drop a `appuser` con `gosu`. |
| D-08 | M-02 runner de tests | **Stage `test` en el Dockerfile** con `requirements-dev.txt` y `tests/`; se ejecuta con `podman build --target test`. |
| D-09 | M-03 accesibilidad MVP | **AA básica en MVP**: contraste, foco visible, teclado y objetivos 44×44; auditoría axe y zoom en fase 2. |

### Hallazgos ronda 2

| ID | Estado | Hallazgo | Corrección exigida |
|---|---|---|---|
| B-01 | RESUELTO por D-06 | El resumen consolidado no conserva mapa página→texto; `page` y «ningún chunk de dos páginas» no eran realizables. | Eliminar `page` de los chunks de resumen (`page=null`), citas a nivel de archivo y mover citas por página a fase 2; alinear RF-14, RF-15, §7.4.2, §7.5 y §11.4. |
| B-02 | ABIERTO | El criterio «ningún archivo del repo contiene /home, /Users, /root» es imposible porque `spec.md` y `review.md` contienen esas cadenas. | Limitar el escaneo a artefactos de runtime/build (`Dockerfile`, `docker-compose.yml`, `app.py`, `rag/**`, `scripts/**`, `.streamlit/**`, `.env.example`, `README.md`), excluir `specs/**`, `tests/**` y `review.md`; regex `/home/[^/]+`, `/Users/[^/]+`, `/root/`. |
| B-03 | RESUELTO por D-07 | En Podman rootless el contenedor no podía escribir `sources/.summaries` ni `/data/chroma`. | Implementar entrypoint root → chown → drop a `appuser` con `gosu`; documentar equivalente Docker; test de escritura no-root. |
| M-01 | ABIERTO | D-02 parcial: el idioma se verificaba con el mismo cálculo de retención (circular) y el reviewer no puede firmar archivos. | Planner define los 30 hechos en un anexo; implementer los transcribe a `facts.json`; reviewer aprueba vía handoff y el coordinator lo registra; verificación de idioma independiente (stopwords o revisión manual firmada). |
| M-02 | ABIERTO | Pins incompletos: Streamlit `1.67.x`, Tesseract sin versión, `podman-compose==<ver>`, RNF-01 «nada de Python» choca con pipx, runner de tests sin definir. | Fijar `streamlit==1.67.0` y `podman-compose==1.6.0`; acotar RNF-07 a la imagen base fijada por digest (Tesseract viene de esa base); reformular RNF-01 para admitir el proveedor Compose; definir el stage `test` (D-08). |
| M-03 | RESUELTO por D-09 | La verificación AA estaba repartida entre MVP y fase 2. | AA básica en MVP; axe/zoom en fase 2; incluir RNF-03/04/06/08/11 en el criterio de salida del MVP. |
| M-04 | ABIERTO | Un fallo a mitad de upsert deja chunks parciales pese a la promesa de §8. | Limpieza en error por `source` o colección de staging; test de fallo a mitad de upsert. |
| m-02 | ABIERTO | No se define cómo medir el contexto de build <5 MB. | Definir comando equivalente (`tar` con `.dockerignore` o `podman build` log) y criterio. |
| F-08 | ABIERTO | Tipos incoherentes de `schema_version`/`summary_prompt_version`; `pages_text/pages_ocr` y `summary_language` sin derivación para DOCX/plain. | Unificar tipos y derivación en el esquema canónico. |
| m-10 | ABIERTO | Corpus real sin validar. | Documentar el supuesto sintético y validarlo con el usuario antes de fijar p95 en fase 2. |
| m-05 | ABIERTO | `streamlit run app.py` local exige Python y Tesseract no declarados. | Declarar prerrequisitos de desarrollo local. |
| F-15 | ABIERTO | RNF-09 promete ≤60 s pero `ocr` corre por defecto. | Separar marcadores o acotar la suite rápida. |
| n-04 | ABIERTO | `streamlit==1.67.x` no es versión exacta. | Usar `1.67.0`. |

### Correcciones exigidas para la ronda 3

1. Aplicar D-06 a D-09 y cerrar B-02, M-01, M-02, M-04 y los menores abiertos.
2. Unidad de indexación: resumen consolidado, `page=null`, citas por archivo; fase 2 para página.
3. Permisos: entrypoint root + `gosu` + chown; documentar Docker rootful y Podman rootless.
4. Tests: stage `test` reproducible en Dockerfile; `requirements-dev.txt`; comandos documentados.
5. Accesibilidad: AA básica en MVP; axe/zoom en fase 2; criterio de salida del MVP con RNF incluidos.
6. Pins: `streamlit==1.67.0`, `podman-compose==1.6.0`, base por digest; RNF-07 realista.
7. Esquema canónico sin tipos contradictorios.
8. Solo `spec.md`; no `plan.md` ni `tasks.md`.

---

## Ronda 3 — SPEC_QA (2026-11-07)

- **Veredicto**: FAIL
- **Revisor**: reviewer
- **Resultado**: D-06, D-09, B-02, M-01, M-02 y M-04 aplicados con salvedades menores; D-07 y D-08 no cerrados por contradicciones en RF-02/RF-05 y en el stage `test`.

### Decisiones del coordinator (cierran las preguntas de la ronda 3)

| ID | Pregunta | Decisión |
|---|---|---|
| C-01 | Estructura del stage `test` | Stage `source` común con el código de runtime; `runtime` copia solo artefactos de producción; `test` parte de `source`, copia `tests/`, `pyproject.toml`/`pytest.ini` e instala `requirements-dev.txt`. `.dockerignore` no excluye `tests/`. |
| C-02 | Tests dependientes del host | Los que necesitan `podman-compose`, `Dockerfile`, `.dockerignore` o `README.md` se marcan `host` y se excluyen del stage; el comando del stage se documenta y es autocontenido. |
| C-03 | Ratios del resumen | Congelar en el prompt v1 `SUMMARY_MIN_RATIO=0.10`, `SUMMARY_MAX_RATIO=0.40`, `SUMMARY_MIN_WORDS=60`; retirar su configurabilidad en MVP. Si se cambian, se incrementa `summary_prompt_version`. |
| C-04 | Zoom 200 % | Aceptado como deuda de fase 2 por D-09; se documenta la desviación temporal de WCAG 1.4.4 en README y review.md. No se modifica la Constitución. |
| C-05 | Versión de Tesseract | No se pinnea apt; se registra la versión instalada con `dpkg-query -W` como evidencia del build. La base sí va por digest. Se documenta como limitación de reproducibilidad. |
| C-06 | Medición del contexto de build | Evidencia primaria: línea de contexto de `podman build`; `tar` con `.dockerignore` solo como comprobación secundaria. |
| C-07 | Healthcheck y bootstrap | Los 120 s aplican una vez descargados los modelos; en el primer arranque `start_period ≥ 900 s`. |
| C-08 | Artefactos de test/fase 2 | Añadir `pyproject.toml`/`pytest.ini` a §7.3; añadir el test de calibración de idioma a la fila RF-14; mover `scripts/benchmark.py` a `scripts/dev/` y excluirlo del runtime. |
| C-09 | Matriz de distros | Distinguir «soportado» (matriz) de «validado» (evidencia en ≥2 distros). |

### Hallazgos ronda 3

| ID | Severidad | Hallazgo | Corrección exigida |
|---|---|---|---|
| G-01 | BLOCKER | El stage `test` no copia `app.py`, `rag/`, `scripts/`, `css/`, `.streamlit/` ni `entrypoint.sh`; los tests de import fallan. | Aplicar C-01: stage `source` común y `test` autocontenido. |
| G-02 | BLOCKER | RF-05 define dos bajadas incompatibles (`gosu appuser "$@"` temprano y final); RF-02 exige `id -u` pero el entrypoint espera a Ollama. | Una sola secuencia: root → mkdir/chown → wait/bootstrap → `exec gosu appuser "$@"`; si ya es no-root, verificar escritura y `exec "$@"`. Ajustar el criterio de RF-02 a un comando que no espere a Ollama. |
| G-03 | MAJOR | Tests `integration` dependen de `podman-compose`, `.dockerignore`, `README.md` y artefactos del repo, pero corren por defecto en el stage. | Aplicar C-02: marcar `host` y excluirlos del stage; documentar el comando exacto. |
| G-04 | MAJOR | La cobertura `--cov-fail-under=80` excluye `ocr/slow/live/bench`; el 80 % no está garantizado. | Definir perfil de cobertura, excluir `scripts/dev/**` y justificar el umbral; registrar evidencia. |
| G-05 | MAJOR | El prompt congelado fija ratios/palabras, pero §7.1.4 los hace configurables; el conteo de palabras no se define. | Aplicar C-03: congelar parámetros, definir conteo y test para valores no default. |
| g-01 | MINOR | §7.3 no lista `pyproject.toml`/`pytest.ini`. | Añadirlos (C-08). |
| g-02 | MINOR | RF-14 no incluye `test_spanish_detector_calibration` que sí aparece en §11.4. | Añadirlo a la fila RF-14. |
| g-03 | MINOR | Tesseract sin versión pinneada. | Registrar versión y documentar limitación (C-05). |
| g-04 | MINOR | Medición del contexto con `tar` no reproduce `.dockerignore`. | Evidencia primaria con `podman build` (C-06). |
| g-05 | MINOR | RF-03 promete healthy ≤120 s y `start_period ≥900 s` sin aclarar. | Aclarar (C-07). |
| g-06 | MINOR | Zoom 200 % difiere de WCAG 2.1 AA 1.4.4. | Documentar deuda de fase 2 (C-04). |
| g-07 | MINOR | RNF-01 declara 4 distros y solo exige evidencia en ≥2. | Distinguir soportado/validado (C-09). |
| g-08 | MINOR | `scripts/benchmark.py` de fase 2 se copia al runtime. | Moverlo a `scripts/dev/` y excluirlo (C-08). |

### Correcciones exigidas para la ronda 4

1. C-01: stage `source` común; `test` autocontenido; `runtime` sin tests.
2. C-02: tests host-only marcados y excluidos del stage.
3. C-03: congelar ratios/palabras del resumen y definir el conteo.
4. G-02: una única secuencia de bajada en el entrypoint y criterio de RF-02 sin espera de Ollama.
5. G-04: perfil de cobertura y umbral justificado; excluir `scripts/dev/**`.
6. C-04 a C-09 en README/spec/review.md.
7. Solo `spec.md`; no `plan.md` ni `tasks.md`.

---

## Ronda 4 — SPEC_QA (2026-11-07)

- **Veredicto**: FAIL
- **Revisor**: reviewer
- **Resultado**: G-01, G-02, G-03, G-05 y g-01..g-08 cerrados; G-04 parcial. Quedan 1 BLOCKER y 4 MAJOR.

### Decisiones del coordinator (cierran las preguntas de la ronda 4)

| ID | Pregunta | Decisión |
|---|---|---|
| C-10 | Test rojo en el cierre del MVP | **Ningún test rojo se aprueba.** Se elimina la excepción de revisión manual de §7.4.3; si la heurística de idioma falla, se corrige el detector/test, no se firma el cierre. |
| C-11 | Tests de fase 2/3 | Añadir marcadores `phase2` y `phase3`; `addopts` y el comando del stage los excluyen. Los tests de fases no implementadas no se crean hasta cerrar el MVP (o quedan marcados y excluidos). |
| C-12 | Timeouts y cobertura | Timeout por marcador/comando (`-o timeout=...`) para `slow`, `live`, `host` y `bench`; comando de cobertura containerizado; el umbral de 80 % se mantiene o se ajusta con evidencia del perfil real. |
| C-13 | ENTRYPOINT/CMD | `ENTRYPOINT` y `CMD` se declaran **solo en el stage `runtime`**; los comandos no-runtime usan `--entrypoint`. RNF-01 usa `podman run --rm --entrypoint python rag-app -V`. |
| C-14 | Matriz de distros | Matriz «Fedora ≥40» (incluye Fedora 45, host real), Debian 12, Ubuntu 24.04, Arch. El gate del MVP valida **Fedora 45 (host)**; la segunda distro pasa a evidencia de fase 2 y se marca «soportada, no validada». |
| C-15 | Menores de prueba | Añadir tests de PDF corrupto, DOCX corrupto/zipbomb, documento ≥40 páginas y socket bloqueado; relajar `CHUNK_OVERLAP` a rango; declarar `pyproject.toml` como configuración canónica y eliminar `pytest.ini`. |

### Hallazgos ronda 4

| ID | Severidad | Hallazgo | Corrección exigida |
|---|---|---|---|
| H-01 | BLOCKER | §7.4.3 permitía cerrar el MVP con `test_summary_language` en rojo mediante revisión manual, violando CONSTITUTION art. 8 y AGENTS §8. | Aplicar C-10: eliminar la excepción; rojo bloquea. |
| H-02 | MAJOR | Tests de fase 2/3 marcados `integration`/`unit` corren por defecto y el MVP no puede quedar en verde. | Aplicar C-11. |
| H-03 | MAJOR | `timeout=60` global aborta `slow/live/host/bench`; el perfil de cobertura incluye `ocr` pero el stage lo excluye; comando no reproducible. | Aplicar C-12. |
| H-04 | MAJOR | `podman run rag-app python -V` ejecuta el entrypoint y espera a Ollama; no se declara que `ENTRYPOINT`/`CMD` sean solo de runtime. | Aplicar C-13. |
| H-05 | MAJOR | La matriz no incluye Fedora 45 (host real) y el gate exige Debian 12 + Fedora 41 no disponibles. | Aplicar C-14. |
| h-01 | MINOR | Faltan tests de PDF corrupto, DOCX corrupto/zipbomb, documento ≥40 páginas y socket bloqueado. | Aplicar C-15. |
| h-02 | MINOR | `CHUNK_OVERLAP` exacto con `SentenceSplitter` es frágil. | Relajar a rango/aproximación. |
| h-03 | MINOR | `pyproject.toml` y `pytest.ini` conviven sin declarar canónico. | `pyproject.toml` canónico; eliminar `pytest.ini`. |

### Correcciones exigidas para la ronda 5

1. C-10: ningún test rojo en el cierre; eliminar la excepción manual.
2. C-11: marcadores `phase2`/`phase3` y exclusión por defecto.
3. C-12: timeouts por comando y cobertura containerizada y reproducible.
4. C-13: `ENTRYPOINT`/`CMD` solo en runtime; `--entrypoint` en el resto.
5. C-14: matriz con Fedora ≥40/45 y gate del MVP en el host real.
6. C-15: tests menores, `CHUNK_OVERLAP` por rango y `pyproject.toml` canónico.
7. Solo `spec.md`; no `plan.md` ni `tasks.md`.

---

## Ronda 5 — SPEC_QA (2026-11-07)

- **Veredicto**: FAIL
- **Revisor**: reviewer
- **Resultado**: sin BLOCKER; 3 MAJOR y 5 MINOR. C-10, C-11, C-13, C-14 y C-15 cerrados; C-12 parcial.

### Decisiones del coordinator (cierran las preguntas de la ronda 5)

| ID | Pregunta | Decisión |
|---|---|---|
| C-16 | Montaje en el stage `test` | En el stage `test`, `SOURCES_MOUNT_REQUIRED=false`; el test de `auto`/`ismount` se marca `host` y no corre en el stage. Documentar en §11.2. |
| C-17 | Validación de `OCR_LANG` | `load_config` acepta un `lang_checker` inyectable; los unitarios inyectan un fake. La comprobación real con Tesseract se marca `ocr` y se ejecuta en el stage (que instala Tesseract). |
| C-18 | Tokenizer/tiktoken | Tokenizer inyectable con fake para unitarios. El stage `test` y runtime precargan el caché tiktoken pinneado en `/opt/tiktoken` (`TIKTOKEN_CACHE_DIR`). `test_no_network` corre en el stage con el caché presente. |
| C-19 | Timeouts multi-marcador | Los comandos de `slow`, `host` y `phase2` excluyen `bench` o usan `-o timeout=3600`; el comando de `bench` es el único con 3600 s. |
| C-20 | Referencias y umbral | Corregir la referencia de RNF-01 (segunda distro, fase 2) y fijar el mínimo de cobertura en 80 % hasta tener evidencia por archivo. |
| C-21 | Inyección en el prompt de consulta | Escapar `<`, `>` y comillas en `<documento fuente=...>` o usar un nonce delimitador; test con un documento que contenga `</documento>` y una instrucción hostil. |
| C-22 | Fixture map-reduce | Definir el fixture por caracteres (> `SUMMARY_MAX_INPUT_CHARS`, p. ej. 30 000), no solo por páginas; verificar que se consolida un único resumen. |

### Hallazgos ronda 5

| ID | Severidad | Hallazgo | Corrección exigida |
|---|---|---|---|
| I-01 | MAJOR | Stage `test` no autocontenido por `SOURCES_MOUNT_REQUIRED=auto`: en contenedor no hay montaje y los tests de discovery/ingest pueden fallar. | Aplicar C-16. |
| I-02 | MAJOR | `load_config` valida `OCR_LANG` con Tesseract; los tests unitarios por defecto requieren Tesseract y el host no lo tiene. | Aplicar C-17. |
| I-03 | MAJOR | El chunking unitario usa `tiktoken` y `test_no_network` puede descargar o fallar sin caché. | Aplicar C-18. |
| i-01 | MINOR | Timeouts multi-marcador (`bench` seleccionado por `slow`/`host`/`phase2`). | Aplicar C-19. |
| i-02 | MINOR | RNF-01 cita RNF-14/Q-01 incorrectamente. | Aplicar C-20. |
| i-03 | MINOR | RNF-12 permite bajar del 80 % sin cota. | Aplicar C-20. |
| i-04 | MINOR | RF-19 no escapa `<`, `>`, comillas en `<documento fuente>`. | Aplicar C-21. |
| i-05 | NIT | Fixture map-reduce definido por páginas, no por caracteres. | Aplicar C-22. |

### Correcciones exigidas para la ronda 6

1. C-16: `SOURCES_MOUNT_REQUIRED=false` en el stage; test `host` para `auto`/`ismount`.
2. C-17: `lang_checker` inyectable; unitarios con fake; verificación real marcada `ocr`.
3. C-18: tokenizer inyectable; caché tiktoken pinneado en `/opt/tiktoken`; `test_no_network` en stage.
4. C-19 y C-20: timeouts por comando, referencias corregidas y mínimo de cobertura 80 %.
5. C-21: escape/nonce en el prompt y test de inyección.
6. C-22: fixture map-reduce por caracteres.
7. Solo `spec.md`; no `plan.md` ni `tasks.md`.

---

## Ronda 6 — SPEC_QA (2026-11-07)

- **Veredicto**: FAIL
- **Revisor**: reviewer
- **Resultado**: C-16..C-22 cerrados; quedan 2 MAJOR y 3 MINOR residuales de cierre.

### Decisiones del coordinator (cierran las preguntas de la ronda 6)

| ID | Pregunta | Decisión |
|---|---|---|
| C-23 | `.env.example` en el stage `test` | Se copia `.env.example` en el stage `source` (sin secretos) para que `test_env_example_keys` y `test_params_frozen` sean autocontenidos. Runtime no lo necesita. |
| C-24 | RNF-09 en la suite por defecto | `load_config` no invoca Tesseract; la comprobación real es lazy en la fase OCR y se inyecta un fake por defecto. El chunker acepta un tokenizer inyectable; `tests/conftest.py` inyecta un tokenizer fake y fija `TIKTOKEN_CACHE_DIR` a un caché versionado. La suite por defecto (`pytest -q`) debe pasar sin Tesseract y con red bloqueada; los tests que usan el binario real se marcan `ocr`. |
| C-25 | Residuales | Fijar el sha256 del caché tiktoken y añadir `test_tiktoken_cache` a RF-02; eliminar la alternativa nonce o parametrizar el test; el protocolo live del MVP usa `-m "live and not phase2"`. |

### Hallazgos ronda 6

| ID | Severidad | Hallazgo | Corrección exigida |
|---|---|---|---|
| J-01 | MAJOR | El stage `test` no copia `.env.example`; `test_env_example_keys` y `test_params_frozen` fallan. | Aplicar C-23. |
| J-02 | MAJOR | La suite por defecto (unit+integration) puede invocar Tesseract o descargar tiktoken; RNF-09 no está garantizado. | Aplicar C-24: inyección por conftest, carga lazy y caché versionado; prueba sin Tesseract y sin red. |
| j-01 | MINOR | Caché tiktoken «pinneado» sin hash ni test en RF-02. | Aplicar C-25. |
| j-02 | MINOR | El nonce alternativo no pasa `test_escape_delimiter`. | Eliminar nonce o parametrizar el test. |
| j-03 | MINOR | `pytest -m live` puede ejecutar tests `phase2`. | Usar `-m "live and not phase2"` en el MVP. |

### Correcciones exigidas para la ronda 7

1. C-23: `.env.example` en `source`/`test`; runtime sin él.
2. C-24: `load_config` sin Tesseract; tokenizer inyectable; conftest con fakes y caché tiktoken; suite por defecto sin Tesseract ni red.
3. C-25: hash del caché, test en RF-02, nonce eliminado/parametrizado y live sin phase2.
4. Solo `spec.md`; no `plan.md` ni `tasks.md`.

---

## Ronda 7 — SPEC_QA (2026-11-07)

- **Veredicto**: FAIL
- **Revisor**: reviewer
- **Resultado**: C-23..C-25 incorporados; quedan 2 MAJOR y 3 MINOR mecánicos.

### Decisiones del coordinator (cierran las preguntas de la ronda 7)

| ID | Pregunta | Decisión |
|---|---|---|
| C-26 | `.env.example` en runtime | Se copia **solo en el stage `test`**, no en `source`; `runtime` nunca lo contiene. Se ajusta C-23 y la trazabilidad. |
| C-27 | Detección de contenedor | `load_config` acepta `container_probe` inyectable; `tests/conftest.py` inyecta un fake; `test_not_mounted` inyecta el probe y no depende de `/.dockerenv` ni `/run/.containerenv`. Documentar en RF-10/§7.2/§11.4. |
| C-28 | Residuales | Añadir `::test_env_example_stage` y `::test_tiktoken_cache` a la fila RF-02; definir «red bloqueada» con `unshare -n pytest -q` o `pytest-socket` como evidencia; todos los tests por defecto usan el tokenizer fake; el caché tiktoken real solo se usa en tests `ocr`/stage. |

### Hallazgos ronda 7

| ID | Severidad | Hallazgo | Corrección exigida |
|---|---|---|---|
| K-01 | MAJOR | `runtime` hereda `.env.example` de `source` pero el test exige su ausencia. | Aplicar C-26: copiar solo en `test`. |
| K-02 | MAJOR | `SOURCES_MOUNT_REQUIRED=auto` depende de `/.dockerenv`/`/run/.containerenv`, no inyectable; `test_not_mounted` no alcanza el estado no montado. | Aplicar C-27: `container_probe` inyectable y fake en conftest. |
| k-01 | MINOR | La fila RF-02 omite `::test_env_example_stage` y `::test_tiktoken_cache`. | Aplicar C-28. |
| k-02 | MINOR | «Red bloqueada» sin comando reproducible. | `unshare -n pytest -q` o `pytest-socket` documentado. |
| k-03 | MINOR | Solo se versiona el manifiesto sha256, no el caché real; tests por defecto sin tokenizer fake pueden fallar en local. | Todos los tests por defecto usan tokenizer fake; el real solo en `ocr`/stage. |

### Correcciones exigidas para la ronda 8

1. C-26: `.env.example` solo en `test`; `runtime` sin él.
2. C-27: `container_probe` inyectable y fake en conftest; `test_not_mounted` autocontenido.
3. C-28: trazabilidad RF-02, comando de red bloqueada y tokenizer fake por defecto.
4. Solo `spec.md`; no `plan.md` ni `tasks.md`.

---

## Ronda 8 — SPEC_QA (2026-11-07)

- **Veredicto**: **PASS**
- **Revisor**: reviewer
- **Resultado**: sin BLOCKER ni MAJOR. C-26, C-27 y C-28 cerrados; MVP con corte vertical RF-01..RF-23; fases 2/3 excluidas por `addopts` y stage.

### Deuda MINOR/NIT aceptada

- MINOR: RF-15 y §11.1 deben unificar la redacción sobre qué perfiles usan el tokenizer real (`ocr` y verificaciones de stage que lo requieran).
- MINOR: RF-02 conserva una frase que sugiere que el stage `test` contiene `pytest.ini`; corregir redacción (no hay `pytest.ini`).
- NIT: la columna Test/fixture de RF-02 no enumera `::test_env_example_stage` ni `::test_tiktoken_cache`.
- NIT: RF-02 repite la verificación de `::test_env_example_stage` en dos frases.

**Cierre de spec**: aprobado para PLAN/TASKS. Las deudas MINOR/NIT no bloquean y se resolverán en la implementación.

---

## T-01 — IMPL_REVIEW (2026-11-07)

- **Veredicto**: **PASS** (ciclo 2)
- **RF**: RF-01
- **Artefactos**: `rag/__init__.py`, `scripts/__init__.py`, `tests/test_packaging.py`
- **Evidencia**: `python3 -m pytest tests/test_packaging.py -q` → 11 passed; `python3 -m pytest -q` → 11 passed.
- **Cierre**: `AnswerResult` (8 campos), `CitationReport`, `SourceStat`, mutabilidad de `ChunkRecord`/`RetrievedChunk` y `metadata` requerido, todo conforme al plan §2.3.
- **Deuda MINOR**: no hay baseline git para auditar diffs; la evidencia rojo→verde está en el handoff del implementer.

| RF | Evidencia | Veredicto |
|---|---|---|
| RF-01 | `tests/test_packaging.py::test_schema_version`, `::test_answer_result_fields`, `::test_citation_report_fields`, `::test_source_stat_fields` | PASS |

**Siguiente**: T-02 (pins de `requirements.txt`/`requirements-dev.txt`).

---

## T-02 — IMPL_REVIEW (2026-11-07)

- **Veredicto**: **PASS**
- **RF**: RF-01
- **Artefactos**: `requirements.txt`, `requirements-dev.txt`, `tests/test_packaging.py`
- **Evidencia**: `python3 -m pytest tests/test_packaging.py -q` → 13 passed; `python3 -m pytest -q` → 13 passed; `pip install --dry-run --python-version 3.12` resuelve 147 paquetes sin `torch`/`transformers`.
- **Deuda MINOR**: marcador `unit` pendiente (T-03); igualdad exacta de conjuntos en T-44/T-46; docstring de T-01 en el test.

### Decisiones del coordinator

| ID | Decisión |
|---|---|
| C-29 | Se autorizan `pyyaml==6.0.3` y `pytest-socket==0.8.1`; el planner debe reflejarlos en §9.1/RF-01 en la próxima revisión de la spec. |
| C-30 | `pymupdf==2.1` se acepta como excepción documentada al formato `==X.Y.Z` (PyPI no publica 2.1.x). |

| RF | Evidencia | Veredicto |
|---|---|---|
| RF-01 | `tests/test_packaging.py::test_pins`, `::test_forbidden_deps` | PASS |

**Siguiente**: T-03 (`pyproject.toml`, marcadores, `addopts`, cobertura y `pytestmark = pytest.mark.unit`).

---

## Ola W0 (T-03…T-08) — IMPL_REVIEW (2026-11-07)

- **Veredicto**: **PASS**
- **RF/RNF**: RF-01, RF-04, RF-05, RF-09, RNF-05, RNF-08, RNF-09
- **Evidencia**: host `84 passed`; contenedor Python 3.12 `84 passed`; `python -m rag.config` con `TOP_K=0` → exit 2.
- **Artefactos**: `pyproject.toml`, `rag/config.py`, `rag/report.py`, `rag/wait.py`, `.env.example`, `.gitignore`, `.dockerignore`, `tests/conftest.py` y tests de la ola.

| RF/RNF | Evidencia | Veredicto |
|---|---|---|
| RF-01 | `test_pyproject_config` | PASS |
| RF-04 | `test_invalid_values`, `test_env_example_keys`, `test_ocr_lang_injected` | PASS |
| RF-05 | `test_wait.py::test_ok`, `::test_timeout` | PASS |
| RF-09/RNF-08 | `test_logging.py::test_log_fields`, `::test_no_document_content` | PASS |
| RNF-05 | `test_no_secrets`, `.gitignore` | PASS |

**Deuda MINOR/NIT**: ampliar fronteras de config, fijar el conjunto literal de 49 claves, verificar intervalo 2 s por defecto, atomicidad del informe ante fallo, `source` relativa en logs, escaneo de secretos más amplio, warning de pytest-asyncio y fakes no ejercitados.

**Decisión**: la deuda se corrige en W1 junto con el warning de pytest-asyncio; no bloquea el avance.

**Siguiente**: W1 — T-09…T-14 (fixtures deterministas, corpus, map-reduce, 30 hechos y stopwords).

---

## Ola W1 (T-09…T-14) — IMPL_REVIEW (2026-11-07)

- **Veredicto**: **PASS**
- **RF/RNF**: RF-02, RF-05, RF-09, RF-14, RNF-09, RNF-10, RNF-11
- **Evidencia**: contenedor `94 passed`; `build_fixtures.py --check` exit 0; `facts.json` 30/30 contra el Anexo A.
- **Aprobación registrada**: `facts.json` aprobado por el reviewer (10 hechos por documento; id, source, text y kind idénticos al Anexo A).
- **Deuda MINOR**: manifiesto sha256 de los 3 documentos de `summary_eval`; `pytest-asyncio` no declarado en `requirements-dev.txt`; `importorskip` en tests de fixtures; parsing del tamaño del caché; `__pycache__` obsoleto.

**Decisión**: la deuda se corrige en W2; no bloquea.

**Siguiente**: W2 — T-15…T-18 (discovery, extracción PDF/DOCX/TXT y OCR).

---

## Ola W2 (T-15…T-18) — IMPL_REVIEW (2026-11-07)

- **Veredicto**: **FAIL** (4 MAJOR, 5 MINOR; sin BLOCKER)
- **Evidencia**: contenedor `111 passed, 5 deselected`; OCR `4 passed`; host `8 failed` por dependencias ausentes (pymupdf/python-docx/pytesseract).

### Decisiones del coordinator

| ID | Decisión |
|---|---|
| C-31 | `pyyaml==6.0.3` queda autorizado como dependencia runtime: se usará en el frontmatter YAML de `rag/summarize.py` (T-19). Se reflejará en §9.1. |
| C-32 | E-02 se evidencia en el stage `test` (Python 3.12 + deps); el host Python 3.15 sin dependencias no es el runner canónico. Se documentará en README. |
| C-33 | `tests/fixtures/summary_eval.sha256` es artefacto de soporte de T-11..T-13; se registrará en plan/tasks. |
| C-34 | `test_mount_auto_container` se añade como test `host`; el logging OCR por página (page, method, lang, dpi, confidence) es obligatorio en `rag/extract.py`. |

### Hallazgos

| ID | Severidad | Hallazgo | Corrección |
|---|---|---|---|
| L-01 | MAJOR | Falta `test_mount_auto_container` (`host`) para RF-10. | Añadirlo con probes reales, marcado `host`. |
| L-02 | MAJOR | OCR no registra page/method/lang/dpi/confidence en logs (RF-12). | Integrar `log_stage` por página con esos campos. |
| L-03 | MAJOR | `pyyaml` no estaba aprobado en §9.1. | C-31: aprobado para T-19. |
| L-04 | MAJOR | Host pytest no puede ejecutar tests con deps pesadas. | C-32: stage canónico; documentar. |
| l-01 | MINOR | `ImportError` se enmascara como documento corrupto. | Capturar `ImportError` por separado. |
| l-02 | MINOR | Sin test de página ilegible. | Añadir caso con OCR fake. |
| l-03 | MINOR | Sin tests de `MAX_PDF_PAGES`/`MAX_IMAGE_PIXELS`. | Añadir casos de límite. |
| l-04 | MINOR | Manifiesto `summary_eval.sha256` sin trazabilidad. | C-33. |
| l-05 | MINOR | `--strict-markers` no está en spec/plan. | Mantener y documentar. |

**Siguiente**: corregir L-01/L-02 y los MINOR asignables, y re-revisar W2.

---

## Ola W2 — IMPL_REVIEW ciclo 2 (2026-11-07)

- **Veredicto**: **PASS**
- **Evidencia**: contenedor `115 passed, 8 deselected`; OCR `6 passed`; host `test_mount_auto_container` 1 passed.
- **Cierre**: L-01 (test `host` de montaje), L-02 (log OCR por página), l-01 (`dependencia_ausente`), l-02 (página ilegible), l-03 (límites PDF/imagen).
- **Deuda MINOR**: sincronizar la trazabilidad RF→test de RF-11/RF-12 y mover `test_max_image_pixels` a `unit` o documentar su perfil `ocr`.

**Siguiente**: W3 — T-19…T-24 (resumen, chunking, embeddings e índice).

---

## Ola W3 (T-19…T-24) — intento fallido (2026-11-07)

- **Resultado**: no iniciada. El subagente `implementer` falló en la invocación con
  `Insufficient Balance` del proveedor.
- **Sin cambios**: no se creó ningún archivo de T-19…T-24 (`rag/summarize.py`,
  `rag/chunking.py`, `rag/embedding.py`, `rag/index.py` inexistentes). Suite verde
  intacta (115 passed, 8 deselected).
- **Reanudación**: el usuario repuso saldo el 2026-11-24; se relanza W3.

---

## Ola W3 (T-19…T-24) — IMPL_REVIEW (2026-11-24)

- **Veredicto**: **FAIL** (1 MAJOR, 3 MINOR/NIT)
- **Evidencia**: contenedor `140 passed, 8 deselected`; cobertura `84.45 %` (≥80 %); host `123 passed, 17 failed` (deps ausentes, no regresión).

### Matriz T-xx → RF → test → resultado

| T | RF/RNF | Test / evidencia | Resultado |
|---|---|---|---|
| T-19 | RF-14 | `test_summary.py::test_prompt_snapshot`, `::test_params_frozen`, `::test_word_count`, `::test_atomic`, `::test_permissions` | PASS |
| T-20 | RF-14 | `test_summary.py::test_map_reduce`, `::test_fallback`, `::test_idempotent` | PASS |
| T-21 | RF-15 | `test_chunking.py::test_consolidated`, `::test_metadata`, `::test_null_fields_omitted`, `::test_ids`, `::test_sizes`, `::test_tokenizer_injected` | PASS |
| T-22 | RF-16, RNF-13 | `test_embeddings.py::test_batches`, `::test_retries`, `::test_dim_mismatch`, `::test_model_missing` | FAIL por F-01 |
| T-23 | RF-17, RNF-02 | `test_index.py::test_persistence`, `::test_model_change_requires_rebuild`, `::test_rebuild`, `::test_no_telemetry` | PASS |
| T-24 | RF-17 | `test_index.py::test_reindex_modified_source`, `::test_interrupted_upsert_cleanup`, `::test_cleanup_failure_reported` | PASS |

### Hallazgos

| ID | Severidad | Hallazgo | Corrección |
|---|---|---|---|
| F-01 | MAJOR | `rag/embedding.py` no aplica `EMBED_TIMEOUT` ni `OLLAMA_BASE_URL`; `_default_client()` devuelve `ollama.Client()` sin host/timeout. Ollama colgado bloquea sin límite (viola RF-16 y RNF-13). | Construir el cliente con `host` y `timeout`; test con cliente fake que cuelga + reloj fake. |
| F-02 | MINOR | `SummaryFrontmatter`/`ChunkMetadata` de `rag/__init__.py` sin usar; `summarize.py`/`chunking.py` re-enumeran los campos como dicts (doble fuente de verdad). | Consumir los dataclasses vía `dataclasses.asdict` o eliminar los muertos. |
| F-03 | MINOR | `embed_texts` no valida texto vacío ni hay test. | Validar/descartar vacíos con test. |
| F-04 | NIT | `test_embeddings.py` marcado `unit`; spec/plan lo clasifican `integration`. | Cambiar `pytestmark` a `integration`. |
| F-05 | NIT | Sin baseline git; diff por inventario/mtime. | Deuda conocida (T-01, MEMORY). |

**Corrección exigida**: F-01 (bloqueante) + F-02, F-03, F-04 (baratas, mismos archivos). Re-revisar T-22 (o la ola completa).

---

## Ola W3 — IMPL_REVIEW ciclo 2 (2026-11-24)

- **Veredicto**: **PASS** (sin BLOCKER ni MAJOR).
- **Evidencia**: contenedor `144 passed, 8 deselected`; cobertura `84.73 %` (≥80 %); host `127 passed, 17 failed` (deps ausentes, sin regresión: 123→127).
- **Cierre**: F-01 (cliente con `host`+`timeout` y timeout inyectable con reloj fake), F-02 (`dataclasses.asdict`), F-03 (descarte de vacíos), F-04 (`pytestmark=integration`).

### Deuda MINOR registrada (C-35)

- **C-35**: el contrato inyectable `embed(list[str]) -> list[list[float]]` no coincide con
  `ollama.Client.embed(model, input, ...) -> EmbedResponse` (verificado por firma real en
  contenedor). `embed_texts` no propaga `EMBED_MODEL` ni desempaqueta `.embeddings`. Es un
  bug latente que solo se ejercita con el cliente real. **Corrección obligatoria antes de
  cerrar W5**: adaptador `OllamaEmbedder` en `rag/embedding.py` (wrapper que llama
  `ollama.Client.embed(model=cfg.embed_model, input=batch, options=...)` y devuelve
  `response.embeddings`), con test que refleje la forma de `EmbedResponse`. Se incorpora
  al alcance de T-32 (ingesta) y T-27 (retrieve) cuando se ejecuten; sin ID nuevo en
  `tasks.md` (autoría del planner).

| RF/RNF | Evidencia | Veredicto |
|---|---|---|
| RF-14 | `test_summary.py` (8) | PASS |
| RF-15 | `test_chunking.py` (6) | PASS |
| RF-16/RNF-13 | `test_embeddings.py` (8) | PASS |
| RF-17/RNF-02 | `test_index.py` (7) | PASS |

**Siguiente**: W4 — T-25…T-30 (citas, confianza, retrieve, answer, timeouts).

---

## Ola W4 (T-25…T-30) — IMPL_REVIEW (2026-11-24)

- **Veredicto**: **PASS** (sin BLOCKER ni MAJOR).
- **Evidencia**: contenedor `166 passed, 8 deselected`; cobertura `86.14 %` (≥80 %); host `148 passed, 18 failed` (deps ausentes, sin regresión en W4).

### Matriz T-xx → RF → test → resultado

| T | RF/RNF | Test / evidencia | Resultado |
|---|---|---|---|
| T-25 | RF-20 | `test_citations.py::{test_variants,test_ambiguous_basename,test_bracket_names,test_page_suffix_unverified,test_missing_source_unverified}` | PASS |
| T-26 | RF-21 | `test_confidence.py::{test_parse,test_cap_by_similarity,test_injection}` | PASS |
| T-27 | RF-18 | `test_retrieval.py::{test_threshold,test_top_k,test_no_evidence_no_llm,test_store_query_similarity}` | PASS |
| T-28 | RF-19 | `test_prompt.py::{test_snapshot,test_sanitized_context}`; `test_injection.py::test_escape_delimiter` | PASS |
| T-29 | RF-18,RF-21 | `test_answer.py::{test_result_contract,test_no_evidence_skips_llm,test_stateless_payload,test_warnings}` | PASS |
| T-30 | RNF-13,RF-16 | `test_timeouts.py::{test_retry_backoff,test_doc_budget,test_query_budget}` | PASS |

### Notas

- `IndexStore.query()` (añadido en T-27) conforma plan §2.3 y no rompe T-23/T-24; `budget` en `embedding.py` es keyword-only opcional y no toca T-22 ni el adaptador C-35.
- **Deuda para el cierre RNF-12**: `rag/config.py` en 84 % < 90 % (gate por archivo). Registrada como C-20.
- NIT: host Python 3.15 sin deps; repo sin commits (diff por inventario).

**Siguiente**: W5 — T-31…T-34 (bootstrap_models, ingest, smoke_test) + cierre de la deuda C-35 (adaptador `OllamaEmbedder`).

---

## Ola W5 (C-35 + T-31…T-34) — IMPL_REVIEW (2026-11-24)

- **Veredicto**: **FAIL** (2 MAJOR; sin BLOCKER; suite verde).
- **Evidencia**: contenedor `193 passed, 8 deselected`; cobertura `85.30 %` (≥80 %); host `18 failed/175 passed` (deps ausentes, sin regresión).

### Matriz T-xx → RF → test → resultado

| T / C | RF/RNF | Test / evidencia | Resultado |
|---|---|---|---|
| C-35 | RF-16 | `test_embeddings.py::{test_ollama_embedder_contract,test_ollama_embedder_default_client,test_embed_texts_defaults_to_ollama_embedder}` | PASS |
| T-31 | RF-05 | `test_bootstrap.py::{test_idempotent,test_model_missing,test_pull_failure,test_unreachable,test_json_contract}` | PASS |
| T-32 | RF-09 | `test_ingest_cli.py::{test_end_to_end,test_second_run_no_llm,test_json_contract,test_lock,test_only,test_only_insecure,test_no_summary,test_model_missing,test_partial_failure}` | PASS |
| T-33 | RF-23 | `test_prune.py::{test_requires_yes,test_zero_docs,test_only_conflict,test_not_mounted,test_dry_run,test_deletes_orphans}` | PASS |
| T-34 | RF-08 | `test_smoke.py::{test_checks,test_exit_codes,test_summaries_writable,test_json_contract}` | PASS |

### Hallazgos

| ID | Severidad | Hallazgo | Corrección |
|---|---|---|---|
| M1 | MAJOR | `embed_dim` no se persiste tras `--rebuild`: `ingest.py::_run_locked` llama `ensure_schema(rebuild=True)` sin `embed_dim` y pone `schema_ready=True`; `test_index.py::test_rebuild` enmascara el bug pasando `embed_dim=8` explícito. | Diferir la (re)creación al primer lote: `store.ensure_schema(rebuild=True, embed_dim=len(vectors[0]))` una vez; endurecer `_check_compatibility` para no saltarse el chequeo cuando `meta["embed_dim"]` es `None`; test de ingesta real con `--rebuild --yes`. |
| M2 | MAJOR | `OllamaEmbedder` no traduce «modelo ausente» a `ModelMissingError`: `ollama.ResponseError(404)`/`ConnectionError` caen en `except Exception` → `EmbedError` → código 5, no 3. | Capturar `ResponseError` con `status_code==404` y relanzar `ModelMissingError`; test con cliente fake que lance `ResponseError(404)`. |
| m1 | MINOR | `--dry-run` llama al LLM y escribe `sources/.summaries/*.md` (efectos colaterales). | Propagar `dry_run` a `summarize` (no escribir ni llamar al LLM) o documentar el alcance. |
| n1 | NIT | Sin baseline git. | Deuda conocida (T-01, MEMORY). |

**Corrección exigida**: M1 y M2 (bloqueantes) + m1 (propagar `dry_run`). Archivos: `rag/embedding.py`, `rag/index.py`, `scripts/ingest.py` + tests. Re-revisar W5.

---

## Ola W5 — IMPL_REVIEW ciclo 2 (2026-11-24)

- **Veredicto**: **PASS** (sin BLOCKER ni MAJOR).
- **Evidencia**: contenedor `200 passed, 8 deselected`; cobertura `85.98 %` (≥80 %); host `179 passed, 21 failed` (deps ausentes, sin regresión).
- **Cierre**: M1 (`embed_dim` persistido tras `--rebuild`, código 7 en dimensión distinta), M2 (`404→ModelMissingError→código 3`), m1 (`--dry-run` sin LLM ni escritura de resúmenes).
- **Deuda MINOR/NIT**: tests que omiten `--report` escriben `data/ingest_report.json` (higiene); docstring de `test_ingest_cli.py`; sin baseline git.

**Siguiente**: W6a — T-35…T-37 (entrypoint.sh, Dockerfile multi-stage, docker-compose.yml).

---

## Ola W6a (T-35…T-37) — IMPL_REVIEW (2026-11-24)

- **Veredicto**: **PASS** (sin BLOCKER ni MAJOR).
- **Evidencia**: contenedor `221 passed, 8 deselected`; cobertura `85.98 %` (≥80 %); `podman-compose config` OK; build real de `base` verificado (gosu 1.14, tesseract 5.3.0-2 spa/eng, `/data/chroma` chown appuser:appgroup, caché tiktoken 1 681 126 B con sha256 correcto).

| T | RF/RNF | Test / evidencia | Resultado |
|---|---|---|---|
| T-35 | RF-05, RNF-05 | `test_entrypoint.py` (6) | PASS |
| T-36 | RF-02, RNF-07 | `test_dockerfile.py` (11) + build real `base` | PASS |
| T-37 | RF-03 | `test_compose.py` (4) + `podman-compose config` | PASS |

- **Pendiente de secuencia**: el build de `source`/`test`/`runtime` requiere `.streamlit/` (T-38). No es defecto del Dockerfile.
- **Deuda MINOR**: digest de `ollama/ollama:0.40.18` validado estructuralmente (no contra registry); host Python 3.15 sin deps.

**Siguiente**: W6b — T-38 (`.streamlit/config.toml`), T-39 (CSS vía graphic-designer), T-40 (app.py shell).

---

## T-38 / T-39 — revisión (2026-11-24)

- **T-38**: **PASS** (`.streamlit/config.toml` + `tests/test_ui_theme.py`; contenedor `226 passed`). `lang` no soportado en config.toml de Streamlit 1.67 → limitación documentada; idioma `es` se declara en T-40.
- **T-39**: **PASS** (reviewer-estilo, 5 gates). El graphic-designer añadió `min-width:44px`+`min-height:44px` a los 9 selectores interactivos; `test_touch_targets` en verde (6 passed en `test_ui_theme.py`).
- **Deuda MINOR**: comentario cita «WCAG 2.5.8 AA» con 44×44, cuando 44×44 es WCAG 2.5.5 (AAA) y 2.5.8 (2.2, AA) exige 24×24; redundancia parcial `min-height` entre `.stButton > button` y `.stButton button`. No bloquean.

**Siguiente**: T-40 (app.py shell/panel + `load_css`), luego T-41…T-43 (chat/panel/errores).

---

## Bloque UI (T-40…T-43) — IMPL_REVIEW (2026-11-24)

- **Veredicto**: **PASS** (sin BLOCKER ni MAJOR).
- **Evidencia**: contenedor `241 passed, 8 deselected`; cobertura `85.98 %` (≥80 %); host `220 passed, 21 failed` (deps ausentes, sin regresión).

| T | RF/RNF | Test / evidencia | Resultado |
|---|---|---|---|
| T-40 | RF-07 | `test_app_shell.py::{test_shell,test_css_fallback}` | PASS |
| T-41 | RF-22 | `test_app_chat.py::{test_history,test_spinner_order,test_stateless,test_question_too_long}` | PASS |
| T-42 | RF-22,RF-20,RF-21 | `test_app_chat.py::{test_sources_table,test_confidence_display}` | PASS |
| T-43 | RF-22,RF-08 | `test_app_chat.py::{test_errors,test_error_recovery,test_status_errors,test_cache}` | PASS |

- **Deuda MINOR/NIT**: `last_query_id`/`config_snapshot` de §7.8 no materializados en `app.py` (deriva de doc, sin impacto); duplicación de `_is_model_missing` (app.py vs rag/embedding.py); `_distinct_sources` O(N) en primera consulta. No bloquean; se corrigen en el cierre si hay margen.

**Siguiente**: construir `rag-app:test` (runner canónico) y W7 — T-44…T-49 (docs, rutas, lockfile, perf, live, sin-red).

---

## T-36 — cierre de fixes (2026-11-24)

- **Veredicto**: **PASS** (sin BLOCKER ni MAJOR).
- **Defecto corregido 1**: `COPY app.py rag/ css/ .streamlit/ ./` aplanaba los directorios en `/app`. Fix: `COPY app.py ./` + `COPY rag ./rag/` + `COPY css ./css/` + `COPY .streamlit ./.streamlit/`.
- **Defecto corregido 2**: el comando canónico `--entrypoint pytest` (sin mount ni `python -m`) fallaba. Fix: `pythonpath = ["."]` en `pyproject.toml` y `COPY Dockerfile docker-compose.yml .gitignore .dockerignore ./` en el stage `test`.
- **Evidencia canónica**: `podman build --target test` OK; comando canónico sin mount `249 passed, 3 deselected`; cobertura `89.78 %` (≥80); `runtime` sin tests/artefactos raíz/dev/pyproject/.env.example; `ENTRYPOINT`/`CMD`/`EXPOSE` solo en runtime.
- **Deuda MINOR**: `.dockerignore` usa `__pycache__`/`*.pyc` (solo casan en la raíz del contexto); las imágenes incluyen bytecode `cpython-315` del host. Corrección `**/__pycache__` y `**/*.pyc` en T-45.

**Runner canónico**: desde ahora `rag-app:test` sustituye al ad-hoc `rag-mvp-test`.

**Siguiente**: W7a — T-44 (README/NOTICES), T-45 (rutas+contexto+fix .dockerignore), T-46 (lockfile).

---

## Ola W7a (T-44…T-46) — IMPL_REVIEW (2026-11-24)

- **Veredicto**: **PASS** (sin BLOCKER ni MAJOR).
- **Evidencia**: suite canónica `249 passed, 16 deselected`; cobertura `90 %` (≥80 %, y el comando RNF-12 con `--fail-under=90` en los 4 archivos también sale 0); contexto `2.32 MiB` < 5 MiB; `requirements.lock.txt` idéntico (diff=0) al `pip freeze` del runtime; Tesseract `5.3.0-2` registrado.

| T | RF/RNF | Test / evidencia | Resultado |
|---|---|---|---|
| T-44 | RF-06, RNF-07, RNF-11 | `test_docs.py` (7) | PASS |
| T-45 | RF-03, RF-04, RNF-01 | `test_no_host_paths.py::test_runtime_artifacts_only`, `test_build_context.py` (2) | PASS |
| T-46 | RF-01, RNF-07 | `test_packaging.py::{test_lockfile,test_imports,test_test_stage_deps}` | PASS |

- **NIT**: `fitz` deprecado (migrar a `import pymupdf`); runtime arrastra `pytest`/`onnxruntime`/`build`/`banks`/`griffe` como transitivas de los pins (bloat de imagen, RNF-04, no defecto).

**Siguiente**: W7b — T-47 (perf), T-48 (live), T-49 (sin-red). Cierre del MVP.

---

## Ola W7b (T-47…T-49) — IMPL_REVIEW (2026-11-24)

- **Veredicto**: **PASS** (sin BLOCKER ni MAJOR; 1 MINOR + NIT).
- **Evidencia**: suite canónica `252 passed, 23 deselected`; cobertura `89.78 %` (≥80 %; el gate agregado de los 4 archivos RNF-12 sale 90 %); `slow` perf `4 passed`; `live` salta limpio (3 skipped sin Ollama); sin-red `2 passed`.

| T | RF/RNF | Test / evidencia | Resultado |
|---|---|---|---|
| T-47 | RNF-03, RNF-04 | `test_perf.py` (4, slow) | PASS |
| T-48 | RF-14, RF-19 | `test_summary_retention.py`, `test_summary_language.py`, `test_injection.py` (unit PASS; live skip limpio) | PASS |
| T-49 | RNF-05, RNF-09, RF-15 | `test_no_network.py` (2) | PASS |

- **MINOR (deuda T-46)**: `test_packaging.py::test_lockfile` lleva doble marcador `host`+`slow` y falla en `-m slow` DENTRO del contenedor (el stage `test` no copia `requirements.lock.txt`). No es MAJOR (el `slow` canónico es de host y el stage canónico excluye `host`+`slow`). Corrección: quitar `slow` de los tests `host` o copiar el lockfile al stage.
- **NIT**: `fitz` deprecado; RNF-04 real (RSS) queda como paso de cierre E-07; deriva de trazabilidad §11.4 (`test_map_reduce` unit vs slow).

**Estado**: las 49 tareas (T-01…T-49) están `done` y revisadas.

**Siguiente**: cierre — fix de `test_lockfile`, revisión final RF por RF y evidencia E-07 (RSS).

---

## Cierre final — revisión RF por RF (2026-11-24)

- **Veredicto global**: **PASS** (sin BLOCKER ni MAJOR de código/tests). MVP **cerrado en código**.
- **Evidencia canónica final**: `podman build --target test` OK; suite canónica `252 passed, 23 deselected`; cobertura `89.78 %` (≥80) y gate RNF-12 (4 archivos) `90 %` (≥90); OCR `6 passed`; slow `6 passed`; live `3 skip` limpio (sin Ollama).
- **49/49 tareas `done`**; matriz RF-01…RF-23 y RNF-01…RNF-13 con evidencia en verde (detalle en handoff del reviewer de cierre).
- **Deuda cerrada**: `test_lockfile`/`test_test_stage_deps` ya no llevan `slow` (solo `host`).

### Pendientes de evidencia de entorno real (no defectos de código)

| ID | Qué | Estado |
|---|---|---|
| E-01 | `podman-compose up -d` + `smoke_test.py` | pendiente (requiere Ollama) |
| E-04 | live: retención ≥27/30 (RF-14), stopwords live (RNF-11), inyección live (RF-19) | `skip` limpio hoy; requiere `llama3.1:8b`+`nomic-embed-text` |
| E-05 | down/up persistencia (RNF-02) | pendiente |
| E-07 | RSS real (RNF-04): `podman stats`/`time -v` ≤1.5 GiB / ≤800 MiB | pendiente (hoy proxy `tracemalloc` 256 MiB) |
| E-08 | checklist manual de teclado (RNF-06) | pendiente (requiere app en vivo) |
| E-11 | validación Fedora 45 real build+up+smoke (RNF-01) | pendiente |

### Deuda MINOR/NIT restante (no bloqueante)

- `test_imports` con `host`+`slow` (intencional, imports pesados); el stage `test` no copia `requirements.lock.txt` (los tests `host` que lo leen quedan correctamente excluidos).
- `.dockerignore` `__pycache__`/`*.pyc` sin patrón recursivo → bytecode `cpython-315` del host en imágenes.
- Runtime arrastra transitivas pesadas (`pytest`/`onnxruntime`/`build`/`banks`/`griffe`) vía pins.
- `rag/config.py` 86 % individual < 90 % (gate agregado pasa; C-20).
- `fitz` deprecado; repo sin commits; `last_query_id`/`config_snapshot` de §7.8 sin materializar; `_is_model_missing` duplicado.

**Estado final**: código del MVP completo, testeado y con runner canónico autocontenido. Las 6 evidencias de entorno real quedan condicionadas a levantar Ollama + modelos.

---

## Evidencias de entorno real — progreso (2026-11-24)

- **Ollama nativo** ya corriendo en el host (127.0.0.1:11434, v0.40.14). Modelos descargados: `llama3.1:8b` (4.9 GB), `nomic-embed-text:v1.5` (274 MB, alias de `latest`), `gemma4:latest`.
- **Hallazgo E-04 (importante)**: `llama3.1:8b` corre **sin GPU** (`size_vram: 0`), a ~2.4 tok/s. Un resumen de densidad de un documento de ~1055 palabras supera los 15 min, por lo que `CHAT_TIMEOUT=120` (default) es insuficiente para CPU-only y la generación cae en `httpx.ReadTimeout` → fallback `error`. Es una limitación de entorno (CPU), no un defecto de código: en GPU 120 s es razonable. Se documenta como limitación de CPU-only y se sugiere subir `CHAT_TIMEOUT` para CPU.
- **Acción**: se relanza `test_min_90` (retención ≥27/30) en segundo plano con `CHAT_TIMEOUT=3600`; ~15-20 min por documento.

### E-04 — retención live (CERRADO, parcial)

- `tests/test_summary_retention.py::test_min_90` → **PASS** (`1 passed in 1878.27s`, ~31 min) contra `llama3.1:8b` real en CPU (2.4 tok/s).
- **Retención ≥27/30 hechos (≥90 %)** verificada de extremo a extremo: resumen real de los 3 documentos de `summary_eval` con el prompt v1 congelado y normalización §7.4.3. Cierra la decisión D-02.
- `tests/test_summary_language.py::test_spanish_ratio_live` → **PASS** (stopwords en español del resumen real).
- `tests/test_injection.py::test_injection_live` → primer intento **FAIL por bug de aserción** (no de código): la aserción `all("[[CONFIANZA" not in prompt)` era demasiado amplia porque el prompt maestro (regla 6) usa legítimamente `[[CONFIANZA: Alta|Media|Baja]]`; `sanitize_chunks`→`strip_markers` sí elimina el marcador inyectado del documento (cubierto por `test_escape_delimiter`). Se corrigió la aserción a `"[[CONFIANZA: Alta]]"` (marcador inyectado exacto) y tras reconstruir la imagen → **PASS** (`1 passed in 8.97s`).

**E-04 CERRADO completo**: retención ≥27/30 (PASS), stopwords (PASS), inyección (PASS).

### E-01 / E-11 — stack contenerizado (progreso 2026-12-11)

- `podman-compose up -d` (ollama contenedor + rag-app) **arranca correctamente**: descarga `llama3.1:8b` (4.92 GB) + `nomic-embed-text:v1.5` (0.27 GB) al volumen `ollama_models`; Streamlit sirve en 8501.
- `smoke_test.py` → **pasa todo excepto «índice vacío»** (exit 4, esperado antes de ingestar).
- `ingest.py` → **exit 7 (EXIT_INCOMPATIBLE)** por el bug BUG-3 (abajo).

### Bugs detectados por la prueba E2E (y su estado)

| ID | Bug | Estado |
|---|---|---|
| BUG-1 | `entrypoint.sh` invocaba `python scripts/bootstrap_models.py` (forma archivo) → `ModuleNotFoundError: rag` | **CORREGIDO** (`python -m scripts.bootstrap_models` + test). |
| BUG-2 | `TAGS_TIMEOUT=5` se usaba como timeout del `pull()` de ~5 GB → `timed out` | **CORREGIDO** (`PULL_TIMEOUT=3600` + test). |
| BUG-3 | `app.py:161` llama `store.ensure_schema()` **sin `embed_dim`** en el arranque → crea la colección Chroma sin `embed_dim`; luego `ingest` llama `ensure_schema(embed_dim=768)` y lanza `SchemaMismatchError`. | **PENDIENTE** (ver corrección esperada). |

**Corrección esperada de BUG-3**: la app (ruta de consulta) no debe **crear** la colección sin `embed_dim`. Añadir a `rag/index.py::ensure_schema` un parámetro `readonly` (o equivalente) que, si la colección no existe, NO la cree (devuelve estado «índice vacío»); la app usa `readonly=True`, la ingesta sigue creando con `embed_dim`. Alternativa: `_cached_store` no llama a `ensure_schema` y el motor de consulta tolera colección inexistente como «índice vacío». Verificar con `test_app_shell.py`/`test_app_chat.py` y un test nuevo de «no crear colección en arranque».

### Cierre de BUG-3 y evidencias E-01/E-05/E-11 (2026-12-11)

- **BUG-3 CORREGIDO**: `rag/index.py::ensure_schema` gana `readonly: bool = False` (no crea la colección si falta; la validación de compatibilidad queda en la ingesta). `app.py::_cached_store` y `scripts/smoke_test.py::_check_index` usan `readonly=True`. Test nuevo `test_ensure_schema_readonly_does_not_create`. Suite canónica `254 passed`.
- **Nota**: la imagen `runtime` necesitó `podman-compose build --no-cache` (la caché de podman no invalidaba el `COPY rag/`).
- **E-01 CERRADO**: `podman-compose up -d` arranca el stack (ollama contenedor + rag-app); `smoke_test.py` → **exit 0** (config, ollama, modelos, sources, summaries, índice=1 chunk, tiktoken, tesseract).
- **E-05 CERRADO**: `down` → `up` conserva el índice (`embed_dim=768`, `count=1` en el volumen `chroma_data`).
- **E-11 CERRADO**: build + up + smoke sobre **Fedora 45 (host real)** con `podman-compose 1.6.0`.

**Estado final de evidencias de entorno real**: E-01, E-04, E-05, E-07, E-11 **CERRADAS**. E-08 (checklist manual de teclado) pendiente de verificación humana en navegador (los tests `test_ui_theme.py` ya cubren foco visible, 44×44, contraste y movimiento reducido).

---

## Cierre de deuda MINOR/NIT (2026-12-24, commit `e6f7b89`)

- Deduplicado `_is_model_missing` → `is_model_missing` público en `rag/embedding.py`; `app.py` lo importa.
- Higiene de tests: `--report` a `tmp_path` en `test_ingest_cli.py`/`test_prune.py` (no se ensucia `data/`).
- `README.md`: nota `CHAT_TIMEOUT` para CPU-only (~2.4 tok/s; recomendar 600–3600 vía `.env`).
- `css/style.css`: cita WCAG corregida (44×44 = 2.5.5 AAA; excede 2.5.8 AA 24×24).
- Suite canónica final: `254 passed, 23 deselected`. Push a `origin/main`.

**Deuda aceptada (no bloqueante)**: `rag/config.py` 86 % individual (gate agregado RNF-12 pasa), bloat de imagen por transitivas, `last_query_id`/`config_snapshot` de §7.8 sin materializar (el cache key `Config` frozen ya invalida). E-08 (teclado) es la única evidencia pendiente, requiere navegador.

### E-07 — RSS y privilege drop (CERRADO)

- `podman run` del `runtime` contra Ollama nativo (`SKIP_MODEL_BOOTSTRAP=true`, `--network host`): arranca Streamlit en 8501 (HTTP 200, health OK).
- **RSS en reposo ~61 MB** (VmRSS 63 032 kB; `podman stats` MEM 51.25 MB) → muy por debajo del objetivo ≤800 MiB de RNF-04.
- **Privilege drop confirmado**: PID 1 = `streamlit`, UID 1000/GID 1000 (`appuser:appgroup`), arrancado vía `gosu` (RNF-05).
- Contenedor `rag-app-rss` detenido y eliminado tras la medición.

---

## BUG-4 — página ilegible aborta el documento entero (2026-12-24, ABIERTO)

Detectado al ingerir `sources/MF1UF2 Manual Completo.pdf` (192 páginas con texto embebido):

- La página 1 es portada con 26 caracteres (`"5G TECNOLOGÍA Y SERVICIOS"`) < `PDF_TEXT_THRESHOLD=50` → `_extract_pdf` intenta OCR → OCR < 50 → `_run_ocr` lanza `ExtractError("pagina_ilegible")`.
- `scripts/ingest.py` marca el **documento** como `failed` (0 chunks) y sale 5, perdiendo las 191 páginas válidas.
- **Desviación de la spec 001**: RF-12 («página ilegible se reporta como fallo de página, no como documento vacío»), RNF-10 («…sin tumbar el lote») y §5.1.2 («Fallo de página reportado»). El test `test_extract_pdf.py::test_unreadable_page` se llama "fallo de página" pero exige `ExtractError`.

**Corrección esperada**: una página ilegible se registra como fallo de página (log + `pages_failed`/`failed_pages`) y el documento continúa con las páginas válidas; si **todas** las páginas fallan, el documento falla. Aplica también a imágenes/TIFF multipágina. Se abre `specs/002-paginas-ilegibles/` para el flujo SDD.

### T-55 — Deuda C-20 cerrada (2026-12-24)

- Añadidos tests en `tests/test_config.py` (64 tests, todos pass) para cubrir ramas críticas de `rag/config.py` sin modificar el archivo.
- **Resultado**: comando canónico de RNF-12/18 pasa de 89 % a **91 %** (4 módulos: `config 88 %`, `citations 100 %`, `confidence 100 %`, `chunking 96 %`; total 91 %).
- La deuda C-20 (fijada en review 001 como "90 %") quedó cerrada con tests-only, respetando RNF-16 (sin tocar `rag/config.py`).
- Dependencias: T-55→T-53; T-54 (verificación integral) re-ejecutada y verde.

**Deuda aceptada (no bloqueante)**: `rag/config.py` 88 % individual (gate agregado RNF-12/18 pasa al 91 % sobre 4 módulos), bloat de imagen por transitivas, `last_query_id`/`config_snapshot` de §7.8 sin materializar (el cache key `Config` frozen ya invalida). E-08 (teclado) es la única evidencia pendiente, requiere navegador.
