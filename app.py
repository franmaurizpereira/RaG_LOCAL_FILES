"""Punto de entrada de la aplicación RAG local (chat, panel y errores; T-40…T-43).

Monta el sistema visual y la estructura de doble panel: chat a la izquierda y
metadatos a la derecha, con sidebar de estado, comando de ingesta y diagnóstico.

- T-40: shell, `load_css` con `st.html` y fallback (RF-07, §7.8-§7.9).
- T-41: chat con historial limitado, rechazo de pregunta larga, spinner antes
  del motor y chat stateless (RF-22).
- T-42: panel derecho con confianza, tabla de fuentes por archivo, modelos y
  estadísticas del índice (RF-20, RF-21, RF-22).
- T-43: estados de error accionables y `@st.cache_resource` (RF-08, RF-22).

El motor de consulta es inyectable (`build_engine`) y la app usa por defecto
recursos cacheados que los tests sustituyen con fakes vía `st.session_state`.
"""

from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from rag.answer import answer
from rag.config import ConfigError, load_config
from rag.discovery import (
    STATE_EMPTY,
    STATE_MISSING,
    STATE_NOT_MOUNTED,
    discover,
)
from rag.embedding import EmbedError, ModelMissingError, OllamaEmbedder
from rag.index import IndexStore

APP_DIR = Path(__file__).resolve().parent
CSS_PATH = APP_DIR / "css" / "style.css"

# Comando de ingesta sugerido (RF-07, §7.8). Sin botón de reindexar en el MVP
# (RF-24, fase 2): solo se muestra el comando.
INGEST_COMMAND = "python -m scripts.ingest --json"

# Comando de diagnóstico mínimo (smoke test).
DIAG_COMMAND = "python -m scripts.smoke_test --json"


# --------------------------------------------------------------------------- #
# Estados de error accionables (T-43, RF-22, §7.8)
# --------------------------------------------------------------------------- #

ERROR_ACTIONS: dict[str, tuple[str, str]] = {
    "ollama": (
        "Ollama no disponible",
        "revisa OLLAMA_BASE_URL y arranca el servicio ollama",
    ),
    "modelo": (
        "Modelo ausente",
        "ejecuta scripts/bootstrap_models.py para descargar los modelos",
    ),
    "indice_vacio": (
        "Índice vacío",
        "ejecuta python -m scripts.ingest --json para indexar los documentos",
    ),
    "indice": (
        "Error del índice",
        "revisa CHROMA_DIR y reconstruye el índice si hace falta",
    ),
    "sources_no_montado": (
        "sources/ no está montado",
        "monta el directorio sources o usa SOURCES_MOUNT_REQUIRED=false",
    ),
    "sources_vacio": (
        "Sin documentos",
        "copia documentos en sources/ y ejecuta la ingesta",
    ),
    "summaries_no_escribible": (
        "sources/.summaries no escribible",
        "revisa los permisos del directorio de resúmenes",
    ),
    "generico": (
        "Error",
        "revisa los logs para más detalle",
    ),
}

CONFIDENCE_ICONS = {"Alta": "✅", "Media": "⚠️", "Baja": "❌"}


class EngineError(Exception):
    """Error accionable del motor de consulta (RF-22, T-43)."""

    def __init__(self, kind: str, message: str = "") -> None:
        self.kind = kind
        self.title, self.action = ERROR_ACTIONS.get(kind, ERROR_ACTIONS["generico"])
        self.message = message
        super().__init__(message or self.title)


class OllamaUnavailable(Exception):
    """Ollama no responde a la consulta (RF-22, T-43)."""


def load_css(path: Path = CSS_PATH) -> None:
    """Inyecta la hoja de estilos con `st.html` y fallback a `st.markdown`.

    Si el archivo no existe o está vacío, no inyecta nada y no falla (RF-07).
    """
    if not path.is_file():
        return
    css = path.read_text(encoding="utf-8").strip()
    if not css:
        return
    style = f"<style>{css}</style>"
    if hasattr(st, "html"):
        st.html(style)
    else:
        st.markdown(style, unsafe_allow_html=True)


# --------------------------------------------------------------------------- #
# Motor de consulta inyectable (T-41…T-43, RF-22)
# --------------------------------------------------------------------------- #


def _is_model_missing(exc: BaseException) -> bool:
    """Detecta «modelo ausente» en una excepción del cliente Ollama."""
    if getattr(exc, "status_code", None) == 404:
        return True
    message = str(exc).lower()
    return "not found" in message or "model not found" in message


