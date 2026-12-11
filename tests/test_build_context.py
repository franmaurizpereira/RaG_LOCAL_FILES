"""Medición del contexto de build (T-45; RF-04).

La evidencia **primaria** es la línea de contexto de `podman build`; la
comprobación **secundaria** es el `tar` con `.dockerignore` (portable y
automatizable dentro del runner `rag-app:test` sin `podman`). El contexto debe
quedar por debajo de 5 MiB.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.host

ROOT = Path(__file__).resolve().parents[1]

# Umbral del contexto de build: 5 MiB (5 242 880 bytes), RF-04.
CONTEXT_LIMIT_BYTES = 5 * 1024 * 1024


def _dockerignore_patterns() -> set[str]:
    path = ROOT / ".dockerignore"
    patterns = set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            patterns.add(line)
    return patterns


def test_dockerignore_recursive_bytecode() -> None:
    """T-45: `.dockerignore` excluye bytecode en subdirectorios.

    La semántica de podman/buildah no aplica `__pycache__`/`*.pyc` a
    subdirectorios; se exigen los patrones recursivos `**/`.
    """
    patterns = _dockerignore_patterns()
    required = {"**/__pycache__", "**/*.pyc", "**/*.pyo"}
    missing = required - patterns
    assert not missing, (
        f".dockerignore debe usar patrones recursivos para bytecode: {sorted(missing)}"
    )


def test_context_size(tmp_path: Path) -> None:
    """RF-04: el contexto de build (con `.dockerignore`) es < 5 MiB."""
    assert (ROOT / ".dockerignore").is_file(), "falta .dockerignore"

    tar_path = tmp_path / "rag-build-context.tar"
    result = subprocess.run(
        [
            "tar",
            "--exclude-from=.dockerignore",
            "--exclude-vcs",
            "-cf",
            str(tar_path),
            ".",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, (
        f"tar falló al medir el contexto: {result.stderr}"
    )

    size = tar_path.stat().st_size
    assert size < CONTEXT_LIMIT_BYTES, (
        f"contexto de build de {size} bytes >= {CONTEXT_LIMIT_BYTES} (5 MiB)"
    )
