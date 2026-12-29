"""New settings: shown in the form, independent, persisted."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from dataclasses import replace

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from proshowpdf.core.models import ConversionSettings
from proshowpdf.persistence.settings_store import SettingsStore
from proshowpdf.ui.user_environment import with_user_environment
from proshowpdf.ui.widgets.options_panel import TOGGLES, OptionsPanel

_FLAGS = [name for name, _label, _tip in TOGGLES]


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _store(tmp_path) -> SettingsStore:
    return SettingsStore(QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat))


def test_every_toggle_defaults_like_the_model(qapp, tmp_path):
    settings = _store(tmp_path).load_settings("out")

    for name in _FLAGS:
        assert getattr(settings, name) is getattr(ConversionSettings(output_dir="out"), name)


@pytest.mark.parametrize("flag", _FLAGS)
def test_each_toggle_is_independent_and_persisted(qapp, tmp_path, flag):
    base = ConversionSettings(output_dir="out")
    changed = replace(base, **{flag: not getattr(base, flag)})
    panel = OptionsPanel()
    panel.load(changed)
    _store(tmp_path).save_settings(panel.to_settings("out"))

    loaded = _store(tmp_path).load_settings("out")

    for name in _FLAGS:
        assert getattr(loaded, name) is getattr(changed, name)


def test_user_environment_is_taken_from_the_system(qapp):
    settings = with_user_environment(ConversionSettings(output_dir="out"))

    assert "_" not in settings.locale and len(settings.locale) >= 2
    assert settings.color_scheme in ("light", "dark")
    assert settings.device_scale_factor >= 1.0
