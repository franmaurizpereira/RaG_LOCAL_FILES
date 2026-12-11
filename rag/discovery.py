"""Descubrimiento determinista de documentos en `sources/` (T-15, RF-10).

El recorrido no sigue symlinks, ignora directorios ocultos (incluido
``.summaries``), exige archivos regulares y aplica el límite ``MAX_FILE_MB``.
Las sondas de montaje y contenedor son inyectables para que los unitarios no
dependan del host (C-16, C-27).
"""

from __future__ import annotations

import os
import re
import stat
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

__all__ = [
    "CAUSE_EMPTY",
    "CAUSE_TOO_LARGE",
    "CAUSE_UNREADABLE",
    "SUPPORTED_EXTENSIONS",
    "STATE_EMPTY",
    "STATE_MISSING",
    "STATE_NOT_MOUNTED",
    "STATE_OK",
    "DiscoveredFile",
    "DiscoveryFailure",
    "DiscoveryResult",
    "discover",
    "sanitize_source",
]

SUPPORTED_EXTENSIONS = frozenset(
    {".pdf", ".docx", ".txt", ".md", ".png", ".jpg", ".jpeg", ".tiff", ".bmp"}
)

STATE_OK = "ok"
STATE_EMPTY = "empty"
STATE_NOT_MOUNTED = "not_mounted"
STATE_MISSING = "missing"

CAUSE_EMPTY = "vacio"
CAUSE_TOO_LARGE = "demasiado_grande"
CAUSE_UNREADABLE = "ilegible"

_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_source(source: str) -> str:
    """Normaliza a NFC y sustituye caracteres de control por ``_``."""
    parts = []
    for part in source.split("/"):
        normalized = unicodedata.normalize("NFC", part)
        parts.append(_CONTROL_RE.sub("_", normalized))
    return "/".join(parts)


@dataclass(frozen=True)
class DiscoveredFile:
    """Documento aceptado, con su ruta real y su ruta relativa saneada."""

    path: Path
    source: str
    size: int


@dataclass(frozen=True)
class DiscoveryFailure:
    """Candidato rechazado con una causa estable para el informe."""

    source: str
    cause: str


@dataclass
class DiscoveryResult:
    """Resultado del descubrimiento; `state` distingue vacío de no montado."""

    state: str
    sources_dir: Path
    mounted: bool = False
    in_container: bool = False
    documents: list[DiscoveredFile] = field(default_factory=list)
    failures: list[DiscoveryFailure] = field(default_factory=list)


def _is_hidden(name: str) -> bool:
    return name.startswith(".")


def discover(
    cfg,
    *,
    mount_probe=None,
    container_probe=None,
) -> DiscoveryResult:
    """Recorre `cfg.sources_dir` y devuelve documentos ordenados por ruta POSIX.

    ``mount_probe`` y ``container_probe`` sustituyen a los valores ya resueltos
    por ``load_config``; el estado ``not_mounted`` solo se aplica cuando el
    montaje es obligatorio.
    """
    sources_dir = Path(cfg.sources_dir)

    in_container = (
        bool(container_probe())
        if container_probe is not None
        else bool(cfg.in_container)
    )
    mounted = (
        bool(mount_probe(sources_dir))
        if mount_probe is not None
        else bool(cfg.sources_mounted)
    )

    required = cfg.sources_mount_required == "true" or (
        cfg.sources_mount_required == "auto" and in_container
    )
    if required and not mounted:
        return DiscoveryResult(
            state=STATE_NOT_MOUNTED,
            sources_dir=sources_dir,
            mounted=mounted,
            in_container=in_container,
        )

    if not sources_dir.is_dir():
        return DiscoveryResult(
            state=STATE_MISSING,
            sources_dir=sources_dir,
            mounted=mounted,
            in_container=in_container,
        )

    max_bytes = int(cfg.max_file_mb) * 1024 * 1024
    documents: list[DiscoveredFile] = []
    failures: list[DiscoveryFailure] = []

    for root, dirnames, filenames in os.walk(
        sources_dir, topdown=True, followlinks=False
    ):
        root_path = Path(root)
        dirnames[:] = sorted(
            name
            for name in dirnames
            if not _is_hidden(name) and not (root_path / name).is_symlink()
        )

        for name in sorted(filenames):
            path = root_path / name
            if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue

            source = sanitize_source(path.relative_to(sources_dir).as_posix())
            try:
                info = path.stat(follow_symlinks=False)
            except OSError:
                failures.append(DiscoveryFailure(source=source, cause=CAUSE_UNREADABLE))
                continue

            if not stat.S_ISREG(info.st_mode):
                # FIFO, socket, dispositivo o symlink: se ignora sin abrirlo.
                continue
            if info.st_size == 0:
                failures.append(DiscoveryFailure(source=source, cause=CAUSE_EMPTY))
                continue
            if info.st_size > max_bytes:
                failures.append(DiscoveryFailure(source=source, cause=CAUSE_TOO_LARGE))
                continue

            documents.append(
                DiscoveredFile(path=path, source=source, size=info.st_size)
            )

    documents.sort(key=lambda item: item.source)
    failures.sort(key=lambda item: item.source)

    state = STATE_OK if documents or failures else STATE_EMPTY
    return DiscoveryResult(
        state=state,
        sources_dir=sources_dir,
        mounted=mounted,
        in_container=in_container,
        documents=documents,
        failures=failures,
    )