def _default_chat_client(cfg):
    """Cliente de chat real sobre Ollama `/api/chat` (lazy; RF-22)."""
    import ollama

    client = ollama.Client(host=cfg.ollama_base_url, timeout=cfg.chat_timeout)

    def chat(prompt: str) -> str:
        try:
            response = client.chat(
                model=cfg.chat_model,
                messages=[{"role": "user", "content": prompt}],
                options={"temperature": cfg.llm_temperature, "seed": cfg.llm_seed},
            )
        except Exception as exc:
            if _is_model_missing(exc):
                raise ModelMissingError(
                    f"modelo de chat ausente: {cfg.chat_model}"
                ) from exc
            raise OllamaUnavailable(str(exc)) from exc
        return response["message"]["content"]

    return chat


@st.cache_resource
def _cached_store(cfg):
    """Índice persistente (Chroma) construido una única vez por configuración."""
    constructor = st.session_state.get("_store_constructor", IndexStore)
    store = constructor(cfg)
    store.ensure_schema(readonly=True)
    return store


@st.cache_resource
def _cached_chat(cfg):
    """Cliente de chat construido una única vez por configuración."""
    constructor = st.session_state.get("_chat_constructor")
    if constructor is None:
        return _default_chat_client(cfg)
    return constructor(cfg)


@st.cache_resource
def _cached_embedder(cfg):
    """Cliente de embeddings construido una única vez por configuración."""
    constructor = st.session_state.get("_embedder_constructor", OllamaEmbedder)
    return constructor(cfg)


def build_engine(cfg, *, embedder=None, store=None, chat=None):
    """Construye el motor de consulta (callable `question -> AnswerResult`).

    ``store``, ``chat`` y ``embedder`` son inyectables; por defecto usan los
    recursos cacheados de la app. El motor traduce los fallos a `EngineError`
    accionables y rechaza el índice vacío sin invocar al LLM (RF-18, RF-22).
    """
    if store is None:
        store = _cached_store(cfg)
    if chat is None:
        chat = _cached_chat(cfg)
    if embedder is None:
        embedder = _cached_embedder(cfg)
    return _make_engine(cfg, store=store, chat=chat, embedder=embedder)


def _make_engine(cfg, *, store, chat, embedder):
    """Cierra el motor sobre recursos ya resueltos (sin E/S en esta fase)."""

    def engine(question: str):
        try:
            empty = store.count() == 0
        except EngineError:
            raise
        except Exception as exc:  # pragma: no cover - defensivo
            raise EngineError("indice", str(exc)) from exc
        if empty:
            raise EngineError("indice_vacio")
        try:
            return answer(question, cfg, store, chat, embedder)
        except EngineError:
            raise
        except ModelMissingError as exc:
            raise EngineError("modelo", str(exc)) from exc
        except EmbedError as exc:
            kind = "modelo" if exc.cause == "modelo" else "ollama"
            raise EngineError(kind, str(exc)) from exc
        except OllamaUnavailable as exc:
            raise EngineError("ollama", str(exc)) from exc
        except (ConnectionError, OSError) as exc:
            raise EngineError("ollama", str(exc)) from exc
        except Exception as exc:  # pragma: no cover - red de seguridad
            raise EngineError("generico", str(exc)) from exc

    return engine


# --------------------------------------------------------------------------- #
# Configuración y estado del entorno (T-43, RF-08)
# --------------------------------------------------------------------------- #


def _load_cfg():
    """Carga la configuración sin tumbar la UI (RF-22).

    Devuelve `(cfg, config_error, mount_warning)`. Si `sources` no está montado
    dentro del contenedor, se tolera como aviso (la UI no debe caerse).
    """
    env = dict(os.environ)
    try:
        return load_config(env), None, None
    except ConfigError as exc:
        if any("no está montado" in error for error in exc.errors):
            env["SOURCES_MOUNT_REQUIRED"] = "false"
            try:
                cfg = load_config(env)
            except ConfigError as relaxed:
                return None, relaxed, None
            return cfg, None, (
                "sources/ no está montado; monta el directorio o usa "
                "SOURCES_MOUNT_REQUIRED=false en desarrollo local"
            )
        return None, exc, None


def _is_writable(path: Path) -> bool:
    try:
        return os.access(str(path), os.W_OK)
    except OSError:  # pragma: no cover - defensivo
        return False


