"""Tests de presupuestos y backoff (T-30; RNF-13, RF-16).

Reloj fake inyectable: los reintentos esperan sin tiempo real y los presupuestos
`QUERY_BUDGET_SECONDS`/`DOC_BUDGET_SECONDS` abortan una operación colgada.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import rag
from rag.answer import answer
from rag.embedding import EmbedError, embed_texts

pytestmark = pytest.mark.unit


def _embed_cfg(**overrides) -> SimpleNamespace:
    values = dict(
        embed_batch_size=32,
        retry_attempts=3,
        retry_backoff_base=1.0,
        retry_backoff_max=10.0,
        embed_timeout=60.0,
        doc_budget_seconds=300.0,
        ollama_base_url="http://ollama:11434",
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def _answer_cfg(**overrides) -> SimpleNamespace:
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


def _chunk(source: str, score: float) -> rag.RetrievedChunk:
    return rag.RetrievedChunk(
        source=source,
        page=None,
        section=None,
        score=score,
        text=f"{source} fragmento",
        metadata={"source": source, "chunk_index": 0},
    )


class _Store:
    def __init__(self, results: list[rag.RetrievedChunk]) -> None:
        self.results = list(results)

    def query(self, vector: list[float], top_k: int) -> list[rag.RetrievedChunk]:
        del vector
        return self.results[:top_k]


# --------------------------------------------------------------------------- #


def test_retry_backoff(fake_clock) -> None:
    """T-30: reintentos con backoff 1 s, 2 s, 2 s (tope `RETRY_BACKOFF_MAX`)."""
    cfg = _embed_cfg(retry_attempts=4, retry_backoff_base=1.0, retry_backoff_max=2.0)

    class _Flaky:
        def __init__(self) -> None:
            self.attempts = 0

        def embed(self, texts: list[str]) -> list[list[float]]:
            self.attempts += 1
            if self.attempts < 4:
                raise ConnectionError("fallo transitorio")
            return [[0.0] for _ in texts]

    client = _Flaky()

    embed_texts(["a"], cfg, client=client, clock=fake_clock)

    assert client.attempts == 4
    assert fake_clock.sleeps == [1.0, 2.0, 2.0]


def test_doc_budget(fake_clock) -> None:
    """T-30: embedding que excede `DOC_BUDGET_SECONDS` aborta sin esperar."""
    cfg = _embed_cfg(doc_budget_seconds=1.0, embed_timeout=60.0, retry_attempts=1)

    class _Slow:
        def __init__(self, clock) -> None:
            self.clock = clock

        def embed(self, texts: list[str]) -> list[list[float]]:
            self.clock.sleep(2.0)
            return [[0.0] for _ in texts]

    client = _Slow(fake_clock)

    with pytest.raises(EmbedError) as exc:
        embed_texts(["uno"], cfg, client=client, clock=fake_clock, budget=1.0)

    assert exc.value.cause == "timeout"
    assert "presupuesto" in str(exc.value)


def test_query_budget(fake_clock, fake_embedder) -> None:
    """T-30: una consulta que excede `QUERY_BUDGET_SECONDS` se aborta con error."""
    cfg = _answer_cfg(query_budget_seconds=1.0)
    store = _Store([_chunk("a.md", 0.8)])

    class _SlowLLM:
        def __init__(self, clock) -> None:
            self.clock = clock
            self.calls = 0

        def __call__(self, prompt: str) -> str:
            self.calls += 1
            self.clock.sleep(2.0)
            return "respuesta [Fuente: a.md]\n[[CONFIANZA: Alta]]"

    llm = _SlowLLM(fake_clock)

    with pytest.raises(TimeoutError):
        answer("q", cfg, store, llm, fake_embedder, clock=fake_clock)

    assert llm.calls == 1
