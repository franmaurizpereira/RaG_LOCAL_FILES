"""Fixtures de evaluación del resumen: hechos literales (T-11, T-12, T-13)."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
SUMMARY_EVAL = FIXTURES / "summary_eval"
FACTS_PATH = FIXTURES / "facts.json"
MANIFEST_PATH = FIXTURES / "summary_eval.sha256"
SUMMARY_SOURCES = (
    "informe_operaciones.md",
    "acta_reunion.md",
    "ficha_tecnica.md",
)


def _fact_list() -> list[dict]:
    assert FACTS_PATH.is_file(), f"falta {FACTS_PATH}"
    data = json.loads(FACTS_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    return data


def _facts_for(source: str) -> list[dict]:
    return [fact for fact in _fact_list() if fact["source"] == source]


def _count_words(text: str) -> int:
    return len(re.findall(r"\w+", unicodedata.normalize("NFKC", text)))


@pytest.mark.parametrize(
    "source",
    list(SUMMARY_SOURCES),
    ids=["informe_operaciones", "acta_reunion", "ficha_tecnica"],
)
def test_facts_literal(source: str) -> None:
    """T-11/T-12/T-13: 10 hechos del Anexo A por documento, literales y válidos."""
    facts = _facts_for(source)
    assert len(facts) == 10
    document = (SUMMARY_EVAL / source).read_text(encoding="utf-8")
    assert 700 <= _count_words(document) <= 1200
    for fact in facts:
        assert fact["text"] in document, f"hecho ausente en {source}: {fact['id']}"


def test_30_facts() -> None:
    """T-13: 30 hechos válidos, 10 por documento y con trazabilidad al fuente."""
    facts = _fact_list()
    assert len(facts) == 30
    assert len({fact["id"] for fact in facts}) == 30
    assert {fact["kind"] for fact in facts} <= {"literal", "number"}

    per_source: dict[str, int] = {}
    for fact in facts:
        assert set(fact) == {"id", "source", "text", "kind"}
        assert len(fact["text"]) <= 120, f"hecho demasiado largo: {fact['id']}"
        assert _count_words(fact["text"]) > 0
        per_source[fact["source"]] = per_source.get(fact["source"], 0) + 1
        document = (SUMMARY_EVAL / fact["source"]).read_text(encoding="utf-8")
        assert fact["text"] in document, f"hecho ausente: {fact['id']}"

    assert per_source == {
        "informe_operaciones.md": 10,
        "acta_reunion.md": 10,
        "ficha_tecnica.md": 10,
    }


def test_sha256_manifest() -> None:
    """El manifiesto fija los 3 documentos y detecta cualquier cambio."""
    assert MANIFEST_PATH.is_file(), f"falta {MANIFEST_PATH}"
    entries: dict[str, str] = {}
    for line in MANIFEST_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([0-9a-f]{64})\s+(\S+)", line)
        assert match, f"línea de manifiesto inválida: {line!r}"
        entries[match.group(2)] = match.group(1)

    assert set(entries) == set(SUMMARY_SOURCES)
    for source, expected in entries.items():
        digest = hashlib.sha256((SUMMARY_EVAL / source).read_bytes()).hexdigest()
        assert digest == expected, f"sha256 distinto para {source}"
