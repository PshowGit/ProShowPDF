"""One light theme: colours in one place, readable, whatever Windows prefers."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from proshowpdf.ui import icons, theme

_QSS = Path(theme.__file__).parent.parent / "resources" / "qss"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _luminance(color: str) -> float:
    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def _contrast(a: str, b: str) -> float:
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("text", ["text", "muted", "done", "warning", "error"])
def test_text_colours_are_readable(text):
    for background in ("window", "surface", "row_alt"):
        assert _contrast(theme.COLORS[text], theme.COLORS[background]) >= 4.5, background


def test_every_placeholder_is_filled_and_margin_shorthand_is_not_used(qapp):
    theme.apply_theme(qapp)
    css = qapp.styleSheet()
    qapp.setStyleSheet("")

    assert "__" not in css
    assert "margin:" not in (_QSS / "light.qss").read_text(encoding="utf-8")


def test_a_dark_system_palette_is_replaced_by_the_light_one(qapp):
    dark = QPalette()
    for role in (QPalette.ColorRole.Window, QPalette.ColorRole.Base):
        dark.setColor(role, QColor("#202020"))
    qapp.setPalette(dark)

    theme.apply_theme(qapp)
    qapp.setStyleSheet("")

    assert qapp.palette().color(QPalette.ColorRole.Window).name() == "#f3f3f3"
    assert qapp.palette().color(QPalette.ColorRole.Base).name() == "#ffffff"
    assert qapp.palette().color(QPalette.ColorRole.Text).name() == "#1b1b1b"


@pytest.mark.parametrize("icon_name", icons.NAMES)
def test_every_icon_renders(qapp, icon_name):
    image = icons.icon(icon_name, "#000000").pixmap(40, 40).toImage()

    assert any(image.pixelColor(x, y).alpha() > 0
               for x in range(image.width()) for y in range(image.height()))
