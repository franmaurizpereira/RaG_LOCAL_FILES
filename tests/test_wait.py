"""Espera a Ollama con `urllib` e inyección de reloj/sonda (T-08; RF-05)."""

from __future__ import annotations

import pytest

import rag.wait as wait

pytestmark = pytest.mark.unit


def test_ok(fake_clock) -> None:
    """T-08: reintenta cada 2 s y termina cuando `/api/tags` responde."""
    responses = iter([False, True])
    calls: list[str] = []

    def probe(url: str) -> bool:
        calls.append(url)
        return next(responses)

    result = wait.wait_for_ollama(
        "http://ollama:11434",
        timeout=10,
        interval=2,
        probe=probe,
        sleep=fake_clock.sleep,
        clock=fake_clock,
    )
    assert result is True
    assert calls == ["http://ollama:11434/api/tags"] * 2
    assert fake_clock.sleeps == [2.0]


def test_default_interval(fake_clock) -> None:
    """Deuda W0: sin `interval` explícito se espera 2 s entre sondas."""
    calls: list[str] = []

    def probe(url: str) -> bool:
        calls.append(url)
        return False

    result = wait.wait_for_ollama(
        "http://ollama:11434",
        timeout=5,
        probe=probe,
        sleep=fake_clock.sleep,
        clock=fake_clock,
    )
    assert result is False
    assert wait.DEFAULT_INTERVAL == 2.0
    assert fake_clock.sleeps == [2.0, 2.0, 1.0]
    assert len(calls) == 4


def test_timeout(fake_clock) -> None:
    """T-08: al agotar `OLLAMA_WAIT_TIMEOUT` devuelve False sin excepción."""
    calls: list[str] = []

    def probe(url: str) -> bool:
        calls.append(url)
        return False

    result = wait.wait_for_ollama(
        "http://ollama:11434",
        timeout=5,
        interval=2,
        probe=probe,
        sleep=fake_clock.sleep,
        clock=fake_clock,
    )
    assert result is False
    assert fake_clock.now == 5
    assert fake_clock.sleeps == [2.0, 2.0, 1.0]
    assert len(calls) == 4


def test_main_exit_code(monkeypatch) -> None:
    """T-08: `python -m rag.wait` sale 2 cuando Ollama no responde."""
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://ollama:11434")
    monkeypatch.setenv("OLLAMA_WAIT_TIMEOUT", "1")
    monkeypatch.setattr(wait, "wait_for_ollama", lambda *args, **kwargs: False)
    assert wait.main([]) == 2
