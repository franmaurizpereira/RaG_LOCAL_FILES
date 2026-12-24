"""Embeddings por lotes con reintentos y dimensión constante (T-22, RF-16).

El cliente de Ollama es inyectable y el ``sleep`` del backoff usa un reloj
inyectable (``clock``) para que los tests no esperen tiempo real (RNF-13). La
dimensión debe ser constante en todos los lotes; un modelo ausente produce un
`EmbedError` con causa ``modelo`` (código 3).
"""

from __future__ import annotations

import time

__all__ = [
    "EmbedError",
    "ModelMissingError",
    "OllamaEmbedder",
    "embed_texts",
    "is_model_missing",
]


class ModelMissingError(Exception):
    """El modelo de embeddings no está disponible en Ollama (código 3)."""


class EmbedError(Exception):
    """Fallo de embeddings con una causa estable para el informe (§7.6)."""

    def __init__(self, cause: str, message: str = "") -> None:
        self.cause = cause
        self.message = message or cause
        super().__init__(self.message)


def _default_client(cfg):
    """Cliente Ollama real con `host` y `timeout` (RF-16, §7.1.1/§7.1.5).

    El import es lazy para no tocar la red ni importar `ollama` en los tests.
    """
    import ollama

    return ollama.Client(host=cfg.ollama_base_url, timeout=cfg.embed_timeout)


def is_model_missing(exc: BaseException) -> bool:
    """Detecta «modelo ausente» en una excepción del cliente Ollama (M2).

    Cubre `ollama.ResponseError` con `status_code == 404` y mensajes que
    indican «not found» cuando el cliente no expone el código de estado.
    """
    if getattr(exc, "status_code", None) == 404:
        return True
    message = str(exc).lower()
    return "not found" in message or "model not found" in message


class OllamaEmbedder:
    """Adaptador sobre el cliente Ollama real (C-35, RF-16).

    Implementa el contrato inyectable ``embed(list[str]) -> list[list[float]]``
    que consume `embed_texts`: llama a
    ``ollama.Client.embed(model=cfg.embed_model, input=batch, options=...)`` y
    desempaqueta ``response.embeddings`` (``EmbedResponse``). Propaga
    ``EMBED_MODEL`` y respeta ``EMBED_TIMEOUT`` al construir el cliente con
    `_default_client` (host + timeout); el mecanismo de timeout/reintentos por
    lote lo sigue gestionando `embed_texts`. Un modelo ausente (404) se
    traduce a `ModelMissingError` (código 3, M2); el resto de excepciones se
    propaga tal cual.
    """

    def __init__(self, cfg, *, client=None, options=None):
        self.cfg = cfg
        self._client = client
        self._options = dict(options) if options else None

    @property
    def client(self):
        """Cliente Ollama real (lazy), reutilizando `_default_client`."""
        if self._client is None:
            self._client = _default_client(self.cfg)
        return self._client

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embebe un lote y devuelve ``response.embeddings``."""
        kwargs = {"model": self.cfg.embed_model, "input": list(texts)}
        if self._options is not None:
            kwargs["options"] = self._options
        try:
            response = self.client.embed(**kwargs)
        except Exception as exc:
            if is_model_missing(exc):
                raise ModelMissingError(
                    f"modelo de embeddings ausente: {self.cfg.embed_model}"
                ) from exc
            raise
        return list(response.embeddings)


def _sleeper(clock):
    if clock is None:
        return time.sleep
    sleep = getattr(clock, "sleep", None)
    return sleep if sleep is not None else clock


def _now(clock):
    """Reloj inyectable para medir `EMBED_TIMEOUT` sin esperar tiempo real."""
    if clock is None:
        return time.monotonic
    return clock


def _backoff(attempt: int, cfg) -> float:
    """Espera exponencial con tope ``RETRY_BACKOFF_MAX``."""
    wait = float(cfg.retry_backoff_base) * (2 ** attempt)
    return min(wait, float(cfg.retry_backoff_max))


def _batches(texts: list[str], batch_size: int):
    for start in range(0, len(texts), batch_size):
        yield texts[start : start + batch_size]


def _embed_batch(batch: list[str], cfg, client, sleeper, now):
    attempts = int(cfg.retry_attempts)
    timeout = float(cfg.embed_timeout)
    for attempt in range(attempts):
        start = now()
        try:
            result = client.embed(batch)
        except ModelMissingError as exc:
            raise EmbedError(
                "modelo",
                "modelo de embeddings ausente; ejecuta scripts/bootstrap_models.py",
            ) from exc
        except Exception as exc:
            if attempt + 1 < attempts:
                sleeper(_backoff(attempt, cfg))
                continue
            raise EmbedError("error", f"fallo de embeddings: {exc}") from exc
        else:
            if now() - start > timeout:
                raise EmbedError(
                    "timeout",
                    f"el embedding excedió EMBED_TIMEOUT ({timeout:g} s)",
                )
            if not isinstance(result, list) or len(result) != len(batch):
                raise EmbedError(
                    "error",
                    "el cliente devolvió un número de vectores incorrecto",
                )
            return result
    raise EmbedError("error", "sin reintentos disponibles")  # pragma: no cover


def embed_texts(texts: list[str], cfg, client=None, *, clock=None, budget=None) -> list[list[float]]:
    """Embebe `texts` por lotes y valida dimensión constante (RF-16).

    Los textos vacíos o solo whitespace se descartan (RF-16: no se embebe
    texto vacío). ``budget`` (segundos) es el presupuesto total opcional de la
    operación (RNF-13): si se supera, se aborta con `EmbedError` de causa
    ``timeout``. Usa ``clock`` (reloj inyectable) para medir sin tiempo real.
    """
    client = client or OllamaEmbedder(cfg)
    sleeper = _sleeper(clock)
    now = _now(clock)

    texts = [text for text in texts if text and text.strip()]

    vectors: list[list[float]] = []
    start = now()
    for batch in _batches(texts, int(cfg.embed_batch_size)):
        vectors.extend(_embed_batch(batch, cfg, client, sleeper, now))
        if budget is not None and now() - start > float(budget):
            raise EmbedError(
                "timeout",
                f"el embedding excedió el presupuesto ({float(budget):g} s)",
            )

    if vectors and len({len(vector) for vector in vectors}) != 1:
        raise EmbedError("dimension", "la dimensión de los embeddings no es constante")
    return vectors
