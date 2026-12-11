"""Observabilidad: logs por etapa e informe JSON (RNF-08, RF-09).

Los logs incluyen etapa, `source` relativa y duración; nunca contenido de
documentos. Los timestamps son ISO 8601 UTC y el informe se escribe de forma
atómica (temporal + `os.replace`).
"""

from __future__ import annotations

import dataclasses
import json
import logging
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TextIO

import rag

__all__ = [
    "LOG_LEVELS",
    "SAFE_LOG_FIELDS",
    "configure_logging",
    "log_stage",
    "report_json",
    "report_to_dict",
    "utc_now_iso",
    "write_report",
]

LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
SAFE_LOG_FIELDS = (
    "page",
    "method",
    "lang",
    "dpi",
    "confidence",
    "model",
    "chunks",
    "documents",
    "count",
    "status",
    "summary",
    "cleanup_failed",
    "error",
    "reason",
)

_LOGGER_NAME = "rag"


def utc_now_iso() -> str:
    """Timestamp ISO 8601 en UTC, con sufijo `Z`."""
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _sanitize(value: Any) -> str:
    """Elimina saltos de línea y caracteres de control de un valor de log."""
    text = str(value)
    cleaned = "".join(
        char if char >= " " and char != "\x7f" else " " for char in text
    )
    return cleaned.strip()


class StageFormatter(logging.Formatter):
    """Formato de log con asctime ISO 8601 UTC."""

    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)s %(message)s")

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        del datefmt
        return (
            datetime.fromtimestamp(record.created, tz=timezone.utc)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z")
        )


def configure_logging(
    level: str | None = None, stream: TextIO | None = None
) -> logging.Logger:
    """Configura el logger `rag` para escribir a `stream` (stdout por defecto)."""
    logger = logging.getLogger(_LOGGER_NAME)
    chosen = (level or os.environ.get("LOG_LEVEL", "INFO")).upper()
    if chosen not in LOG_LEVELS:
        chosen = "INFO"
    logger.setLevel(getattr(logging, chosen))
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
    handler = logging.StreamHandler(stream or sys.stdout)
    handler.setFormatter(StageFormatter())
    logger.addHandler(handler)
    logger.propagate = False
    return logger


def log_stage(
    logger: logging.Logger,
    stage: str,
    source: str,
    *,
    duration_ms: int | float | None = None,
    level: int = logging.INFO,
    **fields: Any,
) -> str:
    """Registra una etapa con `source` relativa y duración.

    Solo se serializan los campos de `SAFE_LOG_FIELDS`; cualquier otro campo
    (por ejemplo contenido de documento) se descarta.
    """
    parts = [f"etapa={_sanitize(stage)}", f"source={_sanitize(source)}"]
    if duration_ms is not None:
        parts.append(f"duration_ms={duration_ms}")
    for key in SAFE_LOG_FIELDS:
        value = fields.get(key)
        if value is not None:
            parts.append(f"{key}={_sanitize(value)}")
    message = " ".join(parts)
    logger.log(level, message)
    return message


def report_to_dict(report: rag.IngestReport) -> dict[str, Any]:
    """Convierte el informe a un diccionario serializable."""
    return dataclasses.asdict(report)


def report_json(report: rag.IngestReport, *, indent: int = 2) -> str:
    """Serializa el informe como JSON UTF-8."""
    return json.dumps(
        report_to_dict(report),
        ensure_ascii=False,
        indent=indent,
        sort_keys=False,
    )


def write_report(report: rag.IngestReport, path: str | Path) -> Path:
    """Escribe el informe de forma atómica y devuelve la ruta final."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = report_json(report) + "\n"
    descriptor, temporary = tempfile.mkstemp(
        dir=target.parent,
        prefix=f".{target.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
    return target
