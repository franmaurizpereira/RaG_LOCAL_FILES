# CONSTITUTION — Principios inamovibles del proyecto

> Autoridad máxima del proyecto. Ningún agente puede modificar este archivo.
> Solo el usuario puede cambiarlo de forma explícita y justificada.
> Si una tarea entra en conflicto con un artículo, el agente se detiene y avisa al coordinator.

## 1. Local-first y privacidad

Todo el procesamiento (LLM, embeddings, OCR, indexación) ocurre en el host. Ningún documento, fragmento, consulta o metadato se envía a servicios externos. No se añaden APIs de terceros ni telemetría sin aprobación explícita del usuario.

## 2. Cero secretos en el repositorio

No se versionan claves, tokens, contraseñas ni archivos `.env`. Solo se admite `.env.example` con valores ficticios. Si se detecta un secreto, el agente se detiene, lo reporta y no lo reproduce en logs.

## 3. Portabilidad

La aplicación debe funcionar en Debian, Ubuntu, Fedora y Arch mediante contenedores, con Podman y Docker. Nada depende de rutas absolutas del host, paquetes del sistema no declarados ni configuración manual fuera de los artefactos del repositorio.

## 4. CPU-first

El despliegue por defecto funciona sin GPU. Cualquier aceleración es opcional, aislada en un override y nunca un requisito.

## 5. Reproducibilidad

Las dependencias de Python están pinneadas. Los builds son deterministas y no descargan código arbitrario en tiempo de ejecución.

## 6. Fuente única de verdad para la conexión

La URL de Ollama proviene de `OLLAMA_BASE_URL`. Dentro de Compose es `http://ollama:11434`; nunca `localhost`.

## 7. Respuestas ancladas al contexto

El LLM responde únicamente con el contexto recuperado. Cada afirmación se cita con `[Fuente: archivo]`. Si no hay evidencia, debe decir que no encuentra la información. Prohibido inventar, completar o extrapolar.

## 8. Tests antes que código

Ninguna tarea se marca como terminada sin una prueba que falle antes y pase después. Los reviewers validan la evidencia; nada se aprueba en rojo.

## 9. Separación de deberes

Planner planifica, implementer implementa, reviewer y reviewer-estilo solo leen y emiten veredictos. Ningún agente revisa su propio trabajo.

## 10. Accesibilidad

Toda interfaz y hoja de estilos cumple WCAG 2.1 AA: contraste suficiente, foco visible, navegación por teclado, movimiento reducido y objetivos táctiles adecuados.

## 11. Nada destructivo sin aprobación

Prohibido borrar datos, volúmenes, ramas o archivos del usuario sin confirmación explícita. `rm -rf`, `podman system prune` y equivalentes requieren autorización.

## 12. Diff mínimo y cero scope creep

Cada cambio se limita a la tarea asignada. No se reformatea código ajeno, no se actualizan dependencias ni se "mejoran" áreas no solicitadas.

## 13. Memoria sin secretos

`MEMORY.md` es operativa, breve (≤50 líneas) y no contiene secretos ni datos personales. Las reglas permanentes se promueven a `AGENTS.md`.

## 14. Gobernanza

Ante conflicto entre este documento, `AGENTS.md`, un rol o una tarea, prevalece este documento. Ante ambigüedad, se detiene el flujo y se consulta al usuario.
