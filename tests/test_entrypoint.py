"""Tests de `entrypoint.sh` (T-35; RF-05, RNF-05).

El entrypoint se ejecuta como subproceso con un `PATH` que antepone binarios
fake (`id`, `chown`, `python`, `gosu`): sin podman, sin red y sin Tesseract.
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[1]
ENTRYPOINT = ROOT / "entrypoint.sh"


@pytest.fixture
def harness(tmp_path: Path) -> dict:
    """Binarios fake y entorno base para lanzar el entrypoint en aislamiento."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    log.touch()
    sources = tmp_path / "sources"
    chroma = tmp_path / "chroma"

    def fake(name: str, body: str) -> None:
        path = bin_dir / name
        path.write_text(body)
        path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    fake(
        "id",
        "#!/bin/sh\n"
        'if [ "$1" = "-u" ]; then echo "${FAKE_UID:-0}"; '
        'elif [ "$1" = "-un" ]; then echo "${FAKE_USER:-root}"; '
        'else echo "0"; fi\n',
    )
    fake("chown", "#!/bin/sh\necho \"chown:$*\" >> \"$CALL_LOG\"\n")
    fake(
        "python",
        "#!/bin/sh\n"
        'echo "python:$*" >> "$CALL_LOG"\n'
        'if [ "$1" = "-m" ] && [ "$2" = "rag.wait" ]; then exit "${FAKE_WAIT_EXIT:-0}"; fi\n'
        'if [ "$1" = "-m" ] && [ "$2" = "scripts.bootstrap_models" ]; then exit "${FAKE_BOOTSTRAP_EXIT:-0}"; fi\n'
        'exec "${REAL_PYTHON}" "$@"\n',
    )
    fake(
        "gosu",
        "#!/bin/sh\necho \"gosu:$1\" >> \"$CALL_LOG\"\nshift\nexec \"$@\"\n",
    )

    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}:{os.environ.get('PATH', '')}"
    env["CALL_LOG"] = str(log)
    env["SOURCES_DIR"] = str(sources)
    env["CHROMA_DIR"] = str(chroma)
    env["OLLAMA_BASE_URL"] = "http://ollama:11434"
    env["OLLAMA_WAIT_TIMEOUT"] = "5"
    env["REAL_PYTHON"] = sys.executable
    return {"env": env, "log": log, "sources": sources, "chroma": chroma}


def _run(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["sh", str(ENTRYPOINT), *args],
        env=env,
        text=True,
        capture_output=True,
        timeout=60,
    )


def _lines(harness: dict) -> list[str]:
    return harness["log"].read_text().splitlines()


def test_timeout(harness) -> None:
    """T-35: Ollama inaccesible → `python -m rag.wait` falla y el entrypoint sale 2."""
    env = harness["env"]
    env["FAKE_WAIT_EXIT"] = "2"

    result = _run(env, "true")

    assert result.returncode == 2
    assert "python:-m rag.wait" in _lines(harness)


def test_exec(harness) -> None:
    """T-35: rama root = chown → wait → bootstrap → `exec gosu appuser "$@"`."""
    env = harness["env"]

    result = _run(env, "sh", "-c", "echo app-ran")

    assert result.returncode == 0
    assert "app-ran" in result.stdout

    lines = _lines(harness)
    assert any(line.startswith("chown:") for line in lines)
    assert "python:-m rag.wait" in lines
    assert any("python:-m scripts.bootstrap_models" in line for line in lines)
    assert [line for line in lines if line.startswith("gosu:")] == ["gosu:appuser"]

    def first(pred) -> int:
        return next(i for i, line in enumerate(lines) if pred(line))

    assert first(lambda l: l.startswith("chown:")) < first(
        lambda l: l == "python:-m rag.wait"
    ) < first(lambda l: "python:-m scripts.bootstrap_models" in l) < first(
        lambda l: l.startswith("gosu:")
    )


def test_privilege_drop(harness) -> None:
    """T-35: en rama root el comando nunca corre como root; siempre baja vía gosu."""
    env = harness["env"]

    result = _run(env, "sh", "-c", "echo ran")

    assert result.returncode == 0
    lines = _lines(harness)
    assert any(line.startswith("gosu:appuser") for line in lines)
    # gosu es la última acción: no hay `exec` directo del comando como root.
    assert lines[-1].startswith("gosu:")


def test_nonroot_path(harness) -> None:
    """T-35: no-root = verifica escritura y `exec "$@"` sin chown/wait/bootstrap."""
    env = harness["env"]
    env["FAKE_UID"] = "1000"
    env["FAKE_USER"] = "appuser"
    harness["sources"].mkdir(parents=True, exist_ok=True)
    (harness["sources"] / ".summaries").mkdir(parents=True, exist_ok=True)
    harness["chroma"].mkdir(parents=True, exist_ok=True)

    result = _run(env, "sh", "-c", "echo nonroot-ran")

    assert result.returncode == 0
    assert "nonroot-ran" in result.stdout
    log = harness["log"].read_text()
    assert "chown:" not in log
    assert "rag.wait" not in log
    assert "bootstrap_models" not in log
    assert "gosu:" not in log

    # Directorio no escribible (CHROMA_DIR apunta a un archivo regular): sale 2.
    chroma_file = harness["chroma"].parent / "chroma_es_archivo"
    chroma_file.write_text("x")
    env2 = dict(env)
    env2["CHROMA_DIR"] = str(chroma_file)

    result2 = _run(env2, "true")

    assert result2.returncode == 2
    assert "chroma_es_archivo" in result2.stderr
    assert "root" in result2.stderr


def test_chown_summaries(harness) -> None:
    """T-35: `chown` del directorio de resúmenes, nunca de `sources/` completo."""
    env = harness["env"]
    env["SKIP_MODEL_BOOTSTRAP"] = "true"

    _run(env, "true")

    log = harness["log"].read_text()
    summaries = str(harness["sources"] / ".summaries")
    assert f"chown:-R appuser:appgroup {summaries}" in log
    # El directorio de documentos en sí no se cede nunca.
    assert f"chown:-R appuser:appgroup {harness['sources']}\n" not in log


def test_chown_chroma(harness) -> None:
    """T-35: `chown` de `CHROMA_DIR` en la rama root."""
    env = harness["env"]
    env["SKIP_MODEL_BOOTSTRAP"] = "true"

    _run(env, "true")

    log = harness["log"].read_text()
    assert f"chown:-R appuser:appgroup {harness['chroma']}" in log
