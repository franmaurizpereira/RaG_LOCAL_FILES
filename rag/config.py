"""Carga y validación centralizada de la configuración (RF-04, §7.1-§7.2).

`load_config` no realiza E/S de red, no invoca Tesseract y no importa
`pytesseract`: las sondas de montaje/contenedor y el comprobador de idiomas son
inyectables (C-16, C-17, C-24, C-27).
"""

from __future__ import annotations

import math
import os
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

__all__ = [
    "Config",
    "ConfigError",
    "DEFAULTS",
    "ENV_KEYS",
    "load_config",
    "main",
]

TIKTOKEN_CACHE_FILE = "9b5ad71b2ce5302211f9c61530b329a4922fc6a4"

DEFAULTS: dict[str, str] = {
    "OLLAMA_BASE_URL": "http://localhost:11434",
    "CHAT_MODEL": "llama3.1:8b",
    "EMBED_MODEL": "nomic-embed-text:v1.5",
    "LLM_TEMPERATURE": "0.0",
    "LLM_SEED": "42",
    "OLLAMA_CONNECT_TIMEOUT": "5",
    "TAGS_TIMEOUT": "5",
    "PULL_TIMEOUT": "3600",
    "RETRY_ATTEMPTS": "3",
    "RETRY_BACKOFF_BASE": "1.0",
    "RETRY_BACKOFF_MAX": "10.0",
    "OLLAMA_WAIT_TIMEOUT": "300",
    "SKIP_MODEL_BOOTSTRAP": "false",
    "SOURCES_DIR": "sources",
    "SUMMARIES_DIRNAME": ".summaries",
    "CHROMA_DIR": "data/chroma",
    "CHROMA_COLLECTION": "rag_documents",
    "TIKTOKEN_CACHE_DIR": "",
    "SOURCES_MOUNT_REQUIRED": "auto",
    "PDF_TEXT_THRESHOLD": "50",
    "OCR_LANG": "spa+eng",
    "OCR_DPI": "300",
    "OCR_MIN_CONFIDENCE": "60",
    "OCR_TIMEOUT": "120",
    "MAX_FILE_MB": "100",
    "MAX_PDF_PAGES": "500",
    "MAX_IMAGE_PIXELS": "40000000",
    "MAX_DOCX_UNCOMPRESSED_MB": "200",
    "SUMMARY_LANGUAGE": "es",
    "SUMMARY_MAX_INPUT_CHARS": "24000",
    "SUMMARY_RETRIES": "1",
    "SUMMARY_TIMEOUT": "180",
    "CHUNK_SIZE": "512",
    "CHUNK_OVERLAP": "64",
    "EMBED_BATCH_SIZE": "32",
    "EMBED_TIMEOUT": "60",
    "TOP_K": "5",
    "MIN_RELEVANCE": "0.20",
    "CHAT_TIMEOUT": "120",
    "QUERY_BUDGET_SECONDS": "180",
    "DOC_BUDGET_SECONDS": "300",
    "MAX_CONTEXT_CHARS": "12000",
    "MAX_QUESTION_CHARS": "2000",
    "MAX_HISTORY_MESSAGES": "20",
    "CONFIDENCE_ALT_MAX_SIMILARITY": "0.45",
    "OLLAMA_BIND": "127.0.0.1",
    "RAG_BIND": "127.0.0.1",
    "APP_UID": "1000",
    "APP_GID": "1000",
    "LOG_LEVEL": "INFO",
}

ENV_KEYS: tuple[str, ...] = tuple(DEFAULTS)

_TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*:[A-Za-z0-9][A-Za-z0-9._-]*$")
_COLLECTION_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{2,63}$")
_OCR_LANG_RE = re.compile(r"^[a-z]{3}(?:\+[a-z]{3})*$")
_HOST_RE = re.compile(r"^[A-Za-z0-9._:\[\]-]+$")
_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
_MOUNT_MODES = ("auto", "true", "false")


