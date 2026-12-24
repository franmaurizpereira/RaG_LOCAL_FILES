"""Tests de guardas de `--prune` y `--rebuild` (T-33; RF-23, §7.6).

Operaciones destructivas con fakes inyectables: sin red ni Chroma/Ollama reales.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import rag
from scripts import ingest as ingest_mod

pytestmark = pytest.mark.integration


def _env(tmp_path: Path) -> dict[str, str]:
    from rag.config import DEFAULTS

    env = dict(DEFAULTS)
    env["SOURCES_DIR"] = str(tmp_path / "sources")
    env["CHROMA_DIR"] = str(tmp_path / "chroma")
    env["SOURCES_MOUNT_REQUIRED"] = "false"
    return env


class FakeLLM:
    """Cliente de chat que devuelve un resumen válido (≥60 palabras)."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, prompt: str) -> str:
        del prompt
        self.calls += 1
        return "Resumen de prueba " * 40


class FakeIndexStore:
    """Índice en memoria con la interfaz que consume el pipeline."""

    def __init__(self, chunks=None) -> None:
        self.items: list[rag.ChunkRecord] = list(chunks or [])

    def ensure_schema(self, *, rebuild: bool = False, embed_dim=None) -> None:
        del embed_dim
        if rebuild:
            self.items = []

    def reindex_source(self, chunks, embeddings) -> SimpleNamespace:
        del embeddings
        source = chunks[0].metadata["source"] if chunks else ""
        self.delete_source(source)
        ids = {chunk.id for chunk in chunks}
        self.items = [item for item in self.items if item.id not in ids]
        self.items.extend(chunks)
        return SimpleNamespace(ok=True, cleanup_failed=False, chunks=len(chunks))

    def delete_source(self, source: str) -> int:
        before = len(self.items)
        self.items = [item for item in self.items if item.metadata.get("source") != source]
        return before - len(self.items)

    def count(self) -> int:
        return len(self.items)

    @property
    def collection(self):
        return self

    def get(self, include=None, where=None) -> dict:
        del include
        items = self.items
        if where is not None:
            items = [c for c in items if c.metadata.get("source") == where.get("source")]
        return {"ids": [c.id for c in items], "metadatas": [c.metadata for c in items]}


def _chunk(source: str, index: int = 0) -> rag.ChunkRecord:
    return rag.ChunkRecord(
        id=f"c1-{source}-{index}",
        text=f"texto de {source}",
        metadata={
            "source": source,
            "chunk_index": index,
            "chunk_total": 1,
            "source_sha256": "a" * 64,
        },
    )


def _write_doc(tmp_path: Path) -> Path:
    sources = tmp_path / "sources"
    sources.mkdir(parents=True, exist_ok=True)
    (sources / "notas.md").write_text("Texto de notas.\n" * 40, encoding="utf-8")
    return sources


# --------------------------------------------------------------------------- #


def test_requires_yes(tmp_path, fake_tokenizer, fake_embedder) -> None:
    """T-33: `--prune` y `--rebuild` sin `--yes` salen 6 sin tocar el índice."""
    _write_doc(tmp_path)
    env = _env(tmp_path)
    store = FakeIndexStore([_chunk("viejo.md")])

    code = ingest_mod.main(
        ["--prune", "--report", str(tmp_path / "report.json")],
        env=env,
        store=store,
    )
    assert code == 6
    assert store.count() == 1

    code2 = ingest_mod.main(
        ["--rebuild", "--report", str(tmp_path / "report.json")],
        env=env,
        store=store,
    )
    assert code2 == 6
    assert store.count() == 1


def test_zero_docs(tmp_path) -> None:
    """T-33: `--prune` con 0 documentos sale 6 y deja `count()` intacto."""
    (tmp_path / "sources").mkdir(parents=True, exist_ok=True)
    env = _env(tmp_path)
    store = FakeIndexStore([_chunk("viejo.md")])

    code = ingest_mod.main(
        ["--prune", "--yes", "--report", str(tmp_path / "report.json")],
        env=env,
        store=store,
    )

    assert code == 6
    assert store.count() == 1


def test_only_conflict(tmp_path) -> None:
    """T-33: `--prune --only` y `--rebuild --only/--prune` se rechazan con 6."""
    _write_doc(tmp_path)
    env = _env(tmp_path)
    store = FakeIndexStore()
    report = str(tmp_path / "report.json")

    assert (
        ingest_mod.main(
            ["--prune", "--yes", "--only", "notas.md", "--report", report],
            env=env,
            store=store,
        )
        == 6
    )
    assert (
        ingest_mod.main(
            ["--rebuild", "--yes", "--only", "notas.md", "--report", report],
            env=env,
            store=store,
        )
        == 6
    )
    assert (
        ingest_mod.main(
            ["--rebuild", "--yes", "--prune", "--report", report],
            env=env,
            store=store,
        )
        == 6
    )


def test_not_mounted(tmp_path) -> None:
    """T-33: `--prune` sin montaje confirmado y `auto` sale 6."""
    _write_doc(tmp_path)
    env = _env(tmp_path)
    env["SOURCES_MOUNT_REQUIRED"] = "auto"
    store = FakeIndexStore([_chunk("viejo.md")])

    code = ingest_mod.main(
        ["--prune", "--yes", "--report", str(tmp_path / "report.json")],
        env=env,
        store=store,
        mount_probe=lambda path: False,
        container_probe=lambda: False,
    )

    assert code == 6
    assert store.count() == 1


def test_dry_run(tmp_path, fake_tokenizer, fake_embedder) -> None:
    """T-33: `--prune --dry-run` informa del plan y no borra nada."""
    _write_doc(tmp_path)
    env = _env(tmp_path)
    store = FakeIndexStore([_chunk("viejo.md"), _chunk("notas.md")])
    report_path = tmp_path / "report.json"

    code = ingest_mod.main(
        ["--prune", "--yes", "--dry-run", "--report", str(report_path)],
        env=env,
        store=store,
        llm=FakeLLM(),
        embedder=fake_embedder,
        tokenizer=fake_tokenizer,
    )

    assert code == 0
    assert {c.metadata["source"] for c in store.items} == {"viejo.md", "notas.md"}
    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["counters"]["pruned_chunks"] == 1


def test_deletes_orphans(tmp_path, fake_tokenizer, fake_embedder) -> None:
    """T-33: `--prune --yes` borra exactamente los chunks de fuentes ausentes."""
    _write_doc(tmp_path)
    env = _env(tmp_path)
    store = FakeIndexStore(
        [_chunk("viejo.md"), _chunk("viejo.md", 1), _chunk("notas.md")]
    )
    report_path = tmp_path / "report.json"

    code = ingest_mod.main(
        ["--prune", "--yes", "--report", str(report_path)],
        env=env,
        store=store,
        llm=FakeLLM(),
        embedder=fake_embedder,
        tokenizer=fake_tokenizer,
    )

    assert code == 0
    assert {c.metadata["source"] for c in store.items} == {"notas.md"}
    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["counters"]["pruned_chunks"] == 2
