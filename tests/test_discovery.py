"""Descubrimiento determinista de `sources/` (T-15, RF-10, RNF-10).

Los unitarios inyectan `mount_probe` y `container_probe`; nunca dependen del
montaje real ni de `/.dockerenv` (C-16, C-27).
"""

from __future__ import annotations

import dataclasses
import os
import socket
import unicodedata
from pathlib import Path

import pytest

from rag.config import load_config
from rag.discovery import (
    CAUSE_EMPTY,
    CAUSE_TOO_LARGE,
    STATE_EMPTY,
    STATE_NOT_MOUNTED,
    STATE_OK,
    DiscoveryResult,
    discover,
)

pytestmark = pytest.mark.unit


def _cfg(tmp_path: Path, **overrides: str):
    env = {
        "SOURCES_DIR": str(tmp_path / "sources"),
        "CHROMA_DIR": str(tmp_path / "chroma"),
        "SOURCES_MOUNT_REQUIRED": "false",
        "MAX_FILE_MB": "1",
    }
    env.update(overrides)
    return load_config(
        env,
        lang_checker=lambda _langs: True,
        mount_probe=lambda _path: True,
        container_probe=lambda: False,
    )


def _write(path: Path, data: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _probe(value: bool):
    def probe(*_args, **_kwargs) -> bool:
        return value

    return probe


def test_tree(tmp_path: Path) -> None:
    """Extensiones case-insensitive, ocultos fuera y orden POSIX estable."""
    cfg = _cfg(tmp_path)
    sources = cfg.sources_dir
    for name in (
        "b.pdf",
        "A.TXT",
        "sub/c.Md",
        "sub/deep/d.docx",
        "imagen.JPEG",
        "foto.bmp",
        "scan.TIFF",
        "x.png",
        "y.jpg",
        "no_soportado.csv",
        ".summaries/resumen.md",
        ".oculto/nota.md",
        "sub/.oculto/otro.md",
    ):
        _write(sources / name)

    result = discover(
        cfg,
        mount_probe=_probe(True),
        container_probe=_probe(False),
    )

    assert isinstance(result, DiscoveryResult)
    assert result.state == STATE_OK
    assert result.failures == []
    assert [item.source for item in result.documents] == [
        "A.TXT",
        "b.pdf",
        "foto.bmp",
        "imagen.JPEG",
        "scan.TIFF",
        "sub/c.Md",
        "sub/deep/d.docx",
        "x.png",
        "y.jpg",
    ]
    assert all(item.path.is_file() for item in result.documents)
    assert all(item.size == 1 for item in result.documents)


def test_limits(tmp_path: Path) -> None:
    """0 bytes y ficheros por encima de `MAX_FILE_MB` se reportan con causa."""
    cfg = _cfg(tmp_path, MAX_FILE_MB="1")
    sources = cfg.sources_dir
    _write(sources / "ok.pdf", b"x")
    _write(sources / "vacio.txt", b"")
    _write(sources / "grande.pdf", b"x" * (cfg.max_file_mb * 1024 * 1024 + 1))

    result = discover(cfg, mount_probe=_probe(True), container_probe=_probe(False))

    assert result.state == STATE_OK
    assert [item.source for item in result.documents] == ["ok.pdf"]
    causes = {failure.source: failure.cause for failure in result.failures}
    assert causes == {
        "grande.pdf": CAUSE_TOO_LARGE,
        "vacio.txt": CAUSE_EMPTY,
    }


def test_symlinks(tmp_path: Path) -> None:
    """No se siguen symlinks a ficheros ni a directorios, internos o externos."""
    cfg = _cfg(tmp_path)
    sources = cfg.sources_dir
    _write(sources / "real.md", b"contenido")

    outside_file = _write(tmp_path / "outside" / "externo.md", b"externo")
    outside_dir = tmp_path / "outside" / "carpeta"
    _write(outside_dir / "dentro.md", b"dentro")

    (sources / "enlace.md").symlink_to(sources / "real.md")
    (sources / "externo.md").symlink_to(outside_file)
    (sources / "carpeta_enlazada").symlink_to(outside_dir, target_is_directory=True)

    result = discover(cfg, mount_probe=_probe(True), container_probe=_probe(False))

    assert [item.source for item in result.documents] == ["real.md"]
    assert result.failures == []


def test_special_files(tmp_path: Path) -> None:
    """FIFO/socket se ignoran y los nombres con control se sanean."""
    cfg = _cfg(tmp_path)
    sources = cfg.sources_dir
    _write(sources / "normal.md", b"normal")
    _write(sources / "linea\nbreak.md", b"salto")
    _write(sources / "tab\tname.md", b"tab")

    fifo = sources / "tuberia.pdf"
    os.mkfifo(fifo)

    sock_path = sources / "socket.md"
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.bind(str(sock_path))
        result = discover(
            cfg, mount_probe=_probe(True), container_probe=_probe(False)
        )
    finally:
        sock.close()

    sources_seen = [item.source for item in result.documents]
    assert "tuberia.pdf" not in sources_seen
    assert "socket.md" not in sources_seen
    assert "normal.md" in sources_seen
    assert all("\n" not in name and "\r" not in name for name in sources_seen)
    assert "linea_break.md" in sources_seen
    assert "tab_name.md" in sources_seen
    assert all(unicodedata.is_normalized("NFC", name) for name in sources_seen)
    assert result.failures == []


def test_mount_detection(tmp_path: Path) -> None:
    """`auto`/`true` distinguen "no montado" de "vacío" con sondas fake."""
    cfg = _cfg(
        tmp_path,
        SOURCES_MOUNT_REQUIRED="auto",
    )

    not_mounted = discover(
        cfg,
        mount_probe=_probe(False),
        container_probe=_probe(True),
    )
    assert not_mounted.state == STATE_NOT_MOUNTED
    assert not_mounted.mounted is False
    assert not_mounted.in_container is True
    assert not_mounted.documents == []
    assert not_mounted.failures == []

    empty = discover(
        cfg,
        mount_probe=_probe(True),
        container_probe=_probe(True),
    )
    assert empty.state == STATE_EMPTY
    assert empty.mounted is True
    assert empty.documents == []
    assert empty.failures == []

    local = discover(
        cfg,
        mount_probe=_probe(False),
        container_probe=_probe(False),
    )
    assert local.state == STATE_EMPTY
    assert local.mounted is False
    assert local.in_container is False

    forced = _cfg(tmp_path / "forced", SOURCES_MOUNT_REQUIRED="true")
    forced_not_mounted = discover(
        forced,
        mount_probe=_probe(False),
        container_probe=_probe(False),
    )
    assert forced_not_mounted.state == STATE_NOT_MOUNTED


@pytest.mark.host
def test_mount_auto_container(tmp_path: Path) -> None:
    """`auto` con las sondas reales del entorno, sin inyección (RF-10).

    Marcado ``host``: el resultado depende del espacio de montaje y de las
    marcas de contenedor reales (``/.dockerenv``, ``/run/.containerenv``), que
    no son reproducibles en el stage ``test`` (C-16, C-27). El stage fija
    ``SOURCES_MOUNT_REQUIRED=false`` y excluye los tests ``host``; aquí se
    comprueba que ``load_config`` resuelve las sondas por defecto y que
    ``discover`` aplica ``auto`` en consecuencia.
    """
    sources = tmp_path / "sources"
    sources.mkdir()
    env = {
        "SOURCES_DIR": str(sources),
        "CHROMA_DIR": str(tmp_path / "chroma"),
        "SOURCES_MOUNT_REQUIRED": "false",
        "MAX_FILE_MB": "1",
    }
    # Sin mount_probe/container_probe: load_config usa os.path.ismount y la
    # detección de /.dockerenv o /run/.containerenv.
    cfg = load_config(env, lang_checker=lambda _langs: True)

    real_mounted = os.path.ismount(sources)
    real_container = os.path.exists("/.dockerenv") or os.path.exists(
        "/run/.containerenv"
    )
    assert cfg.sources_mounted is real_mounted
    assert cfg.in_container is real_container
    # Comprobación de sonda real adicional: la raíz siempre es un montaje.
    assert os.path.ismount("/") is True

    auto = dataclasses.replace(cfg, sources_mount_required="auto")
    result = discover(auto)

    if real_container and not real_mounted:
        assert result.state == STATE_NOT_MOUNTED
    else:
        assert result.state == STATE_EMPTY
    assert result.mounted is real_mounted
    assert result.in_container is real_container
