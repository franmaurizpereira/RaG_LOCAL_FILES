"""Tests de la UI de chat, panel y errores (T-41…T-43; RF-22, RF-20, RF-21, RF-08).

Cubren el chat con historial limitado, el spinner previo al motor, el chat
stateless, el panel de confianza y fuentes, los estados de error accionables y
el caché de recursos (`@st.cache_resource`). Los tests inyectan un motor fake en
`st.session_state["_engine"]` para no tocar red, Ollama ni Chroma.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import app
import rag

ROOT = Path(__file__).resolve().parents[1]
APP_PATH = ROOT / "app.py"

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Aísla el entorno: configuración válida con rutas efímeras por test."""
    monkeypatch.setenv("SOURCES_MOUNT_REQUIRED", "false")
    monkeypatch.setenv("SOURCES_DIR", str(tmp_path / "sources"))
    monkeypatch.setenv("CHROMA_DIR", str(tmp_path / "chroma"))


def _new_app() -> AppTest:
    at = AppTest.from_file(str(APP_PATH), default_timeout=20)
    at.run()
    return at


def _result(
    text: str = "Respuesta [Fuente: notas.md]",
    confidence: str = "Alta",
    sources: list[rag.SourceStat] | None = None,
    warnings: list[str] | None = None,
    no_evidence: bool = False,
) -> rag.AnswerResult:
    return rag.AnswerResult(
        text=text,
        citations=rag.CitationReport(verified=["notas.md"], unverified=[]),
        confidence_model=confidence,
        confidence_final=confidence,
        confidence_reason="sin_ajuste",
        warnings=warnings or [],
        sources=sources or [rag.SourceStat(source="notas.md", chunks=1, max_score=0.8)],
        no_evidence=no_evidence,
    )


# --------------------------------------------------------------------------- #
# T-41 — chat (RF-22)
# --------------------------------------------------------------------------- #


def test_history() -> None:
    """Historial limitado: sobrevive al rerun y descarta los más antiguos."""
    at = _new_app()
    at.session_state["messages"] = [
        {"role": "user", "text": "hola"},
        {"role": "assistant", "text": "respuesta"},
    ]
    at.run()
    assert len(at.chat_message) == 2, "el historial debe sobrevivir al rerun"

    at.session_state["messages"] = [
        {"role": "user", "text": f"m{i}"} for i in range(25)
    ]
    at.run()
    messages = at.session_state["messages"]
    assert len(messages) == 20, "con 25 mensajes deben quedar los 20 más recientes"
    assert messages[0]["text"] == "m5", "se descartan los mensajes más antiguos"


def test_spinner_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """El spinner se abre antes de invocar al motor (grabador de orden)."""
    order: list[str] = []

    class FakeSpinner:
        def __init__(self, text: str) -> None:
            self.text = text

        def __enter__(self):
            order.append("spinner")
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(st, "spinner", FakeSpinner)

    at = _new_app()

    def fake_engine(question: str) -> rag.AnswerResult:
        order.append("engine")
        return _result()

    at.session_state["_engine"] = fake_engine
    at.chat_input[0].set_value("hola").run()

    assert "spinner" in order and "engine" in order
    assert order.index("spinner") < order.index("engine")


def test_stateless() -> None:
    """El motor recibe solo la pregunta actual, nunca el historial previo."""
    at = _new_app()
    seen: list[str] = []

    def fake_engine(question: str) -> rag.AnswerResult:
        seen.append(question)
        return _result()

    at.session_state["_engine"] = fake_engine
    at.session_state["messages"] = [
        {"role": "user", "text": "pregunta previa"},
        {"role": "assistant", "text": "respuesta previa"},
    ]
    at.chat_input[0].set_value("pregunta nueva").run()

    assert seen == ["pregunta nueva"]
    assert all(isinstance(question, str) for question in seen)


def test_question_too_long() -> None:
    """Pregunta por encima de MAX_QUESTION_CHARS se rechaza sin invocar al motor."""
    at = _new_app()
    calls: list[str] = []

    def fake_engine(question: str) -> rag.AnswerResult:
        calls.append(question)
        return _result()

    at.session_state["_engine"] = fake_engine
    too_long = "x" * 2001  # MAX_QUESTION_CHARS = 2000
    at.chat_input[0].set_value(too_long).run()

    assert calls == [], "una pregunta demasiado larga no debe invocar al motor"
    warnings = " ".join(w.value for w in at.warning)
    assert "2000" in warnings


# --------------------------------------------------------------------------- #
# T-42 — panel derecho (RF-22, RF-20, RF-21)
# --------------------------------------------------------------------------- #


