"""Tests de `scripts/smoke_test.py` (T-34; RF-08, §7.6).

Checks de sanidad con fakes inyectables: sin red ni Ollama/Chroma/Tesseract reales.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from scripts import smoke_test as smoke

pytestmark = pytest.mark.integration


def _env(tmp_path: Path) -> dict[str, str]:
    from rag.config import DEFAULTS

    env = dict(DEFAULTS)
    env["SOURCES_DIR"] = str(tmp_path / "sources")
    env["CHROMA_DIR"] = str(tmp_path / "chroma")
    env["SOURCES_MOUNT_REQUIRED"] = "false"
    return env


def _models() -> dict[str, str]:
    return {"llama3.1:8b": "sha256:abc", "nomic-embed-text:v1.5": "sha256:def"}


class FakeOllama:
    def __init__(self, models: dict[str, str] | None = None) -> None:
        self.models = dict(models or {})

    def list(self) -> dict:
        return {"models": [{"model": n, "digest": d} for n, d in self.models.items()]}


class DownOllama:
    def list(self) -> dict:
        raise ConnectionError("no route to host")


class FakeStore:
    def __init__(self, count: int = 5, meta: dict | None = None) -> None:
        self._count = count
        self._meta = meta or {"schema_version": 1, "embed_model": "nomic-embed-text:v1.5"}

    def ensure_schema(self, **kwargs) -> None:
        del kwargs

    def count(self) -> int:
        return self._count

    def collection_meta(self) -> dict:
        return dict(self._meta)


def _setup_sources(tmp_path: Path) -> None:
    (tmp_path / "sources").mkdir(parents=True, exist_ok=True)
    (tmp_path / "sources" / "notas.md").write_text("x" * 40, encoding="utf-8")


# --------------------------------------------------------------------------- #


def test_checks(tmp_path: Path) -> None:
    """T-34: stack sano imprime un PASS por check y sale 0."""
    _setup_sources(tmp_path)
    stdout = io.StringIO()

    code = smoke.main(
        [],
        env=_env(tmp_path),
        client=FakeOllama(_models()),
        store=FakeStore(),
        lang_checker=lambda langs: True,
        mount_probe=lambda path: True,
        writable=lambda path: True,
        stdout=stdout,
    )

    assert code == 0
    out = stdout.getvalue()
    for name in (
        "config", "ollama", "modelos", "sources", "summaries", "indice", "tiktoken", "tesseract",
    ):
        assert f"PASS {name}" in out


def test_exit_codes(tmp_path: Path) -> None:
    """T-34: Ollama caído → 2; modelo ausente → 3; índice vacío → 4."""
    _setup_sources(tmp_path)
    env = _env(tmp_path)

    code_down = smoke.main(
        [], env=env, client=DownOllama(), store=FakeStore(),
        lang_checker=lambda l: True, mount_probe=lambda p: True, writable=lambda p: True,
    )
    assert code_down == 2

    code_model = smoke.main(
        [], env=env, client=FakeOllama({"llama3.1:8b": "sha256:abc"}),
        store=FakeStore(), lang_checker=lambda l: True,
        mount_probe=lambda p: True, writable=lambda p: True,
    )
    assert code_model == 3

    code_empty = smoke.main(
        [], env=env, client=FakeOllama(_models()), store=FakeStore(count=0),
        lang_checker=lambda l: True, mount_probe=lambda p: True, writable=lambda p: True,
    )
    assert code_empty == 4


def test_summaries_writable(tmp_path: Path) -> None:
    """T-34: `.summaries` escribible → 0; no escribible → 2 con acción."""
    _setup_sources(tmp_path)
    env = _env(tmp_path)

    ok = smoke.main(
        [], env=env, client=FakeOllama(_models()), store=FakeStore(),
        lang_checker=lambda l: True, mount_probe=lambda p: True, writable=lambda p: True,
    )
    assert ok == 0

    stdout = io.StringIO()
    bad = smoke.main(
        [], env=env, client=FakeOllama(_models()), store=FakeStore(),
        lang_checker=lambda l: True, mount_probe=lambda p: True,
        writable=lambda p: p.name != ".summaries", stdout=stdout,
    )
    assert bad == 2
    assert "FAIL summaries" in stdout.getvalue()


def test_json_contract(tmp_path: Path) -> None:
    """T-34: `--json` emite un objeto válido con `checks[]` y códigos."""
    _setup_sources(tmp_path)
    stdout = io.StringIO()

    code = smoke.main(
        ["--json"],
        env=_env(tmp_path),
        client=FakeOllama(_models()),
        store=FakeStore(),
        lang_checker=lambda l: True,
        mount_probe=lambda p: True,
        writable=lambda p: True,
        stdout=stdout,
    )

    assert code == 0
    payload = json.loads(stdout.getvalue())
    assert payload["exit_code"] == 0
    assert isinstance(payload["checks"], list)
    assert all("name" in c and "code" in c for c in payload["checks"])
