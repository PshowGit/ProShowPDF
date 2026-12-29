"""Two panels side by side, stacked when the window is too narrow for both."""
from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QBoxLayout, QWidget

_STACK_BELOW = 960


class Columns(QWidget):
    def __init__(self, left: QWidget, right: QWidget) -> None:
        super().__init__()
        self._panels = (left, right)
        self._layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(24)
        self._layout.addWidget(left, 1)
        self._layout.addWidget(right, 1)

    @property
    def stacked(self) -> bool:
        return self._layout.direction() == QBoxLayout.Direction.TopToBottom

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        # Side by side they would demand both widths, and never get to stack.
        widest = max(panel.minimumSizeHint().width() for panel in self._panels)
        return QSize(widest, super().minimumSizeHint().height())

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        direction = (QBoxLayout.Direction.TopToBottom if event.size().width() < _STACK_BELOW
                     else QBoxLayout.Direction.LeftToRight)
        if direction != self._layout.direction():
            self._layout.setDirection(direction)
            self.updateGeometry()
        super().resizeEvent(event)