class ConfigError(Exception):
    """Errores de configuración agregados; cada mensaje nombra su variable."""

    def __init__(self, errors: Sequence[str] | str) -> None:
        if isinstance(errors, str):
            errors = [errors]
        self.errors: tuple[str, ...] = tuple(str(error) for error in errors)
        detail = "\n".join(f"- {error}" for error in self.errors)
        super().__init__(f"Configuración inválida:\n{detail}")


@dataclass(frozen=True)
class Config:
    """Configuración validada de la aplicación."""

    ollama_base_url: str
    chat_model: str
    embed_model: str
    llm_temperature: float
    llm_seed: int
    ollama_connect_timeout: float
    tags_timeout: float
    retry_attempts: int
    retry_backoff_base: float
    retry_backoff_max: float
    ollama_wait_timeout: float
    skip_model_bootstrap: bool
    sources_dir: Path
    summaries_dirname: str
    chroma_dir: Path
    chroma_collection: str
    tiktoken_cache_dir: Path | None
    sources_mount_required: str
    sources_mounted: bool
    in_container: bool
    pdf_text_threshold: int
    ocr_lang: str
    ocr_dpi: int
    ocr_min_confidence: float
    ocr_timeout: float
    max_file_mb: int
    max_pdf_pages: int
    max_image_pixels: int
    max_docx_uncompressed_mb: int
    summary_language: str
    summary_max_input_chars: int
    summary_retries: int
    summary_timeout: float
    chunk_size: int
    chunk_overlap: int
    embed_batch_size: int
    embed_timeout: float
    top_k: int
    min_relevance: float
    chat_timeout: float
    pull_timeout: float
    query_budget_seconds: float
    doc_budget_seconds: float
    max_context_chars: int
    max_question_chars: int
    max_history_messages: int
    confidence_alt_max_similarity: float
    ollama_bind: str
    rag_bind: str
    app_uid: int
    app_gid: int
    log_level: str

    @property
    def summaries_dir(self) -> Path:
        """Directorio de resúmenes dentro de `SOURCES_DIR`."""
        return self.sources_dir / self.summaries_dirname


class _Errors:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def add(self, message: str) -> None:
        self.messages.append(message)

    def __bool__(self) -> bool:
        return bool(self.messages)


def _raw(env: Mapping[str, str], name: str) -> str:
    value = env.get(name, DEFAULTS[name])
    return "" if value is None else str(value).strip()


