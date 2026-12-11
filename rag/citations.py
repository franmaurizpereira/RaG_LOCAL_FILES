"""Post-proceso de citas a nivel de archivo (T-25, RF-20, §7.7).

Extrae las citas `[Fuente: ...]` de la respuesta del LLM y las verifica contra el
conjunto de fuentes conocidas (rutas relativas normalizadas). La normalización es
NFC + `\\`→`/` + recorte de `./` + colapso de espacios; la comparación usa
casefold. El sufijo de página `#pN` no se soporta en el MVP y se marca no
verificado. El texto del LLM nunca se reescribe: solo se contabilizan las citas
no verificadas.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

import rag

__all__ = ["CITATION_RE", "normalize_source", "parse_citations"]

# `[Fuente: <nombre>]`; se detiene en el primer `]` o salto de línea.
CITATION_RE = re.compile(r"\[Fuente:\s*([^\]\n]+)\]")


def _normalize(value: str) -> str:
    """Normalización de citas y fuentes (§7.7/RF-20)."""
    value = unicodedata.normalize("NFC", value)
    value = value.replace("\\", "/")
    while value.startswith("./"):
        value = value[2:]
    return " ".join(value.split())


def normalize_source(source: str) -> str:
    """Normaliza una ruta relativa de fuente (idempotente)."""
    return _normalize(source)


def _casefold(value: str) -> str:
    return unicodedata.normalize("NFC", value).casefold()


def _basename(path: str) -> str:
    return path.rstrip("/").split("/")[-1]


def _bracket_prefix(path: str) -> str:
    """Prefijo hasta el primer `]` (para nombres que lo contienen)."""
    return path.split("]")[0]


def _resolve(
    token: str, norm_known: list[str], cf_known: dict[str, str]
) -> str | None:
    """Resuelve un token citado a una fuente normalizada, o `None` si no se
    puede verificar."""
    if "#" in token:  # sufijo de página: fase 2 (RF-29)
        return None

    exact = cf_known.get(_casefold(token))
    if exact is not None:
        return exact

    basename_matches = [
        source
        for source in norm_known
        if _casefold(_basename(source)) == _casefold(_basename(token))
    ]
    if len(basename_matches) == 1:
        return basename_matches[0]

    prefix = _bracket_prefix(token)
    prefix_matches = [
        source
        for source in norm_known
        if _casefold(_bracket_prefix(source)) == _casefold(prefix)
    ]
    if len(prefix_matches) == 1:
        return prefix_matches[0]

    return None


def parse_citations(text: str, known_sources: Iterable[str]) -> rag.CitationReport:
    """Verifica las citas `[Fuente: ...]` de `text` contra `known_sources`.

    Devuelve un `CitationReport` con las rutas normalizadas verificadas y los
    nombres citados no verificados (inexistentes, basename ambiguo o `#pN`).
    """
    report = rag.CitationReport()
    norm_known = [normalize_source(source) for source in known_sources]
    cf_known = {_casefold(source): source for source in norm_known}

    for match in CITATION_RE.finditer(text):
        token = _normalize(match.group(1))
        resolved = _resolve(token, norm_known, cf_known)
        if resolved is None:
            report.unverified.append(token)
        else:
            report.verified.append(resolved)

    return report
