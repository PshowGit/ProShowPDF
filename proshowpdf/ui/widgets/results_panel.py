"""End-of-batch summary footer: counts, CSV export, open output folder."""
from __future__ import annotations

import csv
import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QPushButton, QWidget,
)

from proshowpdf.core.models import JobResult, JobStatus

_IDLE_HINT = (
    "<span style='color:#7e8aa8'>I risultati appariranno qui al termine della "
    "conversione.</span>"
)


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


class ResultsPanel(QWidget):
    """Compact footer: a summary line plus open-folder / export-CSV actions."""

    def __init__(self) -> None:
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)

        self._summary = QLabel(_IDLE_HINT)
        self._summary.setWordWrap(True)
        row.addWidget(self._summary, 1)

        self._open_btn = QPushButton("Apri cartella")
        self._open_btn.setObjectName("secondary")
        self._open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._open_btn.clicked.connect(self._open_folder)
        self._export_btn = QPushButton("Esporta errori e avvisi CSV")
        self._export_btn.setObjectName("secondary")
        self._export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._export_btn.clicked.connect(self._export_csv)
        row.addWidget(self._open_btn)
        row.addWidget(self._export_btn)

        self._results: list[JobResult] = []
        self._output_dir = ""
        self.set_enabled(False)

    def set_enabled(self, enabled: bool) -> None:
        self._export_btn.setEnabled(enabled)
        self._open_btn.setEnabled(enabled)
        if not enabled:
            self._summary.setText(_IDLE_HINT)

    def show_results(self, results: list[JobResult], output_dir: str) -> None:
        self._results = results
        self._output_dir = output_dir
        done = sum(1 for r in results if r.status is JobStatus.DONE)
        errors = sum(1 for r in results if r.status is JobStatus.ERROR)
        ok_color = "#8ea2ff" if errors == 0 else "#aeb9e0"
        err_color = "#ff6b6b" if errors else "#7e8aa8"
        done_word = "completata" if done == 1 else "completate"
        err_word = "errore" if errors == 1 else "errori"
        warned = sum(1 for r in results if r.warnings)
        images = sum(r.images_attached for r in results)
        extra = f"&nbsp;&nbsp;·&nbsp;&nbsp;<b>⚠ {warned} con avvisi</b>" if warned else ""
        if images:
            extra += f"&nbsp;&nbsp;·&nbsp;&nbsp;{images} immagini allegate"
        self._summary.setText(
            f"<span style='font-size:15px'>"
            f"<b style='color:{ok_color}'>✓ {done} {done_word}</b>"
            f"&nbsp;&nbsp;·&nbsp;&nbsp;"
            f"<b style='color:{err_color}'>✗ {errors} {err_word}</b>"
            f"&nbsp;&nbsp;·&nbsp;&nbsp;"
            f"<span style='color:#8fb3ac'>{len(results)} totali</span>"
            f"{extra}"
            f"</span>"
        )
        self._export_btn.setEnabled(errors > 0 or warned > 0)
        self._open_btn.setEnabled(True)

    def _export_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Esporta esiti", "esiti.csv", "CSV (*.csv)"
        )
        if path:
            write_outcomes_csv(path, self._results)

    def _open_folder(self) -> None:
        if self._output_dir and Path(self._output_dir).exists():
            os.startfile(self._output_dir)  # noqa: S606 - Windows only
