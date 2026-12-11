"""Observabilidad por etapa e informe JSON (T-07; RNF-08, RF-09)."""

from __future__ import annotations

import io
import json
import re
from pathlib import Path

import pytest

import rag
import rag.report as report

pytestmark = pytest.mark.unit


def test_log_fields() -> None:
    """T-07: ISO 8601 UTC, etapa, source relativa y duración."""
    stream = io.StringIO()
    logger = report.configure_logging(stream=stream)
    message = report.log_stage(
        logger,
        "extraccion",
        "sub/carpeta/doc.pdf",
        duration_ms=123,
        page=2,
        method="ocr",
    )
    output = stream.getvalue()
    assert message in output
    line = output.rstrip("\n").splitlines()[-1]
    assert re.match(
        r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z ", line
    ), line
    for token in (
        "etapa=extraccion",
        "source=sub/carpeta/doc.pdf",
        "duration_ms=123",
        "page=2",
        "method=ocr",
    ):
        assert token in line


def test_no_document_content() -> None:
    """T-07: los logs no incluyen contenido de documentos ni saltos de línea."""
    stream = io.StringIO()
    logger = report.configure_logging(stream=stream)
    secret = "CONTENIDO_CONFIDENCIAL_123"
    report.log_stage(
        logger,
        "resumen",
        "carpeta/doc\nmalo.md",
        duration_ms=5,
        content=secret,
        text=secret,
    )
    output = stream.getvalue()
    assert secret not in output
    assert "content=" not in output
    assert "text=" not in output
    assert "doc malo.md" in output
    assert "\n" not in output.rstrip("\n")


def test_report_writer(tmp_path: Path) -> None:
    """T-07: el informe JSON es atómico y conserva el contrato de §7.6."""
    ingest_report = rag.IngestReport(
        started_at="2026-11-07T12:00:00Z",
        finished_at="2026-11-07T12:04:10Z",
        exit_code=0,
        counters=rag.IngestCounters(documents=1, summaries=1, chunks=2),
        documents=[
            rag.DocumentReport(
                source="sub/informe.pdf",
                status="ok",
                method="text",
                pages=12,
                chunks=2,
                summary=True,
                duration_ms=5120,
            )
        ],
    )
    target = report.write_report(ingest_report, tmp_path / "data" / "ingest_report.json")
    assert target.is_file()
    data = json.loads(target.read_text(encoding="utf-8"))
    assert data["schema_version"] == rag.SCHEMA_VERSION
    assert data["exit_code"] == 0
    assert data["counters"]["chunks"] == 2
    assert data["documents"][0]["source"] == "sub/informe.pdf"
    assert data["documents"][0]["duration_ms"] == 5120
    assert not list(target.parent.glob(".*.tmp"))


def test_report_replace_failure(tmp_path: Path, monkeypatch) -> None:
    """Deuda W0: si falla entre escritura y `os.replace` no queda informe parcial."""
    target = tmp_path / "data" / "ingest_report.json"

    def fail_replace(src, dst) -> None:
        raise OSError("fallo simulado en os.replace")

    monkeypatch.setattr(report.os, "replace", fail_replace)
    incomplete = rag.IngestReport(
        started_at="2026-11-07T12:00:00Z",
        finished_at="2026-11-07T12:00:01Z",
        exit_code=5,
    )
    with pytest.raises(OSError, match="os.replace"):
        report.write_report(incomplete, target)

    assert not target.exists()
    assert not list(target.parent.glob(".*.tmp"))
    assert list(target.parent.iterdir()) == []
