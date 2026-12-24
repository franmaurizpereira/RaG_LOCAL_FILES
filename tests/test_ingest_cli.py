"""Tests de `scripts/ingest.py` (T-32; RF-09, §7.6).

Pipeline de ingesta con fakes inyectables: sin red, sin Ollama ni Chroma reales.
"""

from __future__ import annotations

import io
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

import rag
from scripts import ingest as ingest_mod

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "tests" / "fixtures" / "corpus_min"


def _env(tmp_path: Path) -> dict[str, str]:
    from rag.config import DEFAULTS

    env = dict(DEFAULTS)
    env["SOURCES_DIR"] = str(tmp_path / "sources")
    env["CHROMA_DIR"] = str(tmp_path / "chroma")
    env["SOURCES_MOUNT_REQUIRED"] = "false"
    return env


class FakeLLM:
    """Cliente de chat que devuelve un resumen válido (≥60 palabras)."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, prompt: str) -> str:
        del prompt
        self.calls += 1
        return "Resumen de prueba " * 40  # 120 palabras


class FakeIndexStore:
    """Índice en memoria con la interfaz que consume el pipeline."""

    def __init__(self) -> None:
        self.items: list[rag.ChunkRecord] = []
        self.ensure_calls: list[tuple] = []

    def ensure_schema(self, *, rebuild: bool = False, embed_dim=None) -> None:
        self.ensure_calls.append((rebuild, embed_dim))
        if rebuild:
            self.items = []

    def reindex_source(self, chunks, embeddings) -> SimpleNamespace:
        del embeddings
        source = chunks[0].metadata["source"] if chunks else ""
        self.delete_source(source)
        ids = {chunk.id for chunk in chunks}
        self.items = [item for item in self.items if item.id not in ids]
        self.items.extend(chunks)
        return SimpleNamespace(ok=True, cleanup_failed=False, chunks=len(chunks))

    def delete_source(self, source: str) -> int:
        before = len(self.items)
        self.items = [item for item in self.items if item.metadata.get("source") != source]
        return before - len(self.items)

    def count(self) -> int:
        return len(self.items)

    @property
    def collection(self):
        return self

    def get(self, include=None, where=None) -> dict:
        del include
        items = self.items
        if where is not None:
            items = [c for c in items if c.metadata.get("source") == where.get("source")]
        return {"ids": [c.id for c in items], "metadatas": [c.metadata for c in items]}


def _write_docs(tmp_path: Path) -> Path:
    sources = tmp_path / "sources"
    (sources / "sub").mkdir(parents=True, exist_ok=True)
    (sources / "notas.md").write_text("Texto de notas de prueba.\n" * 40, encoding="utf-8")
    (sources / "sub" / "informe.txt").write_text(
        "Informe de operaciones.\n" * 40, encoding="utf-8"
    )
    return sources


class _DimEmbedder:
    """Embebe con una dimensión fija configurable (para probar el código 7)."""

    def __init__(self, dim: int) -> None:
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.1] * self.dim for _ in texts]


class FakeOcr:
    """OCR inyectable por página; registra los números de página recibidos."""

    def __init__(
        self, text: str = "", *, per_page: dict[int, str] | None = None
    ) -> None:
        self.text = text
        self.per_page = per_page or {}
        self.pages: list[int | None] = []

    def __call__(self, image: bytes, page: int | None) -> str:
        assert image
        self.pages.append(page)
        return self.per_page.get(page, self.text)


class _FailingUpsertStore(FakeIndexStore):
    """Índice en memoria cuyo `reindex_source` devuelve `ok=False`."""

    def reindex_source(self, chunks, embeddings) -> SimpleNamespace:
        del chunks, embeddings
        return SimpleNamespace(ok=False, cleanup_failed=False, chunks=0)


def _copy_corpus(tmp_path: Path, *names: str) -> Path:
    sources = tmp_path / "sources"
    sources.mkdir(parents=True, exist_ok=True)
    for name in names:
        shutil.copy(CORPUS / name, sources / name)
    return sources


# --------------------------------------------------------------------------- #


def test_end_to_end(tmp_path, fake_tokenizer, fake_embedder) -> None:
    """T-32: el corpus se ingiere de extremo a extremo y el informe es válido."""
    _write_docs(tmp_path)
    env = _env(tmp_path)
    llm = FakeLLM()
    store = FakeIndexStore()
    report_path = tmp_path / "report.json"

    code = ingest_mod.main(
        ["--report", str(report_path)],
        env=env,
        llm=llm,
        embedder=fake_embedder,
        tokenizer=fake_tokenizer,
        store=store,
    )

    assert code == 0
    assert store.count() == 2
    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["schema_version"] == rag.SCHEMA_VERSION
    assert data["exit_code"] == 0
    assert data["counters"]["documents"] == 2
    assert data["counters"]["summaries"] == 2
    assert data["counters"]["chunks"] == 2
    assert data["counters"]["failures"] == 0
    assert {d["source"] for d in data["documents"]} == {"notas.md", "sub/informe.txt"}
    assert all(d["status"] == "ok" for d in data["documents"])


def test_second_run_no_llm(tmp_path, fake_tokenizer, fake_embedder) -> None:
    """T-32: la 2.ª ejecución sin `--force` no invoca al LLM ni duplica chunks."""
    _write_docs(tmp_path)
    env = _env(tmp_path)
    report_path = tmp_path / "report.json"

    store = FakeIndexStore()
    first_llm = FakeLLM()
    code1 = ingest_mod.main(
        ["--report", str(report_path)],
        env=env,
        llm=first_llm,
        embedder=fake_embedder,
        tokenizer=fake_tokenizer,
        store=store,
    )
    assert code1 == 0
    assert first_llm.calls == 2
    count_after_first = store.count()

    second_llm = FakeLLM()
    code2 = ingest_mod.main(
        ["--report", str(report_path)],
        env=env,
        llm=second_llm,
        embedder=fake_embedder,
        tokenizer=fake_tokenizer,
        store=store,
    )
    assert code2 == 0
    assert second_llm.calls == 0
    assert store.count() == count_after_first


def test_json_contract(tmp_path, fake_tokenizer, fake_embedder) -> None:
    """T-32: `--json` imprime solo JSON en stdout y los logs van a stderr."""
    _write_docs(tmp_path)
    env = _env(tmp_path)
    report_path = tmp_path / "report.json"
    stdout = io.StringIO()
    stderr = io.StringIO()

    code = ingest_mod.main(
        ["--json", "--report", str(report_path)],
        env=env,
        llm=FakeLLM(),
        embedder=fake_embedder,
        tokenizer=fake_tokenizer,
        store=FakeIndexStore(),
        stdout=stdout,
        stderr=stderr,
    )

    assert code == 0
    payload = json.loads(stdout.getvalue())
    assert payload["schema_version"] == rag.SCHEMA_VERSION
    assert payload["exit_code"] == 0
    assert payload["counters"]["documents"] == 2


def test_lock(tmp_path) -> None:
    """T-32: ingesta concurrente sale 8 sin corromper el índice."""
    _write_docs(tmp_path)
    env = _env(tmp_path)
    lock_path = Path(env["CHROMA_DIR"]) / ingest_mod.LOCK_FILENAME
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text("12345", encoding="utf-8")

    stderr = io.StringIO()
    code = ingest_mod.main(
        ["--report", str(tmp_path / "report.json")],
        env=env,
        store=FakeIndexStore(),
        stderr=stderr,
    )

    assert code == 8


def test_only(tmp_path, fake_tokenizer, fake_embedder) -> None:
    """T-32: `--only` procesa un único archivo."""
    _write_docs(tmp_path)
    env = _env(tmp_path)
    store = FakeIndexStore()
    report_path = tmp_path / "report.json"

    code = ingest_mod.main(
        ["--only", "notas.md", "--report", str(report_path)],
        env=env,
        llm=FakeLLM(),
        embedder=fake_embedder,
        tokenizer=fake_tokenizer,
        store=store,
    )

    assert code == 0
    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["counters"]["documents"] == 1
    assert {d["source"] for d in data["documents"]} == {"notas.md"}
    assert store.count() == 1


def test_only_insecure(tmp_path) -> None:
    """T-32: `--only ../x` o absoluto sale 2 con acción."""
    _write_docs(tmp_path)
    env = _env(tmp_path)
    stderr = io.StringIO()

    assert (
        ingest_mod.main(["--only", "../x"], env=env, store=FakeIndexStore(), stderr=stderr)
        == 2
    )
    assert (
        ingest_mod.main(["--only", "/abs/x"], env=env, store=FakeIndexStore(), stderr=stderr)
        == 2
    )
    assert "--only" in stderr.getvalue()


def test_no_summary(tmp_path, fake_tokenizer, fake_embedder) -> None:
    """T-32: `--no-summary` indexa el texto extraído sin invocar al LLM."""
    _write_docs(tmp_path)
    env = _env(tmp_path)
    llm = FakeLLM()
    store = FakeIndexStore()
    report_path = tmp_path / "report.json"

    code = ingest_mod.main(
        ["--no-summary", "--report", str(report_path)],
        env=env,
        llm=llm,
        embedder=fake_embedder,
        tokenizer=fake_tokenizer,
        store=store,
    )

    assert code == 0
    assert llm.calls == 0
    assert store.count() == 2
    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["counters"]["summaries"] == 0
    assert data["counters"]["fallbacks"] == 2
    assert all(d["summary"] is False for d in data["documents"])


def test_model_missing(tmp_path, fake_tokenizer) -> None:
    """T-32: modelo de embeddings ausente sale 3 (EmbedError causa `modelo`)."""
    from rag.embedding import ModelMissingError

    class MissingEmbedder:
        def embed(self, texts):
            del texts
            raise ModelMissingError("model not found")

    _write_docs(tmp_path)
    env = _env(tmp_path)

    code = ingest_mod.main(
        ["--report", str(tmp_path / "report.json")],
        env=env,
        llm=FakeLLM(),
        embedder=MissingEmbedder(),
        tokenizer=fake_tokenizer,
        store=FakeIndexStore(),
    )

    assert code == 3


def test_partial_failure(tmp_path, fake_tokenizer, fake_embedder) -> None:
    """T-32: un documento falla y el resto se procesa → código 5."""
    sources = tmp_path / "sources"
    sources.mkdir(parents=True, exist_ok=True)
    (sources / "notas.md").write_text("Texto de notas.\n" * 40, encoding="utf-8")
    (sources / "vacio.txt").write_text("   ", encoding="utf-8")  # solo espacios

    env = _env(tmp_path)
    report_path = tmp_path / "report.json"

    code = ingest_mod.main(
        ["--report", str(report_path)],
        env=env,
        llm=FakeLLM(),
        embedder=fake_embedder,
        tokenizer=fake_tokenizer,
        store=FakeIndexStore(),
    )

    assert code == 5
    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["counters"]["failures"] == 1
    assert any(d["status"] == "failed" for d in data["documents"])


def test_rebuild_persists_embed_dim(tmp_path, fake_tokenizer) -> None:
    """M1: `--rebuild --yes` persiste `embed_dim` real en la colección."""
    from rag.config import load_config
    from rag.index import IndexStore

    _write_docs(tmp_path)
    env = _env(tmp_path)
    store = IndexStore(load_config(env))
    report_path = tmp_path / "report.json"

    code = ingest_mod.main(
        ["--rebuild", "--yes", "--report", str(report_path)],
        env=env,
        llm=FakeLLM(),
        embedder=_DimEmbedder(8),
        tokenizer=fake_tokenizer,
        store=store,
    )

    assert code == 0
    assert store.collection_meta()["embed_dim"] == 8


def test_rebuild_dim_mismatch_code7(tmp_path, fake_tokenizer) -> None:
    """M1: misma `EMBED_MODEL` con dimensión distinta ⇒ código 7."""
    from rag.config import load_config
    from rag.index import IndexStore

    _write_docs(tmp_path)
    env = _env(tmp_path)
    store = IndexStore(load_config(env))
    report_path = tmp_path / "report.json"

    code1 = ingest_mod.main(
        ["--rebuild", "--yes", "--report", str(report_path)],
        env=env,
        llm=FakeLLM(),
        embedder=_DimEmbedder(8),
        tokenizer=fake_tokenizer,
        store=store,
    )
    assert code1 == 0

    code2 = ingest_mod.main(
        ["--report", str(report_path)],
        env=env,
        llm=FakeLLM(),
        embedder=_DimEmbedder(16),
        tokenizer=fake_tokenizer,
        store=store,
    )
    assert code2 == 7


def test_dry_run_no_llm_no_summaries(tmp_path, fake_tokenizer, fake_embedder) -> None:
    """m1: `--dry-run` no invoca al LLM ni escribe resúmenes; informa el plan."""
    _write_docs(tmp_path)
    env = _env(tmp_path)
    llm = FakeLLM()
    store = FakeIndexStore()
    report_path = tmp_path / "report.json"

    code = ingest_mod.main(
        ["--dry-run", "--report", str(report_path)],
        env=env,
        llm=llm,
        embedder=fake_embedder,
        tokenizer=fake_tokenizer,
        store=store,
    )

    assert code == 0
    assert llm.calls == 0
    assert store.count() == 0  # no escribe en el índice
    summaries_dir = Path(env["SOURCES_DIR"]) / ".summaries"
    written = list(summaries_dir.rglob("*.md")) if summaries_dir.exists() else []
    assert written == []

    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["counters"]["documents"] == 2
    assert all(d["status"] == "ok" for d in data["documents"])


def test_failed_pages_report(tmp_path, fake_tokenizer, fake_embedder) -> None:
    """T-53: un fallo parcial de páginas se refleja en `failed_pages` del informe."""
    _copy_corpus(tmp_path, "mixto.pdf")
    env = _env(tmp_path)
    report_path = tmp_path / "report.json"
    store = FakeIndexStore()
    fake = FakeOcr("ocrcorto")

    code = ingest_mod.main(
        ["--report", str(report_path)],
        env=env,
        llm=FakeLLM(),
        embedder=fake_embedder,
        tokenizer=fake_tokenizer,
        ocr=fake,
        store=store,
    )

    assert code == 0
    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["schema_version"] == rag.SCHEMA_VERSION
    docs = {d["source"]: d for d in data["documents"]}
    assert docs["mixto.pdf"]["status"] == "ok"
    assert docs["mixto.pdf"]["failed_pages"] == [2]
    assert docs["mixto.pdf"]["pages"] == 2
    assert fake.pages == [2]
    assert store.count() > 0


def test_failed_pages_report_upsert_failure(
    tmp_path, fake_tokenizer, fake_embedder
) -> None:
    """T-53: la rama de fallo de upsert también propaga `failed_pages`."""
    _copy_corpus(tmp_path, "mixto.pdf")
    env = _env(tmp_path)
    report_path = tmp_path / "report.json"

    code = ingest_mod.main(
        ["--report", str(report_path)],
        env=env,
        llm=FakeLLM(),
        embedder=fake_embedder,
        tokenizer=fake_tokenizer,
        ocr=FakeOcr("ocrcorto"),
        store=_FailingUpsertStore(),
    )

    assert code == 5
    data = json.loads(report_path.read_text(encoding="utf-8"))
    docs = {d["source"]: d for d in data["documents"]}
    assert docs["mixto.pdf"]["status"] == "failed"
    assert docs["mixto.pdf"]["error"] == "upsert fallido"
    assert docs["mixto.pdf"]["failed_pages"] == [2]


def test_all_pages_illegible_continues_lote(
    tmp_path, fake_tokenizer, fake_embedder
) -> None:
    """T-53: documento totalmente ilegible falla con `failed_pages: []`; el lote sigue."""
    sources = _copy_corpus(tmp_path, "escaneado.pdf")
    (sources / "notas.md").write_text(
        "Texto de notas de prueba.\n" * 40, encoding="utf-8"
    )
    env = _env(tmp_path)
    report_path = tmp_path / "report.json"
    store = FakeIndexStore()

    code = ingest_mod.main(
        ["--report", str(report_path)],
        env=env,
        llm=FakeLLM(),
        embedder=fake_embedder,
        tokenizer=fake_tokenizer,
        ocr=FakeOcr("ocrcorto"),
        store=store,
    )

    assert code == 5
    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["counters"]["failures"] == 1
    docs = {d["source"]: d for d in data["documents"]}
    failed = docs["escaneado.pdf"]
    assert failed["status"] == "failed"
    assert "todas las páginas ilegibles" in failed["error"]
    assert "escaneado.pdf" in failed["error"]
    assert failed["failed_pages"] == []
    valid = docs["notas.md"]
    assert valid["status"] == "ok"
    assert {item.metadata["source"] for item in store.items} == {"notas.md"}


def test_single_all_pages_illegible_exit5(
    tmp_path, fake_tokenizer, fake_embedder
) -> None:
    """T-53: un único documento totalmente ilegible sale 5 con el mensaje completo."""
    _copy_corpus(tmp_path, "escaneado.pdf")
    env = _env(tmp_path)
    report_path = tmp_path / "report.json"

    code = ingest_mod.main(
        ["--report", str(report_path)],
        env=env,
        llm=FakeLLM(),
        embedder=fake_embedder,
        tokenizer=fake_tokenizer,
        ocr=FakeOcr("ocrcorto"),
        store=FakeIndexStore(),
    )

    assert code == 5
    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["counters"]["failures"] == 1
    (doc,) = data["documents"]
    assert doc["status"] == "failed"
    assert "escaneado.pdf: todas las páginas ilegibles (páginas 1, 2)" in doc["error"]
    assert doc["failed_pages"] == []
