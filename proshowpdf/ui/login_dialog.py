"""Log in to a site by hand, and manage the saved sessions."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QVBoxLayout,
)

from proshowpdf.core.url_utils import is_valid_url, normalize_url

_HELP = (
    "Si apre una finestra del browser dedicata a ProShow PDF. Accedi a mano "
    "(anche con 2FA o CAPTCHA), poi torna qui e premi «Ho effettuato l'accesso» "
    "senza chiudere la finestra.\n"
    "La password non viene letta né salvata. Alcuni provider, come Google, "
    "possono rifiutare l'accesso da un browser automatizzato."
)


def _button(text: str, *, secondary: bool = True) -> QPushButton:
    button = QPushButton(text)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    if secondary:
        button.setObjectName("secondary")
    return button


class LoginDialog(QDialog):
    def __init__(self, controller, url: str = "", parent=None) -> None:
        super().__init__(parent)
        self._controller = controller
        self._url = ""
        self.setWindowTitle("Accedi al sito")
        self.setMinimumWidth(560)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        help_text = QLabel(_HELP)
        help_text.setObjectName("hint")
        help_text.setWordWrap(True)
        layout.addWidget(help_text)

        self._address = QLineEdit(url)
        self._address.setPlaceholderText("Indirizzo della pagina di accesso")
        layout.addWidget(self._address)

        actions = QHBoxLayout()
        self._open_btn = _button("Apri browser", secondary=False)
        self._confirm_btn = _button("Ho effettuato l'accesso", secondary=False)
        self._confirm_btn.setEnabled(False)
        actions.addWidget(self._open_btn)
        actions.addWidget(self._confirm_btn)
        actions.addStretch()
        layout.addLayout(actions)

        self._status = QLabel("")
        self._status.setObjectName("loginStatus")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        title = QLabel("Sessioni salvate")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)
        self._list = QListWidget()
        self._list.setMinimumHeight(110)
        layout.addWidget(self._list)

        bottom = QHBoxLayout()
        self._delete_btn = _button("Elimina sessione")
        close = _button("Chiudi")
        bottom.addWidget(self._delete_btn)
        bottom.addStretch()
        bottom.addWidget(close)
        layout.addLayout(bottom)

        self._open_btn.clicked.connect(self._open)
        self._confirm_btn.clicked.connect(self._confirm)
        self._delete_btn.clicked.connect(self._delete)
        close.clicked.connect(self.reject)
        controller.login_opened.connect(self._on_opened)
        controller.login_saved.connect(self._on_saved)
        controller.login_failed.connect(self._on_failed)
        self._refresh()

    def _say(self, message: str, state: str = "") -> None:
        self._status.setText(message)
        self._status.setProperty("state", state)
        self._status.style().unpolish(self._status)
        self._status.style().polish(self._status)

    def _open(self) -> None:
        url = normalize_url(self._address.text())
        if not is_valid_url(url):
            self._say("Inserisci un indirizzo valido.", "error")
            return
        self._url = url
        self._open_btn.setEnabled(False)
        self._say("Apertura del browser…")
        self._controller.start_login(url)

    def _confirm(self) -> None:
        self._confirm_btn.setEnabled(False)
        self._say("Salvataggio della sessione…")
        self._controller.confirm_login(self._url)

    def _on_opened(self) -> None:
        self._confirm_btn.setEnabled(True)
        self._say("Completa l'accesso nella finestra del browser, poi conferma.")

    def _on_saved(self, site: str, warnings: list) -> None:
        self._open_btn.setEnabled(True)
        self._say("\n".join([f"Sessione salvata per {site}.",
                             *[f"Attenzione: {w}" for w in warnings]]), "done")
        self._refresh()

    def _on_failed(self, message: str) -> None:
        self._open_btn.setEnabled(True)
        self._confirm_btn.setEnabled(False)
        self._say(f"Errore: {message}", "error")

    def _refresh(self) -> None:
        self._list.clear()
        for saved in self._controller.sessions.list():
            item = QListWidgetItem(f"{saved.site}  —  salvata il {saved.saved_at:%d/%m/%Y %H:%M}")
            item.setData(Qt.ItemDataRole.UserRole, saved.site)
            self._list.addItem(item)
        self._delete_btn.setEnabled(self._list.count() > 0)

    def _delete(self) -> None:
        item = self._list.currentItem()
        if item is None:
            self._say("Seleziona la sessione da eliminare.")
            return
        self._controller.sessions.delete(item.data(Qt.ItemDataRole.UserRole))
        self._refresh()

    def reject(self) -> None:  # also reached by Esc and the window's close button
        self._controller.cancel_login()
        super().reject()
