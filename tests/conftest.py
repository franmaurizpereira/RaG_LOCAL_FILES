"""Fakes compartidos de la suite (C-24, C-27, C-28).

Ningún test por defecto debe tocar Tesseract, tiktoken real, la red ni las
sondas de montaje/contenedor del host. Estos objetos se inyectan explícitamente.
"""

from __future__ import annotations

import hashlib
import math
from typing import Any

import pytest

import rag

TIKTOKEN_CACHE_FILE = "9b5ad71b2ce5302211f9c61530b329a4922fc6a4"


class FakeLangChecker:
    """Comprueba idiomas contra un conjunto en memoria, sin ejecutar binarios."""

    def __init__(self, available: set[str] | None = None) -> None:
        self.available = set(available or {"spa", "eng"})
        self.calls: list[list[str]] = []

    def __call__(self, langs: list[str]) -> bool:
        self.calls.append(list(langs))
        return set(langs) <= self.available


class FakeProbe:
    """Sonda inyectable con valor mutable; registra cada invocación."""

    def __init__(self, value: Any) -> None:
        self.value = value
        self.calls: list[tuple[Any, ...]] = []

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.calls.append((*args, *kwargs.values()))
        if callable(self.value):
            return self.value(*args, **kwargs)
        return self.value


class FakeClock:
    """Reloj virtual: `sleep` avanza el tiempo sin esperar."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = float(start)
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(float(seconds))
        self.now += float(seconds)


class FakeTokenizer:
    """Tokenizer por palabras; no importa ni descarga tiktoken."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def encode(self, text: str) -> list[str]:
        self.calls.append(text)
        return text.split()

    def decode(self, tokens: list[str]) -> str:
        return " ".join(tokens)

    def __call__(self, text: str) -> list[str]:
        return self.encode(text)


class FakeChat:
    """Cliente de chat que registra llamadas y devuelve una respuesta canned."""

    DEFAULT_REPLY = (
        "Respuesta de prueba [Fuente: notas.md]\n[[CONFIANZA: Alta]]"
    )

    def __init__(self, reply: str | None = None, mode: str = "ok") -> None:
        self.reply = self.DEFAULT_REPLY if reply is None else reply
        self.mode = mode
        self.calls: list[dict[str, Any]] = []

    def chat(self, messages: Any, **kwargs: Any) -> str:
        self.calls.append({"messages": messages, **kwargs})
        if self.mode == "raise":
            raise RuntimeError("fallo simulado de chat")
        if self.mode == "timeout":
            raise TimeoutError("timeout simulado de chat")
        if self.mode == "empty":
            return ""
        return self.reply

    def __call__(self, messages: Any, **kwargs: Any) -> str:
        return self.chat(messages, **kwargs)


class FakeEmbedder:
    """Embeddings deterministas L2-normalizados; registra tamaños de lote."""

    def __init__(self, dim: int = 8) -> None:
        self.dim = dim
        self.batch_sizes: list[int] = []
        self.calls: list[list[str]] = []

    def _vector(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        raw = [byte / 255.0 for byte in digest[: self.dim]]
        norm = math.sqrt(sum(value * value for value in raw)) or 1.0
        return [value / norm for value in raw]

    def embed(self, texts: list[str]) -> list[list[float]]:
        texts = list(texts)
        self.batch_sizes.append(len(texts))
        self.calls.append(texts)
        return [self._vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)

    def __call__(self, texts: list[str]) -> list[list[float]]:
        return self.embed(texts)


class FakeStore:
    """Índice en memoria con la interfaz mínima de `IndexStore`."""

    def __init__(self) -> None:
        self.items: list[rag.ChunkRecord] = []

    def delete_source(self, source: str) -> int:
        before = len(self.items)
        self.items = [item for item in self.items if item.metadata.get("source") != source]
        return before - len(self.items)

    def upsert(self, chunks: list[rag.ChunkRecord]) -> None:
        ids = {chunk.id for chunk in chunks}
        self.items = [item for item in self.items if item.id not in ids]
        self.items.extend(chunks)

    def count(self) -> int:
        return len(self.items)

    def query(self, vector: list[float], top_k: int) -> list[rag.RetrievedChunk]:
        del vector, top_k
        return []

    def collection_meta(self) -> dict[str, Any]:
        return {}


@pytest.fixture
def fake_lang_checker() -> FakeLangChecker:
    return FakeLangChecker()


@pytest.fixture
def fake_mount_probe() -> FakeProbe:
    return FakeProbe(True)


@pytest.fixture
def fake_container_probe() -> FakeProbe:
    return FakeProbe(False)


@pytest.fixture
def fake_clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def fake_sleep(fake_clock: FakeClock):
    return fake_clock.sleep


@pytest.fixture
def fake_tokenizer() -> FakeTokenizer:
    return FakeTokenizer()


@pytest.fixture
def fake_chat() -> FakeChat:
    return FakeChat()


@pytest.fixture
def fake_embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def fake_store() -> FakeStore:
    return FakeStore()


@pytest.fixture
def tiktoken_cache_dir(tmp_path, monkeypatch):
    """Caché de test vacío con el nombre pinneado; nunca descarga."""
    cache = tmp_path / "tiktoken"
    cache.mkdir()
    (cache / TIKTOKEN_CACHE_FILE).write_bytes(b"")
    monkeypatch.setenv("TIKTOKEN_CACHE_DIR", str(cache))
    return cache
