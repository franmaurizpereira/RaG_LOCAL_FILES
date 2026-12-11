"""Tema único y accesibilidad básica (T-38, RF-07, RNF-06).

Verifica:
- `.streamlit/config.toml` fija headless, puerto 8501, telemetría desactivada y
  un tema base coherente con los tokens `--rag-*` de `css/style.css`.
- Contraste WCAG 2.1 AA de los pares texto/fondo en ambos esquemas (claro/oscuro).
- `:focus-visible` y `prefers-reduced-motion` presentes en `css/style.css`.
- Declaración del idioma español (`es`) donde es viable o limitación documentada.

Este archivo **solo inspecciona** `css/style.css` (propiedad del graphic-designer);
no lo modifica. `test_touch_targets` pertenece a T-39 y no se define aquí.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
CSS_PATH = ROOT / "css" / "style.css"
CONFIG_PATH = ROOT / ".streamlit" / "config.toml"

# Umbrales WCAG 2.1 AA.
NORMAL_TEXT_MIN = 4.5
LARGE_TEXT_MIN = 3.0

# Pares texto/fondo exigidos por RF-07, en ambos esquemas.
CONTRAST_PAIRS: tuple[tuple[str, str], ...] = (
    ("text", "bg"),  # texto/fondo
    ("text-muted", "bg"),  # texto atenuado/fondo
    ("accent", "accent-contrast"),  # acento sobre su color de contraste
    ("success", "bg"),  # éxito/fondo
    ("warning", "bg"),  # aviso/fondo
    ("danger", "bg"),  # peligro/fondo
)


def _hex_to_rgb(color: str) -> tuple[int, int, int]:
    """Convierte un color hexadecimal (`#rgb` o `#rrggbb`) a RGB 0–255."""
    value = color.strip().lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    if len(value) != 6:
        raise ValueError(f"color hexadecimal inválido: {color!r}")
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))


def _relative_luminance(rgb: tuple[int, int, int]) -> float:
    """Luminancia relativa WCAG de un color RGB (0–1)."""

    def channel(c: int) -> float:
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def _contrast_ratio(fg: tuple[int, int, int], bg: tuple[int, int, int]) -> float:
    """Ratio de contraste WCAG 2.1 entre dos colores (1.0–21.0)."""
    l1 = _relative_luminance(fg)
    l2 = _relative_luminance(bg)
    if l1 < l2:
        l1, l2 = l2, l1
    return (l1 + 0.05) / (l2 + 0.05)


def _hex_norm(color: str) -> str:
    """Normaliza un color hexadecimal para comparar (minúsculas, sin espacios)."""
    return color.strip().lower()


def _parse_vars(css: str) -> dict[str, str]:
    """Extrae los tokens `--rag-<nombre>: <valor>;` de un fragmento de CSS."""
    tokens: dict[str, str] = {}
    for match in re.finditer(r"--rag-([\w-]+)\s*:\s*([^;]+);", css):
        tokens[match.group(1)] = match.group(2).strip()
    return tokens


def _css_tokens() -> tuple[dict[str, str], dict[str, str]]:
    """Devuelve (tokens_claro, tokens_oscuro) separando el bloque dark."""
    assert CSS_PATH.is_file(), "falta css/style.css"
    css = CSS_PATH.read_text(encoding="utf-8")
    marker = "@media (prefers-color-scheme: dark)"
    idx = css.find(marker)
    light_css = css[:idx] if idx != -1 else css
    dark_css = css[idx:] if idx != -1 else ""
    return _parse_vars(light_css), _parse_vars(dark_css)


def test_config_values() -> None:
    """RF-07: `.streamlit/config.toml` fija headless, 8501, sin telemetría y tema."""
    assert CONFIG_PATH.is_file(), "falta .streamlit/config.toml"
    data = tomllib.loads(CONFIG_PATH.read_text(encoding="utf-8"))

    server = data["server"]
    assert server["headless"] is True
    assert server["address"] == "0.0.0.0"
    assert server["port"] == 8501

    assert data["browser"]["gatherUsageStats"] is False
    assert data["client"]["showErrorDetails"] == "none"

    theme = data["theme"]
    assert theme["base"] == "light"
    assert theme["font"].lower() == "sans serif"

    light, _ = _css_tokens()
    assert _hex_norm(theme["primaryColor"]) == _hex_norm(light["accent"])
    assert _hex_norm(theme["backgroundColor"]) == _hex_norm(light["bg"])
    assert _hex_norm(theme["secondaryBackgroundColor"]) == _hex_norm(light["surface"])
    assert _hex_norm(theme["textColor"]) == _hex_norm(light["text"])


def test_contrast_tokens() -> None:
    """RF-07/RNF-06: contraste AA (≥4.5:1 normal, ≥3:1 grande) en ambos esquemas."""
    light, dark = _css_tokens()
    for scheme, tokens in (("claro", light), ("oscuro", dark)):
        for fg_name, bg_name in CONTRAST_PAIRS:
            fg = _hex_to_rgb(tokens[fg_name])
            bg = _hex_to_rgb(tokens[bg_name])
            ratio = _contrast_ratio(fg, bg)
            assert ratio >= NORMAL_TEXT_MIN, (
                f"esquema {scheme}: {fg_name} sobre {bg_name} "
                f"ratio {ratio:.2f} < {NORMAL_TEXT_MIN}"
            )


def test_focus_visible() -> None:
    """RNF-06: `css/style.css` define `:focus-visible` con outline visible."""
    css = CSS_PATH.read_text(encoding="utf-8")
    match = re.search(r":focus-visible\s*\{([^}]*)\}", css, re.DOTALL)
    assert match, "css/style.css debe definir :focus-visible"
    block = match.group(1)
    assert "outline" in block, "el foco debe declarar un outline"
    assert re.search(r"outline\s*:\s*(?:none|0|transparent)", block) is None, (
        "el outline no puede ser none/0/transparent"
    )


def test_reduced_motion() -> None:
    """RNF-06: `css/style.css` respeta `prefers-reduced-motion` (sin animaciones)."""
    css = CSS_PATH.read_text(encoding="utf-8")
    assert "@media (prefers-reduced-motion: reduce)" in css, (
        "css/style.css debe declarar prefers-reduced-motion"
    )
    block = css[css.index("@media (prefers-reduced-motion: reduce)") :]
    assert re.search(r"animation-duration\s*:\s*0", block), "animación no reducida"
    assert re.search(r"transition-duration\s*:\s*0", block), "transición no reducida"
    assert re.search(r"animation-iteration-count\s*:\s*1", block), (
        "la animación no se limita a una iteración"
    )


def test_lang() -> None:
    """RNF-06/RNF-11: español (`es`) declarado donde es viable o limitación documentada."""
    config = CONFIG_PATH.read_text(encoding="utf-8")
    app_path = ROOT / "app.py"
    app = app_path.read_text(encoding="utf-8") if app_path.is_file() else ""

    app_declares_es = bool(
        re.search(r'lang\s*=\s*["\']es(-[A-Z]{2})?["\']', app, re.IGNORECASE)
    )
    config_documents = (
        "lang" in config.lower()
        and ("español" in config.lower() or "`es`" in config or '"es"' in config)
    )
    assert app_declares_es or config_documents, (
        "ni app.py declara lang=es ni .streamlit/config.toml documenta la "
        "limitación de idioma"
    )


# --- T-39: objetivos táctiles 44×44 (WCAG 2.5.8 AA / RNF-06) -----------------

# Selectores de controles interactivos de Streamlit que deben declarar ambos
# `min-width: 44px` y `min-height: 44px`.
TOUCH_TARGET_PX = 44
TOUCH_SELECTORS: tuple[str, ...] = (
    # Botones
    "button",
    ".stButton button",
    '[role="button"]',
    # Entradas de texto
    "input",
    "textarea",
    # Controles de formulario
    ".stCheckbox",
    ".stRadio",
    ".stSelectbox",
    ".stSlider",
)

_RULE_RE = re.compile(r"([^{}]+)\{([^{}]*)\}", re.DOTALL)


def _parse_rules(css: str) -> list[tuple[tuple[str, ...], str]]:
    """Extrae (selectores, bloque) de cada regla CSS, ignorando comentarios."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    rules: list[tuple[tuple[str, ...], str]] = []
    for group, block in _RULE_RE.findall(css):
        selectors = tuple(sel.strip() for sel in group.split(",") if sel.strip())
        if selectors:
            rules.append((selectors, block))
    return rules


