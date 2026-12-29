"""Conversion options: width, concurrency, timeout, retries, conflict, cookies.

The output directory lives in a separate OutputPicker, so to_settings() takes it
as an argument.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
    QSpinBox, QVBoxLayout, QWidget,
)

from proshowpdf.core.models import ConflictPolicy, ConversionSettings
from proshowpdf.ui.icons import icon
from proshowpdf.ui.theme import color


# (ConversionSettings field, label, tooltip)
TOGGLES: list[tuple[str, str, str]] = [
    ("expand_hidden", "Espandi tab e sezioni nascoste",
     "Apre tab, accordion, testi troncati e riquadri a scorrimento"),
    ("product_only", "Solo prodotto",
     "Sulle schede prodotto toglie menu, piè di pagina, pubblicità, correlati e recensioni"),
    ("attach_images", "Allega immagini e gallerie al PDF",
     "Aggiunge in coda al PDF le immagini del contenuto, una per pagina"),
    ("handle_cookie_banners", "Chiudi banner cookie",
     "Prova a chiudere automaticamente i banner di consenso"),
    ("remove_widgets", "Rimuovi widget flottanti",
     "Nasconde chat, barre social e pulsanti sospesi"),
]
_GROUPS: list[tuple[str, list[str]]] = [
    ("Pulizia della pagina", ["handle_cookie_banners", "remove_widgets"]),
    ("Contenuto", ["expand_hidden", "product_only", "attach_images"]),
]
_TOGGLES_PER_ROW = 2


def _separator() -> QFrame:
    line = QFrame()
    line.setObjectName("separator")
    line.setFixedHeight(1)
    return line


def _group_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("groupTitle")
    return label


class OptionsPanel(QWidget):
    """Grouped conversion options; the technical ones fold away."""

    def __init__(self, destination: QWidget | None = None) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self._toggles: dict[str, QCheckBox] = {}
        labels = {name: (label, tip) for name, label, tip in TOGGLES}
        for title, names in _GROUPS:
            layout.addWidget(_group_title(title))
            grid = QGridLayout()
            grid.setHorizontalSpacing(16)
            grid.setVerticalSpacing(4)
            for position, name in enumerate(names):
                box = QCheckBox(labels[name][0])
                box.setToolTip(labels[name][1])
                grid.addWidget(box, *divmod(position, _TOGGLES_PER_ROW))
                self._toggles[name] = box
            for column in range(_TOGGLES_PER_ROW):
                grid.setColumnStretch(column, 1)
            layout.addLayout(grid)
            layout.addWidget(_separator())

        if destination is not None:
            layout.addWidget(_group_title("Cartella di destinazione"))
            layout.addWidget(destination)
            layout.addWidget(_separator())

        self._width = QSpinBox()
        self._width.setRange(320, 5000)
        self._width.setSingleStep(20)
        self._width.setSuffix(" px")
        self._width.setToolTip("Larghezza del PDF; l'altezza è dinamica e continua")

        self._concurrency = QSpinBox()
        self._concurrency.setRange(1, 10)
        self._concurrency.setToolTip("Quante pagine convertire contemporaneamente")

        self._timeout = QSpinBox()
        self._timeout.setRange(5, 300)
        self._timeout.setSuffix(" s")
        self._timeout.setToolTip("Tempo massimo di attesa per ogni pagina")

        self._retries = QSpinBox()
        self._retries.setRange(0, 5)
        self._retries.setToolTip("Tentativi aggiuntivi in caso di errore")

        self._conflict = QComboBox()
        self._conflict.addItems(["rename", "overwrite"])
        self._conflict.setToolTip("Cosa fare se un file con lo stesso nome esiste già")

        header = QHBoxLayout()
        self._disclosure = QPushButton("Opzioni avanzate")
        self._disclosure.setObjectName("disclosure")
        self._disclosure.setCursor(Qt.CursorShape.PointingHandCursor)
        self._disclosure.clicked.connect(self.toggle_advanced)
        header.addWidget(self._disclosure)
        header.addStretch()
        self._summary = QLabel()
        self._summary.setObjectName("hint")
        header.addWidget(self._summary)
        layout.addLayout(header)

        self._advanced = QWidget()
        self._advanced.setObjectName("plain")
        fields = QGridLayout(self._advanced)
        fields.setContentsMargins(0, 0, 0, 0)
        fields.setHorizontalSpacing(10)
        for position, (label, field) in enumerate((
            ("Larghezza PDF", self._width),
            ("Conversioni parallele", self._concurrency),
            ("Timeout per pagina", self._timeout),
            ("Tentativi (retry)", self._retries),
            ("Conflitti file", self._conflict),
        )):
            row, pair = divmod(position, 2)
            caption = QLabel(label)
            caption.setBuddy(field)
            fields.addWidget(caption, row, 2 * pair)
            fields.addWidget(field, row, 2 * pair + 1)
        fields.setColumnStretch(1, 1)
        fields.setColumnStretch(3, 1)
        self._advanced.setVisible(False)
        layout.addWidget(self._advanced)
        layout.addStretch()

        self._concurrency.valueChanged.connect(self._update_summary)
        self._update_summary()
        self._update_chevron()

    def toggle_advanced(self) -> None:
        self._advanced.setVisible(not self._advanced.isVisible())
        self._update_chevron()

    def advanced_visible(self) -> bool:
        return self._advanced.isVisible()

    def summary_text(self) -> str:
        return self._summary.text()

    def _update_chevron(self) -> None:
        chevron = "chevron_down" if not self._advanced.isHidden() else "chevron_right"
        self._disclosure.setIcon(icon(chevron, color("text")))

    def _update_summary(self) -> None:
        count = self._concurrency.value()
        self._summary.setText("1 conversione alla volta" if count == 1
                              else f"{count} conversioni contemporanee")

    def load(self, s: ConversionSettings) -> None:
        self._width.setValue(s.width_px)
        self._concurrency.setValue(s.max_concurrency)
        self._timeout.setValue(s.timeout_ms // 1000)
        self._retries.setValue(s.retries)
        for name, box in self._toggles.items():
            box.setChecked(getattr(s, name))
        self._conflict.setCurrentText(s.conflict_policy.value)

    def to_settings(self, output_dir: str) -> ConversionSettings:
        return ConversionSettings(
            output_dir=output_dir,
            width_px=self._width.value(),
            max_concurrency=self._concurrency.value(),
            timeout_ms=self._timeout.value() * 1000,
            retries=self._retries.value(),
            conflict_policy=ConflictPolicy(self._conflict.currentText()),
            **{name: box.isChecked() for name, box in self._toggles.items()},
        )
