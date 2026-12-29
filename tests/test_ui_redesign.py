"""Behaviour of the redesigned window: actions, table, counters, layout."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton

from proshowpdf.bridge.controller import ConversionController
from proshowpdf.core.models import ConversionSettings, JobResult, JobStatus
from proshowpdf.persistence.settings_store import SettingsStore
from proshowpdf.ui.main_window import MainWindow
from proshowpdf.ui.theme import apply_theme
from proshowpdf.ui.widgets.options_panel import OptionsPanel
from proshowpdf.ui.widgets.progress_view import ProgressView
from proshowpdf.ui.widgets.url_input import UrlInput

_URLS = ["https://a.example/uno", "https://a.example/due", "https://a.example/tre"]


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


class _Controller(ConversionController):
    def __init__(self):
        super().__init__()
        self.started = []

    def start(self, urls, settings, custom_filenames=None):
        self.started.append(urls)

    def cancel(self):
        self.cancelled.emit()


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(QMessageBox, "information", lambda *a: None)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: None)
    qs = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    qs.setValue("auto_update_enabled", False)
    qs.setValue("output_dir", str(tmp_path))
    apply_theme(qapp)
    instance = MainWindow(_Controller(), SettingsStore(qs))
    instance._tray = None
    yield instance
    instance.close()
    qapp.setStyleSheet("")


def _settle(qapp):
    for _ in range(10):
        qapp.processEvents()


def _done(index, **extra):
    return JobResult(_URLS[index], index, JobStatus.DONE, output_path="x.pdf", **extra)


def _row(view, row):
    return [view.text_at(row, column) for column in range(view.table.columnCount())]


def test_url_input_counts_and_reports_changes(qapp):
    widget = UrlInput()
    changes = []
    widget.urls_changed.connect(lambda: changes.append(len(widget.urls())))

    widget.set_text("https://a.example\nnon valida")

    assert changes[-1] == 1
    assert "1 URL" in widget.counter_text() and "1 riga da correggere" in widget.counter_text()
    widget.clear()
    assert widget.urls() == [] and changes[-1] == 0


def test_options_are_grouped_and_advanced_ones_fold(qapp):
    panel = OptionsPanel()
    panel.load(ConversionSettings(output_dir="out"))
    panel.show()
    _settle(qapp)
    assert not panel.advanced_visible()
    assert "3 conversioni contemporanee" in panel.summary_text()

    panel.toggle_advanced()
    panel._concurrency.setValue(1)

    assert panel.advanced_visible()
    assert "1 conversione alla volta" in panel.summary_text()
    panel.close()


def test_table_lists_queued_rows_then_their_outcome(qapp):
    view = ProgressView()
    view.prepare(_URLS)
    assert [_row(view, r)[2] for r in range(3)] == ["In coda"] * 3

    view.update(JobResult(_URLS[0], 0, JobStatus.RUNNING), 0, 3)
    view.update(_done(1), 1, 3)
    view.update(JobResult(_URLS[2], 2, JobStatus.ERROR, error_type="navigation",
                          error_message="Pagina non trovata (404)"), 2, 3)

    assert _row(view, 0)[:3] == ["1", _URLS[0], "In corso"]
    assert view.busy_indicator(0).maximum() == 0
    assert _row(view, 1)[2] == "Completato"
    assert view.action_button(1).text() == "Apri PDF"
    assert _row(view, 2)[2:4] == ["Errore", "Pagina non trovata (404)"]
    assert view.action_button(2).text() == "Apri pagina"
    assert view.total_text() == ("2 di 3 URL elaborati", "66%")


def test_start_needs_a_valid_url_and_swaps_with_stop(window):
    assert not window._start_btn.isEnabled() and not window._cancel_btn.isEnabled()

    window._url_input.set_text("\n".join(_URLS))
    assert window._start_btn.isEnabled()
    window._start_btn.click()

    assert window._controller.started == [_URLS]
    assert not window._start_btn.isEnabled() and window._cancel_btn.isEnabled()
    assert not window._clear_btn.isEnabled()
    assert window._progress.table.rowCount() == 3


def test_stopping_marks_unfinished_rows_and_counts_follow_the_list(window):
    window._url_input.set_text("\n".join(_URLS))
    window._start_btn.click()
    window._controller.progress.emit(_done(0, warnings=["2 immagini non scaricate"]), 1, 3)
    window._controller.progress.emit(JobResult(_URLS[1], 1, JobStatus.RUNNING), 1, 3)

    window._cancel_btn.click()

    states = [window._progress.text_at(r, 2) for r in range(3)]
    assert states == ["Completato con avviso", "Annullato", "Annullato"]
    assert window._results.counters() == ["3 URL totali", "1 PDF creato", "1 avviso", "0 errori"]
    assert window._export_btn.isEnabled() and window._folder_btn.isEnabled()
    assert window._start_btn.isEnabled()


def test_clear_empties_the_list_but_keeps_the_options(window):
    window._url_input.set_text(_URLS[0])
    window._options._width.setValue(1600)

    window._clear_btn.click()

    assert window._url_input.urls() == []
    assert window._options._width.value() == 1600
    assert window._progress.table.rowCount() == 0


def test_every_command_appears_once(window):
    labels = [b.text() for b in window.findChildren(QPushButton)]
    labels += [a.text() for a in window.toolbar_buttons()]
    for command in ("Importa elenco", "Svuota", "Apri cartella", "Esporta CSV",
                    "Accedi al sito", "Avvia conversione", "Interrompi", "Sfoglia…"):
        assert labels.count(command) == 1, command


@pytest.mark.parametrize("width, stacked", [(1366, False), (800, True)])
def test_columns_stack_when_the_window_is_narrow(qapp, window, width, stacked):
    window.show()
    window.resize(width, 700)
    _settle(qapp)

    assert window._columns.stacked is stacked


def test_fits_a_1366x768_screen_with_the_taskbar(qapp, window):
    window.show()
    window.resize(1366, 697)
    _settle(qapp)

    assert window.height() == 697
    assert window._start_btn.isVisible()
    bottom = window._start_btn.mapTo(window, window._start_btn.rect().bottomLeft()).y()
    assert bottom < window.height()


def _painted_cell_widgets(view):
    """Widgets still drawn inside the table, whether or not a cell owns them."""
    viewport = view.table.viewport()
    return [w for w in viewport.children()
            if w.isWidgetType() and not w.isHidden() and w is not view._empty]


def test_replaced_row_widgets_are_not_left_on_screen(qapp):
    view = ProgressView()
    view.show()
    view.prepare(_URLS[:1])
    view.update(JobResult(_URLS[0], 0, JobStatus.RUNNING), 0, 1)
    view.update(_done(0), 1, 1)
    view.update(_done(0), 1, 1)

    assert len(_painted_cell_widgets(view)) == 1
    view.reset(0)
    assert _painted_cell_widgets(view) == []
    view.close()


def test_url_column_gets_more_room_than_details(qapp):
    view = ProgressView()
    view.resize(1300, 300)
    view.show()
    _settle(qapp)

    assert view.table.columnWidth(1) > view.table.columnWidth(3) * 1.3
    view.close()


def test_toolbar_never_cuts_its_labels(qapp, window):
    window.show()
    for width in (640, 800, 900, 1366):
        window.resize(width, 700)
        _settle(qapp)
        for button in window.toolbar_buttons():
            if button.toolButtonStyle().name == "ToolButtonTextBesideIcon":
                assert button.width() >= button.sizeHint().width(), (width, button.text())


def test_the_logo_is_at_the_top_left(qapp, window):
    window.show()
    window.resize(1366, 700)
    _settle(qapp)
    logo = window.findChild(QLabel, "logo")

    assert logo is not None and not logo.pixmap().isNull()
    assert logo.mapTo(window, logo.rect().topLeft()).x() < 30
    assert logo.geometry().right() < window.toolbar_buttons()[0].geometry().left()
