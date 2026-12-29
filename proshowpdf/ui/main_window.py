"""Main window: assembles widgets and wires controller signals."""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
    QPushButton, QScrollArea, QSystemTrayIcon, QToolButton, QVBoxLayout, QWidget,
)

from proshowpdf import __version__
from proshowpdf.bridge.controller import ConversionController
from proshowpdf.core.models import JobResult, JobStatus
from proshowpdf.persistence.settings_store import SettingsStore
from proshowpdf.update_checker import UpdateChecker
from proshowpdf.ui.icons import icon
from proshowpdf.ui.login_dialog import LoginDialog
from proshowpdf.ui.theme import color
from proshowpdf.ui.update_flow import UpdateFlow
from proshowpdf.ui.user_environment import with_user_environment
from proshowpdf.ui.widgets.card import Card
from proshowpdf.ui.widgets.columns import Columns
from proshowpdf.ui.widgets.options_panel import OptionsPanel
from proshowpdf.ui.widgets.output_picker import OutputPicker
from proshowpdf.ui.widgets.progress_view import ProgressView
from proshowpdf.ui.widgets.results_panel import ResultsPanel
from proshowpdf.ui.widgets.toolbar import Toolbar
from proshowpdf.ui.widgets.url_input import UrlInput

log = logging.getLogger(__name__)

_RESOURCES = Path(__file__).parent.parent / "resources"


