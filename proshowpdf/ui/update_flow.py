"""GUI side of the in-app update: dialogs, progress and the shutdown handoff.

Network, integrity and process launch live in `proshowpdf.updater`; this module
only asks the user, shows progress and closes the app before the installer runs.
"""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox, QProgressDialog

from proshowpdf import __version__
from proshowpdf.persistence.settings_store import SettingsStore
from proshowpdf.update_checker import ReleaseInfo
from proshowpdf.updater import UpdateCancelled, UpdateError, Updater

log = logging.getLogger(__name__)

_MAX_NOTES_CHARS = 700
_MB = 1024 * 1024


class _DownloadWorker(QThread):
    progress = Signal(int, int)
    succeeded = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, updater: Updater, release: ReleaseInfo, parent=None) -> None:
        super().__init__(parent)
        self._updater = updater
        self._release = release
        self._cancel = threading.Event()

    def request_cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:  # noqa: D401 — QThread entry point
        try:
            path = self._updater.prepare(
                self._release, self.progress.emit, self._cancel.is_set
            )
        except UpdateCancelled:
            self.cancelled.emit()
        except UpdateError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001 — never let a thread crash the app
            log.exception("[UPDATE][ERROR] Unexpected failure while preparing the update")
            self.failed.emit(str(exc))
        else:
            self.succeeded.emit(str(path))


class UpdateFlow(QObject):
    """Offers an update, downloads it, then hands over to the installer.

    Nothing is offered or installed while `is_busy()` is true (a conversion is
    running); the release is kept and offered again via `offer_pending()`.
    """

    def __init__(
        self,
        window: QMainWindow,
        store: SettingsStore,
        is_busy: Callable[[], bool],
        updater: Updater | None = None,
    ) -> None:
        super().__init__(window)
        self._window = window
        self._store = store
        self._is_busy = is_busy
        self._updater = updater or Updater()
        self._pending: ReleaseInfo | None = None
        self._downloading = False
        self._worker: _DownloadWorker | None = None
        self._dialog: QProgressDialog | None = None

    def on_update_available(self, release: ReleaseInfo) -> None:
        if self._store.skipped_version() == release.version:
            log.info("[UPDATE] Version %s was skipped by the user", release.version)
            return
        self._pending = release
        if self._is_busy():
            log.info("[UPDATE] Update %s deferred until the batch ends", release.version)
            return
        self.offer_pending()

    def offer_pending(self) -> None:
        if self._pending is None or self._downloading or self._is_busy():
            return
        release, self._pending = self._pending, None
        self._offer(release)

    def _offer(self, release: ReleaseInfo) -> None:
        installable = self._updater.can_auto_update(release)
        box = QMessageBox(self._window)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Nuova versione disponibile")
        box.setText("È disponibile una nuova versione di ProShowPDF.")
        info = (
            f"Versione installata:  {__version__}\n"
            f"Nuova versione:       {release.version.lstrip('vV')}"
        )
        notes = release.release_notes.strip()
        if notes:
            shown = notes[:_MAX_NOTES_CHARS]
            info += "\n\nNovità:\n" + shown + ("…" if len(notes) > len(shown) else "")
        if not installable:
            info += (
                "\n\nQuesta installazione non supporta l'aggiornamento automatico "
                "(installazione da ZIP): scarica il nuovo setup dalla pagina della release."
                if not self._updater.is_updatable_installation()
                else "\n\nL'aggiornamento automatico non è disponibile per questa release: "
                "scarica il setup dalla pagina della release."
            )
        box.setInformativeText(info)
        primary = box.addButton(
            "Scarica aggiornamento" if installable else "Apri pagina download",
            QMessageBox.ButtonRole.AcceptRole,
        )
        box.addButton("Ricordamelo più tardi", QMessageBox.ButtonRole.RejectRole)
        skip = box.addButton("Salta questa versione", QMessageBox.ButtonRole.ActionRole)
        box.setDefaultButton(primary)
        box.exec()
        clicked = box.clickedButton()
        if clicked is primary:
            if installable:
                self._start_download(release)
            else:
                QDesktopServices.openUrl(QUrl(release.url))
        elif clicked is skip:
            self._store.set_skipped_version(release.version)

    def _start_download(self, release: ReleaseInfo) -> None:
        dialog = QProgressDialog("Download aggiornamento…", "Annulla", 0, release.asset_size,
                                 self._window)
        dialog.setWindowTitle("Download aggiornamento")
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.setMinimumDuration(0)
        dialog.setAutoClose(False)
        dialog.setAutoReset(False)
        dialog.setValue(0)

        worker = _DownloadWorker(self._updater, release, self)
        worker.progress.connect(self._on_progress)
        worker.succeeded.connect(self._on_downloaded)
        worker.failed.connect(self._on_failed)
        worker.cancelled.connect(self._on_cancelled)
        dialog.canceled.connect(worker.request_cancel)
        self._dialog, self._worker, self._downloading = dialog, worker, True
        worker.start()
        dialog.show()

    def _on_progress(self, done: int, total: int) -> None:
        if self._dialog is not None:
            self._dialog.setMaximum(total)
            self._dialog.setValue(done)
            self._dialog.setLabelText(
                f"Download aggiornamento\n\n{done / _MB:.0f} MB / {total / _MB:.0f} MB"
            )

    def _finish_download(self) -> None:
        if self._dialog is not None:
            self._dialog.close()
        if self._worker is not None:
            self._worker.wait()
        self._dialog = self._worker = None
        self._downloading = False

    def _on_failed(self, message: str) -> None:
        self._finish_download()
        log.error("[UPDATE][ERROR] %s", message)
        QMessageBox.warning(
            self._window, "Aggiornamento non riuscito",
            f"{message}\n\nPuoi continuare a usare la versione attuale.",
        )

    def _on_cancelled(self) -> None:
        self._finish_download()
        log.info("[UPDATE] Download cancelled by the user")

    def _on_downloaded(self, path: str) -> None:
        self._finish_download()
        installer = Path(path)
        if self._is_busy():
            QMessageBox.information(
                self._window, "Aggiornamento",
                "Una conversione è in corso: l'aggiornamento verrà proposto di nuovo al termine.",
            )
            return
        self._install(installer)

    def _install(self, installer: Path) -> None:
        # No batch is running here (checked by the caller), so no Chromium is alive:
        # closing the window stops the controller and joins its thread.
        log.info("[UPDATE] Application shutdown started")
        self._window.close()
        try:
            self._updater.launch(installer)
        except UpdateError as exc:
            log.error("[UPDATE][ERROR] %s", exc)
            QMessageBox.critical(
                None, "Aggiornamento non riuscito",
                f"{exc}\n\nProShow PDF verrà riavviato nella versione attuale.",
            )
            self._updater.relaunch_current()
        QApplication.quit()