def _parse_int(
    name: str,
    raw: str,
    errors: _Errors,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int | None:
    if not raw:
        errors.add(f"{name}: requiere un valor entero")
        return None
    try:
        value = int(raw)
    except ValueError:
        errors.add(f"{name}: '{raw}' no es un entero")
        return None
    if minimum is not None and value < minimum:
        errors.add(f"{name}: {value} debe ser >= {minimum}")
        return None
    if maximum is not None and value > maximum:
        errors.add(f"{name}: {value} debe ser <= {maximum}")
        return None
    return value


def _parse_float(
    name: str,
    raw: str,
    errors: _Errors,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float | None:
    if not raw:
        errors.add(f"{name}: requiere un valor numérico")
        return None
    try:
        value = float(raw)
    except ValueError:
        errors.add(f"{name}: '{raw}' no es un número")
        return None
    if not math.isfinite(value):
        errors.add(f"{name}: '{raw}' no es un número finito")
        return None
    if minimum is not None and value < minimum:
        errors.add(f"{name}: {value} debe ser >= {minimum}")
        return None
    if maximum is not None and value > maximum:
        errors.add(f"{name}: {value} debe ser <= {maximum}")
        return None
    return value


def _parse_bool(name: str, raw: str, errors: _Errors) -> bool | None:
    lowered = raw.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    errors.add(f"{name}: '{raw}' no es booleano (usa true/false)")
    return None


def _parse_enum(
    name: str, raw: str, allowed: Sequence[str], errors: _Errors, *, lower: bool = True
) -> str | None:
    value = raw.lower() if lower else raw
    if value not in allowed:
        errors.add(f"{name}: '{raw}' no está permitido ({', '.join(allowed)})")
        return None
    return value


def _parse_model(name: str, raw: str, errors: _Errors) -> str | None:
    if not raw:
        errors.add(f"{name}: requiere un tag explícito (nombre:tag)")
        return None
    if not _TAG_RE.match(raw):
        errors.add(f"{name}: '{raw}' no es un modelo con tag (se exige nombre:tag)")
        return None
    return raw


def _parse_url(name: str, raw: str, errors: _Errors) -> str | None:
    if not raw:
        errors.add(f"{name}: requiere una URL http(s)")
        return None
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        errors.add(f"{name}: '{raw}' no es una URL http(s) válida")
        return None
    if raw.endswith("/"):
        errors.add(f"{name}: la URL no debe terminar en '/'")
        return None
    if parsed.query or parsed.fragment:
        errors.add(f"{name}: la URL no debe incluir query ni fragmento")
        return None
    return raw


def _parse_bind(name: str, raw: str, errors: _Errors) -> str | None:
    if not raw:
        errors.add(f"{name}: requiere una IP o nombre de host")
        return None
    if not _HOST_RE.match(raw):
        errors.add(f"{name}: '{raw}' no es una IP o nombre de host válido")
        return None
    return raw


def _parse_dir(name: str, raw: str, errors: _Errors) -> Path | None:
    if not raw:
        errors.add(f"{name}: requiere una ruta de directorio")
        return None
    path = Path(raw).expanduser()
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        errors.add(f"{name}: no se puede crear {path}: {exc}")
        return None
    if not path.is_dir():
        errors.add(f"{name}: {path} no es un directorio")
        return None
    if not os.access(path, os.W_OK):
        errors.add(f"{name}: el directorio {path} no es escribible")
        return None
    return path


def _parse_tiktoken_cache(name: str, raw: str, errors: _Errors) -> Path | None:
    if not raw:
        return None
    path = Path(raw).expanduser()
    if not path.is_dir():
        errors.add(f"{name}: el directorio {path} no existe")
        return None
    if not (path / TIKTOKEN_CACHE_FILE).is_file():
        errors.add(
            f"{name}: {path} no contiene el encoding cl100k_base "
            f"({TIKTOKEN_CACHE_FILE})"
        )
        return None
    return path


def _default_lang_checker(langs: Sequence[str]) -> bool:
    """Fake por defecto: la sintaxis ya se validó; no consulta Tesseract."""
    del langs
    return True


def _default_mount_probe(path: Path) -> bool:
    return os.path.ismount(path)


def _default_container_probe() -> bool:
    return os.path.exists("/.dockerenv") or os.path.exists("/run/.containerenv")


def load_config(
    env: Mapping[str, str],
    *,
    lang_checker: Callable[[Sequence[str]], bool] | None = None,
    mount_probe: Callable[[Path], bool] | None = None,
    container_probe: Callable[[], bool] | None = None,
) -> Config:
    """Valida todas las variables de §7.1 y devuelve una `Config` inmutable.

    Los errores se agregan en un único `ConfigError`. No se toca el sistema de
    archivos si la validación escalar falla.
    """
    errors = _Errors()
    lang_checker = lang_checker or _default_lang_checker
    mount_probe = mount_probe or _default_mount_probe
    container_probe = container_probe or _default_container_probe

    ollama_base_url = _parse_url("OLLAMA_BASE_URL", _raw(env, "OLLAMA_BASE_URL"), errors)
    chat_model = _parse_model("CHAT_MODEL", _raw(env, "CHAT_MODEL"), errors)
    embed_model = _parse_model("EMBED_MODEL", _raw(env, "EMBED_MODEL"), errors)
    llm_temperature = _parse_float(
        "LLM_TEMPERATURE",
        _raw(env, "LLM_TEMPERATURE"),
        errors,
        minimum=0.0,
        maximum=0.2,
    )
    llm_seed = _parse_int(
        "LLM_SEED", _raw(env, "LLM_SEED"), errors, minimum=0, maximum=2_147_483_647
    )
    ollama_connect_timeout = _parse_float(
        "OLLAMA_CONNECT_TIMEOUT",
        _raw(env, "OLLAMA_CONNECT_TIMEOUT"),
        errors,
        minimum=0.0,
    )
    if ollama_connect_timeout == 0.0:
        errors.add("OLLAMA_CONNECT_TIMEOUT: debe ser > 0")
        ollama_connect_timeout = None
    tags_timeout = _parse_float(
        "TAGS_TIMEOUT", _raw(env, "TAGS_TIMEOUT"), errors, minimum=0.0
    )
    if tags_timeout == 0.0:
        errors.add("TAGS_TIMEOUT: debe ser > 0")
        tags_timeout = None
    retry_attempts = _parse_int(
        "RETRY_ATTEMPTS", _raw(env, "RETRY_ATTEMPTS"), errors, minimum=1, maximum=5
    )
    retry_backoff_base = _parse_float(
        "RETRY_BACKOFF_BASE",
        _raw(env, "RETRY_BACKOFF_BASE"),
        errors,
        minimum=0.0,
    )
    if retry_backoff_base == 0.0:
        errors.add("RETRY_BACKOFF_BASE: debe ser > 0")
        retry_backoff_base = None
    retry_backoff_max = _parse_float(
        "RETRY_BACKOFF_MAX", _raw(env, "RETRY_BACKOFF_MAX"), errors, minimum=0.0
    )
    if (
        retry_backoff_base is not None
        and retry_backoff_max is not None
        and retry_backoff_max < retry_backoff_base
    ):
        errors.add(
            "RETRY_BACKOFF_MAX: debe ser >= RETRY_BACKOFF_BASE "
            f"({retry_backoff_base})"
        )
        retry_backoff_max = None
    ollama_wait_timeout = _parse_float(
        "OLLAMA_WAIT_TIMEOUT",
        _raw(env, "OLLAMA_WAIT_TIMEOUT"),
        errors,
        minimum=0.0,
    )
    if ollama_wait_timeout == 0.0:
        errors.add("OLLAMA_WAIT_TIMEOUT: debe ser > 0")
        ollama_wait_timeout = None
    skip_model_bootstrap = _parse_bool(
        "SKIP_MODEL_BOOTSTRAP", _raw(env, "SKIP_MODEL_BOOTSTRAP"), errors
    )

    summaries_dirname = _raw(env, "SUMMARIES_DIRNAME")
    if (
        not summaries_dirname
        or summaries_dirname in {".", ".."}
        or "/" in summaries_dirname
        or "\\" in summaries_dirname
        or ".." in summaries_dirname
    ):
        errors.add(
            "SUMMARIES_DIRNAME: debe ser un nombre simple sin '/' ni '..'"
        )
        summaries_dirname = None

    chroma_collection = _raw(env, "CHROMA_COLLECTION")
    if not _COLLECTION_RE.match(chroma_collection):
        errors.add(
            "CHROMA_COLLECTION: debe cumplir ^[a-zA-Z0-9][a-zA-Z0-9_-]{2,63}$"
        )
        chroma_collection = None

    mount_mode = _parse_enum(
        "SOURCES_MOUNT_REQUIRED",
        _raw(env, "SOURCES_MOUNT_REQUIRED"),
        _MOUNT_MODES,
        errors,
    )

    pdf_text_threshold = _parse_int(
        "PDF_TEXT_THRESHOLD",
        _raw(env, "PDF_TEXT_THRESHOLD"),
        errors,
        minimum=0,
        maximum=1000,
    )
    ocr_lang = _raw(env, "OCR_LANG")
    if not _OCR_LANG_RE.match(ocr_lang):
        errors.add("OCR_LANG: sintaxis inválida (ejemplo: spa+eng)")
        ocr_lang = None
    else:
        try:
            available = bool(lang_checker(ocr_lang.split("+")))
        except Exception as exc:  # pragma: no cover - la sonda no debe lanzar
            errors.add(f"OCR_LANG: no se pudo comprobar '{ocr_lang}': {exc}")
            ocr_lang = None
        else:
            if not available:
                errors.add(
                    f"OCR_LANG: idioma no disponible: {ocr_lang} "
                    "(instala el paquete de Tesseract correspondiente)"
                )
                ocr_lang = None
    ocr_dpi = _parse_int(
        "OCR_DPI", _raw(env, "OCR_DPI"), errors, minimum=150, maximum=600
    )
    ocr_min_confidence = _parse_float(
        "OCR_MIN_CONFIDENCE",
        _raw(env, "OCR_MIN_CONFIDENCE"),
        errors,
        minimum=0.0,
        maximum=100.0,
    )
    ocr_timeout = _parse_float(
        "OCR_TIMEOUT", _raw(env, "OCR_TIMEOUT"), errors, minimum=0.0
    )
    if ocr_timeout == 0.0:
        errors.add("OCR_TIMEOUT: debe ser > 0")
        ocr_timeout = None
    max_file_mb = _parse_int(
        "MAX_FILE_MB", _raw(env, "MAX_FILE_MB"), errors, minimum=1, maximum=1024
    )
    max_pdf_pages = _parse_int(
        "MAX_PDF_PAGES", _raw(env, "MAX_PDF_PAGES"), errors, minimum=1, maximum=10_000
    )
    max_image_pixels = _parse_int(
        "MAX_IMAGE_PIXELS",
        _raw(env, "MAX_IMAGE_PIXELS"),
        errors,
        minimum=1_000_000,
    )
    max_docx_uncompressed_mb = _parse_int(
        "MAX_DOCX_UNCOMPRESSED_MB",
        _raw(env, "MAX_DOCX_UNCOMPRESSED_MB"),
        errors,
        minimum=1,
        maximum=2048,
    )

    summary_language = _parse_enum(
        "SUMMARY_LANGUAGE",
        _raw(env, "SUMMARY_LANGUAGE"),
        ("es", "en"),
        errors,
    )
    summary_max_input_chars = _parse_int(
        "SUMMARY_MAX_INPUT_CHARS",
        _raw(env, "SUMMARY_MAX_INPUT_CHARS"),
        errors,
        minimum=1000,
    )
    summary_retries = _parse_int(
        "SUMMARY_RETRIES", _raw(env, "SUMMARY_RETRIES"), errors, minimum=0, maximum=3
    )
    summary_timeout = _parse_float(
        "SUMMARY_TIMEOUT", _raw(env, "SUMMARY_TIMEOUT"), errors, minimum=0.0
    )
    if summary_timeout == 0.0:
        errors.add("SUMMARY_TIMEOUT: debe ser > 0")
        summary_timeout = None

    chunk_size = _parse_int(
        "CHUNK_SIZE", _raw(env, "CHUNK_SIZE"), errors, minimum=128, maximum=2048
    )
    chunk_overlap = _parse_int(
        "CHUNK_OVERLAP", _raw(env, "CHUNK_OVERLAP"), errors, minimum=0, maximum=4096
    )
    if (
        chunk_size is not None
        and chunk_overlap is not None
        and chunk_overlap > chunk_size / 2
    ):
        errors.add(
            "CHUNK_OVERLAP: debe ser <= CHUNK_SIZE/2 "
            f"({chunk_size / 2:g})"
        )
        chunk_overlap = None
    embed_batch_size = _parse_int(
        "EMBED_BATCH_SIZE",
        _raw(env, "EMBED_BATCH_SIZE"),
        errors,
        minimum=1,
        maximum=256,
    )
    embed_timeout = _parse_float(
        "EMBED_TIMEOUT", _raw(env, "EMBED_TIMEOUT"), errors, minimum=0.0
    )
    if embed_timeout == 0.0:
        errors.add("EMBED_TIMEOUT: debe ser > 0")
        embed_timeout = None
    top_k = _parse_int("TOP_K", _raw(env, "TOP_K"), errors, minimum=1, maximum=20)
    min_relevance = _parse_float(
        "MIN_RELEVANCE",
        _raw(env, "MIN_RELEVANCE"),
        errors,
        minimum=0.0,
        maximum=1.0,
    )

    chat_timeout = _parse_float(
        "CHAT_TIMEOUT", _raw(env, "CHAT_TIMEOUT"), errors, minimum=0.0
    )
    if chat_timeout == 0.0:
        errors.add("CHAT_TIMEOUT: debe ser > 0")
        chat_timeout = None
    pull_timeout = _parse_float(
        "PULL_TIMEOUT", _raw(env, "PULL_TIMEOUT"), errors, minimum=0.0
    )
    if pull_timeout == 0.0:
        errors.add("PULL_TIMEOUT: debe ser > 0")
        pull_timeout = None
    query_budget_seconds = _parse_float(
        "QUERY_BUDGET_SECONDS",
        _raw(env, "QUERY_BUDGET_SECONDS"),
        errors,
        minimum=0.0,
    )
    if query_budget_seconds == 0.0:
        errors.add("QUERY_BUDGET_SECONDS: debe ser > 0")
        query_budget_seconds = None
    doc_budget_seconds = _parse_float(
        "DOC_BUDGET_SECONDS", _raw(env, "DOC_BUDGET_SECONDS"), errors, minimum=0.0
    )
    if doc_budget_seconds == 0.0:
        errors.add("DOC_BUDGET_SECONDS: debe ser > 0")
        doc_budget_seconds = None
    max_context_chars = _parse_int(
        "MAX_CONTEXT_CHARS",
        _raw(env, "MAX_CONTEXT_CHARS"),
        errors,
        minimum=1000,
    )
    max_question_chars = _parse_int(
        "MAX_QUESTION_CHARS",
        _raw(env, "MAX_QUESTION_CHARS"),
        errors,
        minimum=1,
        maximum=10_000,
    )
    max_history_messages = _parse_int(
        "MAX_HISTORY_MESSAGES",
        _raw(env, "MAX_HISTORY_MESSAGES"),
        errors,
        minimum=2,
        maximum=100,
    )
    confidence_alt_max_similarity = _parse_float(
        "CONFIDENCE_ALT_MAX_SIMILARITY",
        _raw(env, "CONFIDENCE_ALT_MAX_SIMILARITY"),
        errors,
        minimum=0.0,
        maximum=1.0,
    )

    ollama_bind = _parse_bind("OLLAMA_BIND", _raw(env, "OLLAMA_BIND"), errors)
    rag_bind = _parse_bind("RAG_BIND", _raw(env, "RAG_BIND"), errors)
    app_uid = _parse_int(
        "APP_UID", _raw(env, "APP_UID"), errors, minimum=1000
    )
    app_gid = _parse_int(
        "APP_GID", _raw(env, "APP_GID"), errors, minimum=1000
    )
    log_level = _parse_enum(
        "LOG_LEVEL", _raw(env, "LOG_LEVEL"), _LOG_LEVELS, errors, lower=False
    )

    if errors:
        raise ConfigError(errors.messages)

    sources_dir = _parse_dir("SOURCES_DIR", _raw(env, "SOURCES_DIR"), errors)
    chroma_dir = _parse_dir("CHROMA_DIR", _raw(env, "CHROMA_DIR"), errors)
    tiktoken_cache_dir = _parse_tiktoken_cache(
        "TIKTOKEN_CACHE_DIR", _raw(env, "TIKTOKEN_CACHE_DIR"), errors
    )

    in_container = False
    try:
        in_container = bool(container_probe())
    except Exception as exc:  # pragma: no cover - sonda inválida
        errors.add(f"SOURCES_MOUNT_REQUIRED: no se pudo detectar contenedor: {exc}")

    sources_mounted = False
    if sources_dir is not None:
        try:
            sources_mounted = bool(mount_probe(sources_dir))
        except Exception as exc:  # pragma: no cover - sonda inválida
            errors.add(f"SOURCES_MOUNT_REQUIRED: no se pudo comprobar el montaje: {exc}")

    required = mount_mode == "true" or (mount_mode == "auto" and in_container)
    if required and sources_dir is not None and not sources_mounted:
        errors.add(
            "SOURCES_MOUNT_REQUIRED: sources no está montado en "
            f"{sources_dir}; monta el directorio o usa "
            "SOURCES_MOUNT_REQUIRED=false en desarrollo local"
        )

    if errors:
        raise ConfigError(errors.messages)

    return Config(
        ollama_base_url=ollama_base_url,  # type: ignore[arg-type]
        chat_model=chat_model,  # type: ignore[arg-type]
        embed_model=embed_model,  # type: ignore[arg-type]
        llm_temperature=llm_temperature,  # type: ignore[arg-type]
        llm_seed=llm_seed,  # type: ignore[arg-type]
        ollama_connect_timeout=ollama_connect_timeout,  # type: ignore[arg-type]
        tags_timeout=tags_timeout,  # type: ignore[arg-type]
        retry_attempts=retry_attempts,  # type: ignore[arg-type]
        retry_backoff_base=retry_backoff_base,  # type: ignore[arg-type]
        retry_backoff_max=retry_backoff_max,  # type: ignore[arg-type]
        ollama_wait_timeout=ollama_wait_timeout,  # type: ignore[arg-type]
        skip_model_bootstrap=skip_model_bootstrap,  # type: ignore[arg-type]
        sources_dir=sources_dir,  # type: ignore[arg-type]
        summaries_dirname=summaries_dirname,  # type: ignore[arg-type]
        chroma_dir=chroma_dir,  # type: ignore[arg-type]
        chroma_collection=chroma_collection,  # type: ignore[arg-type]
        tiktoken_cache_dir=tiktoken_cache_dir,
        sources_mount_required=mount_mode,  # type: ignore[arg-type]
        sources_mounted=sources_mounted,
        in_container=in_container,
        pdf_text_threshold=pdf_text_threshold,  # type: ignore[arg-type]
        ocr_lang=ocr_lang,  # type: ignore[arg-type]
        ocr_dpi=ocr_dpi,  # type: ignore[arg-type]
        ocr_min_confidence=ocr_min_confidence,  # type: ignore[arg-type]
        ocr_timeout=ocr_timeout,  # type: ignore[arg-type]
        max_file_mb=max_file_mb,  # type: ignore[arg-type]
        max_pdf_pages=max_pdf_pages,  # type: ignore[arg-type]
        max_image_pixels=max_image_pixels,  # type: ignore[arg-type]
        max_docx_uncompressed_mb=max_docx_uncompressed_mb,  # type: ignore[arg-type]
        summary_language=summary_language,  # type: ignore[arg-type]
        summary_max_input_chars=summary_max_input_chars,  # type: ignore[arg-type]
        summary_retries=summary_retries,  # type: ignore[arg-type]
        summary_timeout=summary_timeout,  # type: ignore[arg-type]
        chunk_size=chunk_size,  # type: ignore[arg-type]
        chunk_overlap=chunk_overlap,  # type: ignore[arg-type]
        embed_batch_size=embed_batch_size,  # type: ignore[arg-type]
        embed_timeout=embed_timeout,  # type: ignore[arg-type]
        top_k=top_k,  # type: ignore[arg-type]
        min_relevance=min_relevance,  # type: ignore[arg-type]
        chat_timeout=chat_timeout,  # type: ignore[arg-type]
        pull_timeout=pull_timeout,  # type: ignore[arg-type]
        query_budget_seconds=query_budget_seconds,  # type: ignore[arg-type]
        doc_budget_seconds=doc_budget_seconds,  # type: ignore[arg-type]
        max_context_chars=max_context_chars,  # type: ignore[arg-type]
        max_question_chars=max_question_chars,  # type: ignore[arg-type]
        max_history_messages=max_history_messages,  # type: ignore[arg-type]
        confidence_alt_max_similarity=confidence_alt_max_similarity,  # type: ignore[arg-type]
        ollama_bind=ollama_bind,  # type: ignore[arg-type]
        rag_bind=rag_bind,  # type: ignore[arg-type]
        app_uid=app_uid,  # type: ignore[arg-type]
        app_gid=app_gid,  # type: ignore[arg-type]
        log_level=log_level,  # type: ignore[arg-type]
    )


def main(argv: Sequence[str] | None = None) -> int:
    """CLI `python -m rag.config`: 0 si la configuración es válida, 2 si no."""
    del argv
    try:
        cfg = load_config(os.environ)
    except ConfigError as exc:
        for error in exc.errors:
            print(error, file=sys.stderr)
        print(
            "Configuración inválida: corrige las variables anteriores.",
            file=sys.stderr,
        )
        return 2
    print(
        f"Configuración válida: {len(ENV_KEYS)} variables; "
        f"sources={cfg.sources_dir}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
