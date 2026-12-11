"""Tests de `rag/chunking.py` (T-21; RF-15, §7.5).

Chunking del resumen consolidado con tokenizer inyectable; nunca importa
`tiktoken` en el perfil por defecto (C-18, C-24, C-28).
"""

from __future__ import annotations

import hashlib
import re
import sys
from types import SimpleNamespace

import pytest

from rag.chunking import chunk_summary
from rag.summarize import SummaryResult, count_words

pytestmark = pytest.mark.unit

PLAIN_TEXT = (
    "La aplicación procesa documentos locales sin conexión. Cada archivo se "
    "extrae y se resume de forma determinista. El índice persiste en Chroma. "
    "Las consultas se responden solo con el contexto recuperado. "
    "Las citas apuntan a la fuente original. "
)


def _summary(
    source: str = "carpeta/a.md",
    text: str | None = None,
    method: str = "mixed",
    summary: bool = True,
) -> SummaryResult:
    text = PLAIN_TEXT if text is None else text
    return SummaryResult(
        source=source,
        source_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        text=text,
        summary=summary,
        summary_model="llama3.1:8b" if summary else None,
        summary_prompt_version=1 if summary else None,
        summary_language="es",
        method=method,
        pages=None,
        pages_text=[],
        pages_ocr=[],
        source_words=count_words(text),
        summary_words=count_words(text) if summary else 0,
        compression_ratio=1.0 if summary else None,
    )


def _cfg(chunk_size: int = 512, chunk_overlap: int = 64):
    return SimpleNamespace(chunk_size=chunk_size, chunk_overlap=chunk_overlap)


def _overlap_tokens(chunk_a: str, chunk_b: str, tokenizer) -> int:
    toks_a = tokenizer.encode(chunk_a)
    toks_b = tokenizer.encode(chunk_b)
    overlap = 0
    for n in range(1, min(len(toks_a), len(toks_b)) + 1):
        if toks_a[-n:] == toks_b[:n]:
            overlap = n
    return overlap


# --------------------------------------------------------------------------- #


def test_consolidated(fake_tokenizer) -> None:
    """T-21: se trocea el resumen consolidado; `page` siempre null; una fuente."""
    text = (
        "## Introducción\n\n"
        + PLAIN_TEXT
        + "\n\n## Desarrollo\n\n"
        + PLAIN_TEXT
    )
    summary = _summary(text=text)
    chunks = chunk_summary(summary, _cfg(), tokenizer=fake_tokenizer)

    assert chunks
    assert {c.metadata["source"] for c in chunks} == {summary.source}
    for chunk in chunks:
        assert chunk.metadata.get("page") is None  # nunca distinto de null


def test_metadata(fake_tokenizer) -> None:
    """T-21: metadatos obligatorios presentes y coherentes; sección correcta."""
    text = "## Introducción\n\n" + PLAIN_TEXT + "\n\n## Desarrollo\n\n" + PLAIN_TEXT
    summary = _summary(text=text)
    chunks = chunk_summary(summary, _cfg(), tokenizer=fake_tokenizer)

    required = {
        "schema_version",
        "source",
        "source_sha256",
        "chunk_index",
        "chunk_total",
        "method",
        "summary",
        "summary_language",
        "indexed_at",
    }
    chunk_total = chunks[0].metadata["chunk_total"]
    assert chunk_total == len(chunks)
    for index, chunk in enumerate(chunks):
        assert required <= set(chunk.metadata)
        assert chunk.metadata["schema_version"] == 1
        assert chunk.metadata["chunk_index"] == index
        assert chunk.metadata["chunk_total"] == chunk_total
        assert chunk.metadata["method"] == "mixed"
        assert chunk.metadata["summary"] is True
        assert chunk.metadata["summary_language"] == "es"
        assert re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", chunk.metadata["indexed_at"]
        )
        assert chunk.metadata.get("section") in {"Introducción", "Desarrollo", None}


def test_null_fields_omitted(fake_tokenizer) -> None:
    """T-21: claves con valor null se omiten en Chroma (§7.5.1)."""
    summary = _summary(text=PLAIN_TEXT, method="plain", summary=False)
    chunks = chunk_summary(summary, _cfg(), tokenizer=fake_tokenizer)

    assert chunks
    for chunk in chunks:
        assert "page" not in chunk.metadata
        assert "section" not in chunk.metadata  # sin encabezados
        assert "summary_model" not in chunk.metadata  # summary=false
        assert "summary_prompt_version" not in chunk.metadata
        assert chunk.metadata["summary"] is False
        assert chunk.metadata["method"] == "plain"


def test_ids(fake_tokenizer) -> None:
    """T-21: IDs `c1-<sha256>` estables, sensibles a cambios y sin colisión."""
    summary = _summary(source="carpeta/a.md", text=PLAIN_TEXT)
    first = chunk_summary(summary, _cfg(), tokenizer=fake_tokenizer)
    second = chunk_summary(summary, _cfg(), tokenizer=fake_tokenizer)

    assert [c.id for c in first] == [c.id for c in second]
    for chunk in first:
        assert chunk.id.startswith("c1-")
        assert len(chunk.id) == 67
        assert re.fullmatch(r"c1-[0-9a-f]{64}", chunk.id)

    # source_sha256 distinto ⇒ IDs distintos
    changed = _summary(source="carpeta/a.md", text=PLAIN_TEXT + " contenido extra")
    assert {c.id for c in chunk_summary(changed, _cfg(), tokenizer=fake_tokenizer)} != {
        c.id for c in first
    }

    # documentos distintos en carpetas distintas no colisionan
    other = _summary(source="carpeta/b.md", text=PLAIN_TEXT)
    assert not (
        {c.id for c in first} & {c.id for c in chunk_summary(other, _cfg(), tokenizer=fake_tokenizer)}
    )


def test_sizes(fake_tokenizer) -> None:
    """T-21: ≤ CHUNK_SIZE+10 % y solape ±25 % de CHUNK_OVERLAP."""
    sentences = " ".join(
        f"Frase {i} con varias palabras cortas." for i in range(80)
    )
    summary = _summary(text=sentences)
    chunk_size = 128
    chunk_overlap = 32
    chunks = chunk_summary(
        summary, _cfg(chunk_size=chunk_size, chunk_overlap=chunk_overlap), tokenizer=fake_tokenizer
    )

    assert len(chunks) >= 3
    for chunk in chunks:
        size = len(fake_tokenizer.encode(chunk.text))
        assert size <= int(chunk_size * 1.1), f"chunk demasiado grande: {size}"
    for previous, current in zip(chunks, chunks[1:]):
        overlap = _overlap_tokens(previous.text, current.text, fake_tokenizer)
        assert int(chunk_overlap * 0.75) <= overlap <= int(chunk_overlap * 1.25), (
            f"solape fuera de rango: {overlap}"
        )


def test_tokenizer_injected(fake_tokenizer) -> None:
    """T-21: usa el fake inyectado y no importa `tiktoken`."""
    assert "tiktoken" not in sys.modules
    summary = _summary(text=PLAIN_TEXT)
    chunks = chunk_summary(summary, _cfg(), tokenizer=fake_tokenizer)
    assert chunks
    assert fake_tokenizer.calls  # el tokenizer fake fue usado
    assert "tiktoken" not in sys.modules
