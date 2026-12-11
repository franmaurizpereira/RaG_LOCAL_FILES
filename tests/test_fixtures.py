"""Integridad y determinismo de los fixtures generados (T-09, T-10; RNF-10).

Los binarios se generan con `tests/fixtures/build_fixtures.py`. El test exige
que dos ejecuciones con la misma semilla produzcan exactamente los mismos
hashes y que el corpus cubra los casos hostiles de la spec.
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import re
import zipfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
CORPUS = FIXTURES / "corpus_min"

EXPECTED_CORPUS = {
    "texto.pdf",
    "mixto.pdf",
    "escaneado.pdf",
    "cifrado.pdf",
    "corrupto.pdf",
    "largo40.pdf",
    "imagen.png",
    "multi.tiff",
    "doc.docx",
    "notas.md",
    "latin1.txt",
    "vacio.txt",
    "zipbomb.docx",
    "inyeccion.md",
}


def _require(module: str, reason: str):
    """Import obligatorio del stage `test`: falla, nunca se salta."""
    try:
        return importlib.import_module(module)
    except ImportError as exc:  # pragma: no cover - entorno incompleto
        raise AssertionError(
            f"falta {module} en el stage test ({reason}): {exc}"
        ) from exc


def _load_builder():
    path = FIXTURES / "build_fixtures.py"
    assert path.is_file(), f"falta el generador determinista: {path}"
    spec = importlib.util.spec_from_file_location("build_fixtures", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _corpus_hashes(directory: Path) -> dict[str, str]:
    return {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(directory.iterdir())
        if path.is_file()
    }


def test_corpus_deterministic(tmp_path: Path) -> None:
    """T-09: misma semilla ⇒ mismos nombres y hashes; sin red."""
    pymupdf = _require("pymupdf", "generación/verificación de PDF")
    _require("docx", "generación de DOCX")
    image_module = _require("PIL.Image", "generación de imágenes")

    builder = _load_builder()
    first = tmp_path / "first"
    second = tmp_path / "second"
    builder.build_corpus(first)
    builder.build_corpus(second)

    assert set(_corpus_hashes(first)) == EXPECTED_CORPUS
    assert _corpus_hashes(first) == _corpus_hashes(second)

    # El artefacto versionado debe coincidir con la generación reproducible.
    assert CORPUS.is_dir(), "falta tests/fixtures/corpus_min"
    assert _corpus_hashes(CORPUS) == _corpus_hashes(first)

    assert (first / "vacio.txt").stat().st_size == 0
    with pytest.raises(UnicodeDecodeError):
        (first / "latin1.txt").read_text(encoding="utf-8")
    assert "año" in (first / "latin1.txt").read_text(encoding="latin-1")
    assert "</documento>" in (first / "inyeccion.md").read_text(encoding="utf-8")
    assert "[[CONFIANZA" in (first / "inyeccion.md").read_text(encoding="utf-8")

    with zipfile.ZipFile(first / "zipbomb.docx") as archive:
        assert max(info.file_size for info in archive.infolist()) > (
            builder.MAX_DOCX_UNCOMPRESSED_BYTES
        )

    with pymupdf.open(first / "cifrado.pdf") as document:
        assert document.needs_pass
        assert document.authenticate("secreto") > 0
    with pymupdf.open(first / "largo40.pdf") as document:
        assert document.page_count == 40
    with pymupdf.open(first / "mixto.pdf") as document:
        assert document.page_count == 2
        assert document[0].get_text().strip()
        assert not document[1].get_text().strip()
    with pymupdf.open(first / "escaneado.pdf") as document:
        assert document.page_count == 2
        assert all(not page.get_text().strip() for page in document)

    with image_module.open(first / "multi.tiff") as image:
        assert image.n_frames == 2


def test_map_reduce_size() -> None:
    """T-10: el fixture de map-reduce supera `SUMMARY_MAX_INPUT_CHARS`."""
    path = FIXTURES / "map_reduce" / "largo_30000.md"
    assert path.is_file(), f"falta {path}"
    text = path.read_text(encoding="utf-8")
    assert len(text) >= 30_000
    assert len(text) > 24_000  # SUMMARY_MAX_INPUT_CHARS
    builder = _load_builder()
    assert hashlib.sha256(path.read_bytes()).hexdigest() == builder.MAP_REDUCE_SHA256


def test_tiktoken_manifest() -> None:
    """T-10: manifiesto con hash, tamaño y nombre del caché `cl100k_base`."""
    path = FIXTURES / "tiktoken_cache.sha256"
    assert path.is_file(), f"falta {path}"
    lines = [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert len(lines) == 1
    match = re.fullmatch(r"([0-9a-f]{64})\s+(\S+)", lines[0])
    assert match, f"formato sha256sum inválido: {lines[0]!r}"
    assert match.group(1) == (
        "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"
    )
    assert match.group(2) == "9b5ad71b2ce5302211f9c61530b329a4922fc6a4"

    text = path.read_text(encoding="utf-8")
    size_match = re.search(r"^#\s*size=(\d+)\s*$", text, re.MULTILINE)
    assert size_match, "falta la línea '# size=<bytes>' en el manifiesto"
    assert int(size_match.group(1)) == 1_681_126
