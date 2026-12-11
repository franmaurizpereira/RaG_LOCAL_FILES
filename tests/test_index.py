"""Tests de `rag/index.py` (T-23, T-24; RF-17, RNF-02).

Usan `chromadb.PersistentClient` embebido en `tmp_path` (Chroma temporal), sin
red ni telemetría (``anonymized_telemetry=False``).
"""

from __future__ import annotations

import hashlib
from types import SimpleNamespace

import pytest

import rag
from rag.chunking import chunk_id
from rag.index import IndexStore, SchemaMismatchError

pytestmark = pytest.mark.integration


def _cfg(tmp_path, **overrides):
    defaults = dict(
        chroma_dir=str(tmp_path / "chroma"),
        chroma_collection="rag_documents",
        embed_model="nomic-embed-text:v1.5",
        chunk_size=512,
        chunk_overlap=64,
        embed_batch_size=32,
        summary_language="es",
    )
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _vec(seed: str, dim: int = 8) -> list[float]:
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    return [byte / 255.0 for byte in digest[:dim]]


def _chunks_and_embeddings(source: str, n: int, sha: str = "a" * 64):
    chunks: list[rag.ChunkRecord] = []
    embeddings: list[list[float]] = []
    for index in range(n):
        text = f"{source} fragmento {index}"
        metadata = {
            "source": source,
            "source_sha256": sha,
            "chunk_index": index,
            "chunk_total": n,
        }
        chunks.append(
            rag.ChunkRecord(id=chunk_id(source, index, sha), text=text, metadata=metadata)
        )
        embeddings.append(_vec(f"{source}:{index}"))
    return chunks, embeddings


# --------------------------------------------------------------------------- #
# T-23
# --------------------------------------------------------------------------- #


def test_persistence(tmp_path) -> None:
    """T-23: el índice persiste entre instancias y conserva metadatos."""
    cfg = _cfg(tmp_path)
    store = IndexStore(cfg)
    store.ensure_schema(embed_dim=8)
    chunks, embeddings = _chunks_and_embeddings("a.md", 3)
    store.upsert(chunks, embeddings)
    assert store.count() == 3

    reopened = IndexStore(cfg)
    reopened.ensure_schema(embed_dim=8)
    assert reopened.count() == 3
    meta = reopened.collection_meta()
    assert meta["embed_model"] == cfg.embed_model
    assert meta["embed_dim"] == 8
    assert meta["schema_version"] == rag.SCHEMA_VERSION


def test_model_change_requires_rebuild(tmp_path) -> None:
    """T-23: cambiar `EMBED_MODEL` sin `--rebuild` ⇒ SchemaMismatchError (7)."""
    cfg = _cfg(tmp_path)
    store = IndexStore(cfg)
    store.ensure_schema(embed_dim=8)

    changed = IndexStore(_cfg(tmp_path, embed_model="otro-modelo:v2"))
    with pytest.raises(SchemaMismatchError):
        changed.ensure_schema(embed_dim=8)


def test_rebuild(tmp_path) -> None:
    """T-23: `--rebuild` recrea la colección y actualiza metadatos."""
    cfg = _cfg(tmp_path)
    store = IndexStore(cfg)
    store.ensure_schema(embed_dim=8)
    chunks, embeddings = _chunks_and_embeddings("a.md", 3)
    store.upsert(chunks, embeddings)
    assert store.count() == 3

    store.ensure_schema(rebuild=True, embed_dim=8)
    assert store.count() == 0
    assert store.collection_meta()["embed_model"] == cfg.embed_model


def test_missing_embed_dim_flagged(tmp_path) -> None:
    """M1: una colección sin `embed_dim` (bug de `--rebuild`) es incompatible.

    `_check_compatibility` no debe saltarse el chequeo de dimensión cuando el
    metadato `embed_dim` falta: reabrir con dimensión conocida debe lanzar
    `SchemaMismatchError` (código 7).
    """
    cfg = _cfg(tmp_path)
    store = IndexStore(cfg)
    store.ensure_schema(rebuild=True)  # sin embed_dim (reproduce M1)

    reopened = IndexStore(cfg)
    with pytest.raises(SchemaMismatchError):
        reopened.ensure_schema(embed_dim=8)


