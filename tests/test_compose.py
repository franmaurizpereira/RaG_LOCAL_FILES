"""Tests de `docker-compose.yml` (T-37; RF-03, RNF-01).

Validan la estructura del compose parseando el YAML (PyYAML es dependencia
runtime): sin `podman` ni `podman-compose` en la suite por defecto. La
compatibilidad real se verifica aparte con `podman-compose config`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / "docker-compose.yml"


def _compose() -> dict:
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))


def test_config_valid() -> None:
    """T-37: el compose es YAML válido con los dos servicios y `build`/`depends_on`."""
    data = _compose()
    services = data["services"]
    assert set(services) == {"ollama", "rag-app"}

    ollama = services["ollama"]
    assert ollama["image"].startswith("ollama/ollama:")

    rag = services["rag-app"]
    assert rag["build"]["context"] == "."
    assert rag["depends_on"] == ["ollama"]
    assert rag["environment"]["OLLAMA_BASE_URL"] == "http://ollama:11434"


def test_volumes() -> None:
    """T-37: tres puntos de montaje y `OLLAMA_MODELS` coincide con `/models`."""
    data = _compose()
    assert set(data["volumes"]) == {"ollama_models", "chroma_data"}

    ollama = data["services"]["ollama"]
    assert ollama["environment"]["OLLAMA_MODELS"] == "/models"
    assert "ollama_models:/models" in ollama["volumes"]

    rag = data["services"]["rag-app"]
    assert "./sources:/app/sources:Z" in rag["volumes"]
    assert "chroma_data:/data/chroma" in rag["volumes"]


def test_loopback() -> None:
    """T-37: los puertos publican por defecto en loopback (bind configurable)."""
    data = _compose()
    ollama_port = data["services"]["ollama"]["ports"][0]
    rag_port = data["services"]["rag-app"]["ports"][0]
    assert ollama_port == "${OLLAMA_BIND:-127.0.0.1}:11434:11434"
    assert rag_port == "${RAG_BIND:-127.0.0.1}:8501:8501"
    assert "127.0.0.1" in ollama_port
    assert "127.0.0.1" in rag_port


def test_start_period() -> None:
    """T-37: `rag-app` declara `start_period` para el primer arranque (≥900 s)."""
    data = _compose()
    health = data["services"]["rag-app"]["healthcheck"]
    assert health["start_period"] == "900s"
    assert health["interval"] == "15s"
    assert health["timeout"] == "5s"
    assert health["retries"] == 5
    # healthcheck con python + urllib a /_stcore/health (la imagen sí trae Python).
    joined = " ".join(str(item) for item in health["test"])
    assert "python" in joined
    assert "_stcore/health" in joined
