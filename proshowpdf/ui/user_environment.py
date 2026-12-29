"""Make the conversion browser look at pages the way the user's own does."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QLocale, Qt
from PySide6.QtGui import QGuiApplication

from proshowpdf.core.models import ConversionSettings


def with_user_environment(settings: ConversionSettings) -> ConversionSettings:
    """Copy Windows language, app theme and screen scale into the settings.

    The time zone needs nothing: Chromium already uses the system's.
    """
    name = QLocale.system().name()
    locale = name.replace("_", "-") if name and name != "C" else settings.locale
    scheme = QGuiApplication.styleHints().colorScheme()
    screen = QGuiApplication.primaryScreen()
    return replace(
        settings,
        locale=locale,
        color_scheme="dark" if scheme == Qt.ColorScheme.Dark else "light",
        device_scale_factor=max(1.0, screen.devicePixelRatio()) if screen else 1.0,
    )