def _default_status(cfg):
    """Sondea sources y resúmenes sin red (inyectable en tests, RF-08)."""
    status: dict = {"sources": None, "summaries": None, "files": []}
    if cfg is None:
        return status
    try:
        discovery = discover(cfg)
    except Exception as exc:  # pragma: no cover - defensivo
        status["sources"] = (
            "error",
            f"no se pudo explorar sources: {exc}",
            "revisa SOURCES_DIR",
        )
        return status
    if discovery.state == STATE_NOT_MOUNTED:
        status["sources"] = (
            "not_mounted",
            "sources/ no está montado",
            "monta sources o usa SOURCES_MOUNT_REQUIRED=false",
        )
    elif discovery.state == STATE_MISSING:
        status["sources"] = (
            "missing",
            "SOURCES_DIR no existe",
            "crea el directorio sources/",
        )
    elif discovery.state == STATE_EMPTY:
        status["sources"] = (
            "empty",
            "no hay documentos en sources/",
            "copia documentos y ejecuta la ingesta",
        )
    else:
        status["sources"] = ("ok", f"{len(discovery.documents)} documentos", "")
        status["files"] = [
            {"source": failure.source, "cause": failure.cause}
            for failure in discovery.failures
        ]
    if not _is_writable(cfg.summaries_dir):
        status["summaries"] = (
            "no_escribible",
            "sources/.summaries no escribible",
            "revisa los permisos del directorio de resúmenes",
        )
    return status


def get_status(cfg):
    """Estado del entorno; los tests inyectan `st.session_state["_status"]`."""
    override = st.session_state.get("_status")
    if override is not None:
        return override
    return _default_status(cfg)


def _distinct_sources(store) -> int:
    collection = getattr(store, "collection", None)
    if collection is None:
        return 0
    result = collection.get(include=["metadatas"])
    metadatas = result.get("metadatas") or []
    return len({m.get("source") for m in metadatas if m.get("source")})


def _stash_index_stats(cfg) -> None:
    """Cachea (documentos, chunks) tras la primera consulta (T-42)."""
    if st.session_state.get("_index_stats") is not None:
        return
    try:
        store = _cached_store(cfg)
        st.session_state["_index_stats"] = (_distinct_sources(store), store.count())
    except Exception:  # pragma: no cover - defensivo
        st.session_state["_index_stats"] = None


# --------------------------------------------------------------------------- #
# Historial y chat (T-41, RF-22)
# --------------------------------------------------------------------------- #


def _trim_history(cfg) -> None:
    messages = st.session_state.setdefault("messages", [])
    if cfg is None:
        return
    limit = int(cfg.max_history_messages)
    if len(messages) > limit:
        st.session_state["messages"] = messages[-limit:]


def _append_message(role: str, text: str, **extra) -> None:
    messages = st.session_state.setdefault("messages", [])
    messages.append({"role": role, "text": text, **extra})
    st.session_state["messages"] = messages


def _append_result(result) -> None:
    _append_message(
        "assistant",
        result.text,
        citations=result.citations,
        confidence_model=result.confidence_model,
        confidence_final=result.confidence_final,
        confidence_reason=result.confidence_reason,
        warnings=list(result.warnings),
        sources=result.sources,
    )


def _as_engine_error(exc: BaseException) -> EngineError:
    """Normaliza una excepción al contrato accionable `EngineError`.

    Acepta tanto `EngineError` como cualquier excepción inyectada por tests que
    exponga `kind`, `title` y `action` (duck typing): `AppTest.from_file` ejecuta
    `app.py` como `__main__`, por lo que las clases de los fakes no coinciden
    con las del módulo importado.
    """
    if isinstance(exc, EngineError):
        return exc
    if getattr(exc, "kind", None) in ERROR_ACTIONS:
        return exc  # type: ignore[return-value]  # contrato compatible
    return EngineError("generico", str(exc))


def _append_error(exc: EngineError) -> None:
    _append_message(
        "assistant",
        "",
        error={"kind": exc.kind, "title": exc.title, "action": exc.action},
    )


def _render_history(cfg) -> None:
    _trim_history(cfg)
    messages = st.session_state.get("messages", [])
    if not messages:
        with st.chat_message("assistant"):
            st.markdown("Escribe tu pregunta sobre los documentos indexados.")
        return
    for message in messages:
        role = message.get("role", "assistant")
        with st.chat_message(role):
            if message.get("error"):
                error = message["error"]
                st.error(f"{error['title']} — {error['action']}")
            else:
                st.markdown(message.get("text", ""))


def _handle_question(cfg, question: str) -> None:
    """Procesa una pregunta: límites, spinner antes del motor y chat stateless."""
    if len(question) > int(cfg.max_question_chars):
        st.warning(
            f"La pregunta supera el límite de {cfg.max_question_chars} "
            f"caracteres ({len(question)}). Acórtala e inténtalo de nuevo."
        )
        return
    _append_message("user", question)
    with st.chat_message("user"):
        st.markdown(question)

    engine = st.session_state.get("_engine")
    is_default = engine is None
    try:
        if is_default:
            engine = build_engine(cfg)
        with st.spinner("Consultando los documentos…"):
            result = engine(question)
    except Exception as exc:  # red de seguridad: sin tracebacks en la UI
        err = _as_engine_error(exc)
        _append_error(err)
        with st.chat_message("assistant"):
            st.error(f"{err.title} — {err.action}")
        return

    _append_result(result)
    with st.chat_message("assistant"):
        st.markdown(result.text)
    st.session_state["last_result"] = result
    if is_default:
        _stash_index_stats(cfg)


