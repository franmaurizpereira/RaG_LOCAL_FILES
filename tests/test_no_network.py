"""Suite sin red (T-49; RNF-05, RNF-09, RF-15).

Verifica que el chunking y la consulta funcionan sin abrir conexiones. El
tokenizer fake no importa `tiktoken` (`test_chunking_offline`) y
`test_socket_blocked` parchea `socket.socket.connect` para lanzar si algún
componente intenta salir a la red. La «red bloqueada» completa se valida además
con `unshare -n pytest -q` (C-28); este archivo es la segunda barrera.
"""

from __future__ import annotations

import hashlib
import socket
import sys
from types import SimpleNamespace

import pytest

import rag
from rag.chunking import chunk_summary
from rag.retrieve import retrieve
from rag.summarize import SummaryResult, count_words

pytestmark = pytest.mark.unit


def _cfg(**extra) -> SimpleNamespace:
    values = dict(
        chunk_size=128,
        chunk_overlap=32,
        top_k=5,
        min_relevance=0.0,
        embed_batch_size=32,
        retry_attempts=3,
        retry_backoff_base=1.0,
        retry_backoff_max=10.0,
        embed_timeout=60.0,
    )
    values.update(extra)
    return SimpleNamespace(**values)


def _summary(text: str) -> SummaryResult:
    return SummaryResult(
        source="carpeta/notas.md",
        source_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        text=text,
        summary=True,
        summary_model="llama3.1:8b",
        summary_prompt_version=1,
        summary_language="es",
        method="plain",
        pages=None,
        pages_text=[],
        pages_ocr=[],
        source_words=count_words(text),
        summary_words=count_words(text),
        compression_ratio=1.0,
    )


_TEXT = (
    "## Introducción\n\n"
    + " ".join(f"frase {i} con contenido del documento." for i in range(60))
    + "\n\n## Desarrollo\n\n"
    + " ".join(f"detalle {i} de la operación registrada." for i in range(60))
)


class _Store:
    """Índice en memoria que devuelve fragmentos por encima del umbral."""

    def __init__(self, chunks: list[rag.ChunkRecord]) -> None:
        self._items = [
            rag.RetrievedChunk(
                source=chunk.metadata["source"],
                page=chunk.metadata.get("page"),
                section=chunk.metadata.get("section"),
                score=0.9,
                text=chunk.text,
                metadata=dict(chunk.metadata),
            )
            for chunk in chunks
        ]

    def query(self, vector, top_k):
        del vector
        return self._items[:top_k]

    def count(self) -> int:
        return len(self._items)


def test_chunking_offline(fake_tokenizer) -> None:
    """T-49: chunking con tokenizer fake; no importa `tiktoken` ni abre red."""
    assert "tiktoken" not in sys.modules
    chunks = chunk_summary(_summary(_TEXT), _cfg(), tokenizer=fake_tokenizer)
    assert chunks
    assert {chunk.metadata["source"] for chunk in chunks} == {"carpeta/notas.md"}
    assert "tiktoken" not in sys.modules


def test_socket_blocked(monkeypatch, fake_tokenizer, fake_embedder) -> None:
    """T-49: chunking y consulta no abren conexiones (socket.connect lanza)."""
    def _blocked(self, *args, **kwargs):
        raise AssertionError("red abierta durante chunking o consulta")

    monkeypatch.setattr(socket.socket, "connect", _blocked)

    chunks = chunk_summary(_summary(_TEXT), _cfg(), tokenizer=fake_tokenizer)
    assert chunks

    store = _Store(chunks)
    results = retrieve("¿qué dice el documento?", _cfg(), store, fake_embedder)
    assert len(results) <= 5
