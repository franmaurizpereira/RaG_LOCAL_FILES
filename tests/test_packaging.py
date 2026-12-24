"""Contratos del paquete: versión de esquema y dataclasses compartidas (T-01)."""

import re
import tomllib
from dataclasses import MISSING, fields, is_dataclass
from pathlib import Path
from typing import get_args, get_origin, get_type_hints

import pytest

import rag
import scripts

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
PIN_RE = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]*==\d+\.\d+(?:\.\d+)?(?:\.post\d+)?$"
)


def _dependency_lines(path: Path) -> list[str]:
    """Líneas significativas de un requirements, sin vacías ni comentarios."""
    lines = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        lines.append(line)
    return lines


def _field_names(cls: type) -> set[str]:
    return {item.name for item in fields(cls)}


def test_schema_version() -> None:
    assert rag.SCHEMA_VERSION == 1
    assert isinstance(rag.SCHEMA_VERSION, int)


def test_package_imports() -> None:
    assert rag.__name__ == "rag"
    assert scripts.__name__ == "scripts"
    assert hasattr(scripts, "__all__")

    for name in (
        "PageText",
        "ExtractResult",
        "ChunkRecord",
        "ChunkMetadata",
        "SummaryFrontmatter",
        "RetrievedChunk",
        "IngestCounters",
        "DocumentReport",
        "IngestReport",
        "CitationReport",
        "SourceStat",
        "AnswerResult",
    ):
        assert is_dataclass(getattr(rag, name)), f"{name} debe ser un dataclass"


def test_chunk_metadata_fields() -> None:
    assert _field_names(rag.ChunkMetadata) == {
        "schema_version",
        "source",
        "source_sha256",
        "chunk_index",
        "chunk_total",
        "page",
        "section",
        "method",
        "summary",
        "summary_model",
        "summary_prompt_version",
        "summary_language",
        "indexed_at",
    }


def test_summary_frontmatter_fields() -> None:
    assert _field_names(rag.SummaryFrontmatter) == {
        "schema_version",
        "source",
        "source_sha256",
        "summary_model",
        "summary_prompt_version",
        "summary_language",
        "method",
        "pages",
        "pages_text",
        "pages_ocr",
        "source_words",
        "summary_words",
        "compression_ratio",
        "created_at",
    }


def test_retrieved_chunk_fields() -> None:
    assert _field_names(rag.RetrievedChunk) == {
        "source",
        "page",
        "section",
        "score",
        "text",
        "metadata",
    }


def test_ingest_report_fields() -> None:
    assert _field_names(rag.IngestReport) == {
        "schema_version",
        "started_at",
        "finished_at",
        "exit_code",
        "counters",
        "documents",
    }
    assert _field_names(rag.IngestCounters) == {
        "documents",
        "summaries",
        "fallbacks",
        "chunks",
        "pruned_chunks",
        "failures",
        "cleanup_failed",
    }
    assert _field_names(rag.DocumentReport) == {
        "source",
        "status",
        "method",
        "pages",
        "chunks",
        "summary",
        "duration_ms",
        "error",
        "failed_pages",
    }


def test_extract_result_pages_failed_default() -> None:
    """RF-34: `ExtractResult.pages_failed` es aditivo, `list` vacía por defecto."""
    assert "pages_failed" in _field_names(rag.ExtractResult)
    hint = get_type_hints(rag.ExtractResult)["pages_failed"]
    assert get_origin(hint) is list
    assert get_args(hint) == (int,)

    first = rag.ExtractResult(source="a.pdf", method="text", pages=1)
    second = rag.ExtractResult(source="b.pdf", method="text", pages=1)
    assert isinstance(first.pages_failed, list)
    assert first.pages_failed == []
    assert second.pages_failed == []
    first.pages_failed.append(2)
    assert first.pages_failed == [2]
    assert second.pages_failed == []


def test_document_report_failed_pages_default() -> None:
    """RF-34: `DocumentReport.failed_pages` es aditivo, `list` vacía por defecto."""
    assert "failed_pages" in _field_names(rag.DocumentReport)
    hint = get_type_hints(rag.DocumentReport)["failed_pages"]
    assert get_origin(hint) is list
    assert get_args(hint) == (int,)

    first = rag.DocumentReport(source="a.pdf", status="ok")
    second = rag.DocumentReport(source="b.pdf", status="failed")
    assert isinstance(first.failed_pages, list)
    assert first.failed_pages == []
    assert second.failed_pages == []
    first.failed_pages.append(3)
    assert first.failed_pages == [3]
    assert second.failed_pages == []


