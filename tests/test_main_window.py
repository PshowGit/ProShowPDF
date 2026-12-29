"""At small window sizes the controls must scroll, never overlap."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from proshowpdf.bridge.controller import ConversionController
from proshowpdf.persistence.settings_store import SettingsStore
from proshowpdf.ui.main_window import MainWindow
from proshowpdf.ui.theme import apply_theme


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_no_section_is_squeezed_at_minimum_size(qapp, tmp_path, theme):
    qs = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    qs.setValue("auto_update_enabled", False)
    apply_theme(qapp, theme)
    window = MainWindow(ConversionController(), SettingsStore(qs))

    window.resize(window.minimumSize())
    window.show()
    for _ in range(10):
        qapp.processEvents()

    squeezed = {type(w).__name__: (w.height(), w.minimumSizeHint().height())
                for w in (window._url_input, window._options, window._progress, window._results)
                if w.height() < w.minimumSizeHint().height()}
    window.close()
    qapp.setStyleSheet("")
    assert squeezed == {}
