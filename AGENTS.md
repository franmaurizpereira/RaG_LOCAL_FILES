# AGENTS.md — Contrato compartido

> Léelo completo antes de actuar. Si una tarea entra en conflicto con este archivo,
> detente y avisa al coordinator.

## 0. Orden de lectura obligatorio

1. `CONSTITUTION.md` — autoridad máxima.
2. `AGENTS.md` — este contrato.
3. Tu archivo de rol en `.opencode/agents/`.
4. La spec, el plan y la tarea asignada en `specs/<NNN-slug>/`.
5. `MEMORY.md` — estado operativo.

## 1. Jerarquía normativa

`CONSTITUTION.md` > `AGENTS.md` > rol > tarea.

Ningún agente modifica `CONSTITUTION.md`, `AGENTS.md` ni `.opencode/**`. Solo el
coordinator actualiza `MEMORY.md` y los artefactos que le corresponden.

## 2. Contexto del proyecto

Aplicación RAG local en Python/Streamlit sobre Ollama y ChromaDB, contenerizada
para Linux (Podman/Docker).

- Documentos fuente en `sources/` (PDF, DOCX, TXT, MD e imágenes).
- Resúmenes de densidad en `sources/.summaries/`.
- Índice vectorial persistente en ChromaDB.
- Modelos locales: `llama3.1:8b` (chat), `nomic-embed-text` (embeddings) y
  `llava:7b` opcional (visión). OCR con Tesseract `spa+eng` y PyMuPDF.
- Interfaz: chat a la izquierda, metadatos y confianza a la derecha.
- Respuestas con citas `[Fuente: archivo]` y confianza Alta/Media/Baja.

## 3. Comandos de referencia

```bash
podman-compose build          # construir imagen
podman-compose up -d          # levantar ollama + rag-app
podman-compose logs -f        # logs
podman-compose down           # detener (sin borrar volúmenes)
pytest -q                     # tests
streamlit run app.py          # ejecución local sin contenedor
```

Acceso: <http://localhost:8501> — Ollama: `http://ollama:11434` dentro de Compose.

## 4. Propiedad de archivos

| Ruta | Propietario | Resto de agentes |
|---|---|---|
| `CONSTITUTION.md`, `AGENTS.md`, `.opencode/**` | usuario | solo lectura |
| `MEMORY.md` | coordinator | solo lectura |
| `specs/**/spec.md`, `plan.md`, `tasks.md` | planner | lectura |
| `specs/**/review.md`, estado en `tasks.md` | coordinator | lectura |
| `app.py`, `scripts/**`, `tests/**`, `requirements.txt`, `Dockerfile`, `docker-compose.yml`, `.env.example`, `.dockerignore`, `.streamlit/**`, `README.md` | implementer | lectura |
| `css/style.css` | graphic-designer | lectura |
| `sources/**` | usuario | la app solo escribe en `sources/.summaries/` |

Regla: un agente nunca escribe en rutas de otro propietario. Si necesita un cambio
allí, lo reporta al coordinator.

## 5. Flujo SDD y artefactos

```text
INTAKE → SPEC → CLARIFY → PLAN → TASKS → IMPLEMENT → REVIEW → VISUAL → CLOSE
```

```text
specs/<NNN-slug>/
├── spec.md      # RF-xx, RNF-xx, criterios de aceptación, fuera de alcance
├── plan.md      # arquitectura, archivos, orden, tests, riesgos
├── tasks.md     # T-xx con dependencias, archivos, test y estado
└── review.md    # hallazgos y veredictos del reviewer
```

Identificadores: `RF-xx` funcional, `RNF-xx` no funcional, `T-xx` tarea.
Toda `RF` debe poder rastrearse hasta una tarea y una evidencia de test.

## 6. Protocolo de handoff

Cada subagente termina con este bloque, sin texto adicional fuera de él:

```yaml
HANDOFF:
  from: <agente>
  to: coordinator
  phase: <spec|clarify|plan|tasks|implement|review|visual>
  task: <T-xx o N/A>
  status: ready | blocked | fail
  artifacts: [rutas]
  evidence: "comandos ejecutados y resultado"
  decisions: [decisiones tomadas]
  open_questions: [preguntas]
  next: <siguiente paso sugerido>
```

El coordinator es el único que decide el siguiente paso y transmite contexto:
los subagentes arrancan sin memoria, así que cada invocación debe incluir spec,
plan, tarea, restricciones y evidencia previa.

## 7. Reglas de parada

El agente se detiene y avisa al coordinator si:

- La tarea contradice `CONSTITUTION.md` o `AGENTS.md`.
- Hay una ambigüedad que impide implementar o verificar.
- Necesita escribir fuera de su propiedad.
- Detecta un secreto o una operación destructiva.
- Acumula dos ciclos consecutivos de tests en rojo.
- El alcance crece más allá de la tarea asignada.

## 8. Definition of Done

- Test de aceptación escrito antes de la implementación y en verde.
- Suite completa en verde y sin warnings nuevos.
- Sin secretos, sin rutas absolutas del host, sin dependencias sin pinear.
- Documentación o comentarios solo donde aportan.
- Diff mínimo, limitado a la tarea.
- Evidencia registrada en el handoff.

## 9. Memoria operativa

`MEMORY.md` resume estado, decisiones, preguntas abiertas y problemas conocidos.
Máximo ~50 líneas. Sin secretos. Si una decisión se vuelve permanente, se mueve a
este archivo y se elimina de la memoria.

## 10. Comunicación

- Idioma: español.
- Formato: hechos, rutas y evidencia; sin relleno.
- Los reviewers no proponen parches aplicados: describen el fallo y la corrección
  esperada.
- Nunca se afirma que algo funciona sin el comando o la prueba que lo demuestra.

## 11. Resolución de conflictos

Si dos instrucciones chocan, prevalece el orden de jerarquía. Si el conflicto
persiste, el agente no improvisa: se detiene y lo eleva al coordinator, que
decide o consulta al usuario.
