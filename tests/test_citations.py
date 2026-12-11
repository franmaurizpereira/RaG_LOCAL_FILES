"""Tests de `rag/citations.py` (T-25; RF-20, §7.7).

Post-proceso de citas a nivel de archivo: regex `[Fuente: ...]`, normalización
NFC, resolución de basename único, nombres con `]` y sufijo de página `#pN` no
verificado en el MVP.
"""

from __future__ import annotations

import pytest

from rag.citations import parse_citations

pytestmark = pytest.mark.unit


def test_variants() -> None:
    """T-25: tabla de variantes (ruta, `./`, mayúsculas, NFC/NFD, espacios y
    barra invertida) verifica sin ninguna cita no verificada."""
    known = {"docs/informe.pdf", "docs/nota de prensa.md", "docs/acción.md"}
    text = (
        "ver [Fuente: docs/informe.pdf], "
        "[Fuente: ./docs/informe.pdf], "
        "[Fuente: DOCS/INFORME.PDF], "
        "[Fuente: informe.pdf], "
        "[Fuente: docs\\informe.pdf], "
        "[Fuente: docs/nota  de  prensa.md], "
        "[Fuente: accio\u0301n.md]"
    )

    report = parse_citations(text, known)

    assert report.unverified == []
    assert set(report.verified) == {
        "docs/informe.pdf",
        "docs/nota de prensa.md",
        "docs/acción.md",
    }


def test_ambiguous_basename() -> None:
    """T-25: basename presente en varias fuentes ⇒ no verificada."""
    known = {"a/informe.pdf", "b/informe.pdf"}
    text = "ver [Fuente: informe.pdf]"

    report = parse_citations(text, known)

    assert report.verified == []
    assert report.unverified == ["informe.pdf"]


def test_bracket_names() -> None:
    """T-25: nombre con `]` se acepta si el prefijo es único y se rechaza si es
    ambiguo."""
    unique = parse_citations("ver [Fuente: informe[1].pdf]", {"informe[1].pdf"})
    assert unique.verified == ["informe[1].pdf"]
    assert unique.unverified == []

    ambiguous = parse_citations(
        "ver [Fuente: informe[1].pdf]", {"informe[1].pdf", "informe[1].docx"}
    )
    assert ambiguous.verified == []
    assert ambiguous.unverified == ["informe[1"]


def test_page_suffix_unverified() -> None:
    """T-25: `[Fuente: archivo.pdf#p3]` se marca no verificada (fase 2)."""
    known = {"archivo.pdf"}
    text = "ver [Fuente: archivo.pdf#p3]"

    report = parse_citations(text, known)

    assert report.verified == []
    assert report.unverified == ["archivo.pdf#p3"]


def test_missing_source_unverified() -> None:
    """T-25: fuente inexistente ⇒ advertencia sin reescribir el texto."""
    known = {"existente.md"}
    text = "dato [Fuente: inexistente.pdf]"

    report = parse_citations(text, known)

    assert report.verified == []
    assert report.unverified == ["inexistente.pdf"]
