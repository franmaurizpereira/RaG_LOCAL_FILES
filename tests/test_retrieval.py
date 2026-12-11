"""Tests de `rag/retrieve.py` (T-27; RF-18).

Embedding de la pregunta con cliente inyectable, `TOP_K`, umbral `MIN_RELEVANCE`
y orden estable (desempate por `source` + `chunk_index`). Sin evidencia por
encima del umbral no se devuelve ningún fragmento (y, aguas abajo, no se llama
al LLM).
"""

from __future__ import annotations

import hashlib
from types import SimpleNamespace

import pytest

import rag
from rag.index import IndexStore
from rag.retrieve import retrieve

pytestmark = pytest.mark.integration


def _cfg(top_k: int = 5, min_relevance: float = 0.2, **extra) -> SimpleNamespace:
    values = dict(
        top_k=top_k,
        min_relevance=min_relevance,
        embed_batch_size=32,
        retry_attempts=3,
        retry_backoff_base=1.0,
        retry_backoff_max=10.0,
        embed_timeout=60.0,
        ollama_base_url="http://ollama:11434",
    )
    values.update(extra)
    return SimpleNamespace(**values)


def _chunk(
    source: str, score: float, chunk_index: int = 0, text: str = ""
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
    """Índice en memoria que devuelve los primeros `top_k` resultados tal cual."""

    def __init__(self, results: list[rag.RetrievedChunk]) -> None:
        self.results = list(results)
        self.queries: list[tuple[list[float], int]] = []

    def query(self, vector: list[float], top_k: int) -> list[rag.RetrievedChunk]:
        self.queries.append((vector, top_k))
        return self.results[:top_k]


# --------------------------------------------------------------------------- #


def test_threshold(fake_embedder) -> None:
    """T-27: se descartan los fragmentos por debajo de `MIN_RELEVANCE`."""
    cfg = _cfg(top_k=5, min_relevance=0.2)
    store = _Store(
        [
            _chunk("a.md", 0.5, chunk_index=0),
            _chunk("b.md", 0.1, chunk_index=0),
            _chunk("c.md", 0.3, chunk_index=0),
        ]
    )

    results = retrieve("pregunta", cfg, store, fake_embedder)

    assert [chunk.source for chunk in results] == ["a.md", "c.md"]
    assert all(chunk.score >= 0.2 for chunk in results)


def test_top_k(fake_embedder) -> None:
    """T-27: devuelve ≤ `TOP_K`, ordenado por similitud descendente y estable."""
    cfg = _cfg(top_k=3, min_relevance=0.0)
    store = _Store(
        [
            _chunk("b.md", 0.5, chunk_index=0),
            _chunk("a.md", 0.5, chunk_index=1),  # empate con b.md
            _chunk("c.md", 0.4, chunk_index=0),
            _chunk("d.md", 0.9, chunk_index=0),  # fuera del top_k
        ]
    )

    results = retrieve("pregunta", cfg, store, fake_embedder)

    assert store.queries[0][1] == 3
    # desempate: misma similitud, `a.md` antes que `b.md`
    assert [chunk.source for chunk in results] == ["a.md", "b.md", "c.md"]


def test_no_evidence_no_llm(fake_embedder) -> None:
    """T-27: sin fragmentos sobre el umbral la recuperación es vacía (la
    orquestación no invoca al LLM; ver `test_answer.py::test_no_evidence_skips_llm`)."""
    cfg = _cfg(top_k=5, min_relevance=0.2)
    store = _Store([_chunk("a.md", 0.1, chunk_index=0)])

    results = retrieve("fuera de dominio", cfg, store, fake_embedder)

    assert results == []


# --------------------------------------------------------------------------- #
# Cobertura de `IndexStore.query` (similitud `1 - distancia`)


def _index_cfg(tmp_path, **overrides) -> SimpleNamespace:
    values = dict(
        chroma_dir=str(tmp_path / "chroma"),
        chroma_collection="rag_documents",
        embed_model="nomic-embed-text:v1.5",
        chunk_size=512,
        chunk_overlap=64,
        embed_batch_size=32,
        summary_language="es",
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def _vec(seed: str, dim: int = 2) -> list[float]:
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    return [byte / 255.0 for byte in digest[:dim]]


def test_store_query_similarity(tmp_path) -> None:
    """T-27: `IndexStore.query` devuelve `score = 1 - distancia` (coseno)."""
    cfg = _index_cfg(tmp_path)
    store = IndexStore(cfg)
    store.ensure_schema(embed_dim=2)

    vector = [1.0, 0.0]
    chunk = rag.ChunkRecord(
        id="c1-query",
        text="fragmento",
        metadata={"source": "a.md", "source_sha256": "a" * 64, "chunk_index": 0},
    )
    store.upsert([chunk], [vector])

    results = store.query([1.0, 0.0], 5)

    assert len(results) == 1
    assert results[0].source == "a.md"
    assert results[0].page is None
    assert results[0].score == pytest.approx(1.0, abs=1e-4)