def test_ensure_schema_readonly_does_not_create(tmp_path) -> None:
    """BUG-3: `readonly=True` (ruta de consulta) no crea el esquema.

    En un Chroma nuevo, `readonly=True` no crea la colección, deja
    `count() == 0` y devuelve `None`. El modo normal (ingesta) sí la crea
    con `embed_dim` en `collection_meta()`, y una segunda validación no lanza.
    """
    cfg = _cfg(tmp_path)
    store = IndexStore(cfg)

    # En un directorio Chroma nuevo, readonly no crea nada.
    assert store.ensure_schema(readonly=True) is None
    assert store.count() == 0
    assert store.collection is None
    assert store.collection_meta() == {}

    # La colección NO debe existir tras la llamada readonly.
    try:
        store.client.get_collection(cfg.chroma_collection)
    except Exception:
        pass
    else:
        pytest.fail("readonly no debe crear la colección")

    # El modo normal (ingesta) crea la colección con `embed_dim`.
    assert store.ensure_schema(embed_dim=8) is not None
    assert store.collection_meta()["embed_dim"] == 8

    # Una segunda validación del esquema no lanza.
    store.ensure_schema(embed_dim=8)
    assert store.count() == 0


def test_no_telemetry(tmp_path) -> None:
    """T-23: telemetría y reset desactivados en los ajustes del cliente."""
    cfg = _cfg(tmp_path)
    store = IndexStore(cfg)
    store.ensure_schema(embed_dim=8)
    settings = store.client.get_settings()
    assert settings.anonymized_telemetry is False
    assert settings.allow_reset is False


# --------------------------------------------------------------------------- #
# T-24
# --------------------------------------------------------------------------- #


def test_reindex_modified_source(tmp_path) -> None:
    """T-24: reindexar una fuente modificada deja solo los chunks nuevos."""
    cfg = _cfg(tmp_path)
    store = IndexStore(cfg)
    store.ensure_schema(embed_dim=8)

    old_chunks, old_emb = _chunks_and_embeddings("a.md", 3, sha="1" * 64)
    store.reindex_source(old_chunks, old_emb)
    assert store.get_by_source("a.md") == [c.id for c in old_chunks]

    new_chunks, new_emb = _chunks_and_embeddings("a.md", 5, sha="2" * 64)
    outcome = store.reindex_source(new_chunks, new_emb)
    assert outcome.ok is True
    assert not outcome.cleanup_failed
    assert store.get_by_source("a.md") == [c.id for c in new_chunks]
    assert store.count() == 5

    metadatas = store.get_metadatas("a.md")
    assert all(m["chunk_total"] == 5 for m in metadatas)


def test_interrupted_upsert_cleanup(tmp_path, monkeypatch) -> None:
    """T-24: fallo a mitad del upsert ⇒ limpieza por `source` (0 chunks)."""
    cfg = _cfg(tmp_path, embed_batch_size=2)
    store = IndexStore(cfg)
    store.ensure_schema(embed_dim=8)

    chunks, embeddings = _chunks_and_embeddings("a.md", 4)
    real_upsert = store.collection.upsert
    calls = {"n": 0}

    def flaky_upsert(**kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("fallo a mitad del upsert")
        return real_upsert(**kwargs)

    monkeypatch.setattr(store.collection, "upsert", flaky_upsert)
    outcome = store.reindex_source(chunks, embeddings)

    assert outcome.ok is False
    assert outcome.cleanup_failed is False
    assert store.get_by_source("a.md") == []


def test_cleanup_failure_reported(tmp_path, monkeypatch) -> None:
    """T-24: si la limpieza también falla, se reporta `cleanup_failed`."""
    cfg = _cfg(tmp_path, embed_batch_size=2)
    store = IndexStore(cfg)
    store.ensure_schema(embed_dim=8)

    chunks, embeddings = _chunks_and_embeddings("a.md", 4)
    real_upsert = store.collection.upsert
    calls = {"n": 0}

    def flaky_upsert(**kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("fallo a mitad del upsert")
        return real_upsert(**kwargs)

    def failing_delete(**kwargs):
        del kwargs
        raise RuntimeError("fallo de limpieza")

    monkeypatch.setattr(store.collection, "upsert", flaky_upsert)
    monkeypatch.setattr(store.collection, "delete", failing_delete)
    outcome = store.reindex_source(chunks, embeddings)

    assert outcome.ok is False
    assert outcome.cleanup_failed is True
