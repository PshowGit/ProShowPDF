"""The results table, one row per URL, and the overall progress of the batch."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QModelIndex, QObject, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QProgressBar, QPushButton,
    QStyledItemDelegate, QStyleOptionViewItem, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from proshowpdf.core.models import JobResult, JobStatus
from proshowpdf.ui.icons import icon
from proshowpdf.ui.theme import color

_NUMBER, _URL, _STATE, _DETAILS, _ACTION = range(5)
_HEADERS = ("N.", "URL", "Stato", "Dettagli", "Azioni")
_ROW_HEIGHT = 36
_PAYLOAD = Qt.ItemDataRole.UserRole

# status -> (label, icon, palette colour)
_STATES: dict[JobStatus, tuple[str, str, str]] = {
    JobStatus.QUEUED: ("In coda", "clock", "muted"),
    JobStatus.RUNNING: ("In corso", "spinner", "accent"),
    JobStatus.DONE: ("Completato", "check", "done"),
    JobStatus.ERROR: ("Errore", "cross", "error"),
    JobStatus.CANCELLED: ("Annullato", "blocked", "muted"),
}
_WARNED = ("Completato con avviso", "warning", "warning")


class _SingleLine(QStyledItemDelegate):
    """Long addresses are cut with "…" while the other columns still wrap."""

    def initStyleOption(self, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # noqa: N802
        super().initStyleOption(option, index)
        option.features &= ~QStyleOptionViewItem.ViewItemFeature.WrapText


def _centred(widget: QWidget, stretch_after: bool = True) -> QWidget:
    box = QWidget()
    box.setObjectName("plain")
    row = QHBoxLayout(box)
    row.setContentsMargins(8, 2, 8, 2)
    row.addWidget(widget)
    if stretch_after:
        row.addStretch()
    return box


class ProgressView(QWidget):
    """Shows the live status of each URL; `total_panel` summarises the batch."""

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.table = QTableWidget(0, len(_HEADERS))
        self.table.setObjectName("results")
        self.table.setHorizontalHeaderLabels(_HEADERS)
        self.table.setAccessibleName("Avanzamento e risultati")
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(_ROW_HEIGHT)
        self.table.verticalHeader().setMinimumSectionSize(_ROW_HEIGHT)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(True)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setMinimumHeight(180)
        self.table.setItemDelegateForColumn(_URL, _SingleLine(self.table))
        header = self.table.horizontalHeader()
        header.setHighlightSections(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for column, width in ((_NUMBER, 52), (_STATE, 215), (_ACTION, 140)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(column, width)
        header.setSectionResizeMode(_URL, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(_DETAILS, QHeaderView.ResizeMode.Stretch)
        header.sectionResized.connect(lambda *_: self.table.resizeRowsToContents())
        self.table.cellActivated.connect(lambda row, _column: self._open(row))
        layout.addWidget(self.table)

        self._empty = QLabel("Le conversioni appariranno qui.", self.table.viewport())
        self._empty.setObjectName("emptyState")
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.table.viewport().installEventFilter(self)

        self.total_panel = QWidget()
        total = QVBoxLayout(self.total_panel)
        total.setContentsMargins(0, 0, 0, 0)
        total.setSpacing(4)
        line = QHBoxLayout()
        self._total_label = QLabel()
        self._percent = QLabel()
        self._percent.setObjectName("percent")
        line.addWidget(self._total_label, 1)
        line.addWidget(self._percent)
        total.addLayout(line)
        self._bar = QProgressBar()
        self._bar.setTextVisible(False)
        total.addWidget(self._bar)

        self._rows: dict[int, int] = {}
        self._results: dict[int, JobResult] = {}
        self._buttons: dict[int, QPushButton] = {}
        self._busy: dict[int, QProgressBar] = {}
        self.reset(0)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize:
            self._empty.setGeometry(self.table.viewport().rect())
            fixed = sum(self.table.columnWidth(c) for c in (_NUMBER, _STATE, _ACTION))
            shared = self.table.viewport().width() - fixed
            self.table.setColumnWidth(_URL, max(160, shared * 3 // 5))
        return super().eventFilter(watched, event)

    def reset(self, total: int) -> None:
        for row in range(self.table.rowCount()):
            for column in (_DETAILS, _ACTION):
                self._drop_widget(row, column)
        self.table.setRowCount(0)
        self._rows.clear()
        self._results.clear()
        self._buttons.clear()
        self._busy.clear()
        self._empty.setVisible(True)
        self._set_total(0, total)

    def prepare(self, urls: list[str]) -> None:
        """List every URL of a batch as queued, before any of them starts."""
        self.reset(len(urls))
        for index, url in enumerate(urls):
            self._show(JobResult(url, index, JobStatus.QUEUED))

    def update(self, result: JobResult, completed: int, total: int) -> None:
        self._show(result)
        self._set_total(completed, total)

    def mark_unfinished_cancelled(self) -> None:
        """The controller reports nothing per row when a batch is stopped."""
        for result in list(self._results.values()):
            if result.status in (JobStatus.QUEUED, JobStatus.RUNNING):
                self._show(JobResult(result.url, result.index, JobStatus.CANCELLED))

    def text_at(self, row: int, column: int) -> str:
        item = self.table.item(row, column)
        return item.text() if item else ""

    def action_button(self, row: int) -> QPushButton | None:
        return self._buttons.get(row)

    def busy_indicator(self, row: int) -> QProgressBar | None:
        return self._busy.get(row)

    def total_text(self) -> tuple[str, str]:
        return self._total_label.text(), self._percent.text()

    def _set_total(self, completed: int, total: int) -> None:
        self._bar.setRange(0, max(total, 1))
        self._bar.setValue(completed)
        if total:
            self._total_label.setText(f"{completed} di {total} URL elaborati")
            self._percent.setText(f"{completed * 100 // total}%")
        else:
            self._total_label.setText("Nessuna conversione avviata")
            self._percent.setText("")

    def _item(self, row: int, column: int, text: str, tooltip: str = "") -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        item.setToolTip(tooltip)
        self.table.setItem(row, column, item)
        return item

    def _show(self, result: JobResult) -> None:
        row = self._rows.get(result.index)
        if row is None:
            row = self._rows[result.index] = self.table.rowCount()
            self.table.insertRow(row)
            self._empty.setVisible(False)
        self._results[result.index] = result

        warned = result.status is JobStatus.DONE and result.warnings
        label, symbol, tone = _WARNED if warned else _STATES[result.status]
        self._item(row, _NUMBER, str(result.index + 1))
        url = self._item(row, _URL, result.url, result.url)
        font = QFont("Consolas")
        font.setPixelSize(13)
        url.setFont(font)
        url.setData(_PAYLOAD, result.index)
        self._item(row, _STATE, label).setIcon(icon(symbol, color(tone)))

        details, tooltip = self._details(result)
        self._item(row, _DETAILS, details, tooltip)
        self._set_busy(row, result.status is JobStatus.RUNNING)
        self._set_action(row, result)
        self.table.resizeRowToContents(row)

    @staticmethod
    def _details(result: JobResult) -> tuple[str, str]:
        if result.status is JobStatus.ERROR:
            message = result.error_message or ""
            return message, f"{result.error_type}: {message}"
        lines = list(result.warnings)
        if result.images_attached or result.images_gallery:
            counts = f"Immagini allegate: {result.images_attached}"
            if result.images_gallery:
                counts += f" · in galleria: {result.images_gallery}"
            lines.append(counts)
        text = "\n".join(lines)
        return text, text

    def _set_busy(self, row: int, running: bool) -> None:
        if not running:
            if self._busy.pop(row, None) is not None:
                self._drop_widget(row, _DETAILS)
        elif row not in self._busy:
            # The controller reports no phases, so no percentage is shown.
            bar = QProgressBar()
            bar.setRange(0, 0)
            bar.setTextVisible(False)
            bar.setFixedWidth(160)
            bar.setAccessibleName("Conversione in corso")
            self._busy[row] = bar
            self.table.setCellWidget(row, _DETAILS, _centred(bar))

    def _set_action(self, row: int, result: JobResult) -> None:
        if result.status is JobStatus.DONE and result.output_path:
            text = "Apri PDF"
        elif result.status is JobStatus.ERROR:
            text = "Apri pagina"
        else:
            text = ""
        current = self._buttons.get(row)
        if current is not None and current.text() == text:
            return
        if self._buttons.pop(row, None) is not None:
            self._drop_widget(row, _ACTION)
        if not text:
            return
        button = QPushButton(text)
        button.setObjectName("secondary")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolTip("Apre il PDF" if text == "Apri PDF"
                          else "Apre l'URL nel browser per capire il problema")
        button.clicked.connect(lambda _checked=False, r=row: self._open(r))
        self._buttons[row] = button
        self.table.setCellWidget(row, _ACTION, _centred(button))

    def _drop_widget(self, row: int, column: int) -> None:
        widget = self.table.cellWidget(row, column)
        if widget is not None:
            # Qt deletes it later and keeps painting it until then.
            widget.hide()
            self.table.removeCellWidget(row, column)

    def _open(self, row: int) -> None:
        item = self.table.item(row, _URL)
        if item is None:
            return
        result = self._results[item.data(_PAYLOAD)]
        if result.status is JobStatus.DONE and result.output_path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(result.output_path))
        elif result.status is JobStatus.ERROR:
            QDesktopServices.openUrl(QUrl(result.url))
