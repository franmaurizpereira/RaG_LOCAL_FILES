"""Contratos de `README.md` y `THIRD_PARTY_NOTICES` (T-44; RF-06, RNF-07, RNF-11).

Tests textuales que inspeccionan los dos artefactos de documentación. Son
`host` porque leen artefactos del repo (README, notices y requirements) que solo
tienen sentido en el contexto del proyecto desplegado; no requieren `podman`.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.host

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
NOTICES = ROOT / "THIRD_PARTY_NOTICES"
REQUIREMENTS = ROOT / "requirements.txt"

# Digests y valores registrados (resueltos en T-36/T-37 y leídos de la imagen).
BASE_DIGEST = "935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df"
OLLAMA_DIGEST = "1cabd20e1762a7a8444bf4a7110b346d923cd77ab6c97c984434140638c913ec"
TIKTOKEN_SHA256 = "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"
TESSERACT_VERSION = "5.3.0-2"


def _readme() -> str:
    assert README.is_file(), "falta README.md"
    return README.read_text(encoding="utf-8")


def _notices() -> str:
    assert NOTICES.is_file(), "falta THIRD_PARTY_NOTICES"
    return NOTICES.read_text(encoding="utf-8")


def _runtime_deps() -> list[str]:
    """Nombres (minúsculas) de las dependencias directas de `requirements.txt`."""
    names: list[str] = []
    for raw in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        names.append(line.split("==", 1)[0].lower())
    return names


def test_readme_sections() -> None:
    """RF-06: README documenta todos los apartados exigidos (despliegue,
    providers, SELinux, permisos, variables, ingesta, diagnósticos, comandos,
    reproducibilidad, matriz y limitaciones)."""
    text = _readme()

    for section in (
        "Requisitos",
        "pipx",
        "quickstart",
        "SELinux",
        "rootless",
        "rootful",
        "gosu",
        "Variables de entorno",
        "Ingesta",
        "Diagnóstico",
        "Desarrollo local",
        "Comandos de test",
        "Reproducibilidad",
        "Matriz de distribuciones",
        "Limitaciones",
        "down -v",
    ):
        assert section in text, f"README.md debe documentar: {section!r}"

    # Despliegue: proveedores y quickstart con los comandos de build/up.
    assert ":Z" in text, "README.md debe documentar el sufijo SELinux :Z"
    assert "podman-compose build" in text
    assert "podman-compose up -d" in text

    # Reproducibilidad: digest de base, digest de ollama, sha256 del caché y
    # versión de Tesseract registrada con dpkg-query.
    assert BASE_DIGEST in text, "README.md debe registrar el digest de la imagen base"
    assert OLLAMA_DIGEST in text, "README.md debe registrar el digest de ollama"
    assert TIKTOKEN_SHA256 in text, "README.md debe registrar el sha256 del caché tiktoken"
    assert TESSERACT_VERSION in text, "README.md debe registrar la versión de Tesseract"
    assert "dpkg-query" in text, "README.md debe registrar el comando dpkg-query"

    # Matriz de distros: soportadas vs validadas.
    for distro in ("Fedora", "Debian", "Ubuntu", "Arch"):
        assert distro in text, f"README.md debe mencionar la distro {distro}"
    assert "soportada" in text.lower()
    assert "validada" in text.lower()


def test_notices_cover_deps() -> None:
    """RF-06: `THIRD_PARTY_NOTICES` cubre todas las dependencias runtime y lista
    las licencias obligatorias (AGPL de PyMuPDF, Apache/MIT, `gosu`, Tesseract,
    imagen base y los modelos)."""
    text = _notices()
    lowered = text.lower()

    for dep in _runtime_deps():
        assert dep in lowered, f"THIRD_PARTY_NOTICES debe mencionar la dependencia {dep}"

    for required in (
        "agpl-3.0",
        "apache-2.0",
        "mit",
        "bsd-3-clause",
        "gosu",
        "tesseract",
        "python:3.12-slim-bookworm",
        "llama3.1",
        "meta llama 3.1 community license",
        "nomic-embed-text",
    ):
        assert required in lowered, f"THIRD_PARTY_NOTICES debe contener {required!r}"

    # Nota de redistribución de PyMuPDF (obligación AGPL, D-05).
    assert "redistribu" in lowered, (
        "THIRD_PARTY_NOTICES debe incluir la nota de redistribución de PyMuPDF"
    )
    assert "pymupdf" in lowered


def test_commands() -> None:
    """RF-06: README documenta la instalación de `podman-compose==1.6.0` vía
    `pipx` y las tres variantes de Compose."""
    text = _readme()
    assert "pipx install podman-compose==1.6.0" in text
    # Las tres variantes (con espacio, no solo el guion de podman-compose).
    assert "podman-compose" in text
    assert "podman compose" in text
    assert "docker compose" in text


def test_test_commands() -> None:
    """RF-06: README documenta los comandos del stage `test` y los comandos
    `host`, además del comando de generación del lockfile (T-46)."""
    text = _readme()
    assert "rag-app:test" in text, "README debe nombrar la imagen del stage test"
    assert "SOURCES_MOUNT_REQUIRED=false" in text
    assert "pytest" in text
    # Comando host (perfil separado del stage).
    assert "-m host" in text or '"-m host' in text or "'-m host" in text
    # Lockfile (T-46).
    assert "requirements.lock.txt" in text


def test_local_dev() -> None:
    """RF-06: README documenta los prerrequisitos de desarrollo local (Python 3.12,
    Tesseract `spa`/`eng`, Ollama) y los overrides `SOURCES_DIR`/`CHROMA_DIR`/
    `TIKTOKEN_CACHE_DIR`."""
    text = _readme()
    assert "Python 3.12" in text
    assert "Tesseract" in text
    assert "spa" in text and "eng" in text
    assert "Ollama" in text
    assert "SOURCES_DIR" in text
    assert "CHROMA_DIR" in text
    assert "TIKTOKEN_CACHE_DIR" in text
    assert "./.tiktoken" in text
    assert "pip install -r requirements.txt" in text


def test_zoom_deviation() -> None:
    """RF-07/RNF-06: README declara la desviación temporal de WCAG 2.1 AA 1.4.4
    (zoom 200 % diferido a fase 2)."""
    text = _readme().lower()
    for token in ("zoom", "200", "wcag", "1.4.4", "fase 2"):
        assert token in text, f"README.md debe declarar la deuda de zoom 200 % ({token!r})"


def test_language() -> None:
    """RNF-11: README en español (encabezados y cuerpo), sin boilerplate en inglés."""
    text = _readme()
    for spanish in ("Requisitos", "Despliegue", "Diagnóstico", "Desarrollo local", "Limitaciones"):
        assert spanish in text, f"README.md debe usar el encabezado en español {spanish!r}"
    for english in ("Getting Started", "Quick Start", "Prerequisites", "Troubleshooting"):
        assert english not in text, f"README.md no debe usar el encabezado en inglés {english!r}"
