"""Rendimiento y memoria (T-47; RNF-03, RNF-04).

Genera el corpus sintético de rendimiento (100 documentos / ~5 000 chunks) de
forma determinista con `tests/fixtures/build_fixtures.py` (sin red) y mide
umbrales modestos y medibles sobre el motor con fakes. No se declaran
percentiles (p95) ni se mide el render real de Streamlit: se miden recuperación
y rerun del motor (RNF-03) y el pico de memoria del chunking (RNF-04). El RSS
del contenedor (≤1.5 GiB en ingesta, ≤800 MiB en reposo) se mide aparte con
`podman stats` y se registra en `review.md`.

Marcador `slow`: solo se ejecuta con `-m "slow and not bench" -o timeout=1800`.
"""

from __future__ import annotations

import hashlib
import importlib.util
import math
import statistics
import time
import tracemalloc
from pathlib import Path
from types import SimpleNamespace

import pytest

import rag
from rag.answer import answer
from rag.chunking import chunk_summary
from rag.retrieve import retrieve
from rag.summarize import SummaryResult, count_words

pytestmark = pytest.mark.slow

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"

PERF_DOC_COUNT = 100
PERF_CHUNK_MIN = 4000
PERF_CHUNK_MAX = 6000
# sha256 combinado (en orden) de los 100 documentos generados: fija el
# determinismo del corpus sin red (mismo patrón que MAP_REDUCE_SHA256).
PERF_CORPUS_SHA256 = "0976cebfa964001105e938cf940750851f157b701221166937fbf0b901398bf9"

FIRST_RENDER_BUDGET = 5.0  # s; mediana de 5 (RNF-03)
RETRIEVAL_BUDGET = 2.0  # s; mediana de 3 consultas (RNF-03)
RERUN_BUDGET = 5.0  # s; 10 reruns con fakes (RNF-03)
MEMORY_BUDGET = 256 * 1024 * 1024  # bytes; pico tracemalloc en chunking (RNF-04)

DIM = 8


class _WordTokenizer:
    """Tokenizer por palabras (mismo contrato que el fake de `conftest.py`)."""

    def encode(self, text: str) -> list[str]:
        return text.split()


