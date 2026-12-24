"""Contratos compartidos de la aplicación RAG.

Este paquete solo declara la versión de esquema y los dataclasses que cruzan
fronteras entre módulos. No realiza E/S ni lee variables de entorno.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

SCHEMA_VERSION = 1

__all__ = [
    "SCHEMA_VERSION",
    "PageText",
    "ExtractResult",
    "ChunkRecord",
    "ChunkMetadata",
    "SummaryFrontmatter",
    "RetrievedChunk",
    "CitationReport",
    "SourceStat",
    "AnswerResult",
    "IngestCounters",
    "DocumentReport",
    "IngestReport",
]


@dataclass(frozen=True)
class PageText:
    """Texto extraído de una página concreta (1-based)."""

    page: int
    text: str
    method: str  # "text" | "ocr"


@dataclass
class ExtractResult:
    """Resultado de extracción de un documento."""

    source: str
    method: str  # text | ocr | mixed | docx | plain
    pages: int | None
    pages_text: list[int] = field(default_factory=list)
    pages_ocr: list[int] = field(default_factory=list)
    text: str = ""
    pages_map: dict[int, PageText] = field(default_factory=dict)
    pages_failed: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class SummaryFrontmatter:
    """Frontmatter de ``sources/.summaries/<ruta_relativa>.md`` (§7.4.1)."""

    schema_version: int
    source: str
    source_sha256: str
    summary_model: str
    summary_prompt_version: int
    summary_language: str
    method: str
    pages: int | None
    pages_text: list[int]
    pages_ocr: list[int]
    source_words: int
    summary_words: int
    compression_ratio: float
    created_at: str


@dataclass(frozen=True)
class ChunkMetadata:
    """Metadatos canónicos de un chunk en Chroma (§7.5.1)."""

    schema_version: int
    source: str
    source_sha256: str
    chunk_index: int
    chunk_total: int
    page: int | None
    section: str | None
    method: str
    summary: bool
    summary_model: str | None
    summary_prompt_version: int | None
    summary_language: str
    indexed_at: str


@dataclass
class ChunkRecord:
    """Chunk listo para indexar: ID estable, texto y metadatos."""

    id: str
    text: str
    metadata: dict[str, Any]


@dataclass
class RetrievedChunk:
    """Fragmento devuelto por la recuperación (§7.5, RF-18)."""

    source: str
    page: int | None
    section: str | None
    score: float
    text: str
    metadata: dict[str, Any]


@dataclass
class CitationReport:
    """Post-proceso de citas a nivel de archivo (RF-20, §7.7).

    ``verified`` contiene las rutas relativas normalizadas que coinciden con el
    índice; ``unverified`` contiene los nombres citados que no pudieron
    verificarse (inexistentes, basename ambiguo o sufijo ``#pN`` del MVP).
    """

    verified: list[str] = field(default_factory=list)
    unverified: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.verified) + len(self.unverified)

    @property
    def unverified_count(self) -> int:
        return len(self.unverified)


@dataclass
class SourceStat:
    """Fila de la tabla de fuentes del panel derecho (RF-22, §7.8)."""

    source: str
    chunks: int
    max_score: float


@dataclass
class AnswerResult:
    """Respuesta completa de la consulta RAG (RF-18…RF-22, §7.7)."""

    text: str
    citations: CitationReport
    confidence_model: str
    confidence_final: str
    confidence_reason: str
    warnings: list[str]
    sources: list[SourceStat]
    no_evidence: bool


@dataclass(frozen=True)
class IngestCounters:
    """Contadores del informe de ingesta (§7.6)."""

    documents: int = 0
    summaries: int = 0
    fallbacks: int = 0
    chunks: int = 0
    pruned_chunks: int = 0
    failures: int = 0
    cleanup_failed: int = 0


@dataclass(frozen=True)
class DocumentReport:
    """Resultado por documento del informe de ingesta (§7.6)."""

    source: str
    status: str  # ok | fallback | failed | skipped
    method: str | None = None
    pages: int | None = None
    chunks: int = 0
    summary: bool = False
    duration_ms: int = 0
    error: str | None = None
    failed_pages: list[int] = field(default_factory=list)


@dataclass
class IngestReport:
    """Informe de ingesta serializable a ``data/ingest_report.json`` (§7.6)."""

    started_at: str
    finished_at: str | None
    exit_code: int
    schema_version: int = SCHEMA_VERSION
    counters: IngestCounters = field(default_factory=IngestCounters)
    documents: list[DocumentReport] = field(default_factory=list)
