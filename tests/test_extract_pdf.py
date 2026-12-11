"""Extracción de PDF página a página (T-16, RF-11, RNF-10)."""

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
        "PDF_TEXT_THRESHOLD": "50",
        "OCR_LANG": "spa+eng",
        "OCR_DPI": "150",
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


class FakeOcr:
    """OCR inyectable por página; registra los números de página recibidos."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.pages: list[int | None] = []

    def __call__(self, image: bytes, page: int | None) -> str:
        assert image
        self.pages.append(page)
        return self.text


def test_page_map(tmp_path: Path) -> None:
    """PDF de texto: mapa 1-based con dos páginas y método `text`."""
    cfg = _cfg(tmp_path)
    path = _copy(cfg, "texto.pdf")

    result = extract(path, cfg)

    assert result.method == "text"
    assert result.pages == 2
    assert result.pages_text == [1, 2]
    assert result.pages_ocr == []
    assert list(result.pages_map) == [1, 2]
    assert all(item.method == "text" for item in result.pages_map.values())
    assert "1842" in result.text
    assert "TransIbérica" in result.text
    assert result.pages_map[1].text in result.text


def test_threshold(tmp_path: Path) -> None:
    """Subir `PDF_TEXT_THRESHOLD` reclasifica páginas de texto como OCR."""
    default_cfg = _cfg(tmp_path / "default")
    default_result = extract(_copy(default_cfg, "texto.pdf"), default_cfg)
    assert default_result.method == "text"

    high_cfg = _cfg(tmp_path / "high", PDF_TEXT_THRESHOLD="1000")
    fake = FakeOcr("texto de reemplazo " * 100)
    result = extract(_copy(high_cfg, "texto.pdf"), high_cfg, ocr=fake)

    assert result.method == "ocr"
    assert result.pages_text == []
    assert result.pages_ocr == [1, 2]
    assert fake.pages == [1, 2]


def test_encrypted(tmp_path: Path) -> None:
    """Un PDF cifrado se reporta como `cifrado` y no revienta el lote."""
    cfg = _cfg(tmp_path)
    path = _copy(cfg, "cifrado.pdf")

    with pytest.raises(ExtractError) as error:
        extract(path, cfg)

    assert error.value.cause == "cifrado"
    assert "cifrado" in str(error.value).lower()

    # El lote continúa: otro documento se extrae después del fallo.
    assert extract(_copy(cfg, "texto.pdf"), cfg).method == "text"


def test_corrupt_pdf(tmp_path: Path) -> None:
    """Un PDF dañado se reporta como `corrupto` sin excepción no capturada."""
    cfg = _cfg(tmp_path)
    path = _copy(cfg, "corrupto.pdf")

    with pytest.raises(ExtractError) as error:
        extract(path, cfg)

    assert error.value.cause == "corrupto"
    assert extract(_copy(cfg, "texto.pdf"), cfg).method == "text"


def test_mixed_pdf(tmp_path: Path) -> None:
    """PDF mixto: página 1 `text`, página 2 `ocr`, método de documento `mixed`."""
    cfg = _cfg(tmp_path)
    path = _copy(cfg, "mixto.pdf")
    fake = FakeOcr(
        "Segunda pagina escaneada con OCR: pedido 2025 y total 1842 euros."
    )

    result = extract(path, cfg, ocr=fake)

    assert result.method == "mixed"
    assert result.pages == 2
    assert result.pages_text == [1]
    assert result.pages_ocr == [2]
    assert result.pages_map[1].method == "text"
    assert result.pages_map[2].method == "ocr"
    assert fake.pages == [2]
    assert result.pages_map[2].text in result.text
    assert "Primera página" in result.pages_map[1].text


def test_unreadable_page(tmp_path: Path) -> None:
    """OCR por debajo de `PDF_TEXT_THRESHOLD` se reporta como fallo de página."""
    cfg = _cfg(tmp_path, PDF_TEXT_THRESHOLD="50")
    path = _copy(cfg, "mixto.pdf")
    fake = FakeOcr("")  # página 2 queda por debajo del umbral útil

    with pytest.raises(ExtractError) as error:
        extract(path, cfg, ocr=fake)

    assert error.value.cause == "pagina_ilegible"
    assert "página 2" in str(error.value).lower()
    assert fake.pages == [2]


def test_max_pdf_pages(tmp_path: Path) -> None:
    """Un PDF por encima de `MAX_PDF_PAGES` se rechaza con causa `paginas`."""
    cfg = _cfg(tmp_path, MAX_PDF_PAGES="5")
    path = _copy(cfg, "largo40.pdf")

    with pytest.raises(ExtractError) as error:
        extract(path, cfg)

    assert error.value.cause == "paginas"
    assert "MAX_PDF_PAGES=5" in str(error.value)


def test_pdf_missing_dependency(tmp_path: Path, monkeypatch) -> None:
    """`ImportError` de PyMuPDF no se enmascara como PDF corrupto."""
    cfg = _cfg(tmp_path)
    path = _copy(cfg, "texto.pdf")
    monkeypatch.setitem(sys.modules, "pymupdf", None)

    with pytest.raises(ExtractError) as error:
        extract(path, cfg)

    assert error.value.cause == "dependencia_ausente"
    assert "pymupdf" in str(error.value)


@pytest.mark.slow
def test_large_pdf_40_pages(tmp_path: Path) -> None:
    """Un PDF de 40 páginas produce un mapa completo 1-based sin truncado."""
    cfg = _cfg(tmp_path)
    path = _copy(cfg, "largo40.pdf")

    result = extract(path, cfg)

    assert result.method == "text"
    assert result.pages == 40
    assert list(result.pages_map) == list(range(1, 41))
    assert result.pages_text == list(range(1, 41))
    assert result.pages_ocr == []
    assert "Página 40" in result.pages_map[40].text
