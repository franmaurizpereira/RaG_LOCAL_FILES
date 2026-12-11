"""Parseo y tope de confianza (T-26, RF-21, §7.7).

La confianza es **declarada por el modelo** mediante el marcador
`[[CONFIANZA: Alta|Media|Baja]]`. Se parsea el **último** marcador, se elimina
del texto renderizado y se aplica el tope por similitud máxima: si la similitud
máxima queda por debajo de `CONFIDENCE_ALT_MAX_SIMILARITY`, `Alta` se degrada a
`Media`. Sin marcador válido → `Baja` con warning. El mismo módulo expone
`strip_markers` para sanear el contexto de los documentos (neutraliza la
inyección documental).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = [
    "CONFIDENCE_RE",
    "LEVELS",
    "Confidence",
    "parse_confidence",
    "strip_markers",
]

LEVELS = ("Alta", "Media", "Baja")

# Marcador `[[CONFIANZA: Alta|Media|Baja]]`; el valor se acepta sin importar la
# capitalización y se normaliza a canónico (§7.7, RF-21 "minúsculas").
CONFIDENCE_RE = re.compile(r"\[\[CONFIANZA:\s*(Alta|Media|Baja)\s*\]\]", re.IGNORECASE)

_REASON_MISSING = "marcador_ausente"


@dataclass(frozen=True)
class Confidence:
    """Confianza declarada por el modelo, con su valor final y motivo."""

    model: str  # Alta | Media | Baja
    final: str  # tras el tope por similitud
    reason: str  # sin_ajuste | tope_por_similitud | marcador_ausente | sin_evidencia
    warning: str | None = None


def strip_markers(text: str) -> str:
    """Elimina todos los marcadores `[[CONFIANZA: ...]]` de `text`."""
    return CONFIDENCE_RE.sub("", text)


def parse_confidence(text: str, max_score: float, cfg) -> tuple[str, Confidence]:
    """Extrae el último marcador de confianza y devuelve `(texto_limpio, Confidence)`.

    ``max_score`` es la similitud máxima de los fragmentos recuperados; si es
    menor que ``cfg.confidence_alt_max_similarity``, un `Alta` declarado se
    degrada a `Media` con motivo `tope_por_similitud`.
    """
    matches = list(CONFIDENCE_RE.finditer(text))
    clean = strip_markers(text)

    if not matches:
        return clean, Confidence(
            model="Baja",
            final="Baja",
            reason=_REASON_MISSING,
            warning="marcador ausente",
        )

    model = matches[-1].group(1).capitalize()  # el último gana
    threshold = float(cfg.confidence_alt_max_similarity)
    final = model
    reason = "sin_ajuste"
    if model == "Alta" and float(max_score) < threshold:
        final = "Media"
        reason = "tope_por_similitud"

    return clean, Confidence(model=model, final=final, reason=reason)
