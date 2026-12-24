"""Extracción de documentos: PDF, DOCX, texto plano e imágenes (T-16…T-18).

Los PDF se recorren página a página con PyMuPDF y el mapa ``página → texto``
vive solo en memoria. Las páginas se clasifican como ``text`` u ``ocr`` según
``PDF_TEXT_THRESHOLD``. Los errores de un archivo se reportan con ``ExtractError``
y nunca abortan el lote.
"""

from __future__ import annotations

import logging
import warnings
from dataclasses import dataclass
from pathlib import Path

from .discovery import sanitize_source
from .report import log_stage

__all__ = [
    "ExtractError",
    "OcrText",
    "extract",
    "tesseract_lang_checker",
]

IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".tiff", ".bmp"})
PLAIN_EXTENSIONS = frozenset({".txt", ".md"})

_LOGGER = logging.getLogger("rag")


class ExtractError(Exception):
    """Fallo de extracción con una causa estable para el informe (§8)."""

    def __init__(self, cause: str, message: str = "") -> None:
        self.cause = cause
        detail = message or cause
        super().__init__(f"{cause}: {detail}")


@dataclass(frozen=True)
class OcrText:
    """Texto reconocido por OCR y su confianza media (0–100)."""

    text: str
    confidence: float | None = None


def _source_for(path: Path, cfg) -> str:
    try:
        relative = path.resolve().relative_to(
            Path(cfg.sources_dir).resolve()
        ).as_posix()
    except ValueError:
        relative = path.name
    return sanitize_source(relative)


def _useful_length(text: str) -> int:
    return len("".join(text.split()))


def _join_pages(pages_map) -> str:
    return "\n\n".join(pages_map[number].text for number in sorted(pages_map))


def _decision_method(pages_text: list[int], pages_ocr: list[int]) -> str:
    if pages_text and pages_ocr:
        return "mixed"
    if pages_ocr:
        return "ocr"
    return "text"


def _validate_lang(cfg, lang_checker) -> None:
    checker = lang_checker or (lambda _langs: True)
    langs = cfg.ocr_lang.split("+")
    try:
        available = bool(checker(langs))
    except Exception as exc:  # pragma: no cover - sonda inválida
        raise ExtractError(
            "idioma", f"no se pudo comprobar OCR_LANG={cfg.ocr_lang}: {exc}"
        ) from exc
    if not available:
        raise ExtractError(
            "idioma",
            f"OCR_LANG={cfg.ocr_lang} no está disponible; instala el paquete de "
            "Tesseract correspondiente o corrige OCR_LANG",
        )


def _normalize_ocr(raw, page: int) -> OcrText:
    if isinstance(raw, OcrText):
        return raw
    if isinstance(raw, str):
        return OcrText(raw)
    text = getattr(raw, "text", None)
    confidence = getattr(raw, "confidence", None)
    if text is None:
        raise ExtractError("ocr", f"página {page}: el OCR no devolvió texto")
    return OcrText(str(text), confidence)


def _warn_confidence(page: int, recognized: OcrText, cfg) -> None:
    if (
        recognized.confidence is not None
        and recognized.confidence < cfg.ocr_min_confidence
    ):
        warnings.warn(
            f"OCR página {page}: confianza media {recognized.confidence:.1f} "
            f"< {cfg.ocr_min_confidence:g}",
            UserWarning,
            stacklevel=3,
        )


def _run_ocr(image: bytes, page: int, cfg, ocr, source: str) -> OcrText:
    if ocr is not None:
        recognized = _normalize_ocr(ocr(image, page), page)
    else:
        recognized = _default_ocr(image, page, cfg)
    _warn_confidence(page, recognized, cfg)
    log_stage(
        _LOGGER,
        "ocr",
        source,
        page=page,
        method="ocr",
        lang=cfg.ocr_lang,
        dpi=cfg.ocr_dpi,
        confidence=(
            recognized.confidence if recognized.confidence is not None else "n/a"
        ),
    )
    if _useful_length(recognized.text) < cfg.pdf_text_threshold:
        raise ExtractError(
            "pagina_ilegible",
            f"página {page}: el OCR produjo menos de "
            f"{cfg.pdf_text_threshold} caracteres útiles",
        )
    return recognized


