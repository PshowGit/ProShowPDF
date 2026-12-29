"""Warnings and image counts must be visible, not only logged."""
import csv
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from proshowpdf.core.models import JobResult, JobStatus
from proshowpdf.ui.widgets.progress_view import ProgressView
from proshowpdf.ui.widgets.results_panel import ResultsPanel, write_outcomes_csv


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _done(**extra):
    return JobResult("https://x.com", 0, JobStatus.DONE, output_path="x.pdf", **extra)


def test_progress_row_shows_warnings(qapp):
    view = ProgressView()
    view.reset(1)

    view.update(_done(warnings=["primo avviso", "secondo"]), 1, 1)

    assert view.text_at(0, 2) == "Completato con avviso"
    assert "primo avviso" in view.text_at(0, 3) and "secondo" in view.text_at(0, 3)
    assert "secondo" in view.table.item(0, 3).toolTip()


def test_summary_counts_pages_with_warnings_and_enables_export(qapp):
    panel = ResultsPanel()

    results = [_done(warnings=["attenzione"]), _done()]
    results[1].index = 1

    panel.show_results(results, "")

    assert "1 avviso" in panel.counters()
    assert panel.can_export()


def test_csv_lists_errors_and_warnings(tmp_path):
    error = JobResult("https://y.com", 1, JobStatus.ERROR,
                      error_type="blocked", error_message="rifiutata")
    path = tmp_path / "o.csv"

    write_outcomes_csv(path, [_done(warnings=["a", "b"]), error, _done()])

    rows = list(csv.reader(path.open(encoding="utf-8")))[1:]
    assert [(r[0], r[1], r[2]) for r in rows] == [
        ("https://x.com", "avviso", "a"),
        ("https://x.com", "avviso", "b"),
        ("https://y.com", "blocked", "rifiutata"),
    ]


def test_progress_row_shows_gallery_and_attached_counts(qapp):
    view = ProgressView()
    view.reset(1)

    view.update(_done(images_attached=7, images_gallery=6), 1, 1)

    text = view.text_at(0, 3)
    assert "allegate: 7" in text and "in galleria: 6" in text
