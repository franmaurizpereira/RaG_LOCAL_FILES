"""Imágenes y TIFF multipágina con frames ilegibles (T-52, RF-32, RF-33)."""

from __future__ import annotations

import logging
import shutil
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
        "OCR_MIN_CONFIDENCE": "60",
        "MAX_IMAGE_PIXELS": "40000000",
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
    """OCR inyectable con salida por página; registra cada llamada."""

    def __init__(
        self, text: str = "", *, per_page: dict[int, str] | None = None
    ) -> None:
        self.text = text
        self.per_page = per_page or {}
        self.pages: list[int | None] = []

    def __call__(self, image: bytes, page: int | None) -> str:
        assert image
        self.pages.append(page)
        return self.per_page.get(page, self.text)


def test_tiff_partial_illegible(tmp_path: Path, caplog, monkeypatch) -> None:
    """TIFF de 2 frames: frame 1 ilegible como fallo de página y frame 2 válido."""
    cfg = _cfg(tmp_path)
    path = _copy(cfg, "multi.tiff")
    failed_text = "FALLA_OCR_SECRETA"
    frame2_text = (
        "Segunda pagina del anexo con texto suficiente para superar el umbral "
        "de cuarenta caracteres utiles."
    )
    fake = FakeOcr(per_page={1: failed_text, 2: frame2_text})
    monkeypatch.setattr(logging.getLogger("rag"), "propagate", True)
    caplog.set_level(logging.INFO, logger="rag")

    result = extract(path, cfg, ocr=fake)

    assert result.method == "ocr"
    assert result.pages == 2
    assert result.pages_ocr == [2]
    assert result.pages_failed == [1]
    assert list(result.pages_map) == [2]
    assert result.pages_text == []
    assert frame2_text in result.text
    assert failed_text not in result.text
    assert fake.pages == [1, 2]

    lines = [record.getMessage() for record in caplog.records]
    assert any(
        "etapa=extraccion" in line
        and "source=multi.tiff" in line
        and "page=1" in line
        and "method=ocr" in line
        and "status=failed" in line
        and "error=pagina_ilegible" in line
        for line in lines
    ), caplog.text
    assert failed_text not in caplog.text


def test_tiff_all_illegible(tmp_path: Path) -> None:
    """TIFF con todos los frames ilegibles: fallo de documento `pagina_ilegible`."""
    cfg = _cfg(tmp_path)
    path = _copy(cfg, "multi.tiff")
    fake = FakeOcr("ocrcorto")

    with pytest.raises(ExtractError) as error:
        extract(path, cfg, ocr=fake)

    assert error.value.cause == "pagina_ilegible"
    message = str(error.value)
    assert "multi.tiff" in message
    assert "todas las páginas ilegibles (páginas 1, 2)" in message
    assert fake.pages == [1, 2]


def test_image_illegible(tmp_path: Path) -> None:
    """Imagen de 1 frame con OCR corto: fallo de documento `pagina_ilegible`."""
    cfg = _cfg(tmp_path)
    path = _copy(cfg, "imagen.png")
    fake = FakeOcr("ocrcorto")

    with pytest.raises(ExtractError) as error:
        extract(path, cfg, ocr=fake)

    assert error.value.cause == "pagina_ilegible"
    message = str(error.value)
    assert "imagen.png" in message
    assert "todas las páginas ilegibles (páginas 1)" in message
    assert fake.pages == [1]