def _default_ocr(image: bytes, page: int, cfg) -> OcrText:
    """Motor OCR real con pytesseract; reconstruye líneas y confianza media."""
    import io

    try:
        import pytesseract
        from PIL import Image
    except ImportError as exc:
        raise ExtractError(
            "dependencia_ausente",
            f"página {page}: falta pytesseract o Pillow ({exc})",
        ) from exc

    try:
        with Image.open(io.BytesIO(image)) as source:
            data = pytesseract.image_to_data(
                source,
                lang=cfg.ocr_lang,
                config=f"--dpi {cfg.ocr_dpi}",
                timeout=cfg.ocr_timeout,
                output_type=pytesseract.Output.DICT,
            )
    except Exception as exc:
        raise ExtractError(
            "ocr", f"página {page}: fallo del motor OCR ({exc})"
        ) from exc

    texts = data.get("text", [])
    confidences = data.get("conf", [])
    blocks = data.get("block_num", [])
    paragraphs = data.get("par_num", [])
    lines = data.get("line_num", [])

    lines_text: list[str] = []
    words: list[str] = []
    current_key: tuple[int, int, int] | None = None
    values: list[float] = []

    for index, raw in enumerate(texts):
        word = str(raw).strip()
        if not word:
            continue
        key = (int(blocks[index]), int(paragraphs[index]), int(lines[index]))
        if current_key is not None and key != current_key:
            lines_text.append(" ".join(words))
            words = []
        current_key = key
        words.append(word)
        try:
            confidence = float(confidences[index])
        except (TypeError, ValueError):
            confidence = -1.0
        if confidence >= 0:
            values.append(confidence)
    if words:
        lines_text.append(" ".join(words))

    mean = sum(values) / len(values) if values else None
    return OcrText("\n".join(lines_text), mean)


def tesseract_lang_checker():
    """Sonda real de idiomas instalados; solo se usa en tests `ocr`."""

    def checker(langs) -> bool:
        try:
            import pytesseract

            installed = set(pytesseract.get_languages(config=""))
        except Exception:
            return False
        return set(langs) <= installed

    return checker


def _extract_image(path: Path, cfg, source: str, ocr, lang_checker) -> object:
    import io

    import rag

    try:
        from PIL import Image, ImageSequence
    except ImportError as exc:
        raise ExtractError(
            "dependencia_ausente", f"{source}: falta Pillow ({exc})"
        ) from exc

    previous_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = cfg.max_image_pixels
    frames = []
    try:
        with Image.open(path) as image:
            width, height = image.size
            if width * height > cfg.max_image_pixels:
                raise ExtractError(
                    "pixeles",
                    f"{source}: {width}x{height} supera "
                    f"MAX_IMAGE_PIXELS={cfg.max_image_pixels}",
                )
            if getattr(image, "n_frames", 1) > 1:
                for frame in ImageSequence.Iterator(image):
                    frames.append(frame.convert("RGB").copy())
            else:
                frames.append(image.convert("RGB").copy())
    except ExtractError:
        raise
    except Image.DecompressionBombError as exc:
        raise ExtractError(
            "pixeles", f"{source}: imagen demasiado grande ({exc})"
        ) from exc
    except Exception as exc:
        raise ExtractError("corrupto", f"{source}: imagen ilegible ({exc})") from exc
    finally:
        Image.MAX_IMAGE_PIXELS = previous_limit

    _validate_lang(cfg, lang_checker)

    pages_map: dict[int, rag.PageText] = {}
    pages_ocr: list[int] = []
    pages_failed: list[int] = []
    for number, frame in enumerate(frames, start=1):
        buffer = io.BytesIO()
        frame.save(buffer, format="PNG")
        try:
            recognized = _run_ocr(buffer.getvalue(), number, cfg, ocr, source)
        except ExtractError as exc:
            if exc.cause != "pagina_ilegible":
                raise
            log_stage(
                _LOGGER,
                "extraccion",
                source,
                status="failed",
                error="pagina_ilegible",
                page=number,
                method="ocr",
            )
            pages_failed.append(number)
            continue
        pages_map[number] = rag.PageText(
            page=number, text=recognized.text, method="ocr"
        )
        pages_ocr.append(number)

    if not pages_map:
        raise ExtractError(
            "pagina_ilegible",
            f"{source}: todas las páginas ilegibles "
            f"(páginas {', '.join(str(p) for p in pages_failed)})",
        )

    return rag.ExtractResult(
        source=source,
        method="ocr",
        pages=len(frames),
        pages_text=[],
        pages_ocr=pages_ocr,
        text=_join_pages(pages_map),
        pages_map=pages_map,
        pages_failed=pages_failed,
    )


def _decode_text(data: bytes, source: str) -> str:
    """UTF-8 estricto; fallback cp1252 y después latin-1, con warning."""
    text = ""
    used = "utf-8"
    for encoding in ("utf-8", "cp1252", "latin-1"):
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        used = encoding
        break
    if used != "utf-8":
        warnings.warn(
            f"{source}: decodificado con {used} (el archivo no es UTF-8)",
            UserWarning,
            stacklevel=3,
        )
    return text


def _extract_plain(path: Path, cfg, source: str) -> object:
    import rag

    text = _decode_text(path.read_bytes(), source)
    if not text.strip():
        raise ExtractError("vacio", f"{source}: contenido vacío")
    return rag.ExtractResult(source=source, method="plain", pages=None, text=text)


def _check_docx_archive(path: Path, cfg, source: str) -> None:
    import zipfile

    limit = int(cfg.max_docx_uncompressed_mb) * 1024 * 1024
    try:
        with zipfile.ZipFile(path) as archive:
            total = sum(info.file_size for info in archive.infolist())
    except (zipfile.BadZipFile, OSError) as exc:
        raise ExtractError("corrupto", f"{source}: DOCX corrupto ({exc})") from exc
    if total > limit:
        raise ExtractError(
            "zipbomb",
            f"{source}: {total} bytes descomprimidos supera "
            f"MAX_DOCX_UNCOMPRESSED_MB={cfg.max_docx_uncompressed_mb}",
        )


