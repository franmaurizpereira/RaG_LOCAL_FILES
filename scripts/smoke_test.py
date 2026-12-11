"""Checks de sanidad del stack RAG (T-34, RF-08, §7.6).

Verifica configuración, Ollama, modelos, `sources/`, resúmenes, índice, caché
tiktoken y lenguajes Tesseract. `--json` emite `{"checks": [...], "exit_code": N}`
sin rutas de host. Códigos §7.6: 0 ok; 2 entorno/Ollama; 3 modelo; 4 índice vacío.

Las dependencias (cliente Ollama, store, lang_checker, sondas de montaje y
contenedor, probe de escritura) son inyectables para los tests.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from rag.config import TIKTOKEN_CACHE_FILE, ConfigError, load_config
from rag.discovery import STATE_MISSING, STATE_NOT_MOUNTED, discover
from scripts.bootstrap_models import list_digests

__all__ = [
    "EXIT_ENV",
    "EXIT_INDEX_EMPTY",
    "EXIT_MODEL",
    "EXIT_OK",
    "main",
    "run_checks",
]

EXIT_OK = 0
EXIT_ENV = 2
EXIT_MODEL = 3
EXIT_INDEX_EMPTY = 4


def _result(name: str, status: str, code: int, detail: str = "", action: str = "") -> dict:
    return {"name": name, "status": status, "code": code, "detail": detail, "action": action}


def default_client(cfg):
    """Cliente Ollama real (lazy) con `host` y `timeout` de la configuración."""
    import ollama

    return ollama.Client(host=cfg.ollama_base_url, timeout=cfg.tags_timeout)


def _default_lang_checker():
    """Sonda real de idiomas Tesseract (lazy; solo en ejecución real)."""
    from rag.extract import tesseract_lang_checker

    return tesseract_lang_checker()


def _default_writable(path: Path) -> bool:
    return os.access(str(path), os.W_OK)


def _check_index(cfg, store, writable=None):
    """`CHROMA_DIR` escribible y colección legible con metadatos (2/4)."""
    from rag.index import IndexStore

    store = store or IndexStore(cfg)
    writable = writable or _default_writable
    if not writable(Path(cfg.chroma_dir)):
        return _result("indice", "fail", EXIT_ENV, action="CHROMA_DIR no es escribible")
    try:
        store.ensure_schema(readonly=True)
        count = store.count()
        meta = store.collection_meta()
    except Exception as exc:
        return _result(
            "indice", "fail", EXIT_ENV, detail=str(exc),
            action="revisa CHROMA_DIR y los permisos del índice",
        )
    if count == 0:
        return _result(
            "indice", "fail", EXIT_INDEX_EMPTY, detail="0 chunks",
            action="índice vacío; ejecuta scripts/ingest.py --json",
        )
    if not meta.get("schema_version"):
        return _result(
            "indice", "fail", EXIT_ENV, detail="metadatos de esquema ausentes",
            action="reconstruye el índice con scripts/ingest.py --rebuild --yes",
        )
    return _result("indice", "ok", EXIT_OK, detail=f"{count} chunks")


def _check_tiktoken(cfg) -> dict:
    if cfg.tiktoken_cache_dir is None:
        return _result("tiktoken", "ok", EXIT_OK, detail="no configurado")
    if (Path(cfg.tiktoken_cache_dir) / TIKTOKEN_CACHE_FILE).is_file():
        return _result("tiktoken", "ok", EXIT_OK)
    return _result(
        "tiktoken", "fail", EXIT_ENV,
        action="precarga el caché tiktoken o corrige TIKTOKEN_CACHE_DIR",
    )


def _check_tesseract(cfg, lang_checker) -> dict:
    checker = lang_checker or _default_lang_checker()
    try:
        available = bool(checker(cfg.ocr_lang.split("+")))
    except Exception as exc:
        return _result(
            "tesseract", "fail", EXIT_ENV, detail=str(exc),
            action="instala tesseract-ocr con los idiomas de OCR_LANG",
        )
    if not available:
        return _result(
            "tesseract", "fail", EXIT_ENV,
            action=f"faltan idiomas OCR: {cfg.ocr_lang}",
        )
    return _result("tesseract", "ok", EXIT_OK, detail=cfg.ocr_lang)


def run_checks(
    cfg,
    *,
    client=None,
    store=None,
    lang_checker=None,
    mount_probe=None,
    container_probe=None,
    writable=None,
) -> list[dict]:
    """Ejecuta todos los checks de sanidad y devuelve la lista de resultados."""
    writable = writable or _default_writable
    checks: list[dict] = []

    try:
        digests = list_digests(client or default_client(cfg))
    except Exception as exc:
        checks.append(
            _result(
                "ollama", "fail", EXIT_ENV, detail=str(exc),
                action="revisa OLLAMA_BASE_URL y el servicio ollama",
            )
        )
        digests = None
    else:
        checks.append(_result("ollama", "ok", EXIT_OK))

    if digests is not None:
        missing = [m for m in (cfg.chat_model, cfg.embed_model) if not digests.get(m)]
        if missing:
            checks.append(
                _result(
                    "modelos", "fail", EXIT_MODEL, detail=", ".join(missing),
                    action="ejecuta scripts/bootstrap_models.py",
                )
            )
        else:
            checks.append(
                _result(
                    "modelos", "ok", EXIT_OK,
                    detail=", ".join(
                        f"{m} {digests[m]}" for m in (cfg.chat_model, cfg.embed_model)
                    ),
                )
            )
    else:
        checks.append(_result("modelos", "skip", EXIT_OK))

    discovery = discover(cfg, mount_probe=mount_probe, container_probe=container_probe)
    if discovery.state == STATE_NOT_MOUNTED:
        checks.append(
            _result(
                "sources", "fail", EXIT_ENV,
                action="monta sources o usa SOURCES_MOUNT_REQUIRED=false",
            )
        )
    elif discovery.state == STATE_MISSING:
        checks.append(
            _result("sources", "fail", EXIT_ENV, action="SOURCES_DIR no existe")
        )
    else:
        checks.append(
            _result("sources", "ok", EXIT_OK, detail=f"{len(discovery.documents)} documentos")
        )

    if not writable(Path(cfg.summaries_dir)):
        checks.append(
            _result(
                "summaries", "fail", EXIT_ENV,
                action="sources/.summaries no es escribible; revisa los permisos",
            )
        )
    else:
        checks.append(_result("summaries", "ok", EXIT_OK))

    checks.append(_check_index(cfg, store, writable=writable))
    checks.append(_check_tiktoken(cfg))
    checks.append(_check_tesseract(cfg, lang_checker))
    return checks


def _exit_code(checks: list[dict]) -> int:
    for check in checks:
        if check["status"] == "fail":
            return int(check["code"])
    return EXIT_OK


def _emit(json_mode: bool, checks: list[dict], code: int, stdout) -> None:
    if json_mode:
        print(json.dumps({"checks": checks, "exit_code": code}, ensure_ascii=False), file=stdout)
        return
    for check in checks:
        name = check["name"]
        if check["status"] == "ok":
            print(f"PASS {name}", file=stdout)
        elif check["status"] == "fail":
            suffix = f" — {check['action']}" if check.get("action") else ""
            print(f"FAIL {name}: {check['detail']}{suffix}", file=stdout)
        else:
            print(f"SKIP {name}", file=stdout)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scripts/smoke_test.py",
        description="Checks de sanidad del stack RAG.",
    )
    parser.add_argument("--json", action="store_true", help="emite el resultado JSON")
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    client=None,
    store=None,
    lang_checker=None,
    mount_probe=None,
    container_probe=None,
    writable=None,
    stdout=None,
    stderr=None,
) -> int:
    """CLI `python scripts/smoke_test.py`; códigos 0/2/3/4 (§7.6)."""
    args = _build_parser().parse_args(list(argv) if argv is not None else None)
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr

    try:
        cfg = load_config(
            env if env is not None else os.environ,
            lang_checker=lang_checker,
            mount_probe=mount_probe,
            container_probe=container_probe,
        )
    except ConfigError as exc:
        checks = [
            _result(
                "config", "fail", EXIT_ENV, detail="; ".join(exc.errors),
                action="corrige la configuración",
            )
        ]
        _emit(args.json, checks, EXIT_ENV, stdout)
        return EXIT_ENV

    checks = [_result("config", "ok", EXIT_OK)]
    checks += run_checks(
        cfg,
        client=client,
        store=store,
        lang_checker=lang_checker,
        mount_probe=mount_probe,
        container_probe=container_probe,
        writable=writable,
    )
    code = _exit_code(checks)
    _emit(args.json, checks, code, stdout)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