def test_answer_result_fields() -> None:
    """`AnswerResult` expone los ocho campos del contrato del plan §2.3."""
    assert _field_names(rag.AnswerResult) == {
        "text",
        "citations",
        "confidence_model",
        "confidence_final",
        "confidence_reason",
        "warnings",
        "sources",
        "no_evidence",
    }
    hints = get_type_hints(rag.AnswerResult)
    assert hints["citations"] is rag.CitationReport
    assert get_origin(hints["warnings"]) is list
    assert get_args(hints["warnings"]) == (str,)
    assert get_origin(hints["sources"]) is list
    assert get_args(hints["sources"]) == (rag.SourceStat,)
    assert hints["no_evidence"] is bool


def test_citation_report_fields() -> None:
    """`CitationReport` separa citas verificadas de no verificadas (RF-20)."""
    assert _field_names(rag.CitationReport) == {"verified", "unverified"}
    report = rag.CitationReport(
        verified=["notas.md"],
        unverified=["inexistente.pdf", "ambiguo.pdf#p3"],
    )
    assert report.total == 3
    assert report.unverified_count == 2
    assert rag.CitationReport().total == 0


def test_source_stat_fields() -> None:
    """`SourceStat` alimenta la tabla de fuentes del panel (RF-22, §7.8)."""
    assert _field_names(rag.SourceStat) == {"source", "chunks", "max_score"}
    stat = rag.SourceStat(source="notas.md", chunks=3, max_score=0.82)
    assert stat.source == "notas.md"
    assert stat.chunks == 3
    assert stat.max_score == 0.82


def test_chunk_records_mutable_per_plan() -> None:
    """El plan §2.3 muestra `ChunkRecord` y `RetrievedChunk` mutables."""
    chunk = rag.ChunkRecord(id="c1-0", text="texto", metadata={})
    chunk.text = "otro"
    assert chunk.text == "otro"

    retrieved = rag.RetrievedChunk(
        source="notas.md",
        page=None,
        section=None,
        score=0.5,
        text="texto",
        metadata={},
    )
    retrieved.score = 0.7
    assert retrieved.score == 0.7


def test_retrieved_chunk_metadata_required() -> None:
    """El plan §2.3 muestra `metadata` como campo requerido, sin default."""
    metadata = next(
        item for item in fields(rag.RetrievedChunk) if item.name == "metadata"
    )
    assert metadata.default is MISSING
    assert metadata.default_factory is MISSING


def test_pins() -> None:
    """RF-01: toda dependencia directa está pinneada con `==` (T-02)."""
    runtime = ROOT / "requirements.txt"
    dev = ROOT / "requirements-dev.txt"
    assert runtime.is_file(), "falta requirements.txt"
    assert dev.is_file(), "falta requirements-dev.txt"

    names_by_file: dict[str, list[str]] = {}
    for path in (runtime, dev):
        names: list[str] = []
        for line in _dependency_lines(path):
            if line == "-r requirements.txt":
                continue
            assert "#" not in line, f"{path.name}: comentario en dependencia {line!r}"
            assert PIN_RE.match(line), f"{path.name}: pin inválido {line!r}"
            names.append(line.split("==", 1)[0])
        assert names, f"{path.name}: sin dependencias"
        assert len(names) == len(set(names)), f"{path.name}: dependencias duplicadas"
        names_by_file[path.name] = names

    assert "streamlit==1.67.0" in _dependency_lines(runtime)
    assert "pytest" in names_by_file["requirements-dev.txt"]
    assert "pytest-asyncio" in names_by_file["requirements-dev.txt"]
    assert "pytest-asyncio==1.4.1.post1" in _dependency_lines(dev)
    assert "pytest-cov" in names_by_file["requirements-dev.txt"]
    assert "pytest-timeout" in names_by_file["requirements-dev.txt"]
    assert "pytest-socket" in names_by_file["requirements-dev.txt"]
    assert "-r requirements.txt" in _dependency_lines(dev)


def test_forbidden_deps() -> None:
    """RF-01: sin `torch`, `transformers` ni `sentence-transformers` (T-02)."""
    for name in ("requirements.txt", "requirements-dev.txt"):
        text = (ROOT / name).read_text(encoding="utf-8").lower()
        for forbidden in ("torch", "transformers", "sentence-transformers"):
            assert forbidden not in text, f"{name}: dependencia prohibida {forbidden}"


