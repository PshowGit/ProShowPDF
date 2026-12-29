"""Status bar: state of the program, counters of the batch, CSV export."""
from __future__ import annotations

import csv
import os
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLabel

from proshowpdf.core.models import JobResult, JobStatus


def write_outcomes_csv(path: str | Path, results: list[JobResult]) -> None:
    """One row per error and per warning."""
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["url", "error_type", "message", "timestamp"])
        for r in results:
            ts = r.timestamp.strftime("%Y-%m-%d %H:%M:%S")
            if r.status is JobStatus.ERROR:
                writer.writerow([r.url, r.error_type, r.error_message, ts])
            for warning in r.warnings:
                writer.writerow([r.url, "avviso", warning, ts])


def _count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


class ResultsPanel(QFrame):
    """Keeps the outcomes of the batch and shows their totals."""

    export_changed = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("statusBar")
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 5, 16, 5)
        row.setSpacing(0)
        self._message = QLabel("Pronto")
        row.addWidget(self._message, 1)
        self._labels: list[QLabel] = []
        for position in range(5):
            if position:
                row.addSpacing(12)
                line = QFrame()
                line.setObjectName("separator")
                line.setFixedSize(1, 14)
                line.setProperty("before", position)
                row.addWidget(line)
                row.addSpacing(12)
            label = QLabel()
            row.addWidget(label)
            self._labels.append(label)

        self._results: dict[int, JobResult] = {}
        self._total = 0
        self._refresh()

    def set_message(self, message: str) -> None:
        self._message.setText(message)

    def set_total(self, total: int) -> None:
        self._total = total
        self._refresh()

    def set_enabled(self, enabled: bool) -> None:
        """Disabling forgets the previous batch."""
        if not enabled:
            self._results.clear()
            self._refresh()

    def record(self, result: JobResult) -> None:
        self._results[result.index] = result
        self._refresh()

    def show_results(self, results: list[JobResult], output_dir: str) -> None:
        self._results = {r.index: r for r in results}
        self._total = len(results)
        self._refresh()

    def counters(self) -> list[str]:
        return [label.text() for label in self._labels if label.text()]

    def can_export(self) -> bool:
        return any(r.status is JobStatus.ERROR or r.warnings for r in self._results.values())

    def export_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Esporta esiti", "esiti.csv", "CSV (*.csv)"
        )
        if path:
            write_outcomes_csv(path, [self._results[i] for i in sorted(self._results)])

    def open_folder(self, directory: str) -> None:
        if directory and Path(directory).is_dir():
            os.startfile(directory)  # noqa: S606 - Windows only

    def _refresh(self) -> None:
        results = self._results.values()
        done = sum(1 for r in results if r.status is JobStatus.DONE)
        warned = sum(1 for r in results if r.status is JobStatus.DONE and r.warnings)
        errors = sum(1 for r in results if r.status is JobStatus.ERROR)
        images = sum(r.images_attached for r in results)
        texts = [
            _count(self._total, "URL totale", "URL totali"),
            _count(done, "PDF creato", "PDF creati"),
            _count(warned, "avviso", "avvisi"),
            _count(errors, "errore", "errori"),
            _count(images, "immagine allegata", "immagini allegate") if images else "",
        ]
        for label, text in zip(self._labels, texts):
            label.setText(text)
            label.setVisible(bool(text))
        for line in self.findChildren(QFrame, "separator"):
            line.setVisible(bool(texts[line.property("before")]))
        self.export_changed.emit(self.can_export())
