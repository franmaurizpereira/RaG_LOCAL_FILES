"""Tests de orquestación de `rag/answer.py` (T-29; RF-18, RF-21).

Contrato del resultado, no-evidencia sin invocar al LLM y chat stateless.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import rag
from rag.answer import NO_EVIDENCE_TEXT, answer

pytestmark = pytest.mark.integration


def _cfg(**overrides) -> SimpleNamespace:
    values = dict(
        top_k=5,
        min_relevance=0.2,
        max_context_chars=12000,
        confidence_alt_max_similarity=0.45,
        query_budget_seconds=180.0,
        embed_batch_size=32,
        retry_attempts=3,
        retry_backoff_base=1.0,
        retry_backoff_max=10.0,
        embed_timeout=60.0,
        ollama_base_url="http://ollama:11434",
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def _chunk(
    source: str, score: float, text: str = "", chunk_index: int = 0
) -> rag.RetrievedChunk:
    return rag.RetrievedChunk(
        source=source,
        page=None,
        section=None,
        score=score,
        text=text or f"{source} fragmento",
        metadata={"source": source, "chunk_index": chunk_index},
    )


class _Store:
    def __init__(self, results: list[rag.RetrievedChunk]) -> None:
        self.results = list(results)

    def query(self, vector: list[float], top_k: int) -> list[rag.RetrievedChunk]:
        del vector
        return self.results[:top_k]


# --------------------------------------------------------------------------- #


def test_result_contract(fake_chat, fake_embedder) -> None:
    """T-29: `answer()` devuelve un `AnswerResult` con citas, confianza y fuentes."""
    fake_chat.reply = "Esto es una respuesta [Fuente: notas.md]\n[[CONFIANZA: Alta]]"
    cfg = _cfg()
    store = _Store([_chunk("notas.md", 0.8)])

    result = answer("¿qué dice?", cfg, store, fake_chat, fake_embedder)

    assert isinstance(result, rag.AnswerResult)
    assert result.no_evidence is False
    assert result.text == "Esto es una respuesta [Fuente: notas.md]\n"
    assert result.confidence_model == "Alta"
    assert result.confidence_final == "Alta"
    assert result.confidence_reason == "sin_ajuste"
    assert result.citations.verified == ["notas.md"]
    assert result.citations.unverified == []
    assert result.sources == [rag.SourceStat(source="notas.md", chunks=1, max_score=0.8)]


def test_no_evidence_skips_llm(fake_chat, fake_embedder) -> None:
    """T-29: sin fragmentos sobre el umbral no se invoca al LLM."""
    cfg = _cfg(min_relevance=0.2)
    store = _Store([_chunk("notas.md", 0.1)])  # bajo el umbral

    result = answer("fuera de dominio", cfg, store, fake_chat, fake_embedder)

    assert result.no_evidence is True
    assert result.text == NO_EVIDENCE_TEXT
    assert result.confidence_model == "Baja"
    assert result.confidence_final == "Baja"
    assert result.confidence_reason == "sin_evidencia"
    assert fake_chat.calls == []


def test_stateless_payload(fake_chat, fake_embedder) -> None:
    """T-29: el payload enviado al LLM contiene solo la pregunta actual."""
    cfg = _cfg()
    store = _Store([_chunk("notas.md", 0.8)])

    answer("¿pregunta actual?", cfg, store, fake_chat, fake_embedder)

    assert len(fake_chat.calls) == 1
    payload = fake_chat.calls[0]["messages"]
    assert "¿pregunta actual?" in payload
    assert payload.count("Pregunta del usuario:") == 1
    assert "turno anterior" not in payload


def test_warnings(fake_chat, fake_embedder) -> None:
    """T-29: cita no verificada y marcador ausente generan advertencias."""
    fake_chat.reply = "respuesta [Fuente: inexistente.pdf] sin marcador"
    cfg = _cfg()
    store = _Store([_chunk("notas.md", 0.8)])

    result = answer("q", cfg, store, fake_chat, fake_embedder)

    assert result.citations.unverified == ["inexistente.pdf"]
    assert result.confidence_reason == "marcador_ausente"
    assert "marcador ausente" in result.warnings
    assert any("no verificada" in warning for warning in result.warnings)
