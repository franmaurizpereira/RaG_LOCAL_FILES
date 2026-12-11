"""OCR por página, imágenes y TIFF multipágina (T-18, RF-12)."""

from __future__ import annotations

import dataclasses
import logging
import re
import shutil
import unicodedata
import warnings
from pathlib import Path

import pytest

from rag.config import load_config
from rag.extract import ExtractError, OcrText, extract, tesseract_lang_checker

pytestmark = pytest.mark.ocr

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "tests" / "fixtures" / "corpus_min"


def _cfg(tmp_path: Path, **overrides: str):
    env = {
        "SOURCES_DIR": str(tmp_path / "sources"),
        "CHROMA_DIR": str(tmp_path / "chroma"),
        "SOURCES_MOUNT_REQUIRED": "false",
        "PDF_TEXT_THRESHOLD": "10",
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


def _tokens(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return re.findall(r"\w+", normalized)


class FakeOcr:
    """OCR inyectable; devuelve texto/confianza por página y registra llamadas."""

    def __init__(self, text: str, confidence: float | None = 90.0) -> None:
        self.text = text
        self.confidence = confidence
        self.pages: list[int | None] = []

    def __call__(self, image: bytes, page: int | None) -> OcrText:
        assert image
        self.pages.append(page)
        return OcrText(self.text, self.confidence)


def test_image_text(tmp_path: Path) -> None:
    """Imagen fixture con OCR real: ≥90 % de los tokens esperados."""
    cfg = _cfg(tmp_path)
    path = _copy(cfg, "imagen.png")

    result = extract(path, cfg, lang_checker=tesseract_lang_checker())

    assert result.method == "ocr"
    assert result.pages == 1
    assert result.pages_ocr == [1]
    assert result.pages_text == []
    expected = _tokens("Factura numero 2025 Total 1842 euros Cliente Nortec")
    actual = set(_tokens(result.text))
    matched = sum(1 for token in expected if token in actual)
    assert matched / len(expected) >= 0.9, result.text


def test_tiff_multipage(tmp_path: Path) -> None:
    """TIFF multipágina: cada frame es una página con su propio OCR."""
    cfg = _cfg(tmp_path)
    path = _copy(cfg, "multi.tiff")
    fake = FakeOcr("Pagina del anexo con texto suficiente para el umbral.")

    result = extract(path, cfg, ocr=fake)

    assert result.method == "ocr"
    assert result.pages == 2
    assert result.pages_ocr == [1, 2]
    assert result.pages_text == []
    assert sorted(result.pages_map) == [1, 2]
    assert fake.pages == [1, 2]
    assert "Pagina del anexo" in result.pages_map[1].text
    assert "Pagina del anexo" in result.pages_map[2].text


def test_invalid_lang(tmp_path: Path) -> None:
    """Idioma inválido: error explícito antes de invocar al motor OCR."""
    cfg = _cfg(tmp_path)
    path = _copy(cfg, "imagen.png")
    fake = FakeOcr("texto que nunca debería reconocerse")
    invalid = dataclasses.replace(cfg, ocr_lang="xxx")

    def knows_spanish_english(langs):
        return set(langs) <= {"spa", "eng"}

    with pytest.raises(ExtractError) as error:
        extract(
            path,
            invalid,
            ocr=fake,
            lang_checker=knows_spanish_english,
        )

    assert error.value.cause == "idioma"
    assert "xxx" in str(error.value)
    assert fake.pages == []

    checker = tesseract_lang_checker()
    assert checker(["spa", "eng"]) is True
    assert checker(["xxx"]) is False


def test_low_confidence(tmp_path: Path) -> None:
    """Confianza media por debajo de `OCR_MIN_CONFIDENCE` emite warning."""
    cfg = _cfg(tmp_path, OCR_MIN_CONFIDENCE="60")
    path = _copy(cfg, "imagen.png")
    fake = FakeOcr(
        "Texto reconocido con confianza baja pero longitud suficiente "
        "para superar el umbral de la página.",
        confidence=30.0,
    )

    with pytest.warns(UserWarning, match="confianza"):
        result = extract(path, cfg, ocr=fake)

    assert result.pages_ocr == [1]
    assert result.pages_map[1].method == "ocr"


def test_page_log_fields(tmp_path: Path, caplog, monkeypatch) -> None:
    """Cada página OCR registra page/method/lang/dpi/confidence (RF-12).

    El log no incluye el texto reconocido del documento; solo los campos de
    `rag.report.SAFE_LOG_FIELDS`.
    """
    monkeypatch.setattr(logging.getLogger("rag"), "propagate", True)
    caplog.set_level(logging.INFO, logger="rag")
    cfg = _cfg(tmp_path)
    fake = FakeOcr(
        "Texto OCR de prueba con longitud suficiente para el umbral.",
        confidence=87.5,
    )

    result = extract(_copy(cfg, "imagen.png"), cfg, ocr=fake)

    messages = [
        record.getMessage()
        for record in caplog.records
        if record.name == "rag" and "etapa=ocr" in record.getMessage()
    ]
    assert result.pages_ocr == [1]
    assert messages, caplog.text
    line = messages[-1]
    for token in (
        "page=1",
        "method=ocr",
        f"lang={cfg.ocr_lang}",
        f"dpi={cfg.ocr_dpi}",
        "confidence=87.5",
    ):
        assert token in line, line
    assert "Texto OCR de prueba" not in caplog.text


def test_max_image_pixels(tmp_path: Path) -> None:
    """Una imagen por encima de `MAX_IMAGE_PIXELS` se rechaza con causa."""
    from PIL import Image

    cfg = _cfg(tmp_path, MAX_IMAGE_PIXELS="1000000")
    path = cfg.sources_dir / "grande.png"
    Image.new("RGB", (1200, 1000), "white").save(path)
    fake = FakeOcr("texto que no debería procesarse")

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", Image.DecompressionBombWarning)
        with pytest.raises(ExtractError) as error:
            extract(path, cfg, ocr=fake)

    assert error.value.cause == "pixeles"
    assert "MAX_IMAGE_PIXELS=1000000" in str(error.value)
    assert fake.pages == []
