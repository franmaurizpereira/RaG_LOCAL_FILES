"""Tests de `scripts/bootstrap_models.py` (T-31; RF-05, §7.6).

Cliente Ollama inyectable: sin red ni Ollama real en los tests.
"""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest

from scripts import bootstrap_models as bootstrap

pytestmark = pytest.mark.integration


def _env(tmp_path: Path) -> dict[str, str]:
    from rag.config import DEFAULTS

    env = dict(DEFAULTS)
    env["SOURCES_DIR"] = str(tmp_path / "sources")
    env["CHROMA_DIR"] = str(tmp_path / "chroma")
    env["SOURCES_MOUNT_REQUIRED"] = "false"
    return env


class FakeOllama:
    """Cliente fake que lista y descarga modelos en memoria."""

    def __init__(self, models: dict[str, str] | None = None) -> None:
        self.models: dict[str, str] = dict(models or {})
        self.pulled: list[str] = []

    def list(self) -> dict:
        return {
            "models": [
                {"model": name, "digest": digest}
                for name, digest in self.models.items()
            ]
        }

    def pull(self, model: str):
        self.pulled.append(model)
        digest = f"sha256:{hashlib.sha256(model.encode()).hexdigest()[:16]}"
        self.models[model] = digest
        return [{"status": "success", "digest": digest}]


class UnreachableOllama:
    def list(self) -> dict:
        raise ConnectionError("no route to host")


class MissingModelOllama(FakeOllama):
    def pull(self, model: str):
        self.pulled.append(model)
        raise RuntimeError("model not found")


# --------------------------------------------------------------------------- #


def test_idempotent(tmp_path: Path) -> None:
    """T-31: descarga solo lo ausente; la 2.ª ejecución no descarga y sale 0."""
    client = FakeOllama()
    env = _env(tmp_path)

    assert bootstrap.main([], client=client, env=env) == 0
    assert client.pulled == ["llama3.1:8b", "nomic-embed-text:v1.5"]

    # Segunda ejecución: todo presente, sin pull adicional.
    assert bootstrap.main([], client=client, env=env) == 0
    assert client.pulled == ["llama3.1:8b", "nomic-embed-text:v1.5"]


def test_model_missing(tmp_path: Path) -> None:
    """T-31: `--check` con un modelo ausente sale 3 sin descargar nada."""
    client = FakeOllama(models={"llama3.1:8b": "sha256:abc"})
    env = _env(tmp_path)
    stderr = io.StringIO()

    code = bootstrap.main(["--check"], client=client, env=env, stderr=stderr)

    assert code == 3
    assert client.pulled == []
    assert "nomic-embed-text:v1.5" in stderr.getvalue()
    assert "bootstrap_models.py" in stderr.getvalue()


def test_pull_failure(tmp_path: Path) -> None:
    """T-31: un pull que falla (modelo inexistente) sale 3 con acción."""
    client = MissingModelOllama()
    env = _env(tmp_path)
    stderr = io.StringIO()

    code = bootstrap.main([], client=client, env=env, stderr=stderr)

    assert code == 3
    assert "bootstrap_models.py" in stderr.getvalue()


def test_unreachable(tmp_path: Path) -> None:
    """T-31: Ollama inaccesible al listar sale 2."""
    client = UnreachableOllama()
    env = _env(tmp_path)
    stderr = io.StringIO()

    code = bootstrap.main([], client=client, env=env, stderr=stderr)

    assert code == 2
    assert "Ollama inaccesible" in stderr.getvalue()


def test_client_timeout_selection(tmp_path: Path, monkeypatch) -> None:
    """Bugfix T-31/T-05: pull usa PULL_TIMEOUT; --check usa TAGS_TIMEOUT."""
    env = _env(tmp_path)
    captured: dict[str, float | None] = {}

    def fake_default_client(cfg, timeout=None):
        captured["timeout"] = timeout
        # Ambos modelos presentes: sin descargas reales y salida 0 en ambos modos.
        return FakeOllama(models={"llama3.1:8b": "sha256:abc",
                                  "nomic-embed-text:v1.5": "sha256:def"})

    monkeypatch.setattr(bootstrap, "default_client", fake_default_client)

    assert bootstrap.main([], env=env) == 0
    assert captured["timeout"] == 3600.0  # PULL_TIMEOUT al descargar

    captured.clear()
    assert bootstrap.main(["--check"], env=env) == 0
    assert captured["timeout"] == 5.0  # TAGS_TIMEOUT con --check


def test_json_contract(tmp_path: Path) -> None:
    """T-31: `--json` emite un objeto válido con `check` y `models`."""
    client = FakeOllama(models={"llama3.1:8b": "sha256:abc"})
    env = _env(tmp_path)
    stdout = io.StringIO()

    code = bootstrap.main(
        ["--check", "--json"], client=client, env=env, stdout=stdout
    )

    payload = json.loads(stdout.getvalue())
    assert code == 3  # nomic-embed-text ausente en --check
    assert payload["check"] is True
    names = {entry["name"] for entry in payload["models"]}
    assert names == {"llama3.1:8b", "nomic-embed-text:v1.5"}
    present = {e["name"]: e for e in payload["models"]}
    assert present["llama3.1:8b"]["digest"] == "sha256:abc"
    assert present["nomic-embed-text:v1.5"]["present"] is False
