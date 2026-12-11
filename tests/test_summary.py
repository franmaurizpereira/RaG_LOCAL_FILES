"""Tests de `rag/summarize.py` (T-19, T-20; RF-14, §7.4).

T-19 cubre el prompt v1 congelado, los parámetros no configurables, el conteo de
palabras, la escritura atómica y los permisos. T-20 cubre map-reduce, fallback e
idempotencia.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import unicodedata
from pathlib import Path

import pytest
import yaml

import rag
from rag.config import load_config
from rag.summarize import (
    CONSOLIDATION_PROMPT,
    SUMMARY_MAX_RATIO,
    SUMMARY_MIN_RATIO,
    SUMMARY_MIN_WORDS,
    SUMMARY_PROMPT_TEMPLATE,
    SUMMARY_PROMPT_VERSION,
    build_summary_prompt,
    count_words,
    summarize,
)

pytestmark = pytest.mark.unit

SOURCE_TEXT = " ".join(f"termino{i}" for i in range(400))
VALID_SUMMARY = " ".join(f"resumen{i}" for i in range(80))


def _make_cfg(tmp_path: Path, **overrides: str):
    env = {
        "SOURCES_DIR": str(tmp_path / "sources"),
        "CHROMA_DIR": str(tmp_path / "chroma"),
    }
    env.update(overrides)
    return load_config(
        env,
        lang_checker=lambda _langs: True,
        mount_probe=lambda _path: False,
        container_probe=lambda: False,
    )


def _extracted(
    source: str = "sub/doc.pdf",
    method: str = "mixed",
    text: str | None = None,
    pages: int | None = 3,
    pages_text: list[int] | None = None,
    pages_ocr: list[int] | None = None,
) -> rag.ExtractResult:
    return rag.ExtractResult(
        source=source,
        method=method,
        pages=pages,
        pages_text=pages_text if pages_text is not None else [1, 2],
        pages_ocr=pages_ocr if pages_ocr is not None else [3],
        text=SOURCE_TEXT if text is None else text,
    )


def _frontmatter_of(content: str) -> dict:
    match = re.match(r"^---\n(.*?)\n---\n", content, re.DOTALL)
    assert match, "frontmatter ausente"
    return yaml.safe_load(match.group(1))


class _LLM:
    """Cliente de chat mínimo e inyectable (no toca red)."""

    def __init__(self, reply: str = "", mode: str = "ok") -> None:
        self.reply = reply
        self.mode = mode
        self.calls: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.calls.append(prompt)
        if self.mode == "raise":
            raise RuntimeError("fallo simulado de chat")
        if self.mode == "timeout":
            raise TimeoutError("timeout simulado de chat")
        return self.reply


class _SequencedLLM:
    """Devuelve una respuesta distinta por llamada (para map-reduce)."""

    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.calls: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.calls.append(prompt)
        if not self.responses:
            raise RuntimeError("sin respuestas disponibles")
        return self.responses.pop(0)


# --------------------------------------------------------------------------- #
# T-19
# --------------------------------------------------------------------------- #


def test_prompt_snapshot() -> None:
    """T-19: el prompt v1 (y su consolidación) está congelado por sha256."""
    assert hashlib.sha256(SUMMARY_PROMPT_TEMPLATE.encode()).hexdigest() == (
        "f922fa952e1bfd4088dccab512a9982b22b18d5ba620e5d60bf384285dbea24b"
    )
    assert hashlib.sha256(CONSOLIDATION_PROMPT.encode()).hexdigest() == (
        "e7a7e483bacc3161487fbdab73ca4c46be9198b3309d34a69657260fee85f526"
    )
    full = SUMMARY_PROMPT_TEMPLATE + "\n\n" + CONSOLIDATION_PROMPT
    assert hashlib.sha256(full.encode()).hexdigest() == (
        "881656e1f48e1caacf0b6d5c7f9fe150a5c4ab68f3ba4a4db99cfae85e06b5be"
    )
    for rule in (
        "1. Conserva",
        "2. Mantén",
        "3. No añadas",
        "4. No inventes",
        "5. Trata",
        "6. No incluyas",
        "7. Longitud",
        "8. Devuelve",
    ):
        assert rule in SUMMARY_PROMPT_TEMPLATE
    assert '<documento fuente="{source}">' in SUMMARY_PROMPT_TEMPLATE
    assert "{texto}" in SUMMARY_PROMPT_TEMPLATE
    assert "</documento>" in SUMMARY_PROMPT_TEMPLATE
    # el atributo fuente y el texto se escapan antes de interpolar (§7.4.2)
    rendered = build_summary_prompt("a<b&c", "no </documento> aquí")
    assert "a&lt;b&amp;c" in rendered
    assert "no &lt;/documento&gt; aquí" in rendered


def test_params_frozen() -> None:
    """T-19: ratios y mínimo congelados y no configurables; versión 1."""
    assert SUMMARY_MIN_RATIO == 0.10
    assert SUMMARY_MAX_RATIO == 0.40
    assert SUMMARY_MIN_WORDS == 60
    assert SUMMARY_PROMPT_VERSION == 1
    # literales del prompt v1
    assert "10 %" in SUMMARY_PROMPT_TEMPLATE
    assert "40 %" in SUMMARY_PROMPT_TEMPLATE
    assert "60 palabras" in SUMMARY_PROMPT_TEMPLATE
    assert "SUMMARY_LANGUAGE" in SUMMARY_PROMPT_TEMPLATE
    payload = json.dumps(
        [
            SUMMARY_PROMPT_TEMPLATE,
            SUMMARY_MIN_RATIO,
            SUMMARY_MAX_RATIO,
            SUMMARY_MIN_WORDS,
        ],
        ensure_ascii=False,
    )
    assert hashlib.sha256(payload.encode()).hexdigest() == (
        "9d2bf8fe63117b0d66981a441cdba8c3755e54adc3b587c552c4ed2610212fec"
    )


def test_word_count() -> None:
    """T-19: NFKC + split Unicode; dígitos como palabras; guiones separan."""
    assert count_words("") == 0
    assert count_words("hola mundo") == 2
    assert count_words("café ñandú") == 2
    assert count_words("niño") == 1
    assert count_words("2026 y 42") == 3
    assert count_words("términos-clave") == 2
    # coincide exactamente con el split Unicode de la spec (§7.4.2)
    sample = "AÑO—2026 / más datos: 1.234,56"
    assert count_words(sample) == len(
        re.findall(r"\w+", unicodedata.normalize("NFKC", sample))
    )


def test_atomic(tmp_path: Path, monkeypatch) -> None:
    """T-19: escritura atómica; sin temporales ni `.md` parcial."""
    cfg = _make_cfg(tmp_path)
    llm = _LLM(reply=VALID_SUMMARY)
    result = summarize(_extracted(), cfg, llm)

    assert result.path is not None and result.path.is_file()
    files = sorted(p.name for p in cfg.summaries_dir.rglob("*") if p.is_file())
    assert files == ["doc.pdf.md"]  # solo el destino, sin temporales

    content = result.path.read_text(encoding="utf-8")
    assert content.startswith("---\n")
    assert VALID_SUMMARY in content
    frontmatter = _frontmatter_of(content)
    assert frontmatter["source"] == "sub/doc.pdf"
    assert frontmatter["summary_prompt_version"] == 1
    assert frontmatter["summary_language"] == "es"

    # fallo a mitad de escritura: no queda `.md` parcial ni temporal
    real_replace = os.replace

    def boom(src: str, dst: str) -> None:
        del src, dst
        raise OSError("disco lleno")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        summarize(
            _extracted(source="sub/otro.pdf", method="text", pages=1, pages_text=[1]),
            cfg,
            llm,
        )
    remaining = sorted(p.name for p in cfg.summaries_dir.rglob("*") if p.is_file())
    assert remaining == ["doc.pdf.md"]


def test_permissions(tmp_path: Path) -> None:
    """T-19: el resumen se escribe privado (0600), sin bits de grupo/mundo."""
    cfg = _make_cfg(tmp_path)
    llm = _LLM(reply=VALID_SUMMARY)
    result = summarize(_extracted(), cfg, llm)

    mode = stat.S_IMODE(result.path.stat().st_mode)
    assert mode == 0o600
    assert not (mode & 0o007)  # sin lectura/escritura para grupo y otros


# --------------------------------------------------------------------------- #
# T-20
# --------------------------------------------------------------------------- #


def test_map_reduce(tmp_path: Path) -> None:
    """T-20: documento > SUMMARY_MAX_INPUT_CHARS se segmenta y consolida."""
    fixture = (
        Path(__file__).resolve().parents[1]
        / "tests"
        / "fixtures"
        / "map_reduce"
        / "largo_30000.md"
    )
    long_text = fixture.read_text(encoding="utf-8")
    assert len(long_text) > 24_000

    cfg = _make_cfg(tmp_path)
    llm = _SequencedLLM([VALID_SUMMARY, VALID_SUMMARY, VALID_SUMMARY])
    result = summarize(
        _extracted(source="largo.md", method="plain", pages=None, text=long_text),
        cfg,
        llm,
    )

    assert result.summary is True
    assert len(llm.calls) == 3  # 2 segmentos + 1 consolidación
    assert result.path is not None and result.path.is_file()
    files = [p for p in cfg.summaries_dir.rglob("*") if p.is_file()]
    assert len(files) == 1  # un único resumen consolidado
    assert result.text == VALID_SUMMARY
    # la consolidación usa la instrucción congelada
    assert CONSOLIDATION_PROMPT.split("\n")[0] in llm.calls[-1]
    for call in llm.calls[:2]:
        assert '<documento fuente="largo.md">' in call


def test_fallback(tmp_path: Path) -> None:
    """T-20: timeout/error/salida corta ⇒ `summary=false`, sin `.md` parcial."""
    cfg = _make_cfg(tmp_path)  # SUMMARY_RETRIES=1 ⇒ 2 intentos

    error = _LLM(mode="raise")
    result = summarize(_extracted(), cfg, error)
    assert len(error.calls) == 2
    assert result.summary is False
    assert result.text == SOURCE_TEXT
    assert result.summary_model is None
    assert result.summary_prompt_version is None
    assert result.fallback_reason == "error"
    assert result.path is None

    timeout = _LLM(mode="timeout")
    assert summarize(_extracted(), cfg, timeout).fallback_reason == "timeout"

    empty = _LLM(reply="")
    assert summarize(_extracted(), cfg, empty).fallback_reason == "vacio"

    short = _LLM(reply="demasiado corto")
    assert summarize(_extracted(), cfg, short).fallback_reason == "corto"

    assert not list(cfg.summaries_dir.rglob("*.md"))  # nada escrito


def test_idempotent(tmp_path: Path) -> None:
    """T-20: misma clave (source_sha256+modelo+versión+idioma) ⇒ sin LLM."""
    cfg = _make_cfg(tmp_path)
    llm = _LLM(reply=VALID_SUMMARY)
    extracted = _extracted()

    first = summarize(extracted, cfg, llm)
    assert first.summary is True
    assert len(llm.calls) == 1

    llm.reply = "OTRO " + VALID_SUMMARY
    second = summarize(extracted, cfg, llm)
    assert len(llm.calls) == 1  # sin llamada nueva
    assert second.text == first.text
    assert second.path == first.path
    assert second.source_sha256 == first.source_sha256

    # --force fuerza la regeneración
    forced = summarize(extracted, cfg, llm, force=True)
    assert len(llm.calls) == 2
    assert forced.text.startswith("OTRO ")

    # fuente modificada ⇒ nuevo source_sha256 ⇒ regenera
    changed = _extracted(text=SOURCE_TEXT + " contenido nuevo")
    assert summarize(changed, cfg, llm).source_sha256 != first.source_sha256
    assert len(llm.calls) == 3

    # idioma distinto ⇒ cambia la clave de idempotencia
    cfg_en = _make_cfg(tmp_path, SUMMARY_LANGUAGE="en")
    assert summarize(extracted, cfg_en, llm).summary_language == "en"
    assert len(llm.calls) == 4