def test_pyproject_config() -> None:
    """T-03: configuración canónica de pytest y cobertura en `pyproject.toml`."""
    path = ROOT / "pyproject.toml"
    assert path.is_file(), "falta pyproject.toml"
    assert not (ROOT / "pytest.ini").exists(), "no se admite pytest.ini"

    data = tomllib.loads(path.read_text(encoding="utf-8"))
    ini = data["tool"]["pytest"]["ini_options"]
    assert ini["testpaths"] == ["tests"]
    assert ini["timeout"] == 60

    addopts = ini["addopts"]
    assert "--strict-markers" in addopts, "addopts debe activar --strict-markers"
    for marker in ("host", "live", "slow", "ocr", "bench", "phase2", "phase3"):
        assert f"not {marker}" in addopts, f"addopts debe excluir {marker}"

    markers = {
        line.split(":", 1)[0].strip() for line in ini["markers"] if line.strip()
    }
    assert markers == {
        "unit",
        "integration",
        "ocr",
        "host",
        "live",
        "slow",
        "bench",
        "phase2",
        "phase3",
    }

    coverage = data["tool"]["coverage"]
    assert coverage["run"]["source"] == ["rag", "scripts"]
    assert coverage["run"]["omit"] == ["scripts/dev/*"]
    assert coverage["report"]["fail_under"] == 80


# --- T-46: lockfile y deps del stage (host; requieren la imagen; test_imports además slow) ---------

_LOCK_RELAXED_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*==\S+$")


@pytest.mark.host
def test_lockfile() -> None:
    """T-46/RF-01: `requirements.lock.txt` existe, está pinneado y es coherente
    con `requirements.txt` (pins presentes y consistentes), sin deps prohibidas."""
    lock_path = ROOT / "requirements.lock.txt"
    assert lock_path.is_file(), "falta requirements.lock.txt"

    lock_lines = _dependency_lines(lock_path)
    assert lock_lines, "requirements.lock.txt está vacío"

    lock_map: dict[str, str] = {}
    for line in lock_lines:
        assert _LOCK_RELAXED_RE.match(line), f"línea de lock sin pin: {line!r}"
        name, version = line.split("==", 1)
        assert name and version, f"pin vacío en: {line!r}"
        # `pip freeze` emite el nombre canónico (p. ej. `PyYAML`); la comparación
        # con `requirements.txt` es insensible a mayúsculas (PEP 503).
        assert name.lower() not in lock_map, f"dependencia duplicada en lock: {name}"
        lock_map[name.lower()] = version

    # Consistencia: toda dependencia directa de runtime está presente con el
    # mismo pin (RF-01: `pip freeze` del stage runtime == requirements.lock.txt).
    for line in _dependency_lines(ROOT / "requirements.txt"):
        name, version = line.split("==", 1)
        assert name.lower() in lock_map, f"lock no cubre la dependencia directa {name}"
        assert lock_map[name.lower()] == version, (
            f"pin incoherente para {name}: lock={lock_map[name.lower()]}, esperado={version}"
        )

    for forbidden in ("torch", "transformers", "sentence-transformers"):
        assert forbidden not in lock_path.read_text(encoding="utf-8").lower(), (
            f"requirements.lock.txt: dependencia prohibida {forbidden}"
        )


@pytest.mark.host
@pytest.mark.slow
def test_imports() -> None:
    """T-46/RF-01: los imports de runtime y de `rag` se resuelven en el stage."""
    import chromadb  # noqa: F401
    import docx  # noqa: F401
    import fitz  # noqa: F401  (pymupdf)
    import llama_index.core  # noqa: F401
    import ollama  # noqa: F401
    import PIL  # noqa: F401
    import pytesseract  # noqa: F401
    import streamlit  # noqa: F401
    import tiktoken  # noqa: F401

    import app  # noqa: F401
    import rag  # noqa: F401
    import rag.config  # noqa: F401
    import scripts.ingest  # noqa: F401


@pytest.mark.host
def test_test_stage_deps() -> None:
    """T-46/RF-01: las dependencias de test (`pytest`, `pytest-cov`,
    `pytest-timeout`, `pytest-socket`) están pinneadas en `requirements-dev.txt`
    y ausentes de `requirements.txt` (solo se instalan en el stage `test`)."""
    dev_text = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    for dep in ("pytest", "pytest-cov", "pytest-timeout", "pytest-socket"):
        assert f"{dep}==" in dev_text, (
            f"{dep} debe estar pinneado en requirements-dev.txt"
        )

    runtime_names = {
        line.split("==", 1)[0] for line in _dependency_lines(ROOT / "requirements.txt")
    }
    for dep in ("pytest", "pytest-cov", "pytest-timeout", "pytest-socket"):
        assert dep not in runtime_names, (
            f"{dep} es dependencia de dev y no debe estar en requirements.txt"
        )
