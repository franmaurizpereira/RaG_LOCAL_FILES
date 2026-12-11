"""Tests de `rag/embedding.py` (T-22; RF-16, RNF-13).

Cliente Ollama inyectable; sin red ni Ollama real en los tests.
"""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from rag.embedding import EmbedError, ModelMissingError, OllamaEmbedder, embed_texts

pytestmark = pytest.mark.integration


def _cfg(
    embed_batch_size: int = 32,
    retry_attempts: int = 3,
    retry_backoff_base: float = 1.0,
    retry_backoff_max: float = 10.0,
    embed_timeout: float = 60.0,
    ollama_base_url: str = "http://ollama:11434",
    embed_model: str = "nomic-embed-text:v1.5",
):
    return SimpleNamespace(
        embed_batch_size=embed_batch_size,
        retry_attempts=retry_attempts,
        retry_backoff_base=retry_backoff_base,
        retry_backoff_max=retry_backoff_max,
        embed_timeout=embed_timeout,
        ollama_base_url=ollama_base_url,
        embed_model=embed_model,
    )


class _FlakyEmbedder:
    """Falla `failures` veces con un error transitorio y luego devuelve."""

    def __init__(self, failures: int = 2, dim: int = 8) -> None:
        self.failures = failures
        self.dim = dim
        self.attempts = 0

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.attempts += 1
        if self.attempts <= self.failures:
            raise ConnectionError("fallo transitorio")
        return [[0.0] * self.dim for _ in texts]


class _VarDimEmbedder:
    """Devuelve una dimensión distinta por lote."""

    def __init__(self) -> None:
        self.calls = 0

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        return [[0.0] * (3 + self.calls) for _ in texts]


class _MissingModelEmbedder:
    def embed(self, texts: list[str]) -> list[list[float]]:
        del texts
        raise ModelMissingError("model 'nomic-embed-text:v1.5' not found")


class _HangingEmbedder:
    """Duerme más que `EMBED_TIMEOUT` usando el reloj fake inyectado (sin red)."""

    def __init__(self, clock, seconds: float = 2.0) -> None:
        self.clock = clock
        self.seconds = seconds
        self.calls = 0

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        self.clock.sleep(self.seconds)
        return [[0.0] for _ in texts]


# --------------------------------------------------------------------------- #


def test_batches(fake_embedder) -> None:
    """T-22: embebe en lotes ≤ `EMBED_BATCH_SIZE`."""
    cfg = _cfg(embed_batch_size=32)
    texts = [f"texto {i}" for i in range(100)]

    vectors = embed_texts(texts, cfg, client=fake_embedder)

    assert len(vectors) == 100
    assert fake_embedder.batch_sizes == [32, 32, 32, 4]
    assert all(len(vector) == fake_embedder.dim for vector in vectors)


def test_retries(fake_clock) -> None:
    """T-22: 2 fallos ⇒ 2 reintentos con backoff 1 s, 2 s (reloj fake)."""
    cfg = _cfg(retry_attempts=3, retry_backoff_base=1.0, retry_backoff_max=10.0)
    client = _FlakyEmbedder(failures=2)

    vectors = embed_texts(["uno", "dos"], cfg, client=client, clock=fake_clock)

    assert client.attempts == 3
    assert fake_clock.sleeps == [1.0, 2.0]
    assert len(vectors) == 2


def test_dim_mismatch() -> None:
    """T-22: dimensión variable aborta sin devolver vectores."""
    cfg = _cfg(embed_batch_size=2)
    client = _VarDimEmbedder()

    with pytest.raises(EmbedError) as exc:
        embed_texts(["a", "b", "c", "d"], cfg, client=client)
    assert exc.value.cause == "dimension"


def test_model_missing() -> None:
    """T-22: modelo ausente ⇒ EmbedError con instrucción de bootstrap."""
    cfg = _cfg()
    client = _MissingModelEmbedder()

    with pytest.raises(EmbedError) as exc:
        embed_texts(["uno"], cfg, client=client)
    assert exc.value.cause == "modelo"
    assert "bootstrap_models.py" in str(exc.value)


def test_timeout(fake_clock) -> None:
    """F-01: un cliente que cuelga más que `EMBED_TIMEOUT` reporta timeout."""
    cfg = _cfg(embed_timeout=1.0, retry_attempts=1)
    client = _HangingEmbedder(fake_clock, seconds=2.0)

    with pytest.raises(EmbedError) as exc:
        embed_texts(["uno"], cfg, client=client, clock=fake_clock)

    assert exc.value.cause == "timeout"
    assert "EMBED_TIMEOUT" in str(exc.value)
    assert client.calls == 1  # no se reintenta un colgado


def test_empty_texts_discarded(fake_embedder) -> None:
    """F-03: textos vacíos o solo whitespace se descartan antes de embeber."""
    cfg = _cfg()
    texts = ["", "   ", "\n\t", "válido"]

    vectors = embed_texts(texts, cfg, client=fake_embedder)

    assert len(vectors) == 1
    assert fake_embedder.calls == [["válido"]]


def test_all_empty_returns_empty(fake_embedder) -> None:
    """F-03: sin textos no vacíos ⇒ no se embebe nada y no se llama al cliente."""
    cfg = _cfg()

    assert embed_texts(["", "  ", "\n"], cfg, client=fake_embedder) == []
    assert fake_embedder.calls == []