def _render_chat(cfg, config_error) -> None:
    st.subheader("Chat")
    _render_history(cfg)
    question = st.chat_input("Escribe tu pregunta…")
    if question is None:
        return
    if config_error is not None:
        st.error(
            "No se puede responder: la configuración es inválida. "
            "Revisa las variables de entorno."
        )
        return
    _handle_question(cfg, question)


# --------------------------------------------------------------------------- #
# Panel derecho (T-42, RF-20/RF-21/RF-22)
# --------------------------------------------------------------------------- #


def _render_confidence(result) -> None:
    st.markdown("### Confianza")
    icon = CONFIDENCE_ICONS.get(result.confidence_final, "❓")
    st.markdown(f"{icon} {result.confidence_final}")
    st.markdown(f"*Declarada por el modelo: {result.confidence_model}*")
    if result.confidence_reason == "tope_por_similitud":
        st.markdown("Degradada a Media por similitud insuficiente de los fragmentos.")


def _render_sources(result) -> None:
    st.markdown("### Fuentes")
    if not result.sources:
        st.markdown("Sin fuentes verificadas.")
        return
    rows = [
        {
            "Archivo": source.source,
            "Fragmentos": source.chunks,
            "Score máx.": round(source.max_score, 3),
        }
        for source in result.sources
    ]
    st.dataframe(rows, hide_index=True)


def _render_warnings(result) -> None:
    st.markdown("### Advertencias")
    for warning in result.warnings:
        st.warning(warning)


def _render_meta(cfg) -> None:
    st.subheader("Metadatos")
    last = st.session_state.get("last_result")
    if last is not None:
        _render_confidence(last)
        _render_sources(last)
        if last.warnings:
            _render_warnings(last)
    else:
        st.markdown("*Realiza una consulta para ver citas y confianza.*")

    st.markdown("### Modelos activos")
    if cfg is not None:
        st.markdown(f"- Chat: `{cfg.chat_model}`")
        st.markdown(f"- Embeddings: `{cfg.embed_model}`")
    else:
        st.markdown("- —")

    st.markdown("### Índice")
    stats = st.session_state.get("_index_stats")
    if stats:
        documents, chunks = stats
        st.metric("Documentos indexados", documents)
        st.metric("Fragmentos", chunks)
    else:
        st.metric("Documentos indexados", "—")
        st.metric("Fragmentos", "—")


# --------------------------------------------------------------------------- #
# Sidebar (T-40, RF-07/RF-22)
# --------------------------------------------------------------------------- #


def _render_sidebar(cfg, status, config_error, mount_warning) -> None:
    with st.sidebar:
        st.markdown("### Estado del sistema")
        if config_error is not None:
            st.error("Configuración inválida")
            for error in config_error.errors:
                st.markdown(f"- {error}")
        if mount_warning:
            st.warning(mount_warning)
        sources = status.get("sources")
        if sources:
            state, message, action = sources
            if state in ("not_mounted", "missing", "empty", "error"):
                st.warning(f"{message} — {action}")
            else:
                st.markdown(f"- Sources: {message}")
        summaries = status.get("summaries")
        if summaries:
            state, message, action = summaries
            if state == "no_escribible":
                st.warning(f"{message} — {action}")
        files = status.get("files") or []
        if files:
            with st.expander("Fallos por archivo"):
                for failure in files:
                    st.markdown(f"- `{failure['source']}`: {failure['cause']}")

        st.markdown("### Ingesta")
        st.code(INGEST_COMMAND, language="bash")

        st.markdown("### Diagnóstico")
        st.markdown("Ejecuta el smoke test para el diagnóstico completo:")
        st.code(DIAG_COMMAND, language="bash")


def main() -> None:
    st.set_page_config(page_title="RAG local", page_icon="📚", layout="wide")
    load_css()

    st.title("RAG local")
    cfg, config_error, mount_warning = _load_cfg()
    status = get_status(cfg)

    _render_sidebar(cfg, status, config_error, mount_warning)

    chat_col, meta_col = st.columns([2, 1], gap="large", width="stretch")
    with chat_col:
        _render_chat(cfg, config_error)
    with meta_col:
        _render_meta(cfg)


if __name__ == "__main__":
    main()
