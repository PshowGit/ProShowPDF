"""Top bar of icon+text commands."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QResizeEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton

from proshowpdf.ui.icons import icon
from proshowpdf.ui.theme import color


class Toolbar(QFrame):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("toolbar")
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(10, 6, 10, 6)
        self._row.setSpacing(4)
        self.buttons: list[QToolButton] = []

    def add_logo(self, path: str) -> None:
        logo = QLabel()
        logo.setObjectName("logo")
        logo.setPixmap(QIcon(path).pixmap(QSize(28, 28), self.devicePixelRatioF()))
        logo.setAccessibleName("ProShow PDF")
        self._row.addWidget(logo)
        self._row.addSpacing(8)

    def add_button(self, text: str, icon_name: str, tooltip: str) -> QToolButton:
        button = QToolButton()
        button.setObjectName("tool")
        button.setText(text)
        button.setToolTip(tooltip)
        button.setAccessibleName(text)
        button.setIcon(icon(icon_name, color("text")))
        button.setIconSize(QSize(18, 18))
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._row.addWidget(button)
        self.buttons.append(button)
        return button

    def add_separator(self) -> None:
        line = QFrame()
        line.setObjectName("separator")
        line.setFixedSize(1, 24)
        self._row.addSpacing(6)
        self._row.addWidget(line)
        self._row.addSpacing(6)

    def add_stretch(self) -> None:
        self._row.addStretch()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(320, super().minimumSizeHint().height())

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        # Measured, not a fixed breakpoint: label widths follow font and scaling.
        self._set_style(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        if event.size().width() < self._needed_width():
            self._set_style(Qt.ToolButtonStyle.ToolButtonIconOnly)
        super().resizeEvent(event)

    def _set_style(self, style: Qt.ToolButtonStyle) -> None:
        for button in self.buttons:
            button.setToolButtonStyle(style)

    def _needed_width(self) -> int:
        margins = self._row.contentsMargins()
        width = margins.left() + margins.right()
        for index in range(self._row.count()):
            item = self._row.itemAt(index)
            width += item.widget().sizeHint().width() if item.widget() else item.minimumSize().width()
        return width + self._row.spacing() * (self._row.count() - 1)