def test_sources_table() -> None:
    """Tabla de fuentes a nivel de archivo, sin páginas."""
    at = _new_app()

    def fake_engine(question: str) -> rag.AnswerResult:
        return rag.AnswerResult(
            text="Respuesta [Fuente: notas.md] [Fuente: informe.pdf]",
            citations=rag.CitationReport(
                verified=["notas.md", "informe.pdf"], unverified=[]
            ),
            confidence_model="Alta",
            confidence_final="Alta",
            confidence_reason="sin_ajuste",
            warnings=[],
            sources=[
                rag.SourceStat(source="informe.pdf", chunks=3, max_score=0.9),
                rag.SourceStat(source="notas.md", chunks=2, max_score=0.81),
            ],
            no_evidence=False,
        )

    at.session_state["_engine"] = fake_engine
    at.chat_input[0].set_value("hola").run()

    assert len(at.dataframe) >= 1, "debe renderizar la tabla de fuentes"
    df = at.dataframe[0].value
    assert list(df.columns) == ["Archivo", "Fragmentos", "Score máx."]
    assert "page" not in {column.lower() for column in df.columns}
    assert set(df["Archivo"].tolist()) == {"informe.pdf", "notas.md"}


def test_confidence_display() -> None:
    """Confianza con texto + icono y etiqueta «declarada por el modelo»."""
    at = _new_app()
    at.session_state["_engine"] = lambda q: _result(confidence="Alta")
    at.chat_input[0].set_value("hola").run()

    all_markdown = " ".join(m.value for m in at.markdown)
    assert "✅" in all_markdown, "debe mostrar un icono"
    assert "Alta" in all_markdown, "debe mostrar el texto de la confianza"
    assert "Declarada por el modelo" in all_markdown


# --------------------------------------------------------------------------- #
# T-43 — estados de error accionables y caché (RF-22, RF-08)
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("kind", "title"),
    [
        ("ollama", "Ollama no disponible"),
        ("modelo", "Modelo ausente"),
        ("indice_vacio", "Índice vacío"),
    ],
)
def test_errors(kind: str, title: str) -> None:
    """Cada estado de error muestra acción recomendada y ningún traceback."""
    at = _new_app()

    def fake_engine(question: str) -> rag.AnswerResult:
        raise app.EngineError(kind, "detalle de prueba")

    at.session_state["_engine"] = fake_engine
    at.chat_input[0].set_value("hola").run()

    assert not at.exception, "un error accionable no debe volcar un traceback"
    error_texts = " ".join(e.value for e in at.error)
    assert title in error_texts
    assert app.ERROR_ACTIONS[kind][1] in error_texts


def test_error_recovery() -> None:
    """Tras un fallo, una nueva pregunta funciona."""
    at = _new_app()
    calls: list[str] = []

    def flaky(question: str) -> rag.AnswerResult:
        calls.append(question)
        if len(calls) == 1:
            raise app.EngineError("ollama", "caído")
        return _result()

    at.session_state["_engine"] = flaky
    at.chat_input[0].set_value("hola").run()
    assert not at.exception

    at.chat_input[0].set_value("otra").run()
    assert not at.exception
    assert at.session_state["last_result"] is not None
    assert calls == ["hola", "otra"]


def test_status_errors() -> None:
    """Sources no montado, resúmenes no escribibles y fallos por archivo."""
    at = _new_app()
    at.session_state["_status"] = {
        "sources": (
            "not_mounted",
            "sources/ no está montado",
            "monta sources o usa SOURCES_MOUNT_REQUIRED=false",
        ),
        "summaries": (
            "no_escribible",
            "sources/.summaries no escribible",
            "revisa los permisos del directorio de resúmenes",
        ),
        "files": [{"source": "corrupto.pdf", "cause": "corrupto"}],
    }
    at.run()

    warnings = " ".join(w.value for w in at.warning)
    assert "sources/ no está montado" in warnings
    assert "no escribible" in warnings

    assert len(at.expander) >= 1, "los fallos por archivo van en un expander"
    expander_md = " ".join(m.value for m in at.expander[0].markdown)
    assert "corrupto.pdf" in expander_md


def test_cache() -> None:
    """`@st.cache_resource`: dos consultas no reconstruyen los recursos."""
    at = _new_app()
    counters = {"store": 0, "chat": 0, "embedder": 0}

    class Store:
        def __init__(self, cfg) -> None:
            counters["store"] += 1

        def ensure_schema(self, *, readonly: bool = False) -> None:
            pass

        def count(self) -> int:
            return 1

        def query(self, vector, top_k):
            return []

    class Embedder:
        def __init__(self, cfg) -> None:
            counters["embedder"] += 1

        def embed(self, texts):
            return [[0.0] * 8 for _ in texts]

        def embed_query(self, text):
            return [0.0] * 8

    class Chat:
        def __init__(self, cfg) -> None:
            counters["chat"] += 1

        def __call__(self, prompt: str) -> str:
            return "respuesta [[CONFIANZA: Alta]]"

    at.session_state["_store_constructor"] = Store
    at.session_state["_chat_constructor"] = Chat
    at.session_state["_embedder_constructor"] = Embedder

    at.chat_input[0].set_value("hola").run()
    assert counters == {"store": 1, "chat": 1, "embedder": 1}

    at.chat_input[0].set_value("otra").run()
    assert counters == {"store": 1, "chat": 1, "embedder": 1}, (
        "un rerun no debe reconstruir clientes ni embeddings"
    )
