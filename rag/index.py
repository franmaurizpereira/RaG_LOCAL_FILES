"""Índice vectorial en Chroma (T-23, T-24; RF-17, RNF-02).

`IndexStore` envuelve `chromadb.PersistentClient` con telemetría desactivada y
una colección con espacio coseno (`hnsw:space=cosine`). Antes de reindexar una
fuente se borra por `source` y después se hace `upsert` por lotes; si el upsert
falla a mitad, se intenta limpiar por `source` y, si la limpieza también falla,
se reporta `cleanup_failed` (RF-17).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import rag
from .summarize import SUMMARY_PROMPT_VERSION

__all__ = ["IndexStore", "ReindexOutcome", "SchemaMismatchError"]

# Campos cuya discrepancia con la configuración activa exige `--rebuild` (§7.5.2).
_COMPAT_FIELDS = (
    "embed_model",
    "schema_version",
    "chunk_size",
    "chunk_overlap",
    "summary_prompt_version",
)


class SchemaMismatchError(Exception):
    """Índice incompatible con la configuración activa (código 7)."""


@dataclass
class ReindexOutcome:
    """Resultado de reindexar una fuente (RF-17)."""

    source: str
    ok: bool
    cleanup_failed: bool = False
    chunks: int = 0


class IndexStore:
    """Capa de persistencia sobre Chroma con esquema y limpieza por fuente."""

    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self._client = None
        self._collection = None

    @property
    def client(self):
        """Cliente `PersistentClient` (telemetría y reset desactivados)."""
        if self._client is None:
            import chromadb
            from chromadb.config import Settings

            self._client = chromadb.PersistentClient(
                path=str(self.cfg.chroma_dir),
                settings=Settings(anonymized_telemetry=False, allow_reset=False),
            )
        return self._client

    @property
    def collection(self):
        """Colección actual; exige `ensure_schema` previo."""
        return self._collection

    def _collection_meta(self, embed_dim: int | None = None) -> dict[str, Any]:
        meta: dict[str, Any] = {
            "hnsw:space": "cosine",
            "schema_version": int(rag.SCHEMA_VERSION),
            "embed_model": self.cfg.embed_model,
            "chunk_size": int(self.cfg.chunk_size),
            "chunk_overlap": int(self.cfg.chunk_overlap),
            "summary_prompt_version": int(SUMMARY_PROMPT_VERSION),
            "summary_language": self.cfg.summary_language,
        }
        if embed_dim is not None:
            meta["embed_dim"] = int(embed_dim)
        return meta

    def ensure_schema(
        self,
        *,
        rebuild: bool = False,
        embed_dim: int | None = None,
        readonly: bool = False,
    ):
        """Crea o valida la colección; ``rebuild`` la recrea desde cero.

        En modo ``readonly`` (ruta de consulta) nunca crea el esquema: si la
        colección no existe devuelve ``None`` y, si existe, la asigna sin
        validar compatibilidad (la validación es responsabilidad de la ingesta).
        """
        client = self.client
        name = self.cfg.chroma_collection

        if readonly:
            try:
                collection = client.get_collection(name)
            except Exception:
                collection = None
            self._collection = collection
            return collection

        if rebuild:
            try:
                client.delete_collection(name)
            except Exception:
                pass
            self._collection = client.create_collection(
                name=name, metadata=self._collection_meta(embed_dim)
            )
            return self._collection

        try:
            collection = client.get_collection(name)
        except Exception:
            collection = None

        if collection is None:
            self._collection = client.create_collection(
                name=name, metadata=self._collection_meta(embed_dim)
            )
            return self._collection

        self._collection = collection
        self._check_compatibility(collection, embed_dim)
        return collection

    def _check_compatibility(self, collection, embed_dim: int | None) -> None:
        meta = collection.metadata or {}
        expected = self._collection_meta(embed_dim)
        mismatches = [
            key
            for key in _COMPAT_FIELDS
            if str(meta.get(key)) != str(expected[key])
        ]
        if embed_dim is not None and str(meta.get("embed_dim")) != str(embed_dim):
            mismatches.append("embed_dim")
        if mismatches:
            raise SchemaMismatchError(
                "índice incompatible (" + ", ".join(mismatches) + "); usa --rebuild --yes"
            )

    def delete_source(self, source: str) -> int:
        """Borra los chunks de una fuente y devuelve cuántos se eliminaron."""
        collection = self.collection
        if collection is None:
            return 0
        existing = collection.get(where={"source": source}, include=[])
        count = len(existing["ids"])
        if count:
            collection.delete(where={"source": source})
        return count

    def upsert(self, chunks: list[rag.ChunkRecord], embeddings: list[list[float]]) -> None:
        """Upsert por lotes; lanza si algo falla (la limpieza es del caller)."""
        if len(chunks) != len(embeddings):
            raise ValueError("chunks y embeddings deben tener la misma longitud")
        if not chunks:
            return
        collection = self.collection
        batch_size = int(self.cfg.embed_batch_size)
        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            batch_emb = embeddings[start : start + batch_size]
            collection.upsert(
                ids=[chunk.id for chunk in batch],
                embeddings=batch_emb,
                documents=[chunk.text for chunk in batch],
                metadatas=[chunk.metadata for chunk in batch],
            )

    def reindex_source(
        self, chunks: list[rag.ChunkRecord], embeddings: list[list[float]]
    ) -> ReindexOutcome:
        """Borra por `source`, hace upsert y limpia si falla a mitad (RF-17)."""
        if not chunks:
            return ReindexOutcome(source="", ok=True)
        source = chunks[0].metadata["source"]

        self.delete_source(source)
        try:
            self.upsert(chunks, embeddings)
        except Exception:
            cleanup_failed = False
            try:
                self.delete_source(source)
            except Exception:
                cleanup_failed = True
            return ReindexOutcome(
                source=source, ok=False, cleanup_failed=cleanup_failed, chunks=0
            )
        return ReindexOutcome(source=source, ok=True, chunks=len(chunks))

    def count(self) -> int:
        """Número total de chunks indexados."""
        return self.collection.count() if self.collection is not None else 0

    def collection_meta(self) -> dict[str, Any]:
        """Metadatos de la colección (§7.5.2)."""
        return dict(self.collection.metadata or {}) if self.collection is not None else {}

    def get_by_source(self, source: str) -> list[str]:
        """IDs de los chunks de una fuente, en orden de `chunk_index`."""
        if self.collection is None:
            return []
        result = self.collection.get(where={"source": source}, include=["metadatas"])
        pairs = sorted(
            zip(result["ids"], result["metadatas"]),
            key=lambda pair: pair[1].get("chunk_index", 0),
        )
        return [chunk_id for chunk_id, _ in pairs]

    def get_metadatas(self, source: str) -> list[dict[str, Any]]:
        """Metadatos de los chunks de una fuente, ordenados por `chunk_index`."""
        if self.collection is None:
            return []
        result = self.collection.get(where={"source": source}, include=["metadatas"])
        metadatas = result.get("metadatas") or []
        return sorted(metadatas, key=lambda metadata: metadata.get("chunk_index", 0))

    def query(self, vector: list[float], top_k: int) -> list[rag.RetrievedChunk]:
        """Consulta los `top_k` fragmentos más cercanos (coseno → similitud).

        Chroma devuelve la distancia coseno; la capa de lectura la convierte a
        similitud ``1 - distancia`` (RF-18) y repone los campos `null` del MVP
        (`page` se lee como `None`).
        """
        if self.collection is None:
            return []
        result = self.collection.query(
            query_embeddings=[vector],
            n_results=int(top_k),
            include=["documents", "metadatas", "distances"],
        )
        documents = result["documents"][0]
        metadatas = result["metadatas"][0]
        distances = result["distances"][0]
        chunks: list[rag.RetrievedChunk] = []
        for text, metadata, distance in zip(documents, metadatas, distances):
            chunks.append(
                rag.RetrievedChunk(
                    source=str(metadata.get("source", "")),
                    page=metadata.get("page"),
                    section=metadata.get("section"),
                    score=1.0 - float(distance),
                    text=text,
                    metadata=dict(metadata),
                )
            )
        return chunks
