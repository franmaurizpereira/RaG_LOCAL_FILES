"""Retención del resumen en vivo (T-48; RF-14, §7.4.3, E-04).

Genera el resumen real de los 3 documentos de `summary_eval` con `llama3.1:8b`
(`temperature=0`, `seed=42`) y verifica que se retienen ≥27/30 hechos de
`facts.json` tras la normalización de §7.4.3. Salta limpiamente
(`pytest.skip`) si `OLLAMA_BASE_URL` no responde o el modelo no está presente.

- `test_min_90` (marcado `live`): retención ≥27/30; solo se ejecuta con
  `-m "live and not phase2" -o timeout=600`.
- `test_normalize` (marcado `unit`): fija la normalización de §7.4.3 sin Ollama.
"""

from __future__ import annotations

import json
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

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
SUMMARY_EVAL = FIXTURES / "summary_eval"
FACTS_PATH = FIXTURES / "facts.json"
SUMMARY_SOURCES = (
    "informe_operaciones.md",
    "acta_reunion.md",
    "ficha_tecnica.md",
)

MIN_RETAINED = 27  # ≥ 90 % de 30 hechos (E-04)


def _load_facts() -> list[dict]:
    assert FACTS_PATH.is_file(), f"falta {FACTS_PATH}"
    data = json.loads(FACTS_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, list) and len(data) == 30
    return data


def _normalize(text: str) -> str:
    """Normalización de §7.4.3: NFKC, casefold, espacios, comillas/guiones,
    separadores de miles y coma decimal a punto."""
    text = unicodedata.normalize("NFKC", text).casefold()
    text = text.replace("\u2018", "'").replace("\u2019", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    # separador de miles (punto o espacio entre grupos de 3 dígitos)
    text = re.sub(r"(?<=\d)[ .](?=\d{3}(?!\d))", "", text)
    # coma decimal → punto
    text = re.sub(r"(?<=\d),(?=\d)", ".", text)
    return re.sub(r"\s+", " ", text).strip()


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


@pytest.mark.unit
def test_normalize() -> None:
    """T-48 (granularidad): la normalización de §7.4.3 es determinista."""
    assert _normalize("rotación de 6,4 veces") == "rotación de 6.4 veces"
    assert _normalize("coste de 3,80 euros") == "coste de 3.80 euros"
    assert _normalize("presupuesto de 240.000 euros") == "presupuesto de 240000 euros"
    assert _normalize("1.842 palets") == "1842 palets"
    assert _normalize("MARTA RUIZ DELGADO") == "marta ruiz delgado"
    assert _normalize("caudal de 18,5 litros  por minuto") == "caudal de 18.5 litros por minuto"


@pytest.mark.live
def test_min_90(tmp_path: Path) -> None:
    """T-48: retención ≥27/30 hechos contra el resumen real (llama3.1:8b)."""
    cfg = _live_cfg(tmp_path)
    _skip_unless_ollama(cfg)

    facts = _load_facts()
    chat = default_chat(cfg)
    retained = 0
    total = 0

    for source in SUMMARY_SOURCES:
        text = (SUMMARY_EVAL / source).read_text(encoding="utf-8")
        result = summarize(_extracted(source, text), cfg, chat)
        assert result.summary is True, f"fallback inesperado para {source}"
        normalized_summary = _normalize(result.text)
        for fact in facts:
            if fact["source"] != source:
                continue
            total += 1
            if _normalize(fact["text"]) in normalized_summary:
                retained += 1

    assert total == 30
    assert retained >= MIN_RETAINED, f"retención {retained}/30 < {MIN_RETAINED}"
