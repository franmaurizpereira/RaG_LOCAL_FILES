"""Tests del `Dockerfile` multi-stage (T-36; RF-02, RNF-07).

Son tests textuales: parsean el Dockerfile como texto y validan la estructura
de stages, los COPY y las directivas. No requieren build real (eso se valida
aparte con `podman build --target test`).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = ROOT / "Dockerfile"

_STAGE_RE = re.compile(r"^FROM\s+\S+\s+AS\s+(\w+)\s*$", re.MULTILINE)
_SHA256 = "935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df"
_TIKTOKEN_SHA = "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"
_TIKTOKEN_FILE = "9b5ad71b2ce5302211f9c61530b329a4922fc6a4"


def _text() -> str:
    return DOCKERFILE.read_text(encoding="utf-8")


def _stages() -> dict[str, str]:
    """Devuelve `{nombre_stage: bloque de texto}` del Dockerfile."""
    text = _text()
    stages: dict[str, str] = {}
    matches = list(_STAGE_RE.finditer(text))
    for i, match in enumerate(matches):
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        stages[match.group(1)] = text[start:end]
    return stages


def test_stages() -> None:
    """T-36: existen los cuatro stages en orden base → source → test → runtime."""
    text = _text()
    names = [match.group(1) for match in _STAGE_RE.finditer(text)]
    assert names == ["base", "source", "test", "runtime"]


def test_source_stage() -> None:
    """T-36: `source` copia el código sin tests, sin `sources/` ni `.env.example`."""
    stage = _stages()["source"]
    for required in ("app.py", "rag", "scripts/", "css", ".streamlit",
                     "entrypoint.sh", "requirements.txt"):
        assert required in stage, f"source debe copiar {required}"
    assert "rm -rf scripts/dev" in stage
    for forbidden in ("tests/", "sources/", ".env.example"):
        assert forbidden not in stage, f"source no debe copiar {forbidden}"


def _copy_targets(stage: str) -> dict[str, str]:
    """Devuelve `{fuente: destino}` de todas las directivas `COPY` del stage.

    Docker copia el **contenido** de una fuente-directorio al destino indicado;
    para preservar el nombre del directorio, el destino debe nombrarlo
    explícitamente (`COPY rag ./rag`). Un `COPY rag ./` aplanaría `config.py`
    en `/app` y rompería `import rag`.
    """
    targets: dict[str, str] = {}
    for raw in stage.splitlines():
        line = raw.strip()
        if not line.startswith("COPY "):
            continue
        parts = line.split()
        dest = parts[-1]
        for source in parts[1:-1]:
            targets[source] = dest
    return targets


def test_source_copy_preserves_dirs() -> None:
    """T-36: `source` copia `rag`, `css` y `.streamlit` a su propio subdirectorio.

    Regresión: `COPY app.py rag css .streamlit ./` (o `rag/ css/ .streamlit/`)
    aplanaría el contenido de esos directorios en `/app` y el import
    `python -c "import rag"` fallaría con `ModuleNotFoundError: No module named 'rag'`.
    """
    targets = _copy_targets(_stages()["source"])
    for directory in ("rag", "css", ".streamlit"):
        dest = targets.get(directory)
        assert dest is not None, f"source debe copiar {directory}"
        assert dest.rstrip("/").endswith("/" + directory), (
            f"{directory} debe copiarse a su subdirectorio (destino que termine "
            f"en /{directory}), no aplanarse en /app"
        )


@pytest.mark.host
def test_source_stage_preserves_dirs() -> None:
    """T-36 (host): build real de `--target source` y comprobación de que los
    directorios se preservan en `/app` (no se aplanan)."""
    import subprocess

    subprocess.run(
        ["podman", "build", "--target", "source", "-t", "rag-app:source", str(ROOT)],
        check=True,
    )
    script = (
        "import os; "
        "required = ['/app/rag/config.py', '/app/css/style.css', "
        "'/app/.streamlit/config.toml']; "
        "flattened = ['/app/config.toml', '/app/style.css']; "
        "missing = [p for p in required if not os.path.exists(p)]; "
        "present = [p for p in flattened if os.path.exists(p)]; "
        "assert not missing, 'faltan: ' + repr(missing); "
        "assert not present, 'aplanados en la raiz: ' + repr(present); "
        "print('layout-ok')"
    )
    result = subprocess.run(
        ["podman", "run", "--rm", "--entrypoint", "python",
         "rag-app:source", "-c", script],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "layout-ok" in result.stdout


def test_runtime_no_tests() -> None:
    """T-36: `runtime` no copia tests, `scripts/dev/`, `pyproject.toml` ni `.env.example`."""
    stage = _stages()["runtime"]
    for forbidden in ("tests/", "scripts/dev", "pyproject.toml", ".env.example"):
        assert forbidden not in stage, f"runtime no debe contener {forbidden}"


def test_env_example_stage() -> None:
    """T-36: `.env.example` se copia solo en el stage `test` (C-26)."""
    stages = _stages()
    assert ".env.example" in stages["test"]
    assert ".env.example" not in stages["source"]
    assert ".env.example" not in stages["runtime"]


def test_entrypoint_only_runtime() -> None:
    """T-36: `ENTRYPOINT` y `CMD` solo en `runtime` (C-13)."""
    stages = _stages()
    assert "ENTRYPOINT" in stages["runtime"]
    assert "CMD" in stages["runtime"]
    for name in ("base", "source", "test"):
        assert "ENTRYPOINT" not in stages[name], f"{name} no debe declarar ENTRYPOINT"
        assert "CMD" not in stages[name], f"{name} no debe declarar CMD"


def test_base_digest() -> None:
    """T-36: la base se fija por digest `sha256:<64 hex>` (RNF-07), sin placeholder."""
    text = _text()
    match = re.search(r"^FROM\s+python:3\.12-slim-bookworm@sha256:([0-9a-f]{64})",
                      text, re.MULTILINE)
    assert match, "la base debe referenciarse con `@sha256:<64 hex>`"
    assert match.group(1) == _SHA256, "el digest no coincide con el resuelto"
    assert "PLACEHOLDER" not in text


def test_gosu_tesseract() -> None:
    """T-36: `base` instala gosu y Tesseract spa/eng con --no-install-recommends."""
    stage = _stages()["base"]
    assert "--no-install-recommends" in stage
    for pkg in ("gosu", "tesseract-ocr", "tesseract-ocr-spa", "tesseract-ocr-eng"):
        assert pkg in stage, f"base debe instalar {pkg}"
    assert "rm -rf /var/lib/apt/lists/*" in stage


def test_privilege_drop() -> None:
    """T-36: `base` crea el usuario no-root `APP_UID:APP_GID` (1000:1000)."""
    stage = _stages()["base"]
    assert "ARG APP_UID=1000" in stage
    assert "ARG APP_GID=1000" in stage
    assert "groupadd" in stage and "appgroup" in stage
    assert "useradd" in stage and "appuser" in stage
    # root solo existe en el entrypoint: no hay directiva USER que fije otro usuario.
    assert not re.search(r"^USER\b", stage, re.MULTILINE)


def test_dirs_writable() -> None:
    """T-36: `base` crea `/data/chroma` y `/app/sources` y cede `/data/chroma`."""
    stage = _stages()["base"]
    assert "mkdir -p /data/chroma /app/sources" in stage
    assert "chown -R appuser:appgroup /data/chroma" in stage


def test_tiktoken_cache() -> None:
    """T-36: `base` precarga y verifica `cl100k_base` en `/opt/tiktoken` (C-25)."""
    stage = _stages()["base"]
    assert "TIKTOKEN_CACHE_DIR=/opt/tiktoken" in stage
    assert "cl100k_base" in stage
    assert "sha256sum -c" in stage
    assert _TIKTOKEN_SHA in stage
    assert _TIKTOKEN_FILE in stage


def test_test_stage_imports() -> None:
    """T-36: `test` verifica en build la importabilidad de los módulos."""
    stage = _stages()["test"]
    assert 'python -c "import app, rag, rag.config, scripts.ingest"' in stage
    assert "SOURCES_MOUNT_REQUIRED=false" in stage
    assert "requirements-dev.txt" in stage
    assert "pyproject.toml" in stage


def test_test_stage_copies_root_artifacts() -> None:
    """T-36: `test` copia los artefactos de la raíz que los unitarios leen.

    Regresión: varios unitarios leen `Dockerfile`, `docker-compose.yml`,
    `.gitignore` y `.dockerignore` desde la raíz del repo. El comando canónico
    del stage (`pytest` como console script, sin mount del host) necesita esos
    cuatro archivos en `/app`. Deben copiarse SOLO en `test`, nunca en `runtime`.
    """
    stages = _stages()
    artifacts = ("Dockerfile", "docker-compose.yml", ".gitignore", ".dockerignore")
    for artifact in artifacts:
        assert artifact in stages["test"], f"test debe copiar {artifact}"
        assert artifact not in stages["runtime"], (
            f"runtime no debe copiar {artifact}"
        )
