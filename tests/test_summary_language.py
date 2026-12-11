"""Detector de idioma español por stopwords (T-14; RF-14, RNF-11).

El cálculo es una verificación independiente de la retención: no usa los 30
hechos ni llama al LLM. Vive como helper de test porque la aplicación no valida
idioma en tiempo de ejecución; solo lo usa la suite de evaluación.
"""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path

import pytest

import rag
from rag.config import load_config
from rag.summarize import summarize
from scripts.bootstrap_models import default_client, list_digests
from scripts.ingest import default_chat

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
STOPWORDS_PATH = FIXTURES / "summary_eval" / "stopwords_es.txt"
SUMMARY_EVAL = FIXTURES / "summary_eval"
SUMMARY_SOURCES = (
    "informe_operaciones.md",
    "acta_reunion.md",
    "ficha_tecnica.md",
)

STOPWORDS_ES = (
    "de",
    "la",
    "que",
    "el",
    "en",
    "y",
    "a",
    "los",
    "se",
    "del",
    "las",
    "un",
    "por",
    "con",
    "no",
    "una",
    "su",
    "para",
    "es",
    "al",
    "lo",
    "como",
    "más",
    "pero",
    "sus",
    "le",
    "ya",
    "o",
    "este",
    "entre",
    "cuando",
    "muy",
    "sin",
    "sobre",
    "también",
    "me",
    "hasta",
    "hay",
    "donde",
    "desde",
    "todo",
    "nos",
    "durante",
    "todos",
    "uno",
    "les",
    "ni",
    "contra",
    "otros",
    "ese",
    "eso",
)

SPANISH_CONTROL = (
    "El comité de calidad se reunió en la sede central para revisar los "
    "informes del trimestre y aprobar las medidas propuestas por el equipo de "
    "operaciones, que también presentó su plan de mejora para el próximo año. "
    "Durante la sesión se comentaron los resultados de la auditoría interna y "
    "se acordó mantener el calendario de revisiones previsto, aunque algunos "
    "miembros pidieron más tiempo para estudiar las cifras."
)

ENGLISH_CONTROL = (
    "The quarterly operations review covers warehouse throughput, transport "
    "reliability, supplier performance and customer service. Teams examine "
    "the current plan, compare it with last year, and prepare one proposal "
    "for the next period. The report includes charts and tables, but without "
    "any decision. Managers will meet again in December to confirm the "
    "schedule and review the budget."
)


def load_stopwords() -> tuple[str, ...]:
    """Lee la lista versionada; falla si no existe."""
    assert STOPWORDS_PATH.is_file(), f"falta {STOPWORDS_PATH}"
    return tuple(
        line.strip().casefold()
        for line in STOPWORDS_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    )


def spanish_ratio(text: str, stopwords: tuple[str, ...] | None = None) -> float:
    """Proporción de palabras alfabéticas que son stopwords españolas."""
    words = re.findall(
        r"[^\W\d_]+",
        unicodedata.normalize("NFKC", text).casefold(),
    )
    if not words:
        return 0.0
    vocabulary = set(stopwords if stopwords is not None else load_stopwords())
    matches = sum(1 for word in words if word in vocabulary)
    return matches / len(words)


@pytest.mark.unit
def test_spanish_detector_calibration() -> None:
    """T-14: texto español ≥0,20; texto inglés ≤0,08; lista de 51 palabras."""
    stopwords = load_stopwords()
    assert len(stopwords) == 51
    assert len(set(stopwords)) == 51
    assert stopwords == STOPWORDS_ES

    spanish = spanish_ratio(SPANISH_CONTROL, stopwords)
    english = spanish_ratio(ENGLISH_CONTROL, stopwords)
    assert spanish >= 0.20, f"ratio español demasiado bajo: {spanish:.3f}"
    assert english <= 0.08, f"ratio inglés demasiado alto: {english:.3f}"
    assert spanish_ratio("", stopwords) == 0.0

    normalized = re.findall(
        r"[^\W\d_]+",
        unicodedata.normalize("NFKC", SPANISH_CONTROL).casefold(),
    )
    distinct = {word for word in normalized if word in set(stopwords)}
    assert len(distinct) >= 5


def _live_cfg(tmp_path: Path):
    """Configuración real con `sources`/`chroma` efímeros (sin rutas de host)."""
    env = dict(os.environ)
    env["SOURCES_DIR"] = str(tmp_path / "sources")
    env["CHROMA_DIR"] = str(tmp_path / "chroma")
    env["SOURCES_MOUNT_REQUIRED"] = "false"
    return load_config(
        env,
        lang_checker=lambda _langs: True,
        mount_probe=lambda _path: False,
        container_probe=lambda: False,
    )


def _skip_unless_ollama(cfg, model: str | None = None) -> None:
    """Salta limpiamente si Ollama no responde o falta el modelo."""
    model = model or cfg.chat_model
    try:
        digests = list_digests(default_client(cfg, timeout=3))
    except Exception as exc:  # noqa: BLE001 - cualquier fallo de red ⇒ skip
        pytest.skip(f"Ollama no responde en {cfg.ollama_base_url}: {exc}")
    if model not in digests:
        pytest.skip(f"modelo ausente en Ollama: {model}")


def _extracted(source: str, text: str) -> rag.ExtractResult:
    return rag.ExtractResult(
        source=source,
        method="plain",
        pages=None,
        pages_text=[],
        pages_ocr=[],
        text=text,
    )


@pytest.mark.live
def test_spanish_ratio_live(tmp_path: Path) -> None:
    """T-48: cada resumen real tiene ratio de stopwords ≥0.18 y ≥5 distintas."""
    cfg = _live_cfg(tmp_path)
    _skip_unless_ollama(cfg)
    stopwords = load_stopwords()
    chat = default_chat(cfg)

    for source in SUMMARY_SOURCES:
        text = (SUMMARY_EVAL / source).read_text(encoding="utf-8")
        result = summarize(_extracted(source, text), cfg, chat)
        assert result.summary is True, f"fallback inesperado para {source}"
        ratio = spanish_ratio(result.text, stopwords)
        assert ratio >= 0.18, f"ratio de stopwords {ratio:.3f} < 0.18 para {source}"
        words = re.findall(
            r"[^\W\d_]+",
            unicodedata.normalize("NFKC", result.text).casefold(),
        )
        distinct = {word for word in words if word in set(stopwords)}
        assert len(distinct) >= 5, f"solo {len(distinct)} stopwords distintas en {source}"