def _declares_min(block: str, prop: str, min_px: int) -> bool:
    """True si `block` declara `prop` con un valor en px >= `min_px`."""
    match = re.search(rf"{prop}\s*:\s*(\d+(?:\.\d+)?)px", block)
    return match is not None and float(match.group(1)) >= min_px


def test_touch_targets() -> None:
    """RNF-06/RF-07: cada control interactivo declara `min-width: 44px` y
    `min-height: 44px` (objetivo táctil WCAG 2.5.8 AA).

    `css/style.css` es del graphic-designer; este test solo lo inspecciona.
    """
    css = CSS_PATH.read_text(encoding="utf-8")
    rules = _parse_rules(css)

    missing: list[str] = []
    for selector in TOUCH_SELECTORS:
        blocks = [block for sels, block in rules if selector in sels]
        has_width = any(
            _declares_min(block, "min-width", TOUCH_TARGET_PX) for block in blocks
        )
        has_height = any(
            _declares_min(block, "min-height", TOUCH_TARGET_PX) for block in blocks
        )
        if not has_width:
            missing.append(f"{selector} (min-width)")
        if not has_height:
            missing.append(f"{selector} (min-height)")

    assert not missing, (
        "css/style.css debe declarar min-width: 44px y min-height: 44px en "
        "todos los controles interactivos (WCAG 2.5.8 AA / RNF-06). "
        f"Declaraciones ausentes: {missing}"
    )
