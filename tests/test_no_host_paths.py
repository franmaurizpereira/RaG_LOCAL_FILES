"""Escaneo de rutas de host en artefactos runtime/build (T-45; RF-03, RNF-01).

B-02: el escaneo se limita a los artefactos de runtime/build
(`Dockerfile`, `docker-compose.yml`, `app.py`, `rag/**`, `scripts/**`,
`.streamlit/**`, `.env.example` y `README.md`) y excluye `specs/**`, `tests/**`
y `review.md`. Busca `/home/[^/]+`, `/Users/[^/]+` y `/root/`.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.host

ROOT = Path(__file__).resolve().parents[1]

# Artefactos runtime/build que se escanean (lista cerrada de B-02).
RUNTIME_ARTIFACTS = (
    "Dockerfile",
    "docker-compose.yml",
    "app.py",
    "rag",
    "scripts",
    ".streamlit",
    ".env.example",
    "README.md",
)

# Patrones de ruta absoluta de host prohibidos (B-02).
HOST_PATH_PATTERNS = (
    re.compile(r"/home/[^/\s]+"),
    re.compile(r"/Users/[^/\s]+"),
    re.compile(r"/root/"),
)

# Extensiones de bytecode/compilados: no son artefacto fuente y se saltan
# (el `.pyc` embebe la ruta del fuente y daría falsos positivos).
_SKIP_SUFFIXES = (".pyc", ".pyo", ".pyd", ".pyc.orig")


def _artifact_files() -> list[Path]:
    """Archivos fuente bajo los artefactos de runtime/build, sin bytecode."""
    files: list[Path] = []
    for name in RUNTIME_ARTIFACTS:
        path = ROOT / name
        if path.is_dir():
            for child in path.rglob("*"):
                if not child.is_file():
                    continue
                if "__pycache__" in child.parts:
                    continue
                if child.suffix in _SKIP_SUFFIXES:
                    continue
                files.append(child)
        elif path.is_file():
            files.append(path)
    return files


def test_runtime_artifacts_only() -> None:
    """RF-03/RNF-01: ningún artefacto runtime/build contiene rutas de host."""
    violations: list[str] = []
    for path in sorted(_artifact_files()):
        text = path.read_text(encoding="utf-8", errors="replace")
        for pattern in HOST_PATH_PATTERNS:
            for match in pattern.finditer(text):
                violations.append(
                    f"{path.relative_to(ROOT)}: {match.group(0)!r}"
                )
    assert not violations, (
        "rutas absolutas de host en artefactos runtime/build:\n"
        + "\n".join(violations)
    )
