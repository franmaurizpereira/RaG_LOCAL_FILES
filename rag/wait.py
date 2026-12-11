"""Espera a que Ollama responda `GET {OLLAMA_BASE_URL}/api/tags` (RF-05).

Solo usa la librería estándar (`urllib`) y expone sonda, reloj y `sleep`
inyectables para que los tests no abran sockets.
"""

from __future__ import annotations

import os
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence

__all__ = ["main", "tags_url", "wait_for_ollama"]

DEFAULT_BASE_URL = "http://localhost:11434"
DEFAULT_INTERVAL = 2.0
DEFAULT_TIMEOUT = 300.0
DEFAULT_REQUEST_TIMEOUT = 5.0


def tags_url(base_url: str) -> str:
    """URL del endpoint de modelos de Ollama, sin doble barra."""
    return base_url.rstrip("/") + "/api/tags"


def _probe(url: str, request_timeout: float) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=request_timeout) as response:
            status = getattr(response, "status", 200)
            return 200 <= int(status) < 300
    except (urllib.error.URLError, OSError, ValueError):
        return False


def wait_for_ollama(
    base_url: str | None = None,
    timeout: float | None = None,
    *,
    interval: float = DEFAULT_INTERVAL,
    probe: Callable[[str], bool] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> bool:
    """Espera hasta que Ollama responda o se agote el timeout.

    Devuelve `True` si `/api/tags` responde 2xx antes de `timeout`; `False` en
    caso contrario (nunca lanza por indisponibilidad).
    """
    base = base_url or os.environ.get("OLLAMA_BASE_URL", DEFAULT_BASE_URL)
    if timeout is None:
        timeout = float(os.environ.get("OLLAMA_WAIT_TIMEOUT", DEFAULT_TIMEOUT))
    timeout = float(timeout)
    interval = float(interval)
    if timeout <= 0:
        return False
    if interval <= 0:
        interval = DEFAULT_INTERVAL

    url = tags_url(base)
    probe_fn = probe
    if probe_fn is None:

        def default_probe(target: str) -> bool:
            return _probe(target, min(interval, DEFAULT_REQUEST_TIMEOUT))

        probe_fn = default_probe

    deadline = clock() + timeout
    while True:
        if probe_fn(url):
            return True
        remaining = deadline - clock()
        if remaining <= 0:
            return False
        sleep(min(interval, remaining))


def main(argv: Sequence[str] | None = None) -> int:
    """CLI `python -m rag.wait`: 0 si Ollama responde, 2 si se agota."""
    del argv
    raw_timeout = os.environ.get("OLLAMA_WAIT_TIMEOUT", str(DEFAULT_TIMEOUT))
    try:
        timeout = float(raw_timeout)
    except ValueError:
        print(
            f"OLLAMA_WAIT_TIMEOUT inválido: {raw_timeout!r} (usa segundos > 0)",
            file=sys.stderr,
        )
        return 2

    base = os.environ.get("OLLAMA_BASE_URL", DEFAULT_BASE_URL)
    if wait_for_ollama(base, timeout):
        print(f"Ollama disponible en {tags_url(base)}")
        return 0
    print(
        f"Ollama no respondió en {timeout:g}s ({tags_url(base)}); "
        "revisa OLLAMA_BASE_URL y el servicio ollama.",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
