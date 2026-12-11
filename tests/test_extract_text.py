"""Extracción DOCX/TXT/MD (T-17, RF-13)."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

from rag.config import load_config
from rag.extract import ExtractError, extract

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "tests" / "fixtures" / "corpus_min"


def _cfg(tmp_path: Path, **overrides: str):
    env = {
        "SOURCES_DIR": str(tmp_path / "sources"),
        "CHROMA_DIR": str(tmp_path / "chroma"),
        "SOURCES_MOUNT_REQUIRED": "false",
        "MAX_DOCX_UNCOMPRESSED_MB": "200",
        **overrides,
    }
    return load_config(
        env,
        lang_checker=lambda _langs: True,
        mount_probe=lambda _path: True,
        container_probe=lambda: False,
    )


def _copy(cfg, name: str) -> Path:
    destination = cfg.sources_dir / name
    shutil.copy(CORPUS / name, destination)
    return destination


def test_docx(tmp_path: Path) -> None:
    """DOCX: párrafos y tablas en orden, `method=docx` y sin páginas."""
    cfg = _cfg(tmp_path)
    result = extract(_copy(cfg, "doc.docx"), cfg)

    assert result.method == "docx"
    assert result.pages is None
    assert result.pages_text == []
    assert result.pages_ocr == []
    assert result.pages_map == {}
    assert "Informe de operaciones" in result.text
    assert "1842" in result.text
    assert "Indicador" in result.text
    assert "Rotación" in result.text
    assert "6,4" in result.text
    assert "La dirección aprobó un presupuesto de 240000 euros" in result.text
    assert result.text.index("Informe de operaciones") < result.text.index("Indicador")
    assert result.text.index("Indicador") < result.text.index(
        "La dirección aprobó"
    )


def test_latin1(tmp_path: Path) -> None:
    """TXT no UTF-8: fallback cp1252 → latin-1 con warning del encoding usado."""
    cfg = _cfg(tmp_path)

    with pytest.warns(UserWarning, match="cp1252"):
        latin = extract(_copy(cfg, "latin1.txt"), cfg)
    assert latin.method == "plain"
    assert "año" in latin.text

    euro = cfg.sources_dir / "euro.txt"
    euro.write_bytes("Precio: 5 €\n".encode("cp1252"))
    with pytest.warns(UserWarning, match="cp1252"):
        result = extract(euro, cfg)
    assert "€" in result.text

    invalid_cp1252 = cfg.sources_dir / "latin1_puro.txt"
    invalid_cp1252.write_bytes(b"caf\xe9 y \x81\n")
    with pytest.warns(UserWarning, match="latin-1"):
        result = extract(invalid_cp1252, cfg)
    assert "café" in result.text


def test_empty(tmp_path: Path) -> None:
    """Contenido vacío o solo espacios es fallo de extracción."""
    cfg = _cfg(tmp_path)

    with pytest.raises(ExtractError) as error:
        extract(_copy(cfg, "vacio.txt"), cfg)
    assert error.value.cause == "vacio"

    spaces = cfg.sources_dir / "espacios.md"
    spaces.write_text("   \n\t\n", encoding="utf-8")
    with pytest.raises(ExtractError) as error:
        extract(spaces, cfg)
    assert error.value.cause == "vacio"


def test_pages_empty(tmp_path: Path) -> None:
    """DOCX y texto declaran `pages=null`, listas vacías y mapa vacío."""
    cfg = _cfg(tmp_path)

    for name in ("doc.docx", "notas.md"):
        result = extract(_copy(cfg, name), cfg)
        assert result.pages is None
        assert result.pages_text == []
        assert result.pages_ocr == []
        assert result.pages_map == {}


def test_corrupt_docx(tmp_path: Path) -> None:
    """DOCX con ZIP corrupto se reporta sin romper el lote."""
    cfg = _cfg(tmp_path)
    corrupt = cfg.sources_dir / "corrupto.docx"
    corrupt.write_bytes(b"esto no es un ZIP\n")

    with pytest.raises(ExtractError) as error:
        extract(corrupt, cfg)
    assert error.value.cause == "corrupto"

    assert extract(_copy(cfg, "notas.md"), cfg).method == "plain"


def test_docx_zipbomb(tmp_path: Path) -> None:
    """DOCX zip bomb se rechaza antes de parsear, con causa explícita."""
    cfg = _cfg(tmp_path, MAX_DOCX_UNCOMPRESSED_MB="200")

    with pytest.raises(ExtractError) as error:
        extract(_copy(cfg, "zipbomb.docx"), cfg)

    assert error.value.cause == "zipbomb"
    assert "MAX_DOCX_UNCOMPRESSED_MB" in str(error.value)


def test_docx_missing_dependency(tmp_path: Path, monkeypatch) -> None:
    """`ImportError` de python-docx no se enmascara como DOCX corrupto."""
    cfg = _cfg(tmp_path)
    path = _copy(cfg, "doc.docx")
    monkeypatch.setitem(sys.modules, "docx", None)

    with pytest.raises(ExtractError) as error:
        extract(path, cfg)

    assert error.value.cause == "dependencia_ausente"
    assert "docx" in str(error.value)