def _extract_docx(path: Path, cfg, source: str) -> object:
    import rag

    _check_docx_archive(path, cfg, source)

    try:
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError as exc:
        raise ExtractError(
            "dependencia_ausente", f"{source}: falta python-docx ({exc})"
        ) from exc

    try:
        document = Document(path)
        blocks: list[str] = []
        for child in document.element.body.iterchildren():
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                text = Paragraph(child, document).text
                if text.strip():
                    blocks.append(text)
            elif tag == "tbl":
                table = Table(child, document)
                for row in table.rows:
                    cells = [cell.text.strip() for cell in row.cells]
                    if any(cells):
                        blocks.append(" | ".join(cells))
    except ExtractError:
        raise
    except Exception as exc:
        raise ExtractError("corrupto", f"{source}: DOCX corrupto ({exc})") from exc

    text = "\n".join(blocks)
    if not text.strip():
        raise ExtractError("vacio", f"{source}: contenido vacío")
    return rag.ExtractResult(source=source, method="docx", pages=None, text=text)


def _extract_pdf(path: Path, cfg, source: str, ocr, lang_checker) -> object:
    import rag

    try:
        import pymupdf
    except ImportError as exc:
        raise ExtractError(
            "dependencia_ausente", f"{source}: falta pymupdf ({exc})"
        ) from exc

    try:
        document = pymupdf.open(path)
    except Exception as exc:
        raise ExtractError("corrupto", f"{source}: PDF corrupto ({exc})") from exc

    try:
        if document.needs_pass or document.is_encrypted:
            raise ExtractError("cifrado", f"{source}: el PDF está cifrado")
        if document.page_count > cfg.max_pdf_pages:
            raise ExtractError(
                "paginas",
                f"{source}: {document.page_count} páginas supera "
                f"MAX_PDF_PAGES={cfg.max_pdf_pages}",
            )

        pages_map: dict[int, rag.PageText] = {}
        pages_text: list[int] = []
        pages_ocr: list[int] = []
        pages_failed: list[int] = []

        for number in range(1, document.page_count + 1):
            page = document[number - 1]
            try:
                text = page.get_text("text")
            except Exception as exc:
                raise ExtractError(
                    "corrupto", f"{source}: página {number} ilegible ({exc})"
                ) from exc

            if _useful_length(text) >= cfg.pdf_text_threshold:
                pages_map[number] = rag.PageText(
                    page=number, text=text, method="text"
                )
                pages_text.append(number)
                continue

            _validate_lang(cfg, lang_checker)
            try:
                image = page.get_pixmap(dpi=cfg.ocr_dpi).tobytes("png")
            except Exception as exc:
                raise ExtractError(
                    "corrupto",
                    f"{source}: no se pudo rasterizar la página {number} ({exc})",
                ) from exc
            try:
                recognized = _run_ocr(image, number, cfg, ocr, source)
            except ExtractError as exc:
                if exc.cause != "pagina_ilegible":
                    raise
                log_stage(
                    _LOGGER,
                    "extraccion",
                    source,
                    status="failed",
                    error="pagina_ilegible",
                    page=number,
                    method="ocr",
                )
                pages_failed.append(number)
                continue
            pages_map[number] = rag.PageText(
                page=number, text=recognized.text, method="ocr"
            )
            pages_ocr.append(number)

        if not pages_map:
            raise ExtractError(
                "pagina_ilegible",
                f"{source}: todas las páginas ilegibles "
                f"(páginas {', '.join(str(p) for p in pages_failed)})",
            )

        return rag.ExtractResult(
            source=source,
            method=_decision_method(pages_text, pages_ocr),
            pages=document.page_count,
            pages_text=pages_text,
            pages_ocr=pages_ocr,
            text=_join_pages(pages_map),
            pages_map=pages_map,
            pages_failed=pages_failed,
        )
    finally:
        document.close()


def extract(path: str | Path, cfg, *, ocr=None, lang_checker=None):
    """Extrae un documento y devuelve `rag.ExtractResult`.

    ``ocr`` es un callable inyectable ``(image_bytes, page) -> OcrText | str``;
    si es ``None`` se usa Tesseract. ``lang_checker`` es la sonda lazy de
    disponibilidad de idiomas y solo se invoca en páginas que requieren OCR.
    """
    path = Path(path)
    source = _source_for(path, cfg)

    if not path.is_file():
        raise ExtractError("no_existe", f"{source}: no existe")
    if path.stat().st_size == 0:
        raise ExtractError("vacio", f"{source}: archivo vacío")

    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _extract_pdf(path, cfg, source, ocr, lang_checker)
    if suffix == ".docx":
        return _extract_docx(path, cfg, source)
    if suffix in PLAIN_EXTENSIONS:
        return _extract_plain(path, cfg, source)
    if suffix in IMAGE_EXTENSIONS:
        return _extract_image(path, cfg, source, ocr, lang_checker)
    raise ExtractError("no_soportado", f"{source}: extensión no soportada")
