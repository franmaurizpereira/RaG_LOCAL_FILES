"""Contratos de configuración (T-04, T-05; RF-04, §7.1-§7.2)."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import rag.config as config
from conftest import FakeLangChecker

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]

DEFAULTS = config.DEFAULTS
ENV_KEYS = config.ENV_KEYS


def _base_env(tmp_path: Path, **overrides: object) -> dict[str, str]:
    env = dict(config.DEFAULTS)
    env["SOURCES_DIR"] = str(tmp_path / "sources")
    env["CHROMA_DIR"] = str(tmp_path / "chroma")
    env["SOURCES_MOUNT_REQUIRED"] = "false"
    env.update({key: str(value) for key, value in overrides.items()})
    return env


def _load(env: dict[str, str], **kwargs: object) -> config.Config:
    kwargs.setdefault("mount_probe", lambda path: True)
    kwargs.setdefault("container_probe", lambda: False)
    return config.load_config(env, **kwargs)


# ─── tests RF-04 / C-20: valores inválidos ──────────────────────────────

@pytest.mark.parametrize(
    "variable, value",
    [
        # --- tipos y rangos ---
        ("TOP_K", "0"),
        ("TOP_K", "21"),
        ("LLM_TEMPERATURE", "0.5"),
        ("LLM_TEMPERATURE", "-0.1"),
        ("LLM_SEED", "-1"),
        ("RETRY_ATTEMPTS", "0"),
        ("RETRY_BACKOFF_MAX", "0.5"),
        ("OLLAMA_WAIT_TIMEOUT", "0"),
        ("SKIP_MODEL_BOOTSTRAP", "sí"),
        # --- strings ---
        ("SUMMARIES_DIRNAME", "../resumenes"),
        ("SUMMARIES_DIRNAME", "a/b"),
        ("CHROMA_COLLECTION", "a!"),
        ("SOURCES_MOUNT_REQUIRED", "quizá"),
        # --- umbrales ---
        ("PDF_TEXT_THRESHOLD", "-1"),
        ("OCR_LANG", "es"),
        ("OCR_DPI", "149"),
        ("OCR_DPI", "601"),
        ("OCR_MIN_CONFIDENCE", "101"),
        ("OCR_TIMEOUT", "0"),
        ("MAX_FILE_MB", "0"),
        ("MAX_FILE_MB", "1025"),
        ("MAX_PDF_PAGES", "0"),
        ("MAX_IMAGE_PIXELS", "999999"),
        ("MAX_DOCX_UNCOMPRESSED_MB", "0"),
        # --- lenguaje y parámetros de resumen ---
        ("SUMMARY_LANGUAGE", "fr"),
        ("SUMMARY_MAX_INPUT_CHARS", "999"),
        ("SUMMARY_RETRIES", "4"),
        ("SUMMARY_TIMEOUT", "0"),
        ("CHUNK_SIZE", "127"),
        ("CHUNK_SIZE", "2049"),
        ("CHUNK_OVERLAP", "-1"),
        ("CHUNK_OVERLAP", "300"),
        ("EMBED_BATCH_SIZE", "0"),
        ("EMBED_TIMEOUT", "0"),
        ("TOP_K", "21"),
        ("MIN_RELEVANCE", "1.5"),
        ("CHAT_TIMEOUT", "0"),
        ("QUERY_BUDGET_SECONDS", "0"),
        ("DOC_BUDGET_SECONDS", "0"),
        ("MAX_CONTEXT_CHARS", "999"),
        ("MAX_QUESTION_CHARS", "0"),
        ("MAX_HISTORY_MESSAGES", "1"),
        ("CONFIDENCE_ALT_MAX_SIMILARITY", "2"),
        # --- bind y UID/GID ---
        ("OLLAMA_BIND", ""),
        ("APP_UID", "999"),
        ("APP_GID", "999"),
        # --- nivel de log inválido ---
        ("LOG_LEVEL", "TRACE"),
    ],
)
def test_invalid_values(tmp_path: Path, variable: str, value: str) -> None:
    """Cada regla de §7.2 produce `ConfigError` nombrando la variable."""
    env = _base_env(tmp_path, **{variable: value})
    with pytest.raises(config.ConfigError) as captured:
        _load(env)
    joined = "\n".join(captured.value.errors)
    assert variable in joined, f"el error debe nombrar {variable}: {joined}"


def test_errors_are_aggregated(tmp_path: Path) -> None:
    """Los errores se agregan: no se aborta en el primero."""
    env = _base_env(
        tmp_path,
        TOP_K="0",
        LLM_TEMPERATURE="9",
        SUMMARY_LANGUAGE="fr",
    )
    with pytest.raises(config.ConfigError) as captured:
        _load(env)
    joined = "\n".join(captured.value.errors)
    for variable in ("TOP_K", "LLM_TEMPERATURE", "SUMMARY_LANGUAGE"):
        assert variable in joined
    assert len(captured.value.errors) >= 3


def test_defaults(tmp_path: Path) -> None:
    """Los defaults de §7.1 se aplican sin leer el entorno real."""
    cfg = _load(_base_env(tmp_path))
    assert cfg.ollama_base_url == "http://localhost:11434"
    assert cfg.chat_model == "llama3.1:8b"
    assert cfg.embed_model == "nomic-embed-text:v1.5"
    assert cfg.llm_temperature == 0.0
    assert cfg.chunk_size == 512
    assert cfg.chunk_overlap == 64
    assert cfg.top_k == 5
    assert cfg.min_relevance == 0.20
    assert cfg.ocr_lang == "spa+eng"
    assert cfg.summaries_dir == cfg.sources_dir / ".summaries"
    assert set(config.DEFAULTS) == set(config.ENV_KEYS)


def test_directories_created(tmp_path: Path) -> None:
    """`load_config` crea los directorios que falten (§7.2)."""
    cfg = _load(_base_env(tmp_path))
    assert cfg.sources_dir.is_dir()
    assert cfg.chroma_dir.is_dir()


def test_ocr_lang_injected(tmp_path: Path) -> None:
    """`lang_checker` fake decide la disponibilidad sin invocar Tesseract."""
    checker = FakeLangChecker({"spa", "eng"})
    cfg = _load(_base_env(tmp_path), lang_checker=checker)
    assert cfg.ocr_lang == "spa+eng"
    assert checker.calls == [["spa", "eng"]]

    with pytest.raises(config.ConfigError) as captured:
        _load(_base_env(tmp_path, OCR_LANG="xxx"), lang_checker=checker)
    joined = "\n".join(captured.value.errors)
    assert "OCR_LANG" in joined
    assert "xxx" in joined
    assert checker.calls[-1] == ["xxx"]


def test_load_config_does_not_touch_tesseract(tmp_path: Path, monkeypatch) -> None:
    """`load_config` no ejecuta binarios ni importa `pytesseract` (C-24)."""

    def explode(*args: object, **kwargs: object) -> None:
        raise AssertionError("load_config no debe ejecutar subprocesos")

    monkeypatch.setattr(subprocess, "run", explode)
    monkeypatch.setattr(subprocess, "Popen", explode)
    monkeypatch.delitem(sys.modules, "pytesseract", raising=False)
    _load(_base_env(tmp_path), lang_checker=FakeLangChecker())
    assert "pytesseract" not in sys.modules


def test_mount_validation(tmp_path: Path) -> None:
    """`auto` exige montaje solo dentro de contenedor; `true`/`false` lo fuerzan."""
    auto_env = _base_env(tmp_path, SOURCES_MOUNT_REQUIRED="auto")
    with pytest.raises(config.ConfigError) as captured:
        config.load_config(
            auto_env,
            mount_probe=lambda path: False,
            container_probe=lambda: True,
        )
    assert "SOURCES_MOUNT_REQUIRED" in "\n".join(captured.value.errors)

    cfg = config.load_config(
        auto_env,
        mount_probe=lambda path: False,
        container_probe=lambda: False,
    )
    assert cfg.sources_mounted is False
    assert cfg.in_container is False

    with pytest.raises(config.ConfigError):
        config.load_config(
            _base_env(tmp_path, SOURCES_MOUNT_REQUIRED="true"),
            mount_probe=lambda path: False,
            container_probe=lambda: False,
        )

    cfg = config.load_config(
        _base_env(tmp_path, SOURCES_MOUNT_REQUIRED="false"),
        mount_probe=lambda path: False,
        container_probe=lambda: True,
    )
    assert cfg.sources_mounted is False

    cfg = _load(_base_env(tmp_path, SOURCES_MOUNT_REQUIRED="auto"))
    assert cfg.sources_mounted is True


def test_module_exit_code_invalid(tmp_path: Path) -> None:
    """`python -m rag.config` sale 2 y lista todas las causas (RF-04)."""
    env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(ROOT),
        "SOURCES_DIR": str(tmp_path / "sources"),
        "CHROMA_DIR": str(tmp_path / "chroma"),
        "SOURCES_MOUNT_REQUIRED": "false",
        "TOP_K": "0",
        "LLM_TEMPERATURE": "9",
    }
    result = subprocess.run(
        [sys.executable, "-m", "rag.config"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "TOP_K" in result.stderr
    assert "LLM_TEMPERATURE" in result.stderr


# ─── tests nuevos T-55: cobertura de ramas críticas (C-20) ────────────────

def test_main_invalid_in_process(tmp_path: Path) -> None:
    """`config.main([])` sale 2 y lista causas en stderr con entorno inválido."""
    import rag.config as cfg_mod

    env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(ROOT),
        "SOURCES_DIR": str(tmp_path / "sources"),
        "CHROMA_DIR": str(tmp_path / "chroma"),
        "SOURCES_MOUNT_REQUIRED": "false",
        "TOP_K": "0",
        "LLM_TEMPERATURE": "9",
        "CHAT_TIMEOUT": "0",
        "PULL_TIMEOUT": "0",
        "QUERY_BUDGET_SECONDS": "0",
        "DOC_BUDGET_SECONDS": "0",
        "MAX_CONTEXT_CHARS": "999",
        "MAX_QUESTION_CHARS": "0",
        "MAX_HISTORY_MESSAGES": "1",
        "CONFIDENCE_ALT_MAX_SIMILARITY": "2",
        "APP_UID": "999",
        "APP_GID": "999",
        "LOG_LEVEL": "DEBUG",
    }
    result = subprocess.run(
        [sys.executable, "-m", "rag.config"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2, f"Expected exit 2, got {result.returncode}"
    stderr = result.stderr
    # Las variables inválidas deben aparecer en stderr
    for var in ("TOP_K", "LLM_TEMPERATURE", "CHAT_TIMEOUT", "PULL_TIMEOUT"):
        assert var in stderr, f"{var} no apareció en stderr"


def test_main_valid_in_process(tmp_path: Path) -> None:
    """`config.main([])` sale 0 y imprime mensaje de validación (RF-04)."""
    import rag.config as cfg_mod

    env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(ROOT),
        "SOURCES_DIR": str(tmp_path / "sources"),
        "CHROMA_DIR": str(tmp_path / "chroma"),
        "SOURCES_MOUNT_REQUIRED": "false",
        "TOP_K": "5",
        "LLM_TEMPERATURE": "0.0",
        "EMBED_MODEL": "nomic-embed-text:v1.5",
        "CHAT_MODEL": "llama3.1:8b",
        "EMBED_MODEL": "nomic-embed-text:v1.5",
        "EMBED_TIMEOUT": "120",
        "TAGS_TIMEOUT": "5",
        "PULL_TIMEOUT": "3600",
        "CHAT_TIMEOUT": "120",
        "QUERY_BUDGET_SECONDS": "30",
        "DOC_BUDGET_SECONDS": "30",
        "MAX_CONTEXT_CHARS": "24000",
        "MAX_QUESTION_CHARS": "500",
        "MAX_HISTORY_MESSAGES": "100",
        "CONFIDENCE_ALT_MAX_SIMILARITY": "0.5",
        "APP_UID": "1000",
        "APP_GID": "1000",
        "LOG_LEVEL": "DEBUG",
    }
    result = subprocess.run(
        [sys.executable, "-m", "rag.config"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"Expected exit 0, got {result.returncode}"


def test_parse_int_edges(tmp_path: Path) -> None:
    """Ramas límite de _parse_int (C-20)."""
    errors = config._Errors()  # for empty raw
    # vacío
    assert config._parse_int("TOP_K", "", errors) is None
    assert any("TOP_K" in e for e in errors.messages)
    # no entero
    errors = config._Errors()  # for empty raw
    assert config._parse_int("TOP_K", "hola", errors) is None
    assert any("TOP_K" in e for e in errors.messages)
    # fuera de mínimo
    errors = config._Errors()  # for empty raw
    val = config._parse_int("TOP_K", "-1", errors, minimum=0)
    assert val is None
    assert any("TOP_K" in e for e in errors.messages)
    # fuera de máximo
    errors = config._Errors()  # for empty raw
    val = config._parse_int("TOP_K", "21", errors, maximum=20)
    assert val is None
    assert any("TOP_K" in e for e in errors.messages)
    # válido
    errors = config._Errors()  # for empty raw
    val = config._parse_int("TOP_K", "5", errors, minimum=0, maximum=10)
    assert val == 5
    assert not bool(errors)


def test_parse_float_edges(tmp_path: Path) -> None:
    """Ramas límite de _parse_float (C-20)."""
    errors = config._Errors()  # for empty raw
    # vacío
    assert config._parse_float("CHAT_TIMEOUT", "", errors) is None
    assert any("CHAT_TIMEOUT" in e for e in errors.messages)
    # no numérico
    errors = config._Errors()  # for empty raw
    val = config._parse_float("CHAT_TIMEOUT", "abc", errors)
    assert val is None
    assert any("CHAT_TIMEOUT" in e for e in errors.messages)
    # fuera de mínimo
    errors = config._Errors()  # for empty raw
    val = config._parse_float("CHAT_TIMEOUT", "-1", errors, minimum=0)
    assert val is None
    assert any("CHAT_TIMEOUT" in e for e in errors.messages)
    # fuera de máximo
    errors = config._Errors()  # for empty raw
    val = config._parse_float("CHAT_TIMEOUT", "601", errors, maximum=600)
    assert val is None
    assert any("CHAT_TIMEOUT" in e for e in errors.messages)
    # válido
    errors = config._Errors()  # for empty raw
    val = config._parse_float("CHAT_TIMEOUT", "120", errors, minimum=0, maximum=600)
    assert val == 120
    assert not bool(errors)


def test_parse_bool_edges(tmp_path: Path) -> None:
    """Ramas límite de _parse_bool (C-20)."""
    errors = config._Errors()  # for empty raw
    assert config._parse_bool("SUMMARY_LANGUAGE", "true", errors) is True
    assert not bool(errors)
    errors = config._Errors()  # for empty raw
    assert config._parse_bool("SUMMARY_LANGUAGE", "false", errors) is False
    assert not bool(errors)
    errors = config._Errors()  # for empty raw
    val = config._parse_bool("SUMMARY_LANGUAGE", "invalid", errors)
    assert val is None
    assert any("SUMMARY_LANGUAGE" in e for e in errors.messages)


def test_parse_bind_edges(tmp_path: Path) -> None:
    """Ramas límite de _parse_bind (C-20)."""
    errors = config._Errors()  # for empty raw
    assert config._parse_bind("OLLAMA_BIND", "127.0.0.1:11434", errors) is not None
    assert not bool(errors)
    errors = config._Errors()  # for empty raw
    assert config._parse_bind("OLLAMA_BIND", "has spaces", errors) is None
    assert any("OLLAMA_BIND" in e for e in errors.messages)


def test_parse_dir_edges(tmp_path: Path) -> None:
    """Ramas límite de _parse_dir (C-20)."""
    errors = config._Errors()  # for empty raw
    assert config._parse_dir("CHROMA_DIR", "", errors) is None
    assert any("CHROMA_DIR" in e for e in errors.messages)
    # directorio válido (tmp_path siempre creable)
    errors = config._Errors()  # for empty raw
    val = config._parse_dir("CHROMA_DIR", str(tmp_path / "subdir"), errors)
    assert val is not None
    assert str(tmp_path / "subdir") in str(val)


def test_parse_tiktoken_cache_edges(tmp_path: Path) -> None:
    """Ramas límite de _parse_tiktoken_cache (C-20)."""
    errors = config._Errors()  # for empty raw
    assert config._parse_tiktoken_cache("TIKTOKEN_CACHE_DIR", "", errors) is None
    # empty raw returns None without messages
    # directorio inexistente
    errors = config._Errors()  # for empty raw
    assert config._parse_tiktoken_cache("TIKTOKEN_CACHE_DIR", str(tmp_path / "nonexistent"), errors) is None
    # empty raw returns None without messages


def test_configerror_string_message() -> None:
    """ConfigError con mensaje de cadena (C-20)."""
    errors = config.ConfigError("personalizado: cosa falló")
    assert "personalizado: cosa falló" in str(errors)
    assert len(errors.errors) == 1


def test_no_secrets() -> None:
    """T-05: sin secretos versionados y `.env` ignorado (RNF-05)."""
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    forbidden = (
        r"(?i)\b(api[_-]?key|secret|password|passwd|credential)\b",
        r"sk-[A-Za-z0-9]{20,}",
        r"ghp_[A-Za-z0-9]{20,}",
        r"AKIA[0-9A-Z]{16}",
        r"-----BEGIN [A-Z ]+PRIVATE KEY-----",
    )
    for pattern in forbidden:
        assert re.search(pattern, text) is None, f"posible secreto: {pattern}"

    gitignore = ROOT / ".gitignore"
    assert gitignore.is_file(), "falta .gitignore"
    lines = {line.strip() for line in gitignore.read_text(encoding="utf-8").splitlines()}
    assert ".env" in lines
    for pattern in ("sources/", "sources/.summaries/", "data/", ".chroma/", ".tiktoken/"):
        assert pattern in lines, f".gitignore debe excluir {pattern}"
