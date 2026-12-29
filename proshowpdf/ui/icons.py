"""Line icons, drawn from the bundled SVG files in whatever colour is needed."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from proshowpdf.ui.theme import ICONS_DIR

NAMES = (
    "import", "trash", "folder", "download", "login", "play", "stop",
    "check", "spinner", "warning", "cross", "clock", "blocked",
    "chevron_right", "chevron_down",
)
# Large enough to stay sharp at 200% scaling; Qt scales it down.
_SIZE = 64


@lru_cache(maxsize=None)
def pixmap(name: str, color: str, size: int = _SIZE) -> QPixmap:
    svg = (ICONS_DIR / f"{name}.svg").read_text(encoding="utf-8")
    renderer = QSvgRenderer(QByteArray(svg.replace("currentColor", color).encode()))
    canvas = QPixmap(size, size)
    canvas.fill(Qt.GlobalColor.transparent)
    painter = QPainter(canvas)
    renderer.render(painter)
    painter.end()
    return canvas


def icon(name: str, color: str) -> QIcon:
    return QIcon(pixmap(name, color))