def _heading(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("heading")
    return label


class MainWindow(QMainWindow):
    def __init__(self, controller: ConversionController, store: SettingsStore) -> None:
        super().__init__()
        self._controller = controller
        self._store = store
        self._running = False
        self.setWindowTitle(f"ProShow PDF v{__version__}")
        icon_path = _RESOURCES / "ProShowPDF.ico"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.resize(min(1366, screen.width()), min(880, screen.height() - 40))
        self.setMinimumSize(640, 480)

        self._url_input = UrlInput()
        self._output_picker = OutputPicker()
        self._options = OptionsPanel(self._output_picker)
        self._progress = ProgressView()
        self._results = ResultsPanel()

        default_out = str(Path.home() / "Documents")
        initial = store.load_settings(default_out)
        self._options.load(initial)
        self._initial_dir = initial.output_dir

        central = QWidget()
        central.setObjectName("page")
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._toolbar = self._build_toolbar()
        root.addWidget(self._toolbar)
        root.addWidget(self._build_content(), 1)
        root.addWidget(self._build_actions())
        root.addWidget(self._results)
        self.setCentralWidget(central)

        self._tray = self._build_tray()
        self._wire_signals(controller)

        # Check GitHub for a newer release in the background; silent if offline
        # or up to date.
        self._update_flow = UpdateFlow(self, store, is_busy=lambda: self._running)
        self._update_checker: UpdateChecker | None = None
        if store.auto_update_enabled():
            self._update_checker = UpdateChecker()
            self._update_checker.update_available.connect(
                self._update_flow.on_update_available
            )
            self._update_checker.start()

    # ---- Layout builders --------------------------------------------------
    def _build_toolbar(self) -> Toolbar:
        bar = Toolbar()
        bar.add_logo(str(_RESOURCES / "ProShowPDF.ico"))
        self._import_btn = bar.add_button(
            "Importa elenco", "import", "Carica gli URL da un file TXT, CSV, XLSX o XLS")
        self._clear_btn = bar.add_button(
            "Svuota", "trash", "Svuota l'elenco e i risultati; le opzioni restano")
        bar.add_separator()
        self._folder_btn = bar.add_button(
            "Apri cartella", "folder", "Apre la cartella di destinazione")
        self._export_btn = bar.add_button(
            "Esporta CSV", "download", "Salva in CSV gli errori e gli avvisi")
        bar.add_separator()
        self._login_btn = bar.add_button(
            "Accedi al sito", "login", "Accedi a un sito per convertire le pagine riservate")
        bar.add_stretch()
        return bar

    def _build_content(self) -> QScrollArea:
        left = QWidget()
        source = QVBoxLayout(left)
        source.setContentsMargins(0, 0, 0, 0)
        source.addWidget(_heading("Sorgente URL"))
        source.addWidget(self._url_input, 1)

        right = QWidget()
        options = QVBoxLayout(right)
        options.setContentsMargins(0, 0, 0, 0)
        options.addWidget(_heading("Opzioni di conversione"))
        card = Card()
        card.add(self._options)
        options.addWidget(card, 1)

        page = QWidget()
        page.setObjectName("page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 12, 16, 4)
        layout.setSpacing(8)
        self._columns = Columns(left, right)
        layout.addWidget(self._columns)
        layout.addSpacing(6)
        layout.addWidget(_heading("Avanzamento e risultati"))
        layout.addWidget(self._progress, 1)

        # Scrolls on small screens: squeezed layouts would overlap the controls.
        scroll = QScrollArea()
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        return scroll

    def _build_actions(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("actionBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 8, 16, 10)
        row.setSpacing(12)
        self._start_btn = QPushButton("Avvia conversione")
        self._start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn = QPushButton("Interrompi")
        self._cancel_btn.setObjectName("danger")
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.setEnabled(False)
        row.addWidget(self._start_btn)
        row.addWidget(self._cancel_btn)
        row.addWidget(self._progress.total_panel, 1)
        self._update_action_icons()
        return bar

    def toolbar_buttons(self) -> list[QToolButton]:
        return self._toolbar.buttons

    def _build_tray(self) -> QSystemTrayIcon | None:
        """A tray icon used to pop completion toasts; None if unavailable."""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        tray = QSystemTrayIcon(self.windowIcon(), self)
        tray.setToolTip("ProShow PDF")
        tray.show()
        return tray

    def _notify(self, title: str, message: str) -> None:
        """Alert the user that the batch ended, even if the app is in the
        background: a system toast plus a taskbar flash and a sound."""
        if self._tray is not None:
            self._tray.showMessage(
                title, message, QSystemTrayIcon.MessageIcon.Information, 6000
            )
        app = QApplication.instance()
        if app is not None:
            app.alert(self, 0)  # flash the taskbar entry when not focused
            app.beep()

    def _wire_signals(self, controller: ConversionController) -> None:
        self._start_btn.clicked.connect(self._on_start)
        self._cancel_btn.clicked.connect(self._controller.cancel)
        self._import_btn.clicked.connect(self._url_input.import_file)
        self._clear_btn.clicked.connect(self._on_clear)
        self._folder_btn.clicked.connect(
            lambda: self._results.open_folder(self._output_picker.path()))
        self._export_btn.clicked.connect(self._results.export_csv)
        self._login_btn.clicked.connect(self._on_login)
        self._url_input.urls_changed.connect(self._on_urls_changed)
        self._output_picker.path_changed.connect(self._on_output_changed)
        self._results.export_changed.connect(self._export_btn.setEnabled)
        controller.progress.connect(self._on_progress)
        controller.finished.connect(self._on_finished)
        controller.failed.connect(self._on_failed)
        controller.cancelled.connect(self._on_cancelled)
        self._export_btn.setEnabled(False)
        self._output_picker.set_path(self._initial_dir)
        self._on_urls_changed()

    # ---- Slots ------------------------------------------------------------
    def _on_urls_changed(self) -> None:
        count = len(self._url_input.urls())
        self._start_btn.setEnabled(count > 0 and not self._running)
        # Once a batch is listed, the counters describe that batch.
        if not self._progress.table.rowCount():
            self._results.set_total(count)

    def _on_output_changed(self, path: str) -> None:
        self._folder_btn.setEnabled(bool(path) and Path(path).is_dir())

    def _on_start(self) -> None:
        urls = self._url_input.urls()
        if not urls:
            QMessageBox.warning(self, "Nessun URL", "Inserisci almeno un URL valido.")
            return
        settings = self._options.to_settings(self._output_picker.path())
        if not settings.output_dir or not Path(settings.output_dir).is_dir():
            QMessageBox.warning(self, "Output", "Seleziona una cartella di output valida.")
            return
        self._store.save_settings(settings)
        self._results.set_enabled(False)
        self._results.set_total(len(urls))
        self._progress.prepare(urls)
        self._set_running(True)
        self._results.set_message("Conversione in corso")
        custom_filenames = self._url_input.custom_filenames()
        self._controller.start(urls, with_user_environment(settings), custom_filenames)

    def _set_running(self, running: bool) -> None:
        self._running = running
        self._start_btn.setEnabled(not running and bool(self._url_input.urls()))
        self._cancel_btn.setEnabled(running)
        self._clear_btn.setEnabled(not running)

    def _on_progress(self, result: JobResult, completed: int, total: int) -> None:
        self._progress.update(result, completed, total)
        self._results.record(result)

    def _on_finished(self, results: list[JobResult]) -> None:
        self._set_running(False)
        self._results.show_results(results, self._output_picker.path())
        self._results.set_message("Conversione completata")
        done = sum(1 for r in results if r.status is JobStatus.DONE)
        errors = sum(1 for r in results if r.status is JobStatus.ERROR)
        self._notify(
            "Conversione completata",
            f"{done} completate · {errors} errori · {len(results)} totali",
        )
        self._update_flow.offer_pending()

    def _on_failed(self, message: str) -> None:
        self._set_running(False)
        self._progress.mark_unfinished_cancelled()
        self._results.set_message("Conversione fallita")
        self._notify("Conversione fallita", message)
        QMessageBox.critical(self, "Errore", message)
        self._update_flow.offer_pending()

    def _on_cancelled(self) -> None:
        self._set_running(False)
        self._progress.mark_unfinished_cancelled()
        self._results.set_message("Conversione interrotta")
        self._notify("Conversione annullata", "Batch annullato.")
        QMessageBox.information(self, "Annullato", "Batch annullato.")
        self._update_flow.offer_pending()

    def _on_login(self) -> None:
        urls = self._url_input.urls()
        dialog = LoginDialog(self._controller, urls[0] if urls else "", self)
        dialog.exec()
        dialog.deleteLater()

    def _on_clear(self) -> None:
        """Empty the list and the results; options and folder stay as they are."""
        self._progress.reset(0)
        self._results.set_enabled(False)
        self._results.set_message("Pronto")
        self._url_input.clear()
        self._results.set_total(0)

    def _update_action_icons(self) -> None:
        self._start_btn.setIcon(icon("play", "#FFFFFF"))
        self._cancel_btn.setIcon(icon("stop", color("error")))

    def closeEvent(self, event) -> None:  # noqa: N802 — Qt override
        self._controller.shutdown()
        if self._update_checker is not None and self._update_checker.isRunning():
            self._update_checker.wait(2000)
        super().closeEvent(event)
