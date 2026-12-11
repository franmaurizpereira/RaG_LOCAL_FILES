"""Chunking del resumen consolidado (T-21, RF-15, §7.5).

Trocea el resumen (o el texto extraído en fallback) en chunks con un tokenizer
inyectable. El tokenizer real usa ``tiktoken.get_encoding("cl100k_base")``
leído del caché y se importa de forma lazy; los tests por defecto inyectan el
fake de ``tests/conftest.py`` (C-18, C-24, C-28). Los campos con valor ``null``
se omiten en los metadatos de Chroma (§7.5.1).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict
from pathlib import Path

import rag
from .report import utc_now_iso

__all__ = ["chunk_id", "chunk_summary", "default_tokenizer"]

# Encabezado Markdown (1-6 `#`) y frontera de frase (punto seguido de espacio
# o salto de línea). El split es puro y no depende de tiktoken.
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$", re.MULTILINE)
_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+|\n+")


def default_tokenizer():
    """Tokenizer real ``cl100k_base`` desde el caché; import lazy de tiktoken."""
    import tiktoken

    return tiktoken.get_encoding("cl100k_base")


def chunk_id(source: str, chunk_index: int, source_sha256: str) -> str:
    """ID canónico ``c1-`` + sha256 del JSON ordenado (§7.5.3)."""
    payload = json.dumps(
        {
            "schema_version": rag.SCHEMA_VERSION,
            "source": source,
            "chunk_index": chunk_index,
            "source_sha256": source_sha256,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return "c1-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _split_sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_BOUNDARY.split(text) if part.strip()]


def _section_blocks(text: str) -> list[tuple[str | None, str]]:
    """Devuelve bloques ``(encabezado|None, texto)`` respetando los `#`."""
    matches = list(_HEADING.finditer(text))
    if not matches:
        return [(None, text)]
    blocks: list[tuple[str | None, str]] = []
    if matches[0].start() > 0:
        blocks.append((None, text[: matches[0].start()]))
    for index, match in enumerate(matches):
        header = match.group(2).strip()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        blocks.append((header, text[match.start() : end]))
    return blocks


def _build_chunks(sentences: list[str], tokenizer, chunk_size: int, chunk_overlap: int) -> list[str]:
    """Agrupa frases en chunks ≤ `chunk_size` tokens con solape aproximado."""
    chunks: list[str] = []
    window: list[str] = []
    window_len = 0

    def flush() -> None:
        chunks.append("\n".join(window))

    for sentence in sentences:
        sentence_len = len(tokenizer.encode(sentence))
        if window and window_len + sentence_len > chunk_size:
            flush()
            overlap: list[str] = []
            overlap_len = 0
            for previous in reversed(window):
                size = len(tokenizer.encode(previous))
                if overlap_len + size <= chunk_overlap:
                    overlap.append(previous)
                    overlap_len += size
                else:
                    break
            overlap.reverse()
            window = overlap
            window_len = overlap_len
        window.append(sentence)
        window_len += sentence_len
    if window:
        flush()
    return chunks


def _metadata(
    summary,
    chunk_index: int,
    chunk_total: int,
    section: str | None,
    indexed_at: str,
) -> dict:
    """Metadatos canónicos §7.5.1 derivados de `ChunkMetadata` (asdict).

    Las claves con valor `null` se omiten en el caller (`_omit_nulls`).
    """
    return asdict(
        rag.ChunkMetadata(
            schema_version=rag.SCHEMA_VERSION,
            source=summary.source,
            source_sha256=summary.source_sha256,
            chunk_index=chunk_index,
            chunk_total=chunk_total,
            page=None,  # siempre null en el MVP
            section=section,
            method=summary.method,
            summary=summary.summary,
            summary_model=summary.summary_model,
            summary_prompt_version=summary.summary_prompt_version,
            summary_language=summary.summary_language,
            indexed_at=indexed_at,
        )
    )


def _omit_nulls(metadata: dict) -> dict:
    return {key: value for key, value in metadata.items() if value is not None}


def chunk_summary(summary, cfg, tokenizer=None) -> list[rag.ChunkRecord]:
    """Trocea un `SummaryResult` en `ChunkRecord` listos para indexar."""
    tokenizer = tokenizer or default_tokenizer()
    indexed_at = utc_now_iso()

    parts: list[tuple[str | None, str]] = []
    for section, block in _section_blocks(summary.text):
        for chunk_text in _build_chunks(
            _split_sentences(block),
            tokenizer,
            int(cfg.chunk_size),
            int(cfg.chunk_overlap),
        ):
            parts.append((section, chunk_text))

    total = len(parts)
    records: list[rag.ChunkRecord] = []
    for index, (section, chunk_text) in enumerate(parts):
        metadata = _omit_nulls(_metadata(summary, index, total, section, indexed_at))
        records.append(
            rag.ChunkRecord(
                id=chunk_id(summary.source, index, summary.source_sha256),
                text=chunk_text,
                metadata=metadata,
            )
        )
    return records
