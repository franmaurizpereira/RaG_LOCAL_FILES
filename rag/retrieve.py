"""Recuperación de fragmentos relevantes para una pregunta (T-27, RF-18).

Embebe la pregunta con el cliente de embeddings inyectable, consulta `TOP_K`
resultados al índice, descarta los que quedan por debajo de `MIN_RELEVANCE` y
devuelve los fragmentos ordenados por similitud descendente con desempate estable
por `source` + `chunk_index`. Sin fragmentos sobre el umbral devuelve una lista
vacía: la orquestación no invocará al LLM.
"""

from __future__ import annotations

from .embedding import embed_texts

__all__ = ["retrieve"]


def retrieve(question: str, cfg, store, embedder, *, clock=None):
    """Embebe la pregunta, consulta el índice y aplica umbral + orden estable.

    El ``store`` expone ``query(vector, top_k) -> list[RetrievedChunk]`` con el
    ``score`` ya calculado como similitud (``1 - distancia`` coseno).
    """
    vectors = embed_texts([question], cfg, client=embedder, clock=clock)
    if not vectors:
        return []

    vector = vectors[0]
    chunks = store.query(vector, int(cfg.top_k))
    min_relevance = float(cfg.min_relevance)

    kept = [chunk for chunk in chunks if chunk.score >= min_relevance]
    kept.sort(
        key=lambda chunk: (
            -chunk.score,
            chunk.source,
            int(chunk.metadata.get("chunk_index", 0)),
        )
    )
    return kept
