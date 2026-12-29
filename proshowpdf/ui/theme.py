"""The one, light, theme: its colours, its stylesheet and the matching palette."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

_RESOURCES = Path(__file__).parent.parent / "resources"
ICONS_DIR = _RESOURCES / "icons"

# The only definition of the colours and measures: light.qss refers to them as
# __NAME__, and code that paints by hand asks `color()`.
COLORS: dict[str, str] = {
    "window": "#F3F3F3",
    "surface": "#FFFFFF",
    "row_alt": "#F8F8F8",
    "text": "#1B1B1B",
    "muted": "#5C5C5C",
    "border": "#D6D6D6",
    "border_strong": "#8A8A8A",
    "accent": "#0B6BCB",
    "accent_hover": "#0A60B6",
    "accent_pressed": "#09549F",
    "done": "#107C41",
    "warning": "#9A5200",
    "error": "#C42B1C",
    "hover": "#EAEAEA",
    "pressed": "#E0E0E0",
    "selection": "#E5F0FA",
    "track": "#DFE3E8",
    "disabled": "#E4E4E4",
    "disabled_text": "#8A8A8A",
    "radius": "4px",
}


def color(name: str) -> str:
    return COLORS[name]


def _palette() -> QPalette:
    palette = QPalette()
    for role, name in (
        (QPalette.ColorRole.Window, "window"),
        (QPalette.ColorRole.Base, "surface"),
        (QPalette.ColorRole.AlternateBase, "row_alt"),
        (QPalette.ColorRole.Button, "surface"),
        (QPalette.ColorRole.ToolTipBase, "surface"),
        (QPalette.ColorRole.WindowText, "text"),
        (QPalette.ColorRole.Text, "text"),
        (QPalette.ColorRole.ButtonText, "text"),
        (QPalette.ColorRole.ToolTipText, "text"),
        (QPalette.ColorRole.PlaceholderText, "muted"),
        (QPalette.ColorRole.Highlight, "accent"),
    ):
        palette.setColor(role, QColor(COLORS[name]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    return palette


def apply_theme(app: QApplication) -> None:
    """Make the whole application light, even when Windows is in dark mode.

    Parts the stylesheet does not reach (context menus, plain containers) take
    their colours from the style and palette, hence both are set too.

    QSS loaded from a string resolves ``url()`` paths against the working
    directory, so the ``__ICONS__`` token is replaced with an absolute,
    forward-slash path to the bundled icons before the sheet is applied.
    """
    app.setStyle("Fusion")
    app.setPalette(_palette())
    css = (_RESOURCES / "qss" / "light.qss").read_text(encoding="utf-8")
    css = css.replace("__ICONS__", ICONS_DIR.as_posix())
    for name, value in COLORS.items():
        css = css.replace(f"__{name.upper()}__", value)
    app.setStyleSheet(css)
