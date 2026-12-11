"""Descarga idempotente de modelos Ollama (T-31, RF-05).

Descarga solo los modelos ausentes con tag exacto y registra el digest
obtenido. `--check` solo verifica presencia sin descargar. Códigos de salida
(§7.6): 0 ok; 2 configuración u Ollama inaccesible; 3 modelo ausente o fallo de
descarga.

El cliente Ollama es inyectable para que los tests no abran red; el import real
de `ollama` es lazy.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence

from rag.config import ConfigError, load_config

__all__ = [
    "default_client",
    "ensure_models",
    "list_digests",
    "main",
    "pull_digest",
    "resolve_models",
]


def default_client(cfg, timeout=None):
    """Cliente Ollama real (lazy) con `host` y `timeout` de la configuración."""
    import ollama

    return ollama.Client(
        host=cfg.ollama_base_url,
        timeout=float(timeout) if timeout is not None else cfg.tags_timeout,
    )


def list_digests(client) -> dict[str, str]:
    """Nombre -> digest de los modelos presentes en Ollama (`/api/tags`)."""
    response = client.list()
    items = (
        response["models"]
        if isinstance(response, dict)
        else getattr(response, "models", [])
    )
    digests: dict[str, str] = {}
    for model in items:
        name = (
            model["model"] if isinstance(model, dict) else getattr(model, "model", None)
        )
        digest = (
            model.get("digest", "") if isinstance(model, dict) else getattr(model, "digest", "")
        )
        if name:
            digests[str(name)] = str(digest or "")
    return digests


def pull_digest(client, model: str) -> str:
    """Descarga `model` y devuelve el digest final (desempaqueta el progreso)."""
    result = client.pull(model)
    if isinstance(result, dict):
        return str(result.get("digest", ""))
    digest = ""
    for item in result:
        if isinstance(item, dict):
            digest = str(item.get("digest") or digest)
        else:
            digest = str(getattr(item, "digest", "") or digest)
    return digest


def resolve_models(cfg, models_arg: str | None) -> list[str]:
    """Tags a asegurar: `--models` (separado por comas) o CHAT+EMBED."""
    if models_arg:
        return [model.strip() for model in models_arg.split(",") if model.strip()]
    return [cfg.chat_model, cfg.embed_model]


def _entry(name: str, digest: str, *, present: bool, downloaded: bool, error: str | None = None) -> dict:
    data: dict = {
        "name": name,
        "digest": digest,
        "present": present,
        "downloaded": downloaded,
    }
    if error is not None:
        data["error"] = error
    return data


def ensure_models(client, models, *, check: bool = False, present: dict[str, str] | None = None):
    """Asegura los `models` y devuelve `(report, missing)`.

    `present` es el mapa nombre->digest ya obtenido; si es `None` se consulta a
    `client.list()`. `missing` lista los tags que siguen ausentes al terminar
    (en `--check` no se descarga; en modo normal, un pull fallido también queda
    como ausente).
    """
    if present is None:
        present = list_digests(client)

    report: list[dict] = []
    missing: list[str] = []
    for model in models:
        digest = present.get(model)
        if digest:
            report.append(_entry(model, digest, present=True, downloaded=False))
            continue
        if check:
            report.append(_entry(model, "", present=False, downloaded=False))
            missing.append(model)
            continue
        try:
            digest = pull_digest(client, model)
        except Exception as exc:
            report.append(
                _entry(model, "", present=False, downloaded=False, error=str(exc))
            )
            missing.append(model)
            continue
        if not digest:
            digest = list_digests(client).get(model, "")
        report.append(_entry(model, digest, present=True, downloaded=True))
    return report, missing


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scripts/bootstrap_models.py",
        description="Descarga los modelos Ollama ausentes con tag exacto.",
    )
    parser.add_argument("--check", action="store_true", help="solo verifica presencia")
    parser.add_argument("--json", action="store_true", help="salida JSON a stdout")
    parser.add_argument(
        "--models",
        metavar="TAG[,TAG...]",
        help="modelos a asegurar (por defecto CHAT_MODEL + EMBED_MODEL)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        metavar="SEG",
        help="timeout del cliente (por defecto PULL_TIMEOUT al descargar; "
        "TAGS_TIMEOUT con --check)",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    client=None,
    env: Mapping[str, str] | None = None,
    stdout=None,
    stderr=None,
) -> int:
    """CLI `python scripts/bootstrap_models.py`; códigos 0/2/3 (§7.6)."""
    args = _build_parser().parse_args(list(argv) if argv is not None else None)
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr

    try:
        cfg = load_config(env if env is not None else os.environ)
    except ConfigError as exc:
        for error in exc.errors:
            print(error, file=stderr)
        return 2

    timeout = args.timeout
    if timeout is None:
        timeout = cfg.pull_timeout if not args.check else cfg.tags_timeout
    client = client or default_client(cfg, timeout)
    models = resolve_models(cfg, args.models)

    try:
        present = list_digests(client)
    except Exception as exc:
        print(
            f"Ollama inaccesible en {cfg.ollama_base_url}: {exc}; "
            "revisa OLLAMA_BASE_URL y el servicio ollama.",
            file=stderr,
        )
        return 2

    report, missing = ensure_models(client, models, check=args.check, present=present)

    if args.json:
        print(
            json.dumps({"check": args.check, "models": report}, ensure_ascii=False),
            file=stdout,
        )
    else:
        for entry in report:
            if entry["downloaded"]:
                print(f"descargado {entry['name']} {entry['digest']}", file=stdout)
            elif entry["present"]:
                print(f"presente {entry['name']} {entry['digest']}", file=stdout)
            else:
                print(f"ausente {entry['name']}", file=stderr)

    if missing:
        for model in missing:
            print(
                f"modelo ausente: {model}; ejecuta scripts/bootstrap_models.py "
                "para descargarlo.",
                file=stderr,
            )
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
