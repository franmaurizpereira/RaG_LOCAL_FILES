"""Shell de la UI: doble panel, sidebar y carga de CSS (T-40, RF-07, §7.8-§7.9).

Verifica:
- La app arranca sin excepciones y monta el contenedor de chat (izquierda) y el
  panel de metadatos (derecha).
- `load_css` inyecta `css/style.css` con `st.html` y, si el CSS falta o `st.html`
  no está disponible, usa fallback `st.markdown` sin lanzar.

No toca red, Ollama ni Chroma: el shell deja stubs para T-41…T-43.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import app

ROOT = Path(__file__).resolve().parents[1]
APP_PATH = ROOT / "app.py"


@pytest.mark.integration
def test_shell() -> None:
    """RF-07: la app arranca sin excepciones y monta chat + panel de metadatos."""
    at = AppTest.from_file(str(APP_PATH), default_timeout=20)
    at.run()

    assert not at.exception, (
        f"la app no debe lanzar excepciones: {[str(e) for e in at.exception]}"
    )
    assert len(at.chat_message) >= 1, "debe renderizar un contenedor de chat"
    assert len(at.chat_input) >= 1, "debe renderizar el input de chat"
    labels = [m.label for m in at.metric]
    assert "Documentos indexados" in labels, "debe renderizar el panel de metadatos"


@pytest.mark.unit
def test_css_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """RF-07: `load_css` inyecta con `st.html` y cae a `st.markdown` sin lanzar."""
    css_file = tmp_path / "style.css"
    css_file.write_text(":root { --rag-accent: #4f46e5; }", encoding="utf-8")

    calls: dict[str, list[str]] = {"html": [], "markdown": []}
    monkeypatch.setattr(
        app.st, "html", lambda body: calls["html"].append(body), raising=False
    )
    monkeypatch.setattr(
        app.st,
        "markdown",
        lambda body, unsafe_allow_html=False: calls["markdown"].append(body),
        raising=False,
    )

    # 1) CSS presente y st.html disponible → inyecta vía st.html.
    app.load_css(css_file)
    assert calls["html"], "con CSS presente debe inyectar vía st.html"
    assert "--rag-accent" in calls["html"][0]

    # 2) CSS ausente → no falla y no inyecta nada.
    calls["html"].clear()
    app.load_css(tmp_path / "ausente.css")
    assert calls["html"] == []

    # 3) st.html no disponible → fallback a st.markdown sin lanzar.
    monkeypatch.delattr(app.st, "html", raising=False)
    calls["markdown"].clear()
    app.load_css(css_file)
    assert calls["markdown"], "sin st.html debe usar st.markdown como fallback"
    assert "--rag-accent" in calls["markdown"][0]