def test_default_client_host_timeout(monkeypatch) -> None:
    """F-01: el cliente real se construye con `host` y `timeout` de la config."""
    from rag.embedding import _default_client

    captured: dict = {}

    class _FakeOllamaClient:
        def __init__(self, **kwargs) -> None:
            captured.update(kwargs)

    monkeypatch.setitem(sys.modules, "ollama", SimpleNamespace(Client=_FakeOllamaClient))
    cfg = _cfg(embed_timeout=7.5, ollama_base_url="http://ollama:11434")

    _default_client(cfg)

    assert captured.get("host") == "http://ollama:11434"
    assert captured.get("timeout") == 7.5


def test_ollama_embedder_contract() -> None:
    """C-35: `OllamaEmbedder` llama al cliente y desempaqueta `.embeddings`.

    Refleja la forma de `EmbedResponse`: el cliente fake devuelve un objeto con
    el atributo `.embeddings` (lista de vectores), no una lista directamente.
    """
    cfg = _cfg(embed_model="nomic-embed-text:v1.5")
    captured: dict = {}

    class _FakeEmbedResponse:
        def __init__(self, vectors: list[list[float]]) -> None:
            self.embeddings = vectors

    class _FakeOllamaClient:
        def embed(self, **kwargs) -> _FakeEmbedResponse:
            captured.update(kwargs)
            return _FakeEmbedResponse([[0.0, 1.0] for _ in kwargs["input"]])

    embedder = OllamaEmbedder(cfg, client=_FakeOllamaClient())
    vectors = embedder.embed(["uno", "dos"])

    assert vectors == [[0.0, 1.0], [0.0, 1.0]]
    assert captured["model"] == "nomic-embed-text:v1.5"
    assert captured["input"] == ["uno", "dos"]


def test_ollama_embedder_default_client(monkeypatch) -> None:
    """C-35: el cliente real se construye con `host` y `EMBED_TIMEOUT`."""
    captured: dict = {}

    class _FakeOllamaClient:
        def __init__(self, **kwargs) -> None:
            captured.update(kwargs)

        def embed(self, **kwargs) -> object:
            return SimpleNamespace(embeddings=[])

    monkeypatch.setitem(sys.modules, "ollama", SimpleNamespace(Client=_FakeOllamaClient))
    cfg = _cfg(embed_timeout=7.5, ollama_base_url="http://ollama:11434")

    OllamaEmbedder(cfg).embed(["uno"])

    assert captured.get("host") == "http://ollama:11434"
    assert captured.get("timeout") == 7.5


def test_embed_texts_defaults_to_ollama_embedder(monkeypatch) -> None:
    """C-35: sin cliente inyectado, `embed_texts` usa el adaptador real."""
    calls: dict = {}

    class _FakeOllamaClient:
        def __init__(self, **kwargs) -> None:
            calls["init"] = kwargs

        def embed(self, **kwargs) -> object:
            calls["embed"] = kwargs
            return SimpleNamespace(embeddings=[[0.0]])

    monkeypatch.setitem(sys.modules, "ollama", SimpleNamespace(Client=_FakeOllamaClient))
    cfg = _cfg(embed_model="nomic-embed-text:v1.5")

    vectors = embed_texts(["uno"], cfg)

    assert vectors == [[0.0]]
    assert calls["embed"]["model"] == "nomic-embed-text:v1.5"
    assert calls["embed"]["input"] == ["uno"]


class _ResponseError404(Exception):
    """Impostor de `ollama.ResponseError` con estado 404 (modelo ausente)."""

    status_code = 404

    def __str__(self) -> str:  # pragma: no cover - no se usa en el assert
        return "model 'nomic-embed-text:v1.5' not found"


class _NotFoundClient:
    """Cliente fake que lanza un 404 (modelo ausente) al embeber."""

    def embed(self, **kwargs) -> object:
        del kwargs
        raise _ResponseError404("model 'nomic-embed-text:v1.5' not found")


class _GenericErrorClient:
    """Cliente fake que lanza un error no-404 (Ollama caído, etc.)."""

    def embed(self, **kwargs) -> object:
        del kwargs
        raise ConnectionError("connection refused")


def test_ollama_embedder_model_missing() -> None:
    """M2: `ResponseError(404)` se traduce a `ModelMissingError` (código 3)."""
    cfg = _cfg(embed_model="nomic-embed-text:v1.5")
    embedder = OllamaEmbedder(cfg, client=_NotFoundClient())

    with pytest.raises(ModelMissingError):
        embedder.embed(["uno"])


def test_ollama_embedder_model_missing_via_embed_texts() -> None:
    """M2: el 404 recorre el pipeline y produce `EmbedError(cause="modelo")`."""
    cfg = _cfg()
    embedder = OllamaEmbedder(cfg, client=_NotFoundClient())

    with pytest.raises(EmbedError) as exc:
        embed_texts(["uno"], cfg, client=embedder)

    assert exc.value.cause == "modelo"


def test_ollama_embedder_preserves_other_errors() -> None:
    """M2: una excepción no-404 se propaga tal cual (no es «modelo ausente»)."""
    cfg = _cfg()
    embedder = OllamaEmbedder(cfg, client=_GenericErrorClient())

    with pytest.raises(ConnectionError):
        embedder.embed(["uno"])