def _load_builder():
    """Carga `build_fixtures.py` como módulo (mismo patrón que `test_fixtures`)."""
    path = FIXTURES / "build_fixtures.py"
    spec = importlib.util.spec_from_file_location("build_fixtures", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _cfg(**overrides) -> SimpleNamespace:
    values = dict(
        chunk_size=512,
        chunk_overlap=64,
        top_k=5,
        min_relevance=0.0,
        max_context_chars=12000,
        query_budget_seconds=180.0,
        confidence_alt_max_similarity=0.45,
        embed_batch_size=32,
        retry_attempts=3,
        retry_backoff_base=1.0,
        retry_backoff_max=10.0,
        embed_timeout=60.0,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def _summary(source: str, text: str) -> SummaryResult:
    return SummaryResult(
        source=source,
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


def _vector(text: str) -> list[float]:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    raw = [byte / 255.0 for byte in digest[:DIM]]
    norm = math.sqrt(sum(value * value for value in raw)) or 1.0
    return [value / norm for value in raw]


class _ScanStore:
    """Índice en memoria con escaneo coseno real sobre ~5 000 fragmentos.

    Sustituye a Chroma en los tests de rendimiento: el escaneo lineal es un caso
    peor que HNSW, de modo que si la recuperación cumple aquí el presupuesto,
    también lo hará con Chroma.
    """

    def __init__(self, chunks: list[rag.ChunkRecord]) -> None:
        self._items = [
            rag.RetrievedChunk(
                source=chunk.metadata["source"],
                page=chunk.metadata.get("page"),
                section=chunk.metadata.get("section"),
                score=0.0,
                text=chunk.text,
                metadata=dict(chunk.metadata),
            )
            for chunk in chunks
        ]
        self._vectors = [_vector(chunk.text) for chunk in chunks]

    def query(self, vector: list[float], top_k: int) -> list[rag.RetrievedChunk]:
        scored = []
        for item, vec in zip(self._items, self._vectors):
            score = sum(a * b for a, b in zip(vector, vec))
            scored.append((score, item))
        scored.sort(
            key=lambda pair: (
                -pair[0],
                pair[1].source,
                pair[1].metadata.get("chunk_index", 0),
            )
        )
        return [
            rag.RetrievedChunk(
                source=item.source,
                page=item.page,
                section=item.section,
                score=score,
                text=item.text,
                metadata=item.metadata,
            )
            for score, item in scored[:top_k]
        ]

    def count(self) -> int:
        return len(self._items)


def _canned_chat():
    def chat(prompt: str) -> str:
        del prompt
        return "Respuesta de prueba [Fuente: doc_000.md]\n[[CONFIANZA: Media]]"

    return chat


@pytest.fixture(scope="session")
def perf_chunks(tmp_path_factory):
    """Genera 100 documentos y los trocea en ~5 000 chunks deterministas."""
    builder = _load_builder()
    target = tmp_path_factory.mktemp("perf_corpus")
    docs = builder.build_perf_documents(target, n_docs=PERF_DOC_COUNT)
    assert len(docs) == PERF_DOC_COUNT

    combined = hashlib.sha256()
    for path in sorted(docs):
        combined.update(path.read_bytes())
    assert combined.hexdigest() == PERF_CORPUS_SHA256

    tokenizer = _WordTokenizer()
    cfg = _cfg()
    chunks: list[rag.ChunkRecord] = []
    for path in docs:
        text = path.read_text(encoding="utf-8")
        chunks.extend(chunk_summary(_summary(path.name, text), cfg, tokenizer=tokenizer))
    assert PERF_CHUNK_MIN <= len(chunks) <= PERF_CHUNK_MAX
    return {"docs": docs, "chunks": chunks}


@pytest.fixture(scope="session")
def perf_store(perf_chunks):
    return _ScanStore(perf_chunks["chunks"])


def test_first_render(perf_store, fake_embedder) -> None:
    """RNF-03: primer render (motor, fakes) ≤5 s, mediana de 5."""
    cfg = _cfg()
    chat = _canned_chat()
    timings = []
    for _ in range(5):
        start = time.perf_counter()
        result = answer("¿qué dice el documento 000?", cfg, perf_store, chat, fake_embedder)
        timings.append(time.perf_counter() - start)
        assert not result.no_evidence
    median = statistics.median(timings)
    assert median <= FIRST_RENDER_BUDGET, (
        f"primer render {median:.3f}s > {FIRST_RENDER_BUDGET}s"
    )


def test_retrieval_latency(perf_store, fake_embedder) -> None:
    """RNF-03: recuperación sin generación ≤2 s, mediana de 3 consultas."""
    cfg = _cfg()
    timings = []
    for _ in range(3):
        start = time.perf_counter()
        results = retrieve("¿cuántos palets se registraron?", cfg, perf_store, fake_embedder)
        timings.append(time.perf_counter() - start)
        assert len(results) <= int(cfg.top_k)
    median = statistics.median(timings)
    assert median <= RETRIEVAL_BUDGET, (
        f"recuperación {median:.3f}s > {RETRIEVAL_BUDGET}s"
    )


def test_rerun_cache(perf_store, fake_embedder) -> None:
    """RNF-03: 10 reruns ≤5 s; cada rerun embebe solo la pregunta, sin
    re-embeber el corpus (0 embeddings nuevos del corpus)."""
    cfg = _cfg()
    chat = _canned_chat()
    before = len(fake_embedder.batch_sizes)
    start = time.perf_counter()
    for _ in range(10):
        answer("¿qué dice el documento 000?", cfg, perf_store, chat, fake_embedder)
    elapsed = time.perf_counter() - start
    new_batches = fake_embedder.batch_sizes[before:]

    assert elapsed <= RERUN_BUDGET, f"10 reruns {elapsed:.3f}s > {RERUN_BUDGET}s"
    assert len(new_batches) == 10
    assert all(size == 1 for size in new_batches)  # solo la pregunta, no el corpus


def test_memory_budget(perf_chunks) -> None:
    """RNF-04: el chunking del corpus (100 docs / ~5 000 chunks) no crece sin
    límite; pico `tracemalloc` ≤ MEMORY_BUDGET (proxy del RSS del contenedor)."""
    cfg = _cfg()
    tokenizer = _WordTokenizer()
    tracemalloc.start()
    for path in perf_chunks["docs"]:
        text = path.read_text(encoding="utf-8")
        chunk_summary(_summary(path.name, text), cfg, tokenizer=tokenizer)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert peak <= MEMORY_BUDGET, f"pico de memoria {peak} bytes > {MEMORY_BUDGET}"
