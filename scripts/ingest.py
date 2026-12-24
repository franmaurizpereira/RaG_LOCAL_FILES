"""Pipeline de ingesta headless (T-32; RF-09, §7.6).

Orden: validar config → tomar lock → descubrir → (planificar `--prune`) → por
documento (extraer, resumir, chunkar, embeber, borrar chunks de esa fuente,
upsert) → informe. Flags: `--force --only --prune --yes --dry-run --rebuild
--no-summary --json --report`. Códigos §7.6: 0/2/3/4/5/6/7/8.

Las dependencias (llm, embedder, tokenizer, store, ocr, sondas de montaje y
contenedor) son inyectables para que los tests no toquen red ni Ollama/Chroma
reales. El adaptador real de embeddings es `rag.embedding.OllamaEmbedder`
(C-35) y el cliente de chat real se construye de forma lazy.
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

import rag
from rag.chunking import chunk_summary
from rag.config import ConfigError, load_config
from rag.discovery import (
    STATE_MISSING,
    STATE_NOT_MOUNTED,
    SUPPORTED_EXTENSIONS,
    DiscoveredFile,
    discover,
    sanitize_source,
)
from rag.embedding import EmbedError, embed_texts
from rag.extract import ExtractError, extract
from rag.index import IndexStore, SchemaMismatchError
from rag.report import (
    configure_logging,
    log_stage,
    report_json,
    utc_now_iso,
    write_report,
)
from rag.summarize import SUMMARY_PROMPT_VERSION, SummaryResult, count_words, summarize

__all__ = [
    "LOCK_FILENAME",
    "acquire_lock",
    "default_chat",
    "main",
    "release_lock",
    "resolve_only",
    "run",
]

LOCK_FILENAME = ".ingest.lock"
_LOG = logging.getLogger("rag")

# Códigos de salida (§7.6).
EXIT_OK = 0
EXIT_CONFIG = 2
EXIT_MODEL = 3
EXIT_NO_DOCS = 4
EXIT_PARTIAL = 5
EXIT_GUARD = 6
EXIT_INCOMPATIBLE = 7
EXIT_LOCK = 8


def acquire_lock(lock_path: Path):
    """Crea el lockfile de forma exclusiva; devuelve el fd o `None` si ocupado."""
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        return None
    try:
        os.write(fd, str(os.getpid()).encode("ascii"))
    except OSError:
        os.close(fd)
        return None
    return fd


def release_lock(fd, lock_path: Path) -> None:
    """Cierra y elimina el lockfile (mejor esfuerzo)."""
    try:
        os.close(fd)
    except OSError:
        pass
    try:
        os.unlink(str(lock_path))
    except OSError:
        pass


def default_chat(cfg):
    """Cliente de chat real adaptado a `prompt -> str` (import lazy de `ollama`)."""
    state: dict = {"client": None}

    def chat(prompt: str) -> str:
        if state["client"] is None:
            import ollama

            state["client"] = ollama.Client(
                host=cfg.ollama_base_url, timeout=cfg.chat_timeout
            )
        response = state["client"].chat(
            model=cfg.chat_model,
            messages=[{"role": "user", "content": prompt}],
            options={"temperature": cfg.llm_temperature, "seed": cfg.llm_seed},
        )
        return response.message.content

    return chat


def resolve_only(cfg, only: str | None) -> Path | None:
    """Valida `--only` (§7.2): relativa, sin `..`, dentro de `SOURCES_DIR`."""
    if only is None:
        return None
    path = Path(only)
    if path.is_absolute() or ".." in path.parts:
        raise ConfigError(
            [f"--only: {only} debe ser relativa a SOURCES_DIR sin '..' ni ruta absoluta"]
        )
    full = (Path(cfg.sources_dir) / path).resolve()
    if not full.is_relative_to(Path(cfg.sources_dir).resolve()):
        raise ConfigError([f"--only: {only} queda fuera de SOURCES_DIR"])
    if not full.is_file():
        raise ConfigError([f"--only: {only} no existe en SOURCES_DIR"])
    if full.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise ConfigError([f"--only: {only} tiene una extensión no soportada"])
    return full


def _no_summary_result(extracted, cfg) -> SummaryResult:
    """Resultado de `--no-summary`: se indexa el texto extraído (`summary=false`)."""
    source_sha256 = hashlib.sha256(extracted.text.encode("utf-8")).hexdigest()
    return SummaryResult(
        source=extracted.source,
        source_sha256=source_sha256,
        text=extracted.text,
        summary=False,
        summary_model=None,
        summary_prompt_version=None,
        summary_language=cfg.summary_language,
        method=extracted.method,
        pages=extracted.pages,
        pages_text=list(extracted.pages_text),
        pages_ocr=list(extracted.pages_ocr),
        source_words=count_words(extracted.text),
        summary_words=0,
        compression_ratio=None,
        fallback_reason="no_summary",
    )


def _dry_run_summary_result(extracted, cfg) -> SummaryResult:
    """Plan de `--dry-run` (m1): sin llamar al LLM ni escribir `.summaries/*.md`.

    El texto extraído actúa de proxy para el chunking y el informe refleja la
    intención (`summary=True`): qué se habría intentado resumir e indexar.
    """
    source_sha256 = hashlib.sha256(extracted.text.encode("utf-8")).hexdigest()
    return SummaryResult(
        source=extracted.source,
        source_sha256=source_sha256,
        text=extracted.text,
        summary=True,
        summary_model=cfg.chat_model,
        summary_prompt_version=SUMMARY_PROMPT_VERSION,
        summary_language=cfg.summary_language,
        method=extracted.method,
        pages=extracted.pages,
        pages_text=list(extracted.pages_text),
        pages_ocr=list(extracted.pages_ocr),
        source_words=count_words(extracted.text),
        summary_words=0,
        compression_ratio=None,
    )


def _indexed_sources(store) -> dict[str, int]:
    """Fuentes presentes en el índice → nº de chunks (para `--prune`)."""
    collection = getattr(store, "collection", None)
    if collection is None:
        return {}
    result = collection.get(include=["metadatas"])
    counts: dict[str, int] = {}
    for metadata in result.get("metadatas") or []:
        source = (metadata or {}).get("source")
        if source:
            counts[source] = counts.get(source, 0) + 1
    return counts


def _prune_orphans(store, known_sources: set[str], *, dry_run: bool = False) -> int:
    """Borra los chunks de fuentes ausentes de `known_sources` (RF-23)."""
    removed = 0
    for source, count in sorted(_indexed_sources(store).items()):
        if source not in known_sources:
            if not dry_run:
                store.delete_source(source)
            removed += count
    return removed


def _check_destructive_guards(
    cfg, discovery, only, prune: bool, yes: bool, rebuild: bool
) -> tuple[int | None, list[str]]:
    """Valida las guardas de `--prune`/`--rebuild` (RF-23).

    Devuelve `(EXIT_GUARD, motivos)` si falta alguna guarda; `(None, [])` si se
    cumplen o no hay operación destructiva.
    """
    reasons: list[str] = []
    if rebuild:
        if not yes:
            reasons.append("--rebuild requiere --yes")
        if only is not None:
            reasons.append("--rebuild no se combina con --only")
        if prune:
            reasons.append("--rebuild no se combina con --prune")
    elif prune:
        if not yes:
            reasons.append("--prune requiere --yes")
        if only is not None:
            reasons.append("--prune no se combina con --only")
        mount_confirmed = bool(discovery.mounted) or cfg.sources_mount_required == "false"
        if not mount_confirmed:
            reasons.append(
                "--prune exige montaje confirmado (o SOURCES_MOUNT_REQUIRED=false)"
            )
        if not discovery.documents:
            reasons.append("--prune exige al menos 1 documento descubierto")

    if reasons:
        return EXIT_GUARD, reasons
    return None, []


def _run_locked(
    cfg,
    report,
    store,
    llm,
    *,
    force,
    only,
    prune,
    yes,
    dry_run,
    rebuild,
    no_summary,
    embedder,
    tokenizer,
    ocr,
    lang_checker,
    mount_probe,
    container_probe,
    clock,
) -> int:
    discovery = discover(cfg, mount_probe=mount_probe, container_probe=container_probe)

    if prune or rebuild:
        code, reasons = _check_destructive_guards(
            cfg, discovery, only, prune, yes, rebuild
        )
        if code is not None:
            for reason in reasons:
                log_stage(_LOG, "guardas", str(cfg.sources_dir), status="rechazado", reason=reason)
            report.exit_code = code
            report.finished_at = utc_now_iso()
            return code

    if discovery.state == STATE_NOT_MOUNTED:
        report.exit_code = EXIT_CONFIG
        report.finished_at = utc_now_iso()
        return EXIT_CONFIG
    if discovery.state == STATE_MISSING:
        report.exit_code = EXIT_CONFIG
        report.finished_at = utc_now_iso()
        return EXIT_CONFIG

    if only is not None:
        only_path = Path(only).resolve()
        source = sanitize_source(
            only_path.relative_to(Path(cfg.sources_dir).resolve()).as_posix()
        )
        documents = [DiscoveredFile(path=only_path, source=source, size=only_path.stat().st_size)]
    else:
        documents = list(discovery.documents)

    if not documents and not discovery.failures:
        report.exit_code = EXIT_NO_DOCS
        report.finished_at = utc_now_iso()
        return EXIT_NO_DOCS

    documents_report: list[rag.DocumentReport] = []
    summaries = 0
    fallbacks = 0
    chunks_total = 0
    failures = 0
    cleanup_failed = 0

    for failure in discovery.failures:
        failures += 1
        documents_report.append(
            rag.DocumentReport(source=failure.source, status="failed", error=failure.cause)
        )

    schema_ready = False

    for doc in documents:
        started = time.monotonic()

        try:
            extracted = extract(doc.path, cfg, ocr=ocr, lang_checker=lang_checker)
        except ExtractError as exc:
            failures += 1
            documents_report.append(
                rag.DocumentReport(
                    source=doc.source,
                    status="failed",
                    duration_ms=int((time.monotonic() - started) * 1000),
                    error=str(exc),
                )
            )
            log_stage(_LOG, "extraccion", doc.source, status="failed", error=exc.cause)
            continue

        summary = _no_summary_result(extracted, cfg) if no_summary else (
            _dry_run_summary_result(extracted, cfg) if dry_run else summarize(
                extracted, cfg, llm, force=force
            )
        )
        if summary.summary:
            summaries += 1
        else:
            fallbacks += 1

        chunks = chunk_summary(summary, cfg, tokenizer=tokenizer)
        if not chunks:
            documents_report.append(
                rag.DocumentReport(
                    source=doc.source,
                    status="skipped",
                    method=summary.method,
                    pages=summary.pages,
                    chunks=0,
                    summary=summary.summary,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    failed_pages=list(extracted.pages_failed),
                )
            )
            continue

        texts = [chunk.text for chunk in chunks]
        try:
            vectors = embed_texts(texts, cfg, client=embedder, clock=clock)
        except EmbedError as exc:
            if exc.cause == "modelo":
                report.exit_code = EXIT_MODEL
                report.finished_at = utc_now_iso()
                return EXIT_MODEL
            if exc.cause == "dimension":
                report.exit_code = EXIT_INCOMPATIBLE
                report.finished_at = utc_now_iso()
                return EXIT_INCOMPATIBLE
            failures += 1
            documents_report.append(
                rag.DocumentReport(
                    source=doc.source,
                    status="failed",
                    method=summary.method,
                    pages=summary.pages,
                    chunks=0,
                    summary=summary.summary,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    failed_pages=list(extracted.pages_failed),
                    error=str(exc),
                )
            )
            continue

        if not vectors:
            continue

        if not schema_ready and not dry_run:
            try:
                store.ensure_schema(rebuild=rebuild, embed_dim=len(vectors[0]))
            except SchemaMismatchError:
                report.exit_code = EXIT_INCOMPATIBLE
                report.finished_at = utc_now_iso()
                return EXIT_INCOMPATIBLE
            schema_ready = True

        duration_ms = int((time.monotonic() - started) * 1000)
        if dry_run:
            chunks_total += len(chunks)
            documents_report.append(
                rag.DocumentReport(
                    source=doc.source,
                    status="ok",
                    method=summary.method,
                    pages=summary.pages,
                    chunks=len(chunks),
                    summary=summary.summary,
                    duration_ms=duration_ms,
                    failed_pages=list(extracted.pages_failed),
                )
            )
            continue

        outcome = store.reindex_source(chunks, vectors)
        if getattr(outcome, "ok", True):
            n = getattr(outcome, "chunks", len(chunks))
            chunks_total += n
            documents_report.append(
                rag.DocumentReport(
                    source=doc.source,
                    status="ok",
                    method=summary.method,
                    pages=summary.pages,
                    chunks=n,
                    summary=summary.summary,
                    duration_ms=duration_ms,
                    failed_pages=list(extracted.pages_failed),
                )
            )
        else:
            failures += 1
            if getattr(outcome, "cleanup_failed", False):
                cleanup_failed += 1
            documents_report.append(
                rag.DocumentReport(
                    source=doc.source,
                    status="failed",
                    method=summary.method,
                    pages=summary.pages,
                    chunks=0,
                    summary=summary.summary,
                    duration_ms=duration_ms,
                    failed_pages=list(extracted.pages_failed),
                    error="upsert fallido",
                )
            )

    pruned_chunks = 0
    if prune:
        known = {d.source for d in discovery.documents}
        pruned_chunks = _prune_orphans(store, known, dry_run=dry_run)

    report.counters = rag.IngestCounters(
        documents=len(documents_report),
        summaries=summaries,
        fallbacks=fallbacks,
        chunks=chunks_total,
        pruned_chunks=pruned_chunks,
        failures=failures,
        cleanup_failed=cleanup_failed,
    )
    report.documents = documents_report
    report.exit_code = EXIT_PARTIAL if failures else EXIT_OK
    report.finished_at = utc_now_iso()
    return report.exit_code


def run(
    cfg,
    *,
    force: bool = False,
    only=None,
    prune: bool = False,
    yes: bool = False,
    dry_run: bool = False,
    rebuild: bool = False,
    no_summary: bool = False,
    llm=None,
    embedder=None,
    tokenizer=None,
    ocr=None,
    lang_checker=None,
    store=None,
    mount_probe=None,
    container_probe=None,
    clock=None,
    lock_path=None,
) -> tuple[int, rag.IngestReport]:
    """Ejecuta el pipeline y devuelve `(exit_code, report)` (§7.6)."""
    report = rag.IngestReport(started_at=utc_now_iso(), finished_at=None, exit_code=0)
    store = store or IndexStore(cfg)
    llm = llm or default_chat(cfg)

    lock_path = Path(lock_path) if lock_path is not None else (Path(cfg.chroma_dir) / LOCK_FILENAME)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = acquire_lock(lock_path)
    if fd is None:
        report.exit_code = EXIT_LOCK
        report.finished_at = utc_now_iso()
        return EXIT_LOCK, report

    try:
        code = _run_locked(
            cfg,
            report,
            store,
            llm,
            force=force,
            only=only,
            prune=prune,
            yes=yes,
            dry_run=dry_run,
            rebuild=rebuild,
            no_summary=no_summary,
            embedder=embedder,
            tokenizer=tokenizer,
            ocr=ocr,
            lang_checker=lang_checker,
            mount_probe=mount_probe,
            container_probe=container_probe,
            clock=clock,
        )
        return code, report
    finally:
        release_lock(fd, lock_path)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scripts/ingest.py",
        description="Ingesta headless de documentos en el índice RAG.",
    )
    parser.add_argument("--force", action="store_true", help="re-resumir aunque exista resumen")
    parser.add_argument("--only", metavar="RUTA", help="procesa un único archivo relativo a SOURCES_DIR")
    parser.add_argument("--prune", action="store_true", help="borra chunks huérfanos")
    parser.add_argument("--yes", action="store_true", help="confirma operaciones destructivas")
    parser.add_argument("--dry-run", action="store_true", help="muestra el plan sin escribir")
    parser.add_argument("--rebuild", action="store_true", help="recrea la colección desde cero")
    parser.add_argument("--no-summary", action="store_true", help="indexa el texto extraído sin resumir")
    parser.add_argument("--json", action="store_true", help="emite el informe JSON por stdout")
    parser.add_argument("--report", metavar="RUTA", default="data/ingest_report.json",
                        help="ruta del informe (por defecto data/ingest_report.json)")
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    llm=None,
    embedder=None,
    tokenizer=None,
    ocr=None,
    lang_checker=None,
    store=None,
    mount_probe=None,
    container_probe=None,
    clock=None,
    stdout=None,
    stderr=None,
) -> int:
    """CLI `python scripts/ingest.py`; códigos §7.6."""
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
        for error in exc.errors:
            print(error, file=stderr)
        return EXIT_CONFIG

    try:
        only = resolve_only(cfg, args.only)
    except ConfigError as exc:
        for error in exc.errors:
            print(error, file=stderr)
        return EXIT_CONFIG

    configure_logging(cfg.log_level, stream=(stderr if args.json else stdout))

    code, report = run(
        cfg,
        force=args.force,
        only=only,
        prune=args.prune,
        yes=args.yes,
        dry_run=args.dry_run,
        rebuild=args.rebuild,
        no_summary=args.no_summary,
        llm=llm,
        embedder=embedder,
        tokenizer=tokenizer,
        ocr=ocr,
        lang_checker=lang_checker,
        store=store,
        mount_probe=mount_probe,
        container_probe=container_probe,
        clock=clock,
    )

    write_report(report, args.report)
    if args.json:
        print(report_json(report), file=stdout)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
