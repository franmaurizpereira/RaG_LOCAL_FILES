"""Contratos de `.dockerignore` y `.gitignore` (T-06; RF-04, RNF-05)."""

from __future__ import annotations

import fnmatch
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]


def _patterns(name: str) -> list[str]:
    path = ROOT / name
    assert path.is_file(), f"falta {name}"
    patterns: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            patterns.append(line)
    return patterns


def _matches(pattern: str, path: str) -> bool:
    if pattern.startswith("!"):
        return False
    pattern = pattern.strip("/")
    path = path.strip("/")
    if any(char in pattern for char in "*?["):
        return any(
            fnmatch.fnmatch(part, pattern) for part in path.split("/")
        ) or fnmatch.fnmatch(path, pattern)
    return path == pattern or path.startswith(pattern + "/")


def test_dockerignore_patterns() -> None:
    """T-06: patrones obligatorios, sin negaciones y sin excluir artefactos de test."""
    patterns = _patterns(".dockerignore")
    assert not any(pattern.startswith("!") for pattern in patterns)

    required = {
        ".git",
        ".env",
        "sources",
        "specs",
        "data",
        ".venv",
        ".pytest_cache",
        "__pycache__",
        "*.pyc",
        "*.pyo",
    }
    assert required <= set(patterns), f"faltan patrones: {required - set(patterns)}"

    must_stay_in_context = (
        "tests/test_config.py",
        "tests/conftest.py",
        "requirements-dev.txt",
        "pyproject.toml",
        ".env.example",
        "app.py",
        "rag/config.py",
        "scripts/ingest.py",
        "css/style.css",
    )
    for path in must_stay_in_context:
        assert not any(
            _matches(pattern, path) for pattern in patterns
        ), f"{path} no debe quedar excluido del contexto de build"


def test_gitignore() -> None:
    """T-06: `.env`, datos del usuario y cachés quedan fuera de Git."""
    patterns = _patterns(".gitignore")
    positive = [pattern for pattern in patterns if not pattern.startswith("!")]

    required = {
        ".env",
        "sources/",
        "sources/.summaries/",
        "data/",
        ".chroma/",
        ".tiktoken/",
        ".venv/",
        ".pytest_cache/",
        "__pycache__/",
    }
    assert required <= set(patterns), f"faltan patrones: {required - set(patterns)}"

    assert any(_matches(pattern, ".env") for pattern in positive)
    assert not any(_matches(pattern, ".env.example") for pattern in positive)
